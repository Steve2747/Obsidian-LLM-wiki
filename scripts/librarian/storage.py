from __future__ import annotations

import json
import errno
import os
import platform
import secrets
import stat
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath
from typing import Any, Dict, Iterator, Optional

if os.name == "nt":  # pragma: no cover - exercised through injected API tests
    import msvcrt as _windows_lock_api

    _posix_lock_api = None
else:  # pragma: no branch - one backend exists on every supported platform
    import fcntl as _posix_lock_api

    _windows_lock_api = None

from .contracts import canonical_json
from .paths import locks_root


class UnsafePathError(ValueError):
    pass


class LockUnavailable(RuntimeError):
    pass


_CLAIM_POLL_SECONDS = 0.05
_INCOMPLETE_CLAIM_GRACE_SECONDS = 2.0


def lock_backend_name(platform_name: Optional[str] = None) -> str:
    return "windows" if (platform_name or os.name) == "nt" else "posix"


def _acquire_handle_lock(
    handle,
    *,
    blocking: bool,
    platform_name: Optional[str] = None,
    windows_api=None,
    posix_api=None,
) -> None:
    backend = lock_backend_name(platform_name)
    if backend == "windows":
        api = windows_api or _windows_lock_api
        if api is None:
            raise RuntimeError("Windows file-lock API is unavailable")
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write("\0")
            handle.flush()
        handle.seek(0)
        mode = api.LK_LOCK if blocking else api.LK_NBLCK
        try:
            api.locking(handle.fileno(), mode, 1)
        except OSError as exc:
            raise LockUnavailable("lock is already held") from exc
        return
    api = posix_api or _posix_lock_api
    if api is None:
        raise RuntimeError("POSIX file-lock API is unavailable")
    flags = api.LOCK_EX | (0 if blocking else api.LOCK_NB)
    try:
        api.flock(handle.fileno(), flags)
    except (BlockingIOError, OSError) as exc:
        raise LockUnavailable("lock is already held") from exc


def _release_handle_lock(
    handle,
    *,
    platform_name: Optional[str] = None,
    windows_api=None,
    posix_api=None,
) -> None:
    backend = lock_backend_name(platform_name)
    if backend == "windows":
        api = windows_api or _windows_lock_api
        if api is None:
            raise RuntimeError("Windows file-lock API is unavailable")
        handle.seek(0)
        api.locking(handle.fileno(), api.LK_UNLCK, 1)
        return
    api = posix_api or _posix_lock_api
    if api is None:
        raise RuntimeError("POSIX file-lock API is unavailable")
    api.flock(handle.fileno(), api.LOCK_UN)


def _process_identity(pid: int) -> Optional[str]:
    """Return a Linux process-birth identity when available.

    A PID alone can be reused after a container restarts. Linux exposes both a
    boot identifier and the process start tick, which lets a stale claim be
    distinguished from an unrelated process that later received the same PID.
    Other platforms safely fall back to the normal PID liveness check.
    """
    try:
        boot_id = Path("/proc/sys/kernel/random/boot_id").read_text(
            encoding="utf-8"
        ).strip()
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        fields = stat.rsplit(")", 1)[1].split()
        start_ticks = fields[19]
    except (IndexError, OSError):
        return None
    return f"{boot_id}:{start_ticks}"


def _runtime_identity() -> str:
    """Identify the process namespace that can safely verify a claim owner."""
    try:
        pid_namespace = os.readlink("/proc/self/ns/pid")
        boot_id = Path("/proc/sys/kernel/random/boot_id").read_text(
            encoding="utf-8"
        ).strip()
        return f"linux:{boot_id}:{pid_namespace}"
    except OSError:
        return f"{os.name}:{platform.node()}"


def _process_is_alive(pid: Any, identity: Any = None) -> bool:
    try:
        parsed_pid = int(pid)
    except (TypeError, ValueError):
        return False
    if parsed_pid <= 0:
        return False
    try:
        os.kill(parsed_pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    except OSError:
        return False
    if isinstance(identity, str) and identity:
        current = _process_identity(parsed_pid)
        if current is not None and current != identity:
            return False
    return True


def _read_claim_owner(claim_dir: Path) -> Dict[str, Any]:
    try:
        payload = json.loads(
            (claim_dir / "owner.json").read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _claim_is_stale(claim_dir: Path) -> bool:
    try:
        age = max(0.0, time.time() - claim_dir.stat().st_mtime)
    except FileNotFoundError:
        return True
    owner = _read_claim_owner(claim_dir)
    if owner.get("token") and owner.get("pid"):
        owner_runtime = owner.get("runtime_identity")
        if (
            isinstance(owner_runtime, str)
            and owner_runtime
            and owner_runtime != _runtime_identity()
        ):
            # A host process cannot safely check a container PID, and separate
            # containers use separate PID namespaces. Fail closed instead of
            # removing a potentially live writer's claim.
            return False
        return not _process_is_alive(
            owner.get("pid"),
            owner.get("process_identity"),
        )
    return age >= _INCOMPLETE_CLAIM_GRACE_SECONDS


def _claim_owned_by_current_process(claim_dir: Path) -> bool:
    owner = _read_claim_owner(claim_dir)
    return (
        owner.get("pid") == os.getpid()
        and owner.get("runtime_identity") == _runtime_identity()
        and owner.get("process_identity") == _process_identity(os.getpid())
    )


def _remove_stale_claim(claim_dir: Path) -> bool:
    """Remove only the unchanged atomic claim observed as stale."""
    try:
        before = claim_dir.stat()
    except FileNotFoundError:
        return True
    owner_path = claim_dir / "owner.json"
    observed = _read_claim_owner(claim_dir)
    if not _claim_is_stale(claim_dir):
        return False
    try:
        current = claim_dir.stat()
    except FileNotFoundError:
        return True
    if (current.st_dev, current.st_ino) != (before.st_dev, before.st_ino):
        return False
    if observed:
        if _read_claim_owner(claim_dir) != observed:
            return False
        try:
            owner_path.unlink()
        except FileNotFoundError:
            pass
    try:
        claim_dir.rmdir()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True


def _acquire_atomic_claim(claim_dir: Path, *, blocking: bool) -> str:
    """Acquire a mkdir-based claim that works on Docker bind mounts."""
    token = secrets.token_hex(16)
    while True:
        try:
            claim_dir.mkdir()
        except FileExistsError:
            if _claim_owned_by_current_process(claim_dir):
                raise LockUnavailable(
                    "lock is already held by the current process"
                )
            if _claim_is_stale(claim_dir) and _remove_stale_claim(claim_dir):
                continue
            if not blocking:
                raise LockUnavailable("lock is already held")
            time.sleep(_CLAIM_POLL_SECONDS)
            continue
        owner_path = claim_dir / "owner.json"
        owner = {
            "pid": os.getpid(),
            "process_identity": _process_identity(os.getpid()),
            "runtime_identity": _runtime_identity(),
            "token": token,
            "created_at": time.time(),
        }
        try:
            with owner_path.open("x", encoding="utf-8") as handle:
                json.dump(owner, handle, ensure_ascii=False, sort_keys=True)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
        except Exception:
            try:
                owner_path.unlink()
            except FileNotFoundError:
                pass
            try:
                claim_dir.rmdir()
            except OSError:
                pass
            raise
        return token


def _release_atomic_claim(claim_dir: Path, token: str) -> None:
    owner_path = claim_dir / "owner.json"
    owner = _read_claim_owner(claim_dir)
    if owner.get("token") != token:
        return
    try:
        owner_path.unlink()
    except FileNotFoundError:
        pass
    try:
        claim_dir.rmdir()
    except OSError:
        pass


def resolve_relative(root: Path, value: str) -> Path:
    rel = Path(value)
    if rel.is_absolute() or ".." in rel.parts:
        raise UnsafePathError(f"unsafe relative path: {value}")
    resolved = (root / rel).resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise UnsafePathError(f"path escapes root: {value}") from exc
    return resolved


def resolve_mutation_target(root: Path, value: str) -> Path:
    """Keep mutation authority on lexical descendants of the selected root.

    The selected Library root may itself be an alias. Its descendants must not
    redirect owned paths into human files, even when their current bytes match.
    Read-only callers retain the separate resolve_relative contract.
    """
    rel = Path(value)
    if rel.is_absolute() or ".." in rel.parts:
        raise UnsafePathError(f"unsafe relative mutation path: {value}")
    canonical_root = root.resolve()
    current = canonical_root
    for part in rel.parts:
        current = current / part
        try:
            metadata = current.lstat()
        except FileNotFoundError:
            continue
        is_reparse = bool(
            getattr(metadata, "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        )
        if stat.S_ISLNK(metadata.st_mode) or is_reparse:
            raise UnsafePathError(f"linked mutation path is not allowed: {value}")
    return current


def atomic_write_path_problem(path: Path, *, platform_name: str | None = None) -> str | None:
    """Conservative local write budget, including the sibling temporary file.

    Do not require a machine-wide Windows long-path policy. Reserve 32 units
    for the short mkstemp leaf independently of the target filename.
    """
    if (platform_name or os.name) != "nt":
        return None
    selected = PureWindowsPath(str(path))
    units = lambda value: len(str(value).encode("utf-16-le")) // 2
    if units(selected.parent) > 247:
        return "Windows directory path exceeds the supported local write budget (247 UTF-16 units)"
    if max(units(selected), units(selected.parent / ("x" * 32))) >= 260:
        return "Windows file/temporary path exceeds the supported local write budget (259 UTF-16 units)"
    if any(units(part) > 255 for part in selected.parts):
        return "Windows filename component exceeds 255 UTF-16 units"
    return None


def atomic_write_bytes(path: Path, payload: bytes, *, mode: int | None = None) -> None:
    problem = atomic_write_path_problem(path)
    if problem:
        raise OSError(errno.ENAMETOOLONG, problem, str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    # A temporary leaf must not duplicate a potentially long target filename.
    fd, temporary = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
    temp_path = Path(temporary)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is not None:
            os.chmod(temp_path, mode)
        elif path.exists():
            os.chmod(temp_path, path.stat().st_mode)
        os.replace(str(temp_path), str(path))
    finally:
        if temp_path.exists():
            temp_path.unlink()


def atomic_write_text(path: Path, text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))


def atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def read_json(path: Path, default: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if not path.exists():
        return {} if default is None else dict(default)
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return payload


def append_jsonl(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(canonical_json(payload) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


@contextmanager
def file_lock(
    root: Path,
    name: str,
    *,
    blocking: bool = True,
) -> Iterator[None]:
    root = root.resolve()
    lock_directory = locks_root(root)
    lock_path = resolve_mutation_target(root, (lock_directory / f"{name}.lock").relative_to(root).as_posix())
    claim_dir = resolve_mutation_target(root, (lock_directory / f"{name}.claim").relative_to(root).as_posix())
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        claim_token = _acquire_atomic_claim(
            claim_dir,
            blocking=blocking,
        )
    except LockUnavailable as exc:
        raise LockUnavailable(f"lock is already held: {name}") from exc
    try:
        with lock_path.open("a+", encoding="utf-8") as handle:
            try:
                _acquire_handle_lock(handle, blocking=blocking)
            except LockUnavailable as exc:
                raise LockUnavailable(
                    f"lock is already held: {name}"
                ) from exc
            try:
                yield
            finally:
                _release_handle_lock(handle)
    finally:
        _release_atomic_claim(claim_dir, claim_token)
