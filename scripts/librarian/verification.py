from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .contracts import content_sha256
from .revisions import load_revision_observations


NOTE_VERIFICATION_HASH_METHOD = "sha256-note-without-verified-v1"


def _frontmatter_bounds(lines: List[str]) -> Tuple[int, int] | None:
    if not lines or lines[0] != "---":
        return None
    try:
        return 0, lines[1:].index("---") + 1
    except ValueError:
        return None


def _verified_bounds(lines: List[str]) -> Tuple[int, int] | None:
    bounds = _frontmatter_bounds(lines)
    if bounds is None:
        return None
    _, frontmatter_end = bounds
    start = next(
        (
            index
            for index in range(1, frontmatter_end)
            if lines[index].startswith("verified:")
        ),
        None,
    )
    if start is None:
        return None
    end = start + 1
    while end < frontmatter_end and (
        not lines[end] or lines[end].startswith((" ", "\t"))
    ):
        end += 1
    return start, end


def canonical_verification_content(content: str) -> str:
    """Return stable note content with the append-only verification block removed."""

    lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    verified = _verified_bounds(lines)
    if verified is not None:
        start, end = verified
        del lines[start:end]
    normalized = [line.rstrip() for line in lines]
    while normalized and not normalized[-1]:
        normalized.pop()
    return "\n".join(normalized) + ("\n" if normalized else "")


def note_verification_sha256(content: str) -> str:
    return content_sha256(canonical_verification_content(content))


def _scalar(value: str) -> Any:
    value = value.strip()
    if not value:
        return ""
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value


def verification_events(content: str) -> List[Dict[str, Any]]:
    lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    bounds = _verified_bounds(lines)
    if bounds is None:
        return []
    start, end = bounds
    if lines[start].split(":", 1)[1].strip() == "[]":
        return []
    events: List[Dict[str, Any]] = []
    current: Dict[str, Any] | None = None
    for line in lines[start + 1 : end]:
        if line.startswith("  - ") and ":" in line[4:]:
            if current:
                events.append(current)
            key, value = line[4:].split(":", 1)
            current = {key.strip(): _scalar(value)}
        elif current is not None and line.startswith("    ") and ":" in line[4:]:
            key, value = line[4:].split(":", 1)
            current[key.strip()] = _scalar(value)
    if current:
        events.append(current)
    return events


def note_verification_status(
    content: str,
    verification: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    events = verification_events(content)
    human_events = [
        event
        for event in events
        if str(event.get("by", "")).startswith("human:")
    ]
    current_sha256 = note_verification_sha256(content)
    if not human_events:
        return {
            "status": "unverified",
            "current_sha256": current_sha256,
            "verified_sha256": None,
            "event": None,
        }
    latest = human_events[-1]
    verified_sha256 = verification.get("content_sha256") if verification else None
    hash_method = verification.get("hash_method") if verification else None
    event_matches = verification is not None and all(
        verification.get(key) == latest.get(key)
        for key in ("by", "at", "decision")
    )
    if not verification or not event_matches:
        status = "legacy"
    elif hash_method != NOTE_VERIFICATION_HASH_METHOD:
        status = "stale"
    else:
        status = "current" if verified_sha256 == current_sha256 else "stale"
    return {
        "status": status,
        "current_sha256": current_sha256,
        "verified_sha256": verified_sha256,
        "hash_method": hash_method,
        "event": latest,
    }


def _latest_verification_by_path(root: Path) -> Dict[str, Dict[str, Any]]:
    latest: Dict[str, Dict[str, Any]] = {}
    records = load_revision_observations(root)
    current_by_path: Dict[str, Dict[str, Any]] = {}
    for record in records:
        locator = (record.get("revision") or {}).get("locator") or {}
        path = locator.get("path")
        if isinstance(path, str):
            current_by_path[path] = record
    for path, current in current_by_path.items():
        object_id = current.get("object_id")
        for record in records:
            if record.get("object_id") != object_id:
                continue
            verification = record.get("verification")
            if isinstance(verification, dict):
                latest[path] = verification
    return latest


def verification_snapshot(root: Path) -> Dict[str, Any]:
    wiki = root / "Wiki"
    notes = []
    ledger_verifications = _latest_verification_by_path(root)
    if wiki.exists():
        for path in sorted(wiki.rglob("*.md")):
            if (
                path.name == "index.md"
                or path.name == "log.md"
                or path.name.startswith("log-")
            ):
                continue
            relative_path = path.relative_to(root).as_posix()
            result = note_verification_status(
                path.read_text(encoding="utf-8"),
                ledger_verifications.get(relative_path),
            )
            notes.append(
                {
                    "path": relative_path,
                    "status": result["status"],
                    "verified_by": (result.get("event") or {}).get("by"),
                    "verified_at": (result.get("event") or {}).get("at"),
                }
            )
    counts = {name: 0 for name in ("current", "stale", "legacy", "unverified")}
    for note in notes:
        counts[note["status"]] += 1
    return {
        "counts": counts,
        "needs_attention": [
            note for note in notes if note["status"] in {"stale", "legacy"}
        ],
        "notes": notes,
    }
