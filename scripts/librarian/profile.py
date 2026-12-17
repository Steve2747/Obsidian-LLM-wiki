from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List

from .contracts import content_sha256
from .frontmatter import parse_frontmatter


PROFILE_PATH = "Librarian Profile.md"
PROFILE_VERSION = "1.0.0"
MAX_PROFILE_BYTES = 32 * 1024
REQUIRED_SECTIONS = (
    "Audience and writing style",
    "Note granularity",
    "Preferred terminology",
    "Topics, entities, and organization",
    "Inline linking preferences",
    "Uncertainty and contradiction handling",
    "Approved example notes",
    "Additional editorial guidance",
)


def _sections(body: str) -> Dict[str, str]:
    matches = list(re.finditer(r"^##\s+(.+?)\s*$", body, re.MULTILINE))
    sections: Dict[str, str] = {}
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        sections[match.group(1).strip()] = body[start:end].strip()
    return sections


def load_librarian_profile(root: Path) -> Dict[str, Any]:
    """Load the single bounded, user-owned editorial customization surface."""

    path = root / PROFILE_PATH
    if not path.is_file():
        return {
            "path": PROFILE_PATH,
            "version": None,
            "content_sha256": None,
            "sections": {},
            "issues": [],
            "present": False,
        }
    payload = path.read_bytes()
    issues: List[str] = []
    if len(payload) > MAX_PROFILE_BYTES:
        issues.append(
            f"Librarian Profile.md exceeds the {MAX_PROFILE_BYTES}-byte limit"
        )
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError:
        return {
            "path": PROFILE_PATH,
            "version": None,
            "content_sha256": content_sha256(payload),
            "sections": {},
            "issues": ["Librarian Profile.md must be UTF-8"],
            "present": True,
        }
    metadata, body = parse_frontmatter(text)
    version = str(metadata.get("profile_version") or "").strip()
    if version != PROFILE_VERSION:
        issues.append(f"profile_version must be {PROFILE_VERSION}")
    sections = _sections(body)
    for heading in REQUIRED_SECTIONS:
        if not sections.get(heading):
            issues.append(f"missing or empty profile section: {heading}")
    return {
        "path": PROFILE_PATH,
        "version": version or None,
        "content_sha256": content_sha256(payload),
        # Keep the original required headings backward compatible, while
        # forwarding additional user-authored editorial sections through the
        # same bounded profile contract. This makes the Profile adaptable
        # without adding another prompt or configuration surface.
        "sections": sections,
        "issues": issues,
        "present": True,
    }


def editorial_contract(root: Path) -> Dict[str, Any]:
    profile = load_librarian_profile(root)
    return {
        "path": profile["path"],
        "version": profile["version"],
        "content_sha256": profile["content_sha256"],
        "priority": "profile_over_learned_guidance",
        "sections": profile["sections"],
        "present": profile["present"],
    }
