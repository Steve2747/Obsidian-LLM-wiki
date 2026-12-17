"""Read-only qualification of one standalone repository for a file migration.

Organization never stages, commits, restores or rewrites Git metadata. Its
existing file transaction owns the migration; the user reviews its normal commit.
"""
from __future__ import annotations
import hashlib
import os
from pathlib import Path
import subprocess


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _file_hash(path: Path) -> str | None:
    return _hash(path.read_bytes()) if path.is_file() else None


def _git(vault: Path, *args: str) -> str:
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    result = subprocess.run(
        ["git", "-c", "core.fsmonitor=false", "-C", str(vault), *args],
        capture_output=True, text=True, errors="surrogateescape", env=env, timeout=15,
    )
    if result.returncode:
        raise ValueError("Git could not verify the standalone repository")
    return result.stdout.rstrip("\n")


def consolidation_boundary(vault: Path, *, allow_dirty: bool = False) -> dict:
    """Return exact protected metadata plus a clean-checkpoint preview binding."""
    vault = vault.resolve()
    result = {"root": str(vault), "consolidation_supported": False}
    try:
        def refuse(reason):
            raise ValueError(reason)
        marker = vault / ".git"
        if marker.is_symlink() or not marker.is_dir():
            refuse("Git/worktree consolidation requires a standalone local .git directory; worktrees and external Gitdirs remain unsupported")
        keys=_git(vault,"config","--local","--no-includes","--name-only","--list").splitlines()
        if (marker/'config.worktree').exists() or any(key.lower()=='core.worktree' or key.lower().startswith(('include.','includeif.')) for key in keys):
            refuse("Explicit core.worktree, per-worktree or included Git configuration is outside the qualified standalone layout; preserve this checkout and review its path bindings before moving")
        if any(os.environ.get(key) for key in ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE")):
            refuse("Git environment overrides are unsupported for consolidation")
        if Path(_git(vault, "rev-parse", "--show-toplevel")).resolve() != vault:
            refuse("Git repository root must be the vault root")
        gitdir = Path(_git(vault, "rev-parse", "--absolute-git-dir")).resolve()
        common = Path(_git(vault, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
        if gitdir != marker or common != marker or (marker / "commondir").exists() or (marker / "worktrees").exists():
            refuse("Git/worktree consolidation cannot use shared or external Gitdirs")
        for parent, dirs, files in os.walk(marker, followlinks=False):
            if any((Path(parent)/name).is_symlink() for name in [*dirs, *files]):
                refuse("Git metadata symlinks are unsupported for consolidation")
            if any(name.endswith(".lock") for name in [*dirs, *files]):
                refuse("Finish the in-progress Git operation before consolidation")
            # Object contents and old reflogs are not migration inputs. Their
            # top-level symlinks and shared-object alternates are checked here.
            if Path(parent) == marker:
                dirs[:] = [name for name in dirs if name not in {"objects", "logs"}]
        if any((marker/name).exists() for name in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "REBASE_HEAD", "rebase-apply", "rebase-merge", "sequencer", "BISECT_LOG", "info/sparse-checkout", "objects/info/alternates", "modules")):
            refuse("In-progress, sparse, shared-object or submodule Git repositories are unsupported for consolidation")
        for parent, dirs, files in os.walk(vault, followlinks=False):
            if Path(parent) == vault:
                dirs.remove(".git")
            elif ".git" in dirs or ".git" in files:
                refuse("Nested Git repositories are unsupported for consolidation")
        if _git(vault, "rev-parse", "--shared-index-path"):
            refuse("Split/shared Git indexes are unsupported for consolidation")
        entries = _git(vault, "ls-files", "--stage", "-z").split("\0")
        if any(row.startswith("160000 ") for row in entries):
            refuse("Git submodules are unsupported for consolidation")
        flags = _git(vault, "ls-files", "-v", "-z").split("\0")
        if any(row and not row.startswith("H ") for row in flags):
            refuse("Sparse, unmerged or assume-unchanged Git index entries are unsupported for consolidation")
        head = _git(vault, "rev-parse", "--verify", "HEAD")
        head_ref = _git(vault, "symbolic-ref", "-q", "HEAD")
        refs = _git(vault, "show-ref", "--head")
        status = _git(vault, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=none")
        dirty = any(row and not row.startswith("?? ") for row in status.split("\0"))
        if dirty and not allow_dirty:
            refuse("Tracked Git files or the index have changes. Inspect git status and git diff, then explicitly commit your intended upgrade/edits before previewing consolidation again. No files were staged or committed; unrelated untracked files may remain")
        info = marker.stat()
        result.update(consolidation_supported=True,
            protected={"gitdir": str(gitdir), "device": info.st_dev, "inode": info.st_ino,
                "head": head, "head_ref": head_ref, "refs_sha256": _hash(refs.encode(errors="surrogateescape")),
                "index_sha256": _file_hash(marker/"index"), "config_sha256": _file_hash(marker/"config"),
                "shallow_sha256": _file_hash(marker/"shallow"), "exclude_sha256": _file_hash(marker/"info/exclude")},
            status_sha256=_hash(status.encode(errors="surrogateescape")),
            migration_commit="Explicit ordinary user-reviewed commit after verifying the move; organization never stages or commits")
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        result["reason"] = str(exc)
    return result


def assert_protected_git(vault: Path, expected: dict | None) -> None:
    """Permit expected migration dirt; refuse changed Git ownership or metadata."""
    if not isinstance(expected, dict) or not expected.get("consolidation_supported"):
        return
    current = consolidation_boundary(vault, allow_dirty=True)
    if not current.get("consolidation_supported") or current.get("protected") != expected.get("protected"):
        raise ValueError("Git repository identity, HEAD, refs or index changed since the migration preview; no Git state was rewritten. Preserve your work and inspect it before recovery/rollback")
