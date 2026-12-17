from __future__ import annotations

import base64
import binascii
import errno
import os
import shutil
import stat
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .contracts import content_sha256
from .paths import (
    DURABLE_REVIEW_CASES_INDEX,
    DURABLE_REVIEW_CASES_DIR,
    DURABLE_REVIEW_DECISIONS_INDEX,
    DURABLE_SOURCE_INDEX,
    DURABLE_EVIDENCE_INDEX,
    RUNTIME_PENDING_BACKUPS_DIR,
    checkpoint_path as operational_checkpoint_path,
    checkpoints_root,
    receipt_path,
    run_root,
    staging_root,
)
from .storage import (
    UnsafePathError,
    atomic_write_bytes,
    atomic_write_path_problem,
    atomic_write_json,
    file_lock,
    read_json,
    resolve_mutation_target as resolve_relative,
)


FINAL_PHASES = {"finalized", "recovered"}
RECOVERABLE_PHASES = {"prepared", "files_applied", "committed", "backup_recorded"}
ALLOWED_APPLY_PREFIXES = (
    "Wiki/",
    "Review/",
    f"{DURABLE_REVIEW_CASES_DIR}/",
)
ALLOWED_APPLY_EXACT = {
    "Schema/source-manifest.jsonl",
    DURABLE_REVIEW_DECISIONS_INDEX,
    DURABLE_REVIEW_CASES_INDEX,
    DURABLE_SOURCE_INDEX,
    DURABLE_EVIDENCE_INDEX,
}


class TransactionError(RuntimeError):
    pass


class BaseRevisionChanged(TransactionError):
    pass


class RecoveryConflict(TransactionError):
    pass


class InjectedCrash(TransactionError):
    pass


def io_error_reason(exc: OSError) -> str:
    """Keep I/O failure distinct from absence; never probe by changing a file."""
    if getattr(exc, "winerror", None) in {32, 33} or exc.errno in {errno.EBUSY, errno.ETXTBSY}:
        return "File is locked or busy; close the owning application and preview again"
    if isinstance(exc, PermissionError):
        return "Permission denied; make the selected local file/directory accessible and preview again"
    if isinstance(exc, FileNotFoundError):
        return "Selected file or directory is missing; restore it and preview again"
    detail = exc.strerror or type(exc).__name__
    return f"I/O check failed ({detail}); verify local file availability and preview again"


def path_io_problem(path: Path, *, writing: bool = False, missing_ok: bool = False) -> str | None:
    """Metadata-only availability/permission check. No hydration or lock guarantee."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None if missing_ok else "Selected file or directory is missing; restore it and preview again"
    except OSError as exc:
        return io_error_reason(exc)
    if stat.S_ISLNK(info.st_mode) or (hasattr(path, "is_junction") and path.is_junction()):
        return "Linked files/directories are unsupported; select an ordinary local location"
    if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
        return "Expected an ordinary local file or directory"
    if ((getattr(info, "st_flags", 0) or 0) & getattr(stat, "UF_DATALESS", 0x40000000)
            or (getattr(info, "st_file_attributes", 0) or 0) & (0x1000 | 0x40000 | 0x400000)):
        return "Offline/cloud placeholder; make the selected files available locally before previewing (no download was requested)"
    if not info.st_mode & 0o444 or not os.access(path, os.R_OK):
        return "File/directory is unreadable; check permissions and local availability"
    if writing and (not info.st_mode & 0o222 or not os.access(path, os.W_OK)):
        return "File/directory is read-only; check write permissions before previewing"
    return None


def _write_parent_problem(path: Path) -> str | None:
    parent = path.parent
    while True:
        try:
            info = parent.lstat()
        except FileNotFoundError:
            if parent == parent.parent:
                return "No existing local parent directory"
            parent = parent.parent
            continue
        except OSError as exc:
            return io_error_reason(exc)
        if stat.S_ISLNK(info.st_mode) or (hasattr(parent, 'is_junction') and parent.is_junction()):
            raise UnsafePathError('symlink/junction write parent is forbidden: '+str(parent))
        if not stat.S_ISDIR(info.st_mode):
            return "Write parent must be an ordinary directory"
        problem = path_io_problem(parent, writing=True)
        if problem:
            return problem
        if os.name != "nt" and (not info.st_mode & 0o111 or not os.access(parent, os.X_OK)):
            return "Write parent is not traversable; check directory permissions"
        return None


def file_sha256(path: Path) -> Optional[str]:
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise TransactionError(f"{path}: {io_error_reason(exc)}") from exc
    if not stat.S_ISREG(info.st_mode):
        raise TransactionError(f"{path}: expected a regular file")
    problem = path_io_problem(path)
    if problem:
        raise TransactionError(f"{path}: {problem}")
    try:
        return content_sha256(path.read_bytes())
    except OSError as exc:
        raise TransactionError(f"{path}: {io_error_reason(exc)}") from exc


DIRECTORY_OPERATIONS = {'remove_empty_directory', 'restore_empty_directory'}


def directory_metadata(path: Path) -> dict | None:
    """Bound ordinary empty-folder metadata; contents are never read as files."""
    try:info=path.lstat()
    except FileNotFoundError:return None
    if (not stat.S_ISDIR(info.st_mode) or path.is_symlink()
            or (getattr(info,'st_file_attributes',0) or 0)&(0x400|0x2|0x4)
            or path.is_mount()):
        raise TransactionError(f'{path}: linked, hidden, system or mounted directory is protected')
    if hasattr(os,'geteuid') and info.st_uid!=os.geteuid():
        raise TransactionError(f'{path}: directory ownership is unverified')
    if stat.S_IMODE(info.st_mode)&0o7000 or info.st_gid!=path.parent.stat().st_gid:
        raise TransactionError(f'{path}: custom directory permissions/group require manual preservation')
    if hasattr(os,'listxattr') and os.listxattr(path,follow_symlinks=False):
        raise TransactionError(f'{path}: directory metadata requires manual preservation')
    return {'identity':[info.st_dev,info.st_ino,info.st_uid,info.st_gid],
            'mode':stat.S_IMODE(info.st_mode),'uid':info.st_uid,'gid':info.st_gid}


def directory_sha256(path: Path) -> str | None:
    meta=directory_metadata(path)
    return content_sha256({'empty_directory_metadata':{key:meta[key] for key in ('mode','uid','gid')}}) if meta else None


def _record_sha256(path: Path, record: dict) -> str | None:
    return directory_sha256(path) if record['operation'] in DIRECTORY_OPERATIONS else file_sha256(path)


def file_mode(path: Path) -> int | None:
    try:
        return stat.S_IMODE(path.lstat().st_mode)
    except FileNotFoundError:
        return None


def file_mode_matches(path: Path, record: dict, side: str) -> bool:
    key = f"{side}_mode"
    return os.name == "nt" or key not in record or file_mode(path) == record[key]


def _write_record_bytes(path: Path, payload: bytes, record: dict, side: str) -> None:
    mode = record.get(f"{side}_mode") if os.name != "nt" else None
    if mode is None:
        atomic_write_bytes(path, payload)
    else:
        atomic_write_bytes(path, payload, mode=mode)


def _directory_children(path: Path, allowed: set[Path], error=BaseRevisionChanged) -> None:
    if any(child not in allowed for child in path.iterdir()):
        raise error(f'{path}: directory contains hidden, custom or newly appeared entries; no recursive deletion is allowed')


def _prepare_directory_record(root: Path, change: dict, changes: list, allowed_paths) -> dict:
    rel=change['path'];target=resolve_relative(root,rel);operation=change['operation']
    if rel in {'','.'} or rel not in set(allowed_paths or []) or any(part.casefold() in {'.git','human','.wanderloots-llm-wiki'} or part.casefold().startswith('.obsidian') for part in Path(rel).parts):
        raise UnsafePathError('Directory cleanup requires exact non-protected organization paths')
    meta=directory_metadata(target);base=directory_sha256(target)
    if base!=change.get('base_sha256'):raise BaseRevisionChanged(f'{rel}: directory changed after preview')
    expected=change.get('directory_metadata')
    if (not isinstance(expected,dict) or set(expected)!={'identity','mode','uid','gid'}
            or any(type(expected.get(key)) is not int for key in ('mode','uid','gid'))
            or not 0<=expected['mode']<=0o777 or expected['uid']<0 or expected['gid']<0
            or not isinstance(expected['identity'],list) or len(expected['identity'])!=4
            or any(type(value) is not int or value<0 for value in expected['identity'])
            or expected['identity'][2:]!=[expected['uid'],expected['gid']]):
        raise TransactionError('Directory cleanup requires its reviewed metadata')
    if operation=='remove_empty_directory':
        if meta!=expected or not meta or not all(meta['identity'][:2]):raise BaseRevisionChanged(f'{rel}: directory identity is unverified or changed')
        allowed={resolve_relative(root,row['path']) for row in changes if row['operation']=='remove_empty_directory'}
        _directory_children(target,allowed)
        result=None
    else:
        if meta is not None:raise BaseRevisionChanged(f'{rel}: restore directory target is occupied')
        result=content_sha256({'empty_directory_metadata':{key:expected[key] for key in ('mode','uid','gid')}})
    return {'operation':operation,'path':rel,'base_sha256':base,'result_sha256':result,
            'stage_ref':None,'content_encoding':None,'backup_ref':None,'existed':meta is not None,
            'directory_metadata':expected}


def _restore_directory(target: Path, expected: dict) -> dict:
    if (hasattr(os,'geteuid') and expected['uid']!=os.geteuid()) or target.parent.stat().st_gid!=expected['gid']:
        raise RecoveryConflict('Directory ownership cannot be restored without changing ownership; retain the journal')
    target.mkdir(mode=expected['mode'])
    target.chmod(expected['mode'])
    meta=directory_metadata(target)
    if any(meta[key]!=expected[key] for key in ('mode','uid','gid')):
        raise RecoveryConflict('Restored directory metadata differs; preserve the journal')
    return meta


def _recover_directory_changes(root: Path, run_id: str, checkpoint: dict) -> dict:
    phase=checkpoint['phase']
    if phase=='committed':raise RecoveryConflict('Directory cleanup cannot participate in a Git commit transaction')
    records=checkpoint['changes'] if phase in {'files_applied','backup_recorded'} else [row for row in checkpoint['changes'] if row.get('applied') or row.get('mutation_pending')]
    skip=set()
    created={resolve_relative(root,row['path']) for row in records if row['operation']=='restore_empty_directory'}
    restored={resolve_relative(root,row['path']) for row in records if row.get('directory_recovered') and row['operation']=='remove_empty_directory'}
    # Validate every inverse before changing any directory. A new file or a
    # replacement directory is never removed to make compensation succeed.
    for row in records:
        target=resolve_relative(root,row['path']);meta=directory_metadata(target)
        if row.get('directory_recovered'):
            if row['operation']=='restore_empty_directory':
                if meta is not None:raise RecoveryConflict('Later directory edit blocks recovery')
            else:
                if meta!=row.get('directory_recovery_metadata'):raise RecoveryConflict('Recovered directory changed; preserve later edits')
                _directory_children(target,restored,RecoveryConflict)
            skip.add(row['path']);continue
        if row['operation']=='remove_empty_directory':
            if meta is not None:
                if row.get('mutation_pending') and not row.get('applied') and meta==row['directory_metadata']:
                    skip.add(row['path']);continue
                raise RecoveryConflict('Directory was replaced after cleanup; no directories restored')
        else:
            if meta is None and row.get('mutation_pending') and not row.get('applied'):
                skip.add(row['path']);continue
            if not meta or meta!=row.get('directory_result_metadata'):
                raise RecoveryConflict('Directory creation is not proven unchanged; preserve the journal')
            _directory_children(target,created,RecoveryConflict)
    for row in reversed(records):
        if row['path'] in skip:continue
        target=resolve_relative(root,row['path'])
        if row['operation']=='remove_empty_directory':
            row['directory_recovery_metadata']=_restore_directory(target,row['directory_metadata'])
        else:
            if directory_metadata(target)!=row['directory_result_metadata']:raise RecoveryConflict('Directory changed before recovery')
            target.rmdir()
        row['directory_recovered']=True
        checkpoint['completed_side_effects'].append('compensate:'+row['path'])
        _set_phase(root,run_id,checkpoint,phase)
    checkpoint['recovery_action']='compensated'
    return _set_phase(root,run_id,checkpoint,'recovered')


def _validate_target(
    rel: str,
    allowed_paths: Optional[Iterable[str]] = None,
) -> None:
    explicit = set(allowed_paths or [])
    if rel in explicit:
        return
    if rel not in ALLOWED_APPLY_EXACT and not any(
        rel.startswith(prefix) for prefix in ALLOWED_APPLY_PREFIXES
    ):
        raise UnsafePathError(f"librarian apply cannot mutate {rel}")


def _checkpoint_path(root: Path, run_id: str) -> Path:
    root = root.resolve()
    return resolve_relative(root, operational_checkpoint_path(root, run_id).relative_to(root).as_posix())


def _transaction_id(run_id: str, changes: Iterable[Dict[str, Any]]) -> str:
    def digest(change: Dict[str, Any]) -> Optional[str]:
        content = change.get("content")
        if isinstance(content, str):
            return content_sha256(content)
        encoded = change.get("content_base64")
        if isinstance(encoded, str):
            try:
                return content_sha256(
                    base64.b64decode(encoded.encode("ascii"), validate=True)
                )
            except (UnicodeEncodeError, binascii.Error):
                return None
        return None

    stable = [
        {
            "operation": change["operation"],
            "path": change["path"],
            "content_sha256": digest(change),
            **{key: change[key] for key in ("base_mode", "result_mode") if key in change},
        }
        for change in changes
    ]
    return f"txn_{content_sha256({'run_id': run_id, 'changes': stable})[:24]}"


def transaction_write_preflight(root: Path, changes: List[Dict[str, Any]], *,
                                run_id: str | None = None, extra_paths=(),
                                platform_name: str | None = None,
                                inspect_io: bool = True) -> Dict[str, Any]:
    """Read-only generated-path, local I/O and conservative staging/backup budget.

    Free space and permissions are rechecked at apply. Metadata/read checks cannot
    prove absence of Windows sharing locks or prevent a concurrent change.
    """
    run_id = run_id or "run_" + "0" * 32
    transaction_id = _transaction_id(run_id, changes)
    paths = [(_checkpoint_path(root, run_id), "checkpoint")]
    stage = staging_root(root, run_id)
    backup = root / RUNTIME_PENDING_BACKUPS_DIR / transaction_id
    blocked = []
    stage_bytes = backup_bytes = atomic_peak_bytes = 0
    for index, change in enumerate(changes):
        target = resolve_relative(root, change["path"])
        paths.append((target, "source" if change["operation"] == "delete" else "target"))
        if change["operation"] in {"create","replace"}:
            paths.append((stage / f"{index:04d}.bin", "stage"))
            if isinstance(change.get("content"), str):
                size = len(change["content"].encode("utf-8"))
            elif isinstance(change.get("content_base64"), str):
                try:size = len(base64.b64decode(change["content_base64"].encode('ascii'), validate=True))
                except (UnicodeEncodeError,binascii.Error,ValueError) as exc:
                    raise TransactionError(f"{change['path']}: content_base64 must be valid canonical base64") from exc
            else:
                size = change.get("result_bytes", 0)
            stage_bytes += size
            atomic_peak_bytes = max(atomic_peak_bytes, size)
        if change.get("base_sha256") is not None and change['operation'] not in DIRECTORY_OPERATIONS:
            paths.append((backup / f"{index:04d}.bin", "backup"))
            if inspect_io:
                problem = path_io_problem(target, writing=True)
                if problem:
                    blocked.append({"path": str(target), "kind": "availability", "reason": problem})
                else:
                    try:
                        size = target.stat().st_size
                        backup_bytes += size
                        atomic_peak_bytes = max(atomic_peak_bytes, size)
                    except OSError as exc:
                        blocked.append({"path": str(target), "kind": "availability", "reason": io_error_reason(exc)})
    paths.extend((Path(path), "audit") for path in extra_paths)
    for path, kind in paths:
        problem = atomic_write_path_problem(path, platform_name=platform_name)
        if problem:
            blocked.append({"path": str(path), "kind": kind, "reason": problem})
        if inspect_io:
            problem = _write_parent_problem(path)
            if not problem and kind in {"target", "audit", "checkpoint"}:
                problem = path_io_problem(path, writing=True, missing_ok=True)
            if problem:
                blocked.append({"path": str(path), "kind": "permissions", "reason": problem})
    # Original sources already occupy disk. Additional space covers staged and
    # installed results, every original backup, two atomic transient leaves, and
    # conservative journal/receipt growth. This is an estimate, not a reservation.
    reserve = 10_000_000 + len(changes) * 8192
    required = stage_bytes * 2 + backup_bytes + atomic_peak_bytes * 2 + reserve
    storage = {"staging_bytes": stage_bytes, "backup_bytes": backup_bytes,
               "atomic_peak_bytes": atomic_peak_bytes * 2, "recovery_reserve_bytes": reserve,
               "required_free_bytes": required, "status": "not_assessed" if not inspect_io else "sufficient_at_check"}
    if inspect_io:
        try:
            free = shutil.disk_usage(root).free
            if free < required:
                storage.update(status="insufficient", available_bytes=free)
                blocked.append({"path": str(root), "kind": "storage", "reason":
                    f"Insufficient free space for staging, all backups and recovery reserve: need approximately {required} bytes, available {free}; free space and preview again"})
        except OSError as exc:
            storage["status"] = "unknown"
            blocked.append({"path": str(root), "kind": "storage", "reason": io_error_reason(exc)})
    return {"safe_to_write": not blocked, "blocked": blocked,
            "backup_layout": "indexed-flat-v1", "checked_write_paths": len(paths),
            "storage": storage, "lock_check": "Metadata/read checks only; native sharing locks and later races may still refuse apply"}


def prepare_transaction(
    root: Path,
    run_id: str,
    changes: List[Dict[str, Any]],
    expected_git_parent: Optional[str] = None,
    allowed_paths: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    root = root.resolve()
    if not changes:
        raise TransactionError("a state-changing transaction needs at least one change")
    if any(change['operation'] in DIRECTORY_OPERATIONS for change in changes):
        if expected_git_parent is not None or any(change['operation'] not in DIRECTORY_OPERATIONS for change in changes):
            raise TransactionError('Directory cleanup must use its own exact organization transaction')
    transaction_id = _transaction_id(run_id, changes)
    stage_dir = resolve_relative(root, staging_root(root, run_id).relative_to(root).as_posix())
    stage_dir.mkdir(parents=True, exist_ok=True)
    records = []
    seen = set()
    for index, change in enumerate(changes):
        operation = change.get("operation")
        rel = change.get("path")
        if operation not in {"create", "replace", "delete", *DIRECTORY_OPERATIONS}:
            raise TransactionError(f"unsupported automatic operation: {operation}")
        if not isinstance(rel, str):
            raise TransactionError("change path must be a string")
        _validate_target(rel, allowed_paths)
        if rel in seen:
            raise TransactionError(f"duplicate transaction path: {rel}")
        seen.add(rel)
        target = resolve_relative(root, rel)
        if operation in DIRECTORY_OPERATIONS:
            records.append(_prepare_directory_record(root,change,changes,allowed_paths))
            continue
        base_sha = file_sha256(target)
        declared_base = change.get("base_sha256")
        if declared_base != base_sha:
            raise BaseRevisionChanged(f"{rel}: expected base {declared_base}, current base is {base_sha}")
        if operation == "create" and base_sha is not None:
            raise BaseRevisionChanged(f"{rel}: create target already exists")
        if operation == "replace" and base_sha is None:
            raise BaseRevisionChanged(f"{rel}: replace target does not exist")
        if operation == "delete" and base_sha is None:
            raise BaseRevisionChanged(f"{rel}: delete target does not exist")
        modes = {key: change[key] for key in ("base_mode", "result_mode") if key in change}
        if modes:
            if (os.name == "nt" or rel not in (allowed_paths or ())
                    or set(modes) != {"base_mode", "result_mode"}
                    or any(value is not None and (type(value) is not int or not 0 <= value <= 0o777)
                           for value in modes.values())
                    or (modes["base_mode"] is None) != (operation == "create")
                    or (modes["result_mode"] is None) != (operation == "delete")):
                raise TransactionError(f"{rel}: invalid reviewed file mode")
            if not file_mode_matches(target, modes, "base"):
                raise BaseRevisionChanged(f"{rel}: file mode changed before staging")
        content = change.get("content")
        content_base64 = change.get("content_base64")
        payload = None
        content_encoding = None
        if operation in {"create", "replace"}:
            if isinstance(content, str) and content_base64 is None:
                payload = content.encode("utf-8")
                content_encoding = "utf-8"
            elif isinstance(content_base64, str) and content is None:
                try:
                    payload = base64.b64decode(
                        content_base64.encode("ascii"),
                        validate=True,
                    )
                except (UnicodeEncodeError, binascii.Error) as exc:
                    raise TransactionError(
                        f"{rel}: content_base64 must be valid canonical base64"
                    ) from exc
                content_encoding = "base64"
            else:
                raise TransactionError(
                    f"{rel}: provide exactly one of text content or content_base64"
                )
        stage_rel = None
        result_sha = None
        if operation in {"create", "replace"}:
            suffix = ".txt" if content_encoding == "utf-8" else ".bin"
            stage_path = stage_dir / f"{index:04d}{suffix}"
            stage_rel = stage_path.relative_to(root).as_posix()
            atomic_write_bytes(resolve_relative(root, stage_rel), payload)
            result_sha = content_sha256(payload)
        records.append(
            {
                "operation": operation,
                "path": rel,
                "base_sha256": base_sha,
                "result_sha256": result_sha,
                "stage_ref": stage_rel,
                "content_encoding": content_encoding,
                "backup_ref": None,
                "existed": base_sha is not None,
                **modes,
            }
        )
    checkpoint = {
        "transaction_id": transaction_id,
        "run_id": run_id,
        "phase": "prepared",
        "allowlisted_paths": [record["path"] for record in records],
        "base_hashes": {record["path"]: record["base_sha256"] for record in records},
        "result_hashes": {record["path"]: record["result_sha256"] for record in records},
        "completed_side_effects": [],
        "changes": records,
        "resulting_commit": None,
        "expected_parent": expected_git_parent,
        "backup_ref": f"{RUNTIME_PENDING_BACKUPS_DIR}/{transaction_id}",
        "recovery_action": None,
    }
    atomic_write_json(_checkpoint_path(root, run_id), checkpoint)
    return checkpoint


def _set_phase(root: Path, run_id: str, checkpoint: Dict[str, Any], phase: str) -> Dict[str, Any]:
    checkpoint["phase"] = phase
    atomic_write_json(_checkpoint_path(root, run_id), checkpoint)
    return checkpoint


def apply_transaction(
    root: Path,
    run_id: str,
    changes: List[Dict[str, Any]],
    fail_after_phase: Optional[str] = None,
    defer_finalize: bool = False,
    expected_git_parent: Optional[str] = None,
    allowed_paths: Optional[Iterable[str]] = None,
    blocking: bool = True,
) -> Dict[str, Any]:
    root = root.resolve()
    checkpoint_path = _checkpoint_path(root, run_id)
    if checkpoint_path.exists():
        checkpoint = read_json(checkpoint_path)
        if checkpoint.get("phase") in FINAL_PHASES:
            return checkpoint
        raise TransactionError(
            f"{run_id}: incomplete transaction at {checkpoint.get('phase')}; recover before retry"
        )
    with file_lock(root, "apply", blocking=blocking):
        budget = transaction_write_preflight(root, changes, run_id=run_id)
        if not budget["safe_to_write"]:
            first = budget["blocked"][0]
            raise TransactionError(first["reason"] + ": " + first["path"])
        checkpoint = prepare_transaction(
            root,
            run_id,
            changes,
            expected_git_parent,
            allowed_paths,
        )
        if fail_after_phase == "prepared":
            raise InjectedCrash("injected crash after prepared")
        for record in checkpoint["changes"]:
            target = resolve_relative(root, record["path"])
            current = _record_sha256(target,record)
            if current != record["base_sha256"] or not file_mode_matches(target, record, "base"):
                raise BaseRevisionChanged(
                    f"{record['path']}: expected base {record['base_sha256']}, current base is {current}"
                )
        backup_root = resolve_relative(root, checkpoint["backup_ref"])
        # Finish every verified backup before any target changes. A late
        # backup-creation failure must leave all source/destination bytes intact.
        for index, record in enumerate(checkpoint["changes"]):
            target = resolve_relative(root, record["path"])
            if _record_sha256(target,record) != record["base_sha256"] or not file_mode_matches(target, record, "base"):
                raise BaseRevisionChanged(f"{record['path']}: changed before mutation")
            if record["existed"] and record['operation'] not in DIRECTORY_OPERATIONS:
                # The checkpoint maps each compact name to its exact path and
                # base hash. Historical nested backup_ref values remain valid.
                backup = backup_root / f"{index:04d}.bin"
                backup_payload = resolve_relative(root, record["path"]).read_bytes()
                if content_sha256(backup_payload) != record["base_sha256"]:
                    raise BaseRevisionChanged(f"{record['path']}: changed before backup")
                backup = resolve_relative(root, backup.relative_to(root).as_posix())
                atomic_write_bytes(backup, backup_payload)
                if file_sha256(backup) != record["base_sha256"]:
                    raise TransactionError("Backup verification failed before target mutation")
                record["backup_ref"] = backup.relative_to(root).as_posix()
                checkpoint["completed_side_effects"].append(f"backup:{record['path']}")
                _set_phase(root, run_id, checkpoint, "prepared")
        if fail_after_phase == "backups_prepared":
            raise InjectedCrash("injected crash after all backups, before target mutation")
        for index, record in enumerate(checkpoint["changes"]):
            record["mutation_pending"] = True
            _set_phase(root, run_id, checkpoint, "prepared")
            target = resolve_relative(root, record["path"])
            if _record_sha256(target,record) != record["base_sha256"] or not file_mode_matches(target, record, "base"):
                raise BaseRevisionChanged(f"{record['path']}: changed before mutation")
            if record['operation'] in DIRECTORY_OPERATIONS:
                if record['operation']=='remove_empty_directory':
                    if directory_metadata(target)!=record['directory_metadata']:raise BaseRevisionChanged('Directory identity changed before removal')
                    target.rmdir()  # Atomic empty-only removal; never recursive.
                else:
                    record['directory_result_metadata']=_restore_directory(target,record['directory_metadata'])
                checkpoint['completed_side_effects'].append(record['operation']+':'+record['path'])
            elif record["operation"] == "delete":
                target.unlink()
                checkpoint["completed_side_effects"].append(f"delete:{record['path']}")
            else:
                stage_path = resolve_relative(root, record["stage_ref"])
                payload = stage_path.read_bytes()
                if content_sha256(payload) != record["result_sha256"]:
                    raise TransactionError("Staged bytes changed before apply")
                target = resolve_relative(root, record["path"])
                if _record_sha256(target,record) != record["base_sha256"] or not file_mode_matches(target, record, "base"):
                    raise BaseRevisionChanged(f"{record['path']}: changed before mutation")
                _write_record_bytes(target, payload, record, "result")
                checkpoint["completed_side_effects"].append(f"write:{record['path']}")
            record["applied"] = True
            record["mutation_pending"] = False
            _set_phase(root, run_id, checkpoint, "prepared")
            if fail_after_phase == f"change:{index + 1}":
                raise InjectedCrash("injected interruption between file changes")
        _set_phase(root, run_id, checkpoint, "files_applied")
        if fail_after_phase == "files_applied":
            raise InjectedCrash("injected crash after files_applied")

        _set_phase(root, run_id, checkpoint, "backup_recorded")
        if fail_after_phase == "backup_recorded":
            raise InjectedCrash("injected crash after backup_recorded")

        if not defer_finalize:
            _set_phase(root, run_id, checkpoint, "finalized")
    return checkpoint


def finalize_transaction(root: Path, run_id: str) -> Dict[str, Any]:
    root = root.resolve()
    checkpoint_path = _checkpoint_path(root, run_id)
    with file_lock(root, "apply"):
        checkpoint = read_json(checkpoint_path)
        if checkpoint.get("phase") == "finalized":
            return checkpoint
        if checkpoint.get("phase") not in {"backup_recorded", "committed"}:
            raise TransactionError(
                f"{run_id}: transaction cannot finalize from {checkpoint.get('phase')}"
            )
        return _set_phase(root, run_id, checkpoint, "finalized")


def record_git_commit(
    root: Path,
    run_id: str,
    resulting_commit: str,
) -> Dict[str, Any]:
    root = root.resolve()
    checkpoint_path = _checkpoint_path(root, run_id)
    with file_lock(root, "apply"):
        checkpoint = read_json(checkpoint_path)
        if checkpoint.get("phase") != "backup_recorded":
            raise TransactionError(
                f"{run_id}: cannot record Git commit from {checkpoint.get('phase')}"
            )
        checkpoint["resulting_commit"] = resulting_commit
        checkpoint["completed_side_effects"].append(f"commit:{resulting_commit}")
        return _set_phase(root, run_id, checkpoint, "committed")


def recover_transaction(root: Path, run_id: str) -> Dict[str, Any]:
    root = root.resolve()
    checkpoint_path = _checkpoint_path(root, run_id)
    if not checkpoint_path.exists():
        raise TransactionError(f"{run_id}: no checkpoint exists")
    with file_lock(root, "apply"):
        checkpoint = read_json(checkpoint_path)
        phase = checkpoint.get("phase")
        if phase in FINAL_PHASES:
            return checkpoint
        if phase not in RECOVERABLE_PHASES:
            raise TransactionError(f"{run_id}: unsupported recovery phase {phase}")
        run = read_json(resolve_relative(root, (run_root(root, run_id) / "run.json").relative_to(root).as_posix()))
        if (run.get("scope") or {}).get("queue_checkpoint_completion"):
            from .git_backend import repository_parent
            intent = (run.get("scope") or {}).get("queue_checkpoint_intent") or {}
            from .review_checkpoint import journal_path
            state = read_json(journal_path(root, run["scope"]["queue_checkpoint_completion"]))
            plan = state.get("plan") or {}
            if (state.get("run_id") != run_id or state.get("receipt_id") != run.get("receipt_id")
                    or state.get("state_sha256") != content_sha256({k:v for k,v in state.items() if k!="state_sha256"})
                    or plan.get("plan_id") != content_sha256({k:v for k,v in plan.items() if k!="plan_id"})
                    or plan.get("intent") != intent or plan.get("root") != str(root)):
                raise RecoveryConflict("Exact confirmed recovery-intent journal is required")
            records = checkpoint.get("changes", [])
            from .git_backend import _git
            if _git(root, ["ls-files", "--error-unmatch", "--", intent.get("path", "")], check=False).returncode == 0:
                raise RecoveryConflict("Owned recovery intent was staged outside its confirmed completion")
            if (phase == "committed" or checkpoint.get("resulting_commit")
                    or repository_parent(root) != checkpoint.get("expected_parent")
                    or len(records) != 1 or records[0].get("path") != intent.get("path")
                    or records[0].get("operation") != "create" or records[0].get("existed")
                    or records[0].get("base_sha256") is not None
                    or records[0].get("result_sha256") != intent.get("sha256")):
                raise RecoveryConflict("A queued checkpoint may already be committed; only its exact confirmed completion plan may resume. Intent-only rollback is refused")
        terminal_receipt = (
            resolve_relative(root, receipt_path(root, run["receipt_id"]).relative_to(root).as_posix())
            if run.get("receipt_id")
            else None
        )
        if (
            phase in {"backup_recorded", "committed"}
            and terminal_receipt is not None
            and terminal_receipt.exists()
        ):
            if phase == "committed":
                # A receipt may be durable before its Git commit's HEAD read
                # or user-index reconciliation succeeds. It cannot prove that
                # the terminal checkpoint completed, even with a matching ID.
                raise RecoveryConflict(
                    f"{run_id}: terminal receipt checkpoint completion is unverified; "
                    "automatic finalization refused. Preserve current commits and staging"
                )
            receipt = read_json(terminal_receipt)
            transaction = receipt.get("transaction", {})
            if transaction.get("transaction_id") == checkpoint.get(
                "transaction_id"
            ):
                checkpoint["recovery_action"] = "finished_from_terminal_receipt"
                return _set_phase(root, run_id, checkpoint, "finalized")
        if any(row['operation'] in DIRECTORY_OPERATIONS for row in checkpoint['changes']):
            if any(row['operation'] not in DIRECTORY_OPERATIONS for row in checkpoint['changes']):raise RecoveryConflict('Mixed directory checkpoint is unsupported')
            return _recover_directory_changes(root,run_id,checkpoint)
        if phase == "committed":
            from .git_backend import create_checkpoint_commit, repository_parent

            resulting_commit = checkpoint.get("resulting_commit")
            if not resulting_commit or repository_parent(root) != resulting_commit:
                raise RecoveryConflict(
                    f"{run_id}: Git HEAD changed after the interrupted librarian commit"
                )
            for record in reversed(checkpoint["changes"]):
                target = resolve_relative(root, record["path"])
                current = file_sha256(target)
                if current != record["result_sha256"] or not file_mode_matches(target, record, "result"):
                    raise RecoveryConflict(
                        f"{record['path']}: content changed after the interrupted commit"
                    )
                if record["existed"]:
                    backup_ref = record.get("backup_ref")
                    if not backup_ref:
                        raise RecoveryConflict(f"{record['path']}: backup is missing")
                    backup = resolve_relative(root, backup_ref)
                    payload = backup.read_bytes()
                    target = resolve_relative(root, record["path"])
                    if file_sha256(target) != record["result_sha256"] or not file_mode_matches(target, record, "result"):
                        raise RecoveryConflict(f"{record['path']}: changed before recovery")
                    _write_record_bytes(target, payload, record, "base")
                elif target.exists():
                    target.unlink()
                checkpoint["completed_side_effects"].append(
                    f"compensate:{record['path']}"
                )
            recovery_git = create_checkpoint_commit(
                root,
                resulting_commit,
                checkpoint["allowlisted_paths"],
                f"{run_id}-recovery",
                "receipt_recovery_pending",
                "recovery",
                "recovered",
            )
            checkpoint["recovery_commit"] = recovery_git.get("resulting_commit")
            checkpoint["completed_side_effects"].append(
                f"recovery_commit:{checkpoint['recovery_commit']}"
            )
            checkpoint["recovery_action"] = "compensating_commit"
            return _set_phase(root, run_id, checkpoint, "recovered")
        records = checkpoint["changes"] if phase in {"files_applied", "backup_recorded"} else [record for record in checkpoint["changes"] if record.get("applied") or record.get("mutation_pending")]
        if records:
            # Verify the complete compensation set before restoring anything.
            for record in records:
                target = resolve_relative(root, record["path"])
                current = file_sha256(target)
                if current == record["base_sha256"] and file_mode_matches(target, record, "base") and record.get("mutation_pending"):
                    continue
                if current != record["result_sha256"] or not file_mode_matches(target, record, "result"):
                    raise RecoveryConflict(f"{record['path']}: later edit blocks recovery")
                if record["existed"]:
                    backup = resolve_relative(root, record["backup_ref"])
                    if file_sha256(backup) != record["base_sha256"]:
                        raise RecoveryConflict("Backup changed; recovery refused")
            for record in reversed(records):
                target = resolve_relative(root, record["path"])
                current = file_sha256(target)
                if record.get("mutation_pending") and current == record["base_sha256"] and file_mode_matches(target, record, "base"):
                    continue
                if current != record["result_sha256"] or not file_mode_matches(target, record, "result"):
                    raise RecoveryConflict(
                        f"{record['path']}: current content no longer matches the interrupted transaction"
                    )
                if record["existed"]:
                    backup_ref = record.get("backup_ref")
                    if not backup_ref:
                        raise RecoveryConflict(f"{record['path']}: backup is missing")
                    backup = resolve_relative(root, backup_ref)
                    payload = backup.read_bytes()
                    target = resolve_relative(root, record["path"])
                    if file_sha256(target) != record["result_sha256"] or not file_mode_matches(target, record, "result"):
                        raise RecoveryConflict(f"{record['path']}: changed before recovery")
                    _write_record_bytes(target, payload, record, "base")
                elif target.exists():
                    target.unlink()
                checkpoint["completed_side_effects"].append(f"compensate:{record['path']}")
        checkpoint["recovery_action"] = "compensated"
        _set_phase(root, run_id, checkpoint, "recovered")
    return checkpoint


def incomplete_transactions(root: Path) -> List[Dict[str, Any]]:
    root = root.resolve()
    checkpoint_root = resolve_relative(root, checkpoints_root(root).relative_to(root).as_posix())
    if not checkpoint_root.exists():
        return []
    result = []
    for path in sorted(checkpoint_root.glob("run_*.json")):
        checkpoint = read_json(resolve_relative(root, path.relative_to(root).as_posix()))
        if checkpoint.get("phase") not in FINAL_PHASES:
            result.append(checkpoint)
    return result
