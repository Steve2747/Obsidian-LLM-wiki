"""Portable pre-install vault snapshots and non-destructive restore-to-copy."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import tempfile
import unicodedata
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .contracts import canonical_json
from .transactions import file_sha256


SNAPSHOT_MANIFEST_NAME = "vault-snapshot-manifest.json"
SNAPSHOT_CONTENT_ROOT = "vault"
SNAPSHOT_SCHEMA_VERSION = 1
SNAPSHOT_MANIFEST_LIMIT = 16 * 1024 * 1024
SNAPSHOT_FILE_LIMIT = 100_000
SNAPSHOT_SPACE_FLOOR = 16 * 1024 * 1024
SNAPSHOT_EXCLUSIONS = (
    "**/.git",
    ".wanderloots-llm-wiki/runtime/",
)
_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_WINDOWS_RESERVED = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}
_ZIP_EPOCH = (1980, 1, 1, 0, 0, 0)


class VaultSnapshotError(RuntimeError):
    pass


def default_snapshot_directory(root: Path) -> Path:
    resolved = root.resolve()
    return resolved.parent / f"{resolved.name} Backups"


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def _portable_key(relative: str, label: str) -> str:
    if not isinstance(relative, str) or not relative or relative.startswith(("/", "\\")):
        raise VaultSnapshotError(f"{label} is not a safe relative path: {relative!r}")
    if "\\" in relative or "\x00" in relative:
        raise VaultSnapshotError(f"{label} is not portable: {relative!r}")
    parts = relative.split("/")
    if any(not part or part in {".", ".."} for part in parts):
        raise VaultSnapshotError(f"{label} is not a safe relative path: {relative!r}")
    for part in parts:
        if any(ord(char) < 32 for char in part):
            raise VaultSnapshotError(f"{label} is not portable: {relative!r}")
    return unicodedata.normalize("NFC", relative)


def _validate_restore_names(manifest: Dict[str, Any]) -> None:
    if os.name != "nt":
        return
    values = list(manifest["directories"])
    values.extend(item["path"] for item in manifest["files"])
    for relative in values:
        for part in relative.split("/"):
            if part[-1:] in {" ", "."} or any(char in '<>:"|?*' for char in part):
                raise VaultSnapshotError(
                    "vault snapshot contains a filename unsupported on Windows: "
                    + relative
                )
            if part.split(".", 1)[0].upper() in _WINDOWS_RESERVED:
                raise VaultSnapshotError(
                    "vault snapshot contains a reserved Windows filename: "
                    + relative
                )


def _excluded_path(relative: str) -> bool:
    parts = tuple(part for part in relative.split("/") if part)
    return ".git" in parts or parts[:2] == (
        ".wanderloots-llm-wiki",
        "runtime",
    )


def _raise_walk_error(error: OSError) -> None:
    raise error


def _inventory(root: Path) -> Tuple[List[str], List[Tuple[str, Path, os.stat_result]]]:
    resolved = root.resolve()
    if not resolved.is_dir():
        raise VaultSnapshotError("vault root is not a directory")
    directories: List[str] = []
    files: List[Tuple[str, Path, os.stat_result]] = []
    portable: Dict[str, str] = {}
    try:
        for current_text, dirnames, filenames in os.walk(
            resolved,
            followlinks=False,
            onerror=_raise_walk_error,
        ):
            current = Path(current_text)
            kept = []
            for name in sorted(dirnames):
                child = current / name
                relative = child.relative_to(resolved).as_posix()
                if _excluded_path(relative):
                    continue
                if child.is_symlink():
                    raise VaultSnapshotError(
                        f"vault snapshot refuses symbolic-link directory: {relative}"
                    )
                key = _portable_key(relative, "vault directory")
                if key in portable:
                    raise VaultSnapshotError(
                        "vault paths collide after Unicode normalization: "
                        f"{portable[key]} and {relative}"
                    )
                portable[key] = relative
                directories.append(relative)
                kept.append(name)
            dirnames[:] = kept
            for name in sorted(filenames):
                path = current / name
                relative = path.relative_to(resolved).as_posix()
                if _excluded_path(relative):
                    continue
                if path.is_symlink():
                    raise VaultSnapshotError(
                        f"vault snapshot refuses symbolic-link file: {relative}"
                    )
                metadata = path.lstat()
                if not stat.S_ISREG(metadata.st_mode):
                    raise VaultSnapshotError(
                        f"vault snapshot refuses non-regular file: {relative}"
                    )
                key = _portable_key(relative, "vault file")
                if key in portable:
                    raise VaultSnapshotError(
                        "vault paths collide after Unicode normalization: "
                        f"{portable[key]} and {relative}"
                    )
                portable[key] = relative
                files.append((relative, path, metadata))
    except OSError as exc:
        raise VaultSnapshotError(f"vault inventory failed: {exc}") from exc
    if len(files) > SNAPSHOT_FILE_LIMIT:
        raise VaultSnapshotError(
            f"vault contains more than {SNAPSHOT_FILE_LIMIT} files; snapshot stopped"
        )
    if len(directories) > SNAPSHOT_FILE_LIMIT:
        raise VaultSnapshotError(
            f"vault contains more than {SNAPSHOT_FILE_LIMIT} directories; snapshot stopped"
        )
    return sorted(directories), sorted(files, key=lambda item: item[0])


def _inventory_identity(
    directories: Iterable[str],
    files: Iterable[Tuple[str, Path, os.stat_result]],
) -> Tuple[Tuple[str, ...], Tuple[Tuple[Any, ...], ...]]:
    return (
        tuple(directories),
        tuple(
            (
                relative,
                metadata.st_dev,
                metadata.st_ino,
                metadata.st_size,
                metadata.st_mtime_ns,
                metadata.st_mode,
            )
            for relative, _, metadata in files
        ),
    )


def _snapshot_directory(root: Path, requested: Optional[Path]) -> Path:
    resolved_root = root.resolve()
    candidate = requested or default_snapshot_directory(resolved_root)
    candidate = candidate.expanduser()
    if not candidate.is_absolute():
        candidate = resolved_root.parent / candidate
    if candidate.is_symlink():
        raise VaultSnapshotError("vault snapshot directory may not be a symbolic link")
    resolved = candidate.resolve(strict=False)
    if resolved == resolved_root or _is_within(resolved, resolved_root):
        raise VaultSnapshotError("vault snapshots must be stored outside the vault")
    try:
        resolved.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise VaultSnapshotError(f"vault snapshot directory is unavailable: {exc}") from exc
    if not resolved.is_dir():
        raise VaultSnapshotError("vault snapshot destination is not a directory")
    return resolved


def _required_space(uncompressed_bytes: int) -> int:
    return uncompressed_bytes + max(SNAPSHOT_SPACE_FLOOR, uncompressed_bytes // 20)


def _check_space(directory: Path, uncompressed_bytes: int) -> None:
    try:
        free = shutil.disk_usage(directory).free
    except OSError as exc:
        raise VaultSnapshotError(f"could not check snapshot disk space: {exc}") from exc
    required = _required_space(uncompressed_bytes)
    if free < required:
        raise VaultSnapshotError(
            f"not enough free space for a safe vault snapshot; need {required} bytes, have {free}"
        )


def _file_info(name: str, executable: bool) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=_ZIP_EPOCH)
    info.create_system = 3
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = (0o100755 if executable else 0o100644) << 16
    return info


def _directory_info(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name.rstrip("/") + "/", date_time=_ZIP_EPOCH)
    info.create_system = 3
    info.compress_type = zipfile.ZIP_STORED
    info.external_attr = 0o40755 << 16
    return info


def _stream_to_archive(
    archive: zipfile.ZipFile,
    relative: str,
    path: Path,
    before: os.stat_result,
) -> Dict[str, Any]:
    executable = bool(before.st_mode & 0o111)
    digest = hashlib.sha256()
    length = 0
    info = _file_info(f"{SNAPSHOT_CONTENT_ROOT}/{relative}", executable)
    try:
        with path.open("rb") as source, archive.open(info, "w") as destination:
            while True:
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
                length += len(chunk)
                destination.write(chunk)
        after = path.lstat()
    except OSError as exc:
        raise VaultSnapshotError(f"could not snapshot {relative}: {exc}") from exc
    identity_before = (
        before.st_dev,
        before.st_ino,
        before.st_size,
        before.st_mtime_ns,
    )
    identity_after = (
        after.st_dev,
        after.st_ino,
        after.st_size,
        after.st_mtime_ns,
    )
    if identity_before != identity_after or length != before.st_size:
        raise VaultSnapshotError(f"vault file changed while snapshotting: {relative}")
    return {
        "path": relative,
        "length": length,
        "sha256": digest.hexdigest(),
        "executable": executable,
    }


def _portable_filename(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "-", value).strip(" .-")
    return cleaned[:80] or "Agentic-Librarian-Vault"


def create_vault_snapshot(
    root: Path,
    *,
    source_version: str,
    target_version: str,
    snapshot_directory: Optional[Path] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    resolved_root = root.resolve()
    directories, inventory = _inventory(resolved_root)
    uncompressed_bytes = sum(metadata.st_size for _, _, metadata in inventory)
    destination_directory = _snapshot_directory(resolved_root, snapshot_directory)
    _check_space(destination_directory, uncompressed_bytes)
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(
        microsecond=0
    )
    stamp = current.strftime("%Y%m%dT%H%M%SZ")
    suffix = secrets.token_hex(4)
    snapshot_id = f"vault_snapshot_{stamp.lower()}_{suffix}"
    filename = (
        f"{_portable_filename(resolved_root.name)} - before "
        f"{_portable_filename(target_version)} - "
        f"{stamp} - {suffix}.zip"
    )
    destination = destination_directory / filename
    partial = destination.with_name(destination.name + ".partial")
    manifest: Dict[str, Any]
    try:
        with zipfile.ZipFile(
            partial,
            "x",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=6,
            allowZip64=True,
        ) as archive:
            for relative in directories:
                archive.writestr(
                    _directory_info(f"{SNAPSHOT_CONTENT_ROOT}/{relative}"), b""
                )
            files = [
                _stream_to_archive(archive, relative, path, metadata)
                for relative, path, metadata in inventory
            ]
            after_directories, after_inventory = _inventory(resolved_root)
            if _inventory_identity(
                directories, inventory
            ) != _inventory_identity(after_directories, after_inventory):
                raise VaultSnapshotError(
                    "vault changed while snapshotting; no snapshot was accepted"
                )
            manifest = {
                "schema_version": SNAPSHOT_SCHEMA_VERSION,
                "snapshot_id": snapshot_id,
                "created_at": current.isoformat().replace("+00:00", "Z"),
                "vault_name": resolved_root.name,
                "content_root": SNAPSHOT_CONTENT_ROOT,
                "source_version": source_version,
                "target_version": target_version,
                "excluded": list(SNAPSHOT_EXCLUSIONS),
                "directory_count": len(directories),
                "file_count": len(files),
                "uncompressed_bytes": uncompressed_bytes,
                "directories": directories,
                "files": files,
            }
            manifest_bytes = (canonical_json(manifest) + "\n").encode("utf-8")
            if len(manifest_bytes) > SNAPSHOT_MANIFEST_LIMIT:
                raise VaultSnapshotError("vault snapshot manifest is too large")
            archive.writestr(
                _file_info(SNAPSHOT_MANIFEST_NAME, False), manifest_bytes
            )
        os.replace(partial, destination)
    except Exception as exc:
        partial.unlink(missing_ok=True)
        if isinstance(exc, VaultSnapshotError):
            raise
        raise VaultSnapshotError(f"vault snapshot failed: {exc}") from exc
    try:
        archive_sha256 = file_sha256(destination)
    except OSError as exc:
        destination.unlink(missing_ok=True)
        raise VaultSnapshotError(f"vault snapshot digest failed: {exc}") from exc
    return {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "snapshot_id": snapshot_id,
        "created_at": manifest["created_at"],
        "source_version": source_version,
        "target_version": target_version,
        "path": str(destination),
        "archive_sha256": archive_sha256,
        "file_count": manifest["file_count"],
        "directory_count": manifest["directory_count"],
        "uncompressed_bytes": uncompressed_bytes,
        "excluded": list(SNAPSHOT_EXCLUSIONS),
        "manual_restore": (
            "This is a standard ZIP. If Agentic Librarian cannot start, extract it "
            "and open the vault/ folder as a separate Obsidian vault."
        ),
    }


def _require_manifest(value: Any) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise VaultSnapshotError("vault snapshot manifest must be an object")
    required = {
        "schema_version",
        "snapshot_id",
        "created_at",
        "vault_name",
        "content_root",
        "source_version",
        "target_version",
        "excluded",
        "directory_count",
        "file_count",
        "uncompressed_bytes",
        "directories",
        "files",
    }
    if set(value) != required or value.get("schema_version") != SNAPSHOT_SCHEMA_VERSION:
        raise VaultSnapshotError("unsupported vault snapshot manifest")
    if value.get("content_root") != SNAPSHOT_CONTENT_ROOT:
        raise VaultSnapshotError("vault snapshot content root is invalid")
    identity_fields = (
        "snapshot_id",
        "created_at",
        "vault_name",
        "source_version",
        "target_version",
    )
    if not all(
        isinstance(value.get(key), str) and value[key] for key in identity_fields
    ):
        raise VaultSnapshotError("vault snapshot identity is incomplete")
    try:
        created_at = datetime.fromisoformat(value["created_at"].replace("Z", "+00:00"))
    except ValueError as exc:
        raise VaultSnapshotError("vault snapshot timestamp is invalid") from exc
    if (
        not value["created_at"].endswith("Z")
        or created_at.utcoffset() != timezone.utc.utcoffset(created_at)
    ):
        raise VaultSnapshotError("vault snapshot timestamp must be UTC")
    if value.get("excluded") != list(SNAPSHOT_EXCLUSIONS):
        raise VaultSnapshotError("vault snapshot exclusion contract changed")
    for count_name in ("directory_count", "file_count", "uncompressed_bytes"):
        count = value.get(count_name)
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            raise VaultSnapshotError(f"vault snapshot {count_name} is invalid")
    directories = value.get("directories")
    files = value.get("files")
    if not isinstance(directories, list) or not isinstance(files, list):
        raise VaultSnapshotError("vault snapshot inventory is invalid")
    if value.get("directory_count") != len(directories) or value.get(
        "file_count"
    ) != len(files):
        raise VaultSnapshotError("vault snapshot inventory counts changed")
    if len(files) > SNAPSHOT_FILE_LIMIT:
        raise VaultSnapshotError("vault snapshot contains too many files")
    portable: Dict[str, str] = {}
    previous = None
    for relative in directories:
        key = _portable_key(relative, "snapshot directory")
        if previous is not None and relative <= previous:
            raise VaultSnapshotError("snapshot directories must be strictly sorted")
        previous = relative
        if key in portable:
            raise VaultSnapshotError(
                "snapshot paths collide after Unicode normalization"
            )
        portable[key] = relative
    previous = None
    total = 0
    for item in files:
        if not isinstance(item, dict) or set(item) != {
            "path",
            "length",
            "sha256",
            "executable",
        }:
            raise VaultSnapshotError("vault snapshot file record is invalid")
        relative = item.get("path")
        key = _portable_key(relative, "snapshot file")
        if previous is not None and relative <= previous:
            raise VaultSnapshotError("snapshot files must be strictly sorted")
        previous = relative
        if key in portable:
            raise VaultSnapshotError(
                "snapshot paths collide after Unicode normalization"
            )
        portable[key] = relative
        length = item.get("length")
        if not isinstance(length, int) or isinstance(length, bool) or length < 0:
            raise VaultSnapshotError("vault snapshot file length is invalid")
        if not isinstance(item.get("sha256"), str) or not _SHA256.fullmatch(
            item["sha256"]
        ):
            raise VaultSnapshotError("vault snapshot file digest is invalid")
        if not isinstance(item.get("executable"), bool):
            raise VaultSnapshotError("vault snapshot executable flag is invalid")
        total += length
    if value.get("uncompressed_bytes") != total:
        raise VaultSnapshotError("vault snapshot expanded size changed")
    return value


def _archive_inventory(
    snapshot_path: Path,
) -> Tuple[zipfile.ZipFile, Dict[str, Any], Dict[str, zipfile.ZipInfo]]:
    if not snapshot_path.is_file() or snapshot_path.is_symlink():
        raise VaultSnapshotError("vault snapshot is not a regular ZIP file")
    try:
        archive = zipfile.ZipFile(snapshot_path, "r")
    except (OSError, zipfile.BadZipFile) as exc:
        raise VaultSnapshotError("vault snapshot is not a readable ZIP file") from exc
    try:
        infos = archive.infolist()
        if len(infos) > SNAPSHOT_FILE_LIMIT * 2 + 2:
            raise VaultSnapshotError("vault snapshot contains too many archive members")
        by_name: Dict[str, zipfile.ZipInfo] = {}
        portable: Dict[str, str] = {}
        for info in infos:
            name = info.filename
            safe_name = name[:-1] if name.endswith("/") else name
            key = _portable_key(safe_name, "archive member")
            if key in portable:
                raise VaultSnapshotError(
                    "vault snapshot contains duplicate normalized paths"
                )
            portable[key] = name
            mode = info.external_attr >> 16
            kind = stat.S_IFMT(mode)
            if info.flag_bits & 0x1:
                raise VaultSnapshotError("encrypted vault snapshots are unsupported")
            if info.is_dir():
                if kind not in (0, stat.S_IFDIR):
                    raise VaultSnapshotError("snapshot directory entry is not a directory")
                if info.file_size != 0:
                    raise VaultSnapshotError("snapshot directory entry contains data")
            elif kind not in (0, stat.S_IFREG):
                raise VaultSnapshotError("snapshot contains a link or special file")
            by_name[name] = info
        manifest_info = by_name.get(SNAPSHOT_MANIFEST_NAME)
        if manifest_info is None or manifest_info.file_size > SNAPSHOT_MANIFEST_LIMIT:
            raise VaultSnapshotError("vault snapshot manifest is missing or too large")
        raw_manifest = archive.read(manifest_info)
        try:
            manifest = _require_manifest(json.loads(raw_manifest.decode("utf-8")))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise VaultSnapshotError("vault snapshot manifest is invalid JSON") from exc
        if raw_manifest != (canonical_json(manifest) + "\n").encode("utf-8"):
            raise VaultSnapshotError("vault snapshot manifest is not canonical JSON")
        expected = {SNAPSHOT_MANIFEST_NAME}
        expected.update(
            f"{SNAPSHOT_CONTENT_ROOT}/{relative}/"
            for relative in manifest["directories"]
        )
        expected.update(
            f"{SNAPSHOT_CONTENT_ROOT}/{item['path']}"
            for item in manifest["files"]
        )
        if set(by_name) != expected:
            raise VaultSnapshotError("vault snapshot archive differs from its manifest")
        for item in manifest["files"]:
            info = by_name[f"{SNAPSHOT_CONTENT_ROOT}/{item['path']}"]
            if info.file_size != item["length"]:
                raise VaultSnapshotError(
                    f"vault snapshot member size changed: {item['path']}"
                )
        return archive, manifest, by_name
    except VaultSnapshotError:
        archive.close()
        raise
    except Exception as exc:
        archive.close()
        raise VaultSnapshotError(
            f"vault snapshot archive validation failed: {exc}"
        ) from exc


def inspect_vault_snapshot(snapshot_path: Path) -> Dict[str, Any]:
    requested = snapshot_path.expanduser()
    if requested.is_symlink():
        raise VaultSnapshotError("vault snapshot may not be a symbolic link")
    resolved = requested.resolve()
    archive, manifest, _ = _archive_inventory(resolved)
    archive.close()
    return {
        "snapshot_id": manifest["snapshot_id"],
        "created_at": manifest["created_at"],
        "vault_name": manifest["vault_name"],
        "source_version": manifest["source_version"],
        "target_version": manifest["target_version"],
        "file_count": manifest["file_count"],
        "directory_count": manifest["directory_count"],
        "uncompressed_bytes": manifest["uncompressed_bytes"],
        "path": str(resolved),
        "archive_sha256": file_sha256(resolved),
    }


def _default_restore_destination(root: Path, manifest: Dict[str, Any]) -> Path:
    stamp = re.sub(r"[^0-9TZ]", "", manifest["created_at"])
    return root.resolve().parent / f"{root.resolve().name} - Restored {stamp}"


def restore_vault_snapshot(
    root: Path,
    snapshot_path: Path,
    *,
    destination: Optional[Path] = None,
    expected_archive_sha256: Optional[str] = None,
) -> Dict[str, Any]:
    resolved_root = root.resolve()
    requested_snapshot = snapshot_path.expanduser()
    if requested_snapshot.is_symlink():
        raise VaultSnapshotError("vault snapshot may not be a symbolic link")
    resolved_snapshot = requested_snapshot.resolve()
    archive, manifest, by_name = _archive_inventory(resolved_snapshot)
    try:
        _validate_restore_names(manifest)
    except VaultSnapshotError:
        archive.close()
        raise
    try:
        archive_sha256 = file_sha256(resolved_snapshot)
    except OSError as exc:
        archive.close()
        raise VaultSnapshotError(f"vault snapshot digest failed: {exc}") from exc
    if expected_archive_sha256 and archive_sha256 != expected_archive_sha256:
        archive.close()
        raise VaultSnapshotError("vault snapshot archive digest changed")
    target = destination or _default_restore_destination(resolved_root, manifest)
    target = target.expanduser()
    if not target.is_absolute():
        target = resolved_root.parent / target
    if target.is_symlink():
        archive.close()
        raise VaultSnapshotError("restore destination may not be a symbolic link")
    target = target.resolve(strict=False)
    if target == resolved_root or _is_within(target, resolved_root):
        archive.close()
        raise VaultSnapshotError("restore destination must be outside the current vault")
    if target.exists():
        archive.close()
        raise VaultSnapshotError("restore destination already exists")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        _check_space(target.parent, manifest["uncompressed_bytes"])
        temporary = Path(
            tempfile.mkdtemp(prefix=f".{target.name}.partial-", dir=str(target.parent))
        )
    except (OSError, VaultSnapshotError):
        archive.close()
        raise
    try:
        for relative in manifest["directories"]:
            (temporary / Path(*relative.split("/"))).mkdir(
                parents=True, exist_ok=True
            )
        for item in manifest["files"]:
            relative = item["path"]
            output = temporary / Path(*relative.split("/"))
            output.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            written = 0
            info = by_name[f"{SNAPSHOT_CONTENT_ROOT}/{relative}"]
            with archive.open(info, "r") as source, output.open("xb") as handle:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > item["length"]:
                        raise VaultSnapshotError(
                            f"restored file exceeds its declared length: {relative}"
                        )
                    digest.update(chunk)
                    handle.write(chunk)
            if written != item["length"] or digest.hexdigest() != item["sha256"]:
                raise VaultSnapshotError(
                    f"restored file failed checksum verification: {relative}"
                )
            output.chmod(0o755 if item["executable"] else 0o644)
        os.replace(temporary, target)
    except (OSError, VaultSnapshotError, zipfile.BadZipFile) as exc:
        shutil.rmtree(temporary, ignore_errors=True)
        if isinstance(exc, VaultSnapshotError):
            raise
        raise VaultSnapshotError(f"vault restore failed: {exc}") from exc
    finally:
        archive.close()
    return {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "snapshot_id": manifest["snapshot_id"],
        "source_version": manifest["source_version"],
        "target_version": manifest["target_version"],
        "snapshot_path": str(resolved_snapshot),
        "archive_sha256": archive_sha256,
        "restored_to": str(target),
        "verified_files": manifest["file_count"],
        "verified_directories": manifest["directory_count"],
        "current_vault_unchanged": True,
        "next_step": "Open the restored folder as a separate Obsidian vault and verify it before replacing anything.",
    }
