from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Iterable, Optional

from .contracts import content_sha256, load_json
from .paths import receipt_index_path, receipt_path, revision_ledger_path
from .storage import append_jsonl, atomic_write_text, file_lock


def render_human_log_entry(
    existing: str,
    finished_at: str,
    summary: str,
    verdict: str,
    reason_codes: Iterable[str],
    receipt_id: str,
) -> str:
    if not existing:
        existing = "# Wiki Log\n"
    if not existing.endswith("\n"):
        existing += "\n"
    return (
        existing
        + f"\n- {finished_at} — {summary} "
        + f"(`{verdict}`; {', '.join(reason_codes)}; receipt `{receipt_id}`)\n"
    )


def project_human_log(
    root: Path,
    existing: str,
    finished_at: str,
    summary: str,
    verdict: str,
    reason_codes: Iterable[str],
    receipt_id: str,
) -> Dict[str, Optional[str]]:
    policy = load_json(root / "Schema" / "librarian-policy.json")
    limit = int(policy["limits"]["log_rotation_entry_limit"])
    entry_count = sum(
        1 for line in existing.splitlines() if line.startswith("- ")
    )
    archive_path = None
    archive_content = None
    active = existing
    if limit > 0 and entry_count >= limit:
        stamp = "".join(character for character in finished_at if character.isdigit())[:14]
        digest = content_sha256(existing)[:12]
        archive_path = f"Wiki/Logs/log-{stamp}-{digest}.md"
        date = finished_at[:10]
        archive_content = (
            "---\n"
            "tags:\n"
            "  - log\n"
            "topics: []\n"
            "status: archived\n"
            f"created: {date}\n"
            f"updated: {date}\n"
            "sources: []\n"
            "source_count: 0\n"
            "aliases: []\n"
            "---\n\n"
            "# Wiki Log Archive\n\n"
            f"Preserved {entry_count} operational log entries.\n\n"
            "## Archived entries\n\n"
            f"{existing.rstrip()}\n\n"
            "## Related\n\n"
            "- [[Wiki/log]]\n\n"
            "## Sources\n\n"
            "- None (operational record).\n"
        )
        active = (
            "# Wiki Log\n\n"
            f"- {finished_at} — Rotated {entry_count} prior entries to "
            f"[[{archive_path[:-3]}|Wiki log archive]].\n"
        )
    return {
        "content": render_human_log_entry(
            active,
            finished_at,
            summary,
            verdict,
            reason_codes,
            receipt_id,
        ),
        "archive_path": archive_path,
        "archive_content": archive_content,
    }


def index_receipt(
    root: Path,
    receipt: Dict[str, Any],
    *,
    project_member_surfaces: bool = True,
    checkpoint_git: bool = True,
) -> None:
    def projection_state() -> Dict[str, str]:
        candidates = []
        review = root / "Review"
        if review.exists():
            candidates.extend(review.rglob("*.md"))
        home = root / "LLM Wiki Home.md"
        if home.is_file():
            candidates.append(home)
        return {
            path.relative_to(root).as_posix(): content_sha256(path.read_bytes())
            for path in sorted(set(candidates))
            if path.is_file()
        }

    before_projection = projection_state() if project_member_surfaces else {}
    with file_lock(root, "receipt-index"):
        append_jsonl(
            receipt_index_path(root),
            {
                "receipt_id": receipt["receipt_id"],
                "run_id": receipt["run_id"],
                "finished_at": receipt["finished_at"],
                "verdict": receipt["verdict"],
                "reason_codes": receipt["reason_codes"],
            },
        )
    if project_member_surfaces:
        # Review Markdown is a rebuildable user interface over the canonical
        # ledger. Refresh it only after the terminal receipt is durable so
        # resolved rollups never become a second source of truth.
        from .review_projection import rebuild_review_projection
        from .obsidian_surface import STATUS_START, STATUS_END, update_home_status
        from .git_backend import GitStateUnsafe, assert_paths_clean

        rebuild_review_projection(root)
        # Upgrade transactions include kit-owned surfaces in their reversible
        # checkpoint. A post-transaction Home rewrite would look like a user
        # edit and correctly block rollback, so leave that cosmetic refresh to
        # the next normal run or explicit settings command.
        operation_type = str((receipt.get("operation") or {}).get("type", ""))
        if "upgrade" not in operation_type:
            home_checkpoint_safe = True
            if (receipt.get("git") or {}).get("status") == "committed":
                try:
                    assert_paths_clean(
                        root,
                        ["LLM Wiki Home.md"],
                        managed_regions={
                            "LLM Wiki Home.md": (STATUS_START, STATUS_END),
                        },
                    )
                except GitStateUnsafe:
                    # Home is a cosmetic projection. Defer its refresh rather
                    # than include human edits in the receipt commit/index.
                    home_checkpoint_safe = False
            if home_checkpoint_safe:
                update_home_status(root)
    after_projection = (
        projection_state() if project_member_surfaces else before_projection
    )
    projection_paths = sorted(
        rel
        for rel in set(before_projection) | set(after_projection)
        if before_projection.get(rel) != after_projection.get(rel)
    )
    from .git_backend import create_receipt_checkpoint

    checkpoint_paths = [
        receipt_path(root, receipt["receipt_id"]).relative_to(root).as_posix(),
        receipt_index_path(root).relative_to(root).as_posix(),
        *projection_paths,
    ]
    revision_result = (receipt.get("operation") or {}).get(
        "revision_ledger"
    )
    revision_path = revision_ledger_path(root)
    if isinstance(revision_result, dict) and revision_path.is_file():
        checkpoint_paths.append(
            revision_path.relative_to(root).as_posix()
        )
    if checkpoint_git:
        create_receipt_checkpoint(root, receipt, checkpoint_paths)


def append_human_log(root: Path, receipt: Dict[str, Any], summary: str) -> None:
    log_path = root / "Wiki" / "log.md"
    with file_lock(root, "human-log"):
        existing = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
        log_path.parent.mkdir(parents=True, exist_ok=True)
        projection = project_human_log(
            root,
            existing,
            receipt["finished_at"],
            summary,
            receipt["verdict"],
            receipt["reason_codes"],
            receipt["receipt_id"],
        )
        if projection["archive_path"]:
            archive = root / str(projection["archive_path"])
            if archive.exists() and archive.read_text(encoding="utf-8") != projection["archive_content"]:
                raise RuntimeError(f"log archive collision: {projection['archive_path']}")
            atomic_write_text(archive, str(projection["archive_content"]))
        atomic_write_text(
            log_path,
            str(projection["content"]),
        )
    index_receipt(root, receipt)
