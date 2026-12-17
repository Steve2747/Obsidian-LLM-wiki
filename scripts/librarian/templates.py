from __future__ import annotations

import re
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional, Set

from .contracts import content_sha256
from .frontmatter import parse_frontmatter


TEMPLATE_BY_WIKI_FOLDER: Dict[str, str] = {
    "Concepts": "_templates/concept-note.md",
    "Entities": "_templates/entity-note.md",
    "Logs": "_templates/log-note.md",
    "Projects": "_templates/project-note.md",
    "Topics": "_templates/topic-note.md",
}
TYPE_BY_WIKI_FOLDER: Dict[str, str] = {
    "Concepts": "Concept",
    "Entities": "Entity",
    "Logs": "Log",
    "Projects": "Project",
    "Topics": "Topic",
}
SEMANTIC_NOTE_TYPES: Dict[str, Dict[str, str]] = {
    "concept": {
        "folder": "Concepts",
        "frontmatter_type": "Concept",
        "tag": "concept",
        "template": "_templates/concept-note.md",
    },
    "entity": {
        "folder": "Entities",
        "frontmatter_type": "Entity",
        "tag": "entity",
        "template": "_templates/entity-note.md",
    },
    "topic": {
        "folder": "Topics",
        "frontmatter_type": "Topic",
        "tag": "topic",
        "template": "_templates/topic-note.md",
    },
    "comparison": {
        "folder": "Concepts",
        "frontmatter_type": "Comparison",
        "tag": "comparison",
        "template": "_templates/comparison-note.md",
    },
    "project": {
        "folder": "Projects",
        "frontmatter_type": "Project",
        "tag": "project",
        "template": "_templates/project-note.md",
    },
    "guide": {
        "folder": "Concepts",
        "frontmatter_type": "Guide",
        "tag": "guide",
        "template": "_templates/guide-note.md",
    },
}
ALLOWED_WIKI_TAGS = {
    "source",
    "log",
    # Molecular proposals share the canonical proposal validator even though
    # their notes remain a separately owned, optional human knowledge system.
    "atom",
    "molecule",
    "alloy",
    *(
        contract["tag"]
        for contract in SEMANTIC_NOTE_TYPES.values()
    ),
}
TEMPLATE_BY_NOTE_TYPE: Dict[str, str] = {
    note_type: contract["template"]
    for note_type, contract in SEMANTIC_NOTE_TYPES.items()
}
TEMPLATE_BY_NOTE_TYPE.update({
    "log": "_templates/log-note.md",
})
FRONTMATTER_TYPE_BY_NOTE_TYPE: Dict[str, str] = {
    **{
        note_type: contract["frontmatter_type"]
        for note_type, contract in SEMANTIC_NOTE_TYPES.items()
    },
    "log": "Log",
}
RESERVED_FRONTMATTER = {
    "type",
    "topics",
    "sources",
    "source_count",
    "origin",
    "author",
    "generated",
    "verified",
    "created",
    "updated",
}
SAFE_TEMPLATE_DEFAULTS = {"tags", "status", "aliases", "cssclasses"}


def template_ref_for_target(rel: str) -> Optional[str]:
    parts = PurePosixPath(rel).parts
    if len(parts) < 3 or parts[0] != "Wiki":
        return None
    return TEMPLATE_BY_WIKI_FOLDER.get(parts[1])


def template_ref_for_note_type(note_type: str) -> Optional[str]:
    return TEMPLATE_BY_NOTE_TYPE.get(note_type.casefold())


def expected_type_for_target(rel: str) -> Optional[str]:
    parts = PurePosixPath(rel).parts
    if len(parts) < 3 or parts[0] != "Wiki":
        return None
    return TYPE_BY_WIKI_FOLDER.get(parts[1])


def ordered_headings(text: str) -> List[str]:
    _, body = parse_frontmatter(text)
    return [
        match.group(1).strip()
        for match in re.finditer(r"^##\s+(.+?)\s*$", body, re.MULTILINE)
    ]


def headings(text: str) -> Set[str]:
    return set(ordered_headings(text))


def template_contracts(root: Path) -> Dict[str, Dict[str, Any]]:
    """Return bounded create contracts derived from user-owned templates."""

    contracts: Dict[str, Dict[str, Any]] = {}
    for note_type, rel in sorted(TEMPLATE_BY_NOTE_TYPE.items()):
        path = root / rel
        if not path.is_file():
            default_heading = {
                "project": "Status",
                "topic": "Scope",
            }.get(note_type, "Details")
            contracts[note_type] = {
                "path": rel,
                "content_sha256": None,
                "headings": [default_heading, "Related", "Sources"],
                "frontmatter_defaults": {
                    "tags": [note_type],
                    "status": (
                        "active" if note_type in {"project", "topic"} else "seed"
                    ),
                    "aliases": [],
                },
                "issues": [],
                "present": False,
            }
            continue
        payload = path.read_bytes()
        issues: List[str] = []
        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError:
            contracts[note_type] = {
                "path": rel,
                "content_sha256": content_sha256(payload),
                "headings": [],
                "frontmatter_defaults": {},
                "issues": [f"template must be UTF-8: {rel}"],
                "present": True,
            }
            continue
        metadata, _ = parse_frontmatter(text)
        expected_type = FRONTMATTER_TYPE_BY_NOTE_TYPE[note_type]
        if metadata.get("type") != expected_type:
            issues.append(f"{rel}: type must be {expected_type}")
        ordered = ordered_headings(text)
        if len(ordered) != len(set(ordered)):
            issues.append(f"{rel}: duplicate H2 headings are not allowed")
        for required in ("Related", "Sources"):
            if required not in ordered:
                issues.append(f"{rel}: missing template section: {required}")
        defaults = {
            key: value
            for key, value in metadata.items()
            if key in SAFE_TEMPLATE_DEFAULTS and key not in RESERVED_FRONTMATTER
        }
        contracts[note_type] = {
            "path": rel,
            "content_sha256": content_sha256(payload),
            "headings": ordered,
            "frontmatter_defaults": defaults,
            "issues": issues,
            "present": True,
        }
    return contracts


def template_contract_for_page(
    root: Path,
    *,
    note_type: str,
) -> Dict[str, Any]:
    return template_contracts(root).get(note_type.casefold(), {})


def structure_issues(
    rel: str,
    content: str,
    *,
    operation: str,
    current_content: Optional[str] = None,
    expected_note_type: Optional[str] = None,
) -> List[str]:
    """Return deterministic template/provenance shape issues.

    Templates control presentation defaults while schemas remain authoritative
    for machine-owned safety fields. New notes must match the folder's
    canonical type and common Related/Sources contract.
    Updates may add headings but may not silently discard existing structure.
    """

    issues: List[str] = []
    data, _ = parse_frontmatter(content)
    expected_type = (
        FRONTMATTER_TYPE_BY_NOTE_TYPE.get(expected_note_type.casefold())
        if isinstance(expected_note_type, str)
        else expected_type_for_target(rel)
    )
    if expected_type and data.get("type") != expected_type:
        issues.append(
            f"type must be {expected_type} for {PurePosixPath(rel).parts[1]}"
        )
    proposed_headings = headings(content)
    for required in ("Related", "Sources"):
        if required not in proposed_headings:
            issues.append(f"missing template section: {required}")
    if operation == "replace" and current_content:
        removed = sorted(headings(current_content) - proposed_headings)
        if removed:
            issues.append(
                "existing structure removed: " + ", ".join(removed)
            )
    return issues
