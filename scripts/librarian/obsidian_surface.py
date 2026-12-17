from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from .review import decision_confirmation, list_cases
from .runs import load_receipts
from .contracts import content_sha256
from .settings import load_effective_policy, settings_report
from .storage import atomic_write_text, file_lock
from .verification import verification_snapshot


STATUS_START = "<!-- llm-wiki:status:start -->"
STATUS_END = "<!-- llm-wiki:status:end -->"


def _content_counts(root: Path) -> Dict[str, int]:
    raw = root / "Raw"
    wiki = root / "Wiki"
    raw_count = sum(
        1
        for path in raw.rglob("*.md")
        if path.name != "index.md"
    ) if raw.exists() else 0
    wiki_count = sum(
        1
        for path in wiki.rglob("*.md")
        if path.name != "index.md"
        and path.name != "log.md"
        and not path.name.startswith("log-")
    ) if wiki.exists() else 0
    active = [
        case for case in list_cases(root) if case.get("status") != "resolved"
    ]
    return {
        "raw": raw_count,
        "review": len(active),
        "wiki": wiki_count,
        "contradictions": sum(
            case.get("case_type") == "contradiction" for case in active
        ),
        "deferred": sum(case.get("status") == "deferred" for case in active),
    }


def home_status(
    root: Path,
    *,
    settings_override: Dict[str, Any] | None = None,
    policy_override: Dict[str, Any] | None = None,
    settings_sha256_override: str | None = None,
) -> Dict[str, Any]:
    counts = _content_counts(root)
    settings = settings_override or settings_report(root)
    policy = policy_override or load_effective_policy(root)
    receipts = sorted(
        load_receipts(root).values(),
        key=lambda item: item.get("finished_at", ""),
        reverse=True,
    )
    latest = receipts[0] if receipts else None
    latest_case = next(
        (
            case
            for case in list_cases(root)
            if latest and case.get("case_id") == latest.get("case_id")
        ),
        None,
    )
    user_settings = policy["user_settings"]
    settings_path = root / "LLM Wiki Settings.md"
    return {
        "counts": counts,
        "mode": policy["mode"],
        "automation": user_settings["automation_preference"],
        "review_surface": user_settings["review_surface"],
        "git_checkpoints": bool(policy.get("git", {}).get("enabled")),
        "memory_enabled": bool(policy.get("memory", {}).get("enabled")),
        "memory_mode": user_settings["memory_mode"],
        "molecular_enabled": bool(
            policy.get("molecular_zettelkasten", {}).get("enabled")
        ),
        "molecular_root": policy.get(
            "molecular_zettelkasten",
            {},
        ).get("root"),
        "settings": settings,
        "settings_sha256": (
            settings_sha256_override
            if settings_sha256_override is not None
            else (
                content_sha256(settings_path.read_bytes())
                if settings_path.is_file()
                else None
            )
        ),
        "latest_receipt": latest,
        "latest_confirmation": (
            decision_confirmation(latest_case, latest)
            if latest_case
            else None
        ),
        "verification": verification_snapshot(root),
    }


def render_status_block(
    root: Path,
    *,
    status_override: Dict[str, Any] | None = None,
) -> str:
    status = status_override or home_status(root)
    counts = status["counts"]
    latest = status["latest_receipt"]
    confirmation = status.get("latest_confirmation")
    verification = status["verification"]["counts"]
    settings_label = (
        "valid"
        if status["settings"]["valid"]
        else f"{len(status['settings']['issues'])} issue(s); invalid values ignored"
    )
    latest_line = (
        f"> Last run: `{latest['verdict']}` at {latest['finished_at']} — receipt `{latest['receipt_id']}`"
        if latest
        else "> Last run: none yet"
    )
    lines = [
            STATUS_START,
            "> [!summary] Librarian status",
            (
                f"> 🟤 Raw: **{counts['raw']}** · ⚪ Review: **{counts['review']}** "
                f"· 🟡 Wiki: **{counts['wiki']}**"
            ),
            (
                f"> Mode: `{status['mode']}` · Review: `{status['review_surface']}` "
                f"· Automation: `{status['automation']}`"
            ),
            (
                f"> Git checkpoints: `{'on' if status['git_checkpoints'] else 'off'}` "
                f"· Memory: `{'on' if status['memory_enabled'] else 'off'}` "
                f"(`{status['memory_mode']}`)"
            ),
            f"> Settings: `{settings_label}`",
            (
                f"> Human verification: `{verification['current']} current` · "
                f"`{verification['stale']} stale` · "
                f"`{verification['legacy']} legacy`"
            ),
            f"<!-- llm-wiki:settings-sha256:{status['settings_sha256'] or 'none'} -->",
            latest_line,
    ]
    if confirmation:
        lines.append(
            f"> **Last decision: {confirmation['headline']}** — "
            f"{confirmation['detail']}"
        )
    if status.get("molecular_enabled"):
        lines.append(
            "> Molecular Zettelkasten: `on` · "
            "[[Molecular Zettelkasten Home|Open its learning and review area]]"
        )
    lines.append(STATUS_END)
    return "\n".join(lines)


def default_home(root: Path) -> str:
    body = "\n".join(
        [
            "---",
            'type: "LLM Wiki Home"',
            'status: "active"',
            "---",
            "",
            "# LLM Wiki Home",
            "",
            "[[Raw/index|Start with one captured source]]",
            "",
            render_status_block(root),
            "",
            "## Needs you",
            "",
            "![[LLM Wiki Library.base#Needs you]]",
            "",
            "## Recently updated Wiki",
            "",
            "![[LLM Wiki Library.base#Recently updated]]",
            "",
            "[[Wiki/index|Back to Wiki]] · [[LLM Wiki Help|Help]]",
            "",
        ]
    )

    from .locations import project_entry_links, resolve_locations
    return project_entry_links(body.encode(), "LLM Wiki Home.md", ".", resolve_locations(root).library_relative).decode()


def update_home_status(root: Path) -> Dict[str, Any]:
    path = root / "LLM Wiki Home.md"
    with file_lock(root, "obsidian-home"):
        if not path.is_file():
            atomic_write_text(path, default_home(root))
            return {"path": path.name, "updated": True, "created": True, "issue": None}
        prepared = prepare_home_status_update(root)
        if prepared.get("issue"):
            return prepared
        if prepared["updated"]:
            atomic_write_text(path, prepared["content"])
        return {
            key: value
            for key, value in prepared.items()
            if key != "content"
        }


def prepare_home_status_update(
    root: Path,
    *,
    settings_override: Dict[str, Any] | None = None,
    policy_override: Dict[str, Any] | None = None,
    settings_sha256_override: str | None = None,
) -> Dict[str, Any]:
    path = root / "LLM Wiki Home.md"
    if not path.is_file():
        return {
            "path": path.name,
            "updated": False,
            "created": False,
            "issue": "Home note is missing; user content was preserved",
        }
    text = path.read_text(encoding="utf-8")
    start = text.find(STATUS_START)
    end = text.find(STATUS_END)
    if start < 0 or end < start:
        return {
            "path": path.name,
            "updated": False,
            "created": False,
            "issue": (
                "managed status markers are missing; "
                "user content was preserved"
            ),
        }
    end += len(STATUS_END)
    status = home_status(
        root,
        settings_override=settings_override,
        policy_override=policy_override,
        settings_sha256_override=settings_sha256_override,
    )
    updated = (
        text[:start]
        + render_status_block(root, status_override=status)
        + text[end:]
    )
    return {
        "path": path.name,
        "updated": updated != text,
        "created": False,
        "issue": None,
        "content": updated,
    }
