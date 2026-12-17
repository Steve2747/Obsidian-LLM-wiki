from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .paths import RUNTIME_DIR, caches_root


class GitCheckpointError(RuntimeError):
    pass


class GitStateUnsafe(GitCheckpointError):
    pass


def _git(
    root: Path,
    args: Iterable[str],
    *,
    env: Optional[Dict[str, str]] = None,
    check: bool = True,
) -> subprocess.CompletedProcess:
    command = ["git", "-C", str(root), *args]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
    except OSError as exc:
        result = subprocess.CompletedProcess(
            command,
            127,
            stdout="",
            stderr=f"Git executable unavailable: {exc}",
        )
    if check and result.returncode:
        detail = result.stderr.strip() or result.stdout.strip() or "unknown Git error"
        raise GitCheckpointError(f"{' '.join(command[3:])}: {detail}")
    return result


def repository_parent(root: Path) -> Optional[str]:
    inside = _git(root, ["rev-parse", "--is-inside-work-tree"], check=False,
                  env={**os.environ, "LC_ALL": "C"})
    if inside.returncode:
        # A failed probe is not proof that an existing repository is absent.
        # Preserve non-Git use while failing before any known-Git mutation.
        if any((path / ".git").exists() or (path / ".git").is_symlink()
               for path in (root.resolve(), *root.resolve().parents)):
            detail = inside.stderr.strip() or inside.stdout.strip() or "no diagnostic"
            raise GitCheckpointError(
                f"Git discovery failed for an existing repository (exit {inside.returncode}): {detail}"
            )
        if inside.returncode != 127 and "not a git repository" not in inside.stderr.lower():
            detail = inside.stderr.strip() or inside.stdout.strip() or "no diagnostic"
            raise GitCheckpointError(f"Git could not establish repository absence (exit {inside.returncode}): {detail}")
        return None
    if inside.stdout.strip() != "true":
        raise GitCheckpointError("Git discovered a repository without a usable work tree")
    top = _git(root, ["rev-parse", "--show-toplevel"]).stdout.strip()
    if Path(top).resolve() != root.resolve():
        # A paired discovery record names the contained Library; an arbitrary
        # child directory must never gain checkpoint authority over its parent.
        from .locations import resolve_locations, LocationError
        try:
            locations = resolve_locations(root)
            host = resolve_locations(Path(top))
        except (OSError, ValueError, LocationError) as exc:
            raise GitCheckpointError(f"Git Library pairing could not be verified: {exc}") from exc
        if (not locations.library_id or locations.library_root != root.resolve()
                or locations.vault_root != Path(top).resolve()
                or host.library_id != locations.library_id
                or host.library_root != root.resolve()):
            raise GitCheckpointError("Git checkpoint requires the current matching vault/Library identity")
        marker = Path(top) / ".git"
        if marker.is_symlink() or not marker.is_dir():
            raise GitCheckpointError("Contained Git checkpoints require a standalone local repository")
        common = _git(root, ["rev-parse", "--path-format=absolute", "--git-common-dir"]).stdout.strip()
        if Path(common).resolve() != marker or (marker / "worktrees").exists():
            raise GitCheckpointError("Contained Git checkpoints cannot use shared/external Gitdirs")
    return _git(root, ["rev-parse", "HEAD"]).stdout.strip()


def _tracked(root: Path, rel: str) -> bool:
    return _git(root, ["ls-files", "--error-unmatch", "--", rel], check=False).returncode == 0


def _ignored(root: Path, rel: str) -> bool:
    return _git(root, ["check-ignore", "-q", "--", rel], check=False).returncode == 0


def checkpoint_paths(root: Path, paths: Iterable[str]) -> List[str]:
    result = []
    for rel in sorted(set(paths)):
        if rel == RUNTIME_DIR or rel.startswith(f"{RUNTIME_DIR}/"):
            continue
        if _tracked(root, rel) or (root / rel).exists() and not _ignored(root, rel):
            result.append(rel)
    return result


def _only_managed_region_differs(
    root: Path,
    rel: str,
    markers: Tuple[str, str],
) -> bool:
    """Return true when a tracked file differs only inside one managed region.

    Compare both the worktree and index with ``HEAD``. This preserves staged
    human edits even when an unstaged edit cancels them in the worktree, while
    allowing a deterministic projection such as the Home status block into the next
    receipt-backed transaction.
    """

    path = root / rel
    if not path.is_file():
        return False
    baseline = _git(root, ["show", f"HEAD:./{rel}"], check=False)
    if baseline.returncode:
        return False
    try:
        current = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    start_marker, end_marker = markers

    def outside_region(text: str) -> Optional[Tuple[str, str]]:
        if text.count(start_marker) != 1 or text.count(end_marker) != 1:
            return None
        start = text.find(start_marker)
        end = text.find(end_marker, start + len(start_marker))
        if end < 0:
            return None
        return text[:start], text[end + len(end_marker) :]

    staged = _git(root, ["show", f":./{rel}"], check=False)
    if staged.returncode:
        return False
    before = outside_region(baseline.stdout)
    after = outside_region(current)
    indexed = outside_region(staged.stdout)
    return before is not None and before == after and before == indexed


def assert_paths_clean(
    root: Path,
    paths: Iterable[str],
    *,
    managed_regions: Optional[Dict[str, Tuple[str, str]]] = None,
) -> None:
    selected = checkpoint_paths(root, paths)
    if not selected:
        return
    managed_regions = managed_regions or {}
    changed = []
    for rel in selected:
        result = _git(
            root,
            ["status", "--porcelain=v1", "--untracked-files=all", "--", rel],
        )
        if not result.stdout.strip():
            continue
        markers = managed_regions.get(rel)
        if markers and _only_managed_region_differs(root, rel, markers):
            continue
        changed.append(rel)
    if changed:
        raise GitStateUnsafe(
            "Git checkpoint paths already contain user changes: "
            + ", ".join(sorted(changed))
            + ". Inspect those paths with git status and git diff. Preserve or commit your intended edits, then preview again; unrelated dirty paths need no change."
        )


def _identity_env(root: Path, index_path: Path) -> Dict[str, str]:
    env = dict(os.environ)
    env["GIT_INDEX_FILE"] = str(index_path)
    author_name = _git(root, ["config", "user.name"], check=False).stdout.strip()
    author_email = _git(root, ["config", "user.email"], check=False).stdout.strip()
    if not author_name:
        env["GIT_AUTHOR_NAME"] = "LLM Wiki Librarian"
        env["GIT_COMMITTER_NAME"] = "LLM Wiki Librarian"
    if not author_email:
        env["GIT_AUTHOR_EMAIL"] = "librarian@llm-wiki.local"
        env["GIT_COMMITTER_EMAIL"] = "librarian@llm-wiki.local"
    return env


def _reconcile_user_index(root: Path, commit: str, paths: Iterable[str]) -> None:
    """Advance only librarian-owned index entries to the new checkpoint tree."""

    top = Path(_git(root, ["rev-parse", "--show-toplevel"]).stdout.strip()).resolve()
    for rel in paths:
        repository_rel = (root.resolve() / rel).relative_to(top).as_posix()
        entry = _git(root, ["ls-tree", commit, "--", rel]).stdout.strip()
        if not entry:
            _git(top, ["update-index", "--force-remove", "--", repository_rel])
            continue
        metadata, reported_path = entry.split("\t", 1)
        mode, object_type, object_id = metadata.split()
        if object_type != "blob" or reported_path != rel:
            raise GitCheckpointError(f"unexpected Git tree entry for {rel}")
        _git(
            top,
            ["update-index", "--add", "--cacheinfo", mode, object_id, repository_rel],
        )


def create_checkpoint_commit(
    root: Path,
    expected_parent: str,
    paths: Iterable[str],
    run_id: str,
    receipt_id: str,
    mode: str,
    verdict: str,
) -> Dict[str, Any]:
    current_parent = repository_parent(root)
    if current_parent != expected_parent:
        raise GitStateUnsafe(
            f"Git parent changed: expected {expected_parent}, current {current_parent}"
        )
    selected = checkpoint_paths(root, paths)
    if not selected:
        return {
            "status": "no_checkpointable_changes",
            "expected_parent": expected_parent,
            "resulting_commit": None,
            "paths": [],
        }

    cache = caches_root(root)
    cache.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix="git-index-", dir=str(cache))
    os.close(descriptor)
    index_path = Path(temporary)
    index_path.unlink()
    env = _identity_env(root, index_path)
    try:
        _git(root, ["read-tree", expected_parent], env=env)
        _git(root, ["add", "-A", "--", *selected], env=env)
        changed = _git(root, ["diff", "--cached", "--quiet"], env=env, check=False)
        if changed.returncode == 0:
            return {
                "status": "no_changes",
                "expected_parent": expected_parent,
                "resulting_commit": None,
                "paths": selected,
            }
        if changed.returncode != 1:
            from wanderloots_expansions.kernel import _safe_error

            detail = _safe_error(changed.stderr.strip() or "no Git stderr")
            raise GitCheckpointError(
                "could not inspect the isolated Git index "
                f"(git diff --cached --quiet exit {changed.returncode}): {detail}"
            )
        message = (
            f"llm-wiki: run {run_id} — apply {len(selected)}\n\n"
            f"Receipt: {receipt_id}\n"
            f"Mode: {mode}\n"
            f"Verdict: {verdict}"
        )
        _git(root, ["commit", "--no-verify", "-m", message], env=env)
        commit = _git(root, ["rev-parse", "HEAD"]).stdout.strip()
        _reconcile_user_index(root, commit, selected)
        return {
            "status": "committed",
            "expected_parent": expected_parent,
            "resulting_commit": commit,
            "paths": selected,
        }
    finally:
        if index_path.exists():
            index_path.unlink()


def create_receipt_checkpoint(
    root: Path,
    receipt: Dict[str, Any],
    paths: Iterable[str],
) -> Dict[str, Any]:
    """Commit the terminal receipt after its content commit without recursion.

    The receipt records the content commit. This follow-up commit contains the
    immutable receipt and compact receipt index, so the receipt never needs to
    contain (and therefore hash) the commit that contains itself.
    """

    git = receipt.get("git") or {}
    content_commit = git.get("resulting_commit")
    if git.get("status") != "committed" or not content_commit:
        return {
            "status": "unavailable",
            "expected_parent": content_commit,
            "resulting_commit": None,
            "paths": [],
        }
    if repository_parent(root) != content_commit:
        raise GitStateUnsafe(
            "Git parent changed before the terminal receipt checkpoint"
        )
    return create_checkpoint_commit(
        root,
        content_commit,
        paths,
        receipt["run_id"],
        receipt["receipt_id"],
        "receipt",
        receipt["verdict"],
    )
