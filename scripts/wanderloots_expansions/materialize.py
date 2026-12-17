from __future__ import annotations

import os
import tarfile
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

from .digests import sha256_file


MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_MEMBERS = 10_000
MAX_EXPANDED_BYTES = 256 * 1024 * 1024
MAX_FILE_BYTES = 64 * 1024 * 1024


class MaterializationError(ValueError):
    pass


def materialize_trusted_tar_gz(
    release: dict[str, Any],
    archive_path: Path,
    destination_root: Path,
) -> Path:
    """Verify and safely materialize a caller-trusted bundled component archive.

    Trust in the enclosing bundle remains the caller's responsibility. This helper
    establishes that the exact archive pinned by component release metadata becomes
    a plain directory without links, special files, traversal, or overwrite.
    """

    artifact = release.get("artifact")
    if not isinstance(artifact, dict) or artifact.get("format") != "tar.gz":
        raise MaterializationError("component release does not declare a tar.gz artifact")
    archive_path = archive_path.resolve(strict=True)
    if not archive_path.is_file() or archive_path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise MaterializationError("bundled component archive is missing or exceeds the size limit")
    if sha256_file(archive_path) != artifact.get("sha256"):
        raise MaterializationError("bundled component archive digest mismatch")
    declared_root = artifact.get("payload_path")
    if not isinstance(declared_root, str) or not declared_root:
        raise MaterializationError("component release payload_path is invalid")
    if "\\" in declared_root:
        raise MaterializationError("component release payload_path contains a non-portable separator")
    root_parts = PurePosixPath(declared_root).parts
    if len(root_parts) != 1 or root_parts[0] in {".", ".."}:
        raise MaterializationError("component archive must declare one relative payload root")

    destination_root = destination_root.resolve()
    destination_root.mkdir(parents=True, exist_ok=True)
    final_root = destination_root / declared_root
    if final_root.exists():
        raise MaterializationError(f"materialization target already exists: {final_root}")

    temporary = Path(tempfile.mkdtemp(prefix=".component-", dir=destination_root))
    seen: set[str] = set()
    try:
        with tarfile.open(archive_path, mode="r:gz") as archive:
            members = archive.getmembers()
            if not members:
                raise MaterializationError("component archive is empty")
            if len(members) > MAX_MEMBERS:
                raise MaterializationError("component archive exceeds the member limit")
            file_sizes = [member.size for member in members if member.isfile()]
            if any(size < 0 or size > MAX_FILE_BYTES for size in file_sizes):
                raise MaterializationError("component archive contains an oversized file")
            if sum(file_sizes) > MAX_EXPANDED_BYTES:
                raise MaterializationError("component archive exceeds the expanded-size limit")
            for member in members:
                if "\\" in member.name:
                    raise MaterializationError(f"unsafe component archive path: {member.name}")
                path = PurePosixPath(member.name)
                if path.is_absolute() or ".." in path.parts or not path.parts or path.parts[0] != declared_root:
                    raise MaterializationError(f"unsafe component archive path: {member.name}")
                normalized = path.as_posix().rstrip("/")
                if normalized in seen:
                    raise MaterializationError(f"duplicate component archive path: {member.name}")
                seen.add(normalized)
                if member.issym() or member.islnk() or member.isdev() or member.isfifo():
                    raise MaterializationError(f"unsupported component archive member: {member.name}")
                target = temporary.joinpath(*path.parts)
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=False)
                    target.chmod(member.mode & 0o755)
                    continue
                if not member.isfile():
                    raise MaterializationError(f"unsupported component archive member: {member.name}")
                target.parent.mkdir(parents=True, exist_ok=True)
                source = archive.extractfile(member)
                if source is None:
                    raise MaterializationError(f"cannot read component archive member: {member.name}")
                descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, member.mode & 0o755 or 0o600)
                with os.fdopen(descriptor, "wb") as output:
                    while chunk := source.read(1024 * 1024):
                        output.write(chunk)
            staged_root = temporary / declared_root
            if not staged_root.is_dir():
                raise MaterializationError("component archive lacks its declared payload root")
        os.replace(staged_root, final_root)
    except Exception:
        import shutil

        shutil.rmtree(temporary, ignore_errors=True)
        raise
    else:
        temporary.rmdir()
    return final_root
