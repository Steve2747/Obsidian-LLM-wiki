from __future__ import annotations

import json
import os
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .contracts import content_sha256
from .paths import review_case_path, DURABLE_REVIEW_CASES_DIR
from .frontmatter import parse_frontmatter, replace_frontmatter_scalar
from .frontmatter_equivalence import (parse_review_frontmatter, formatting_equivalent, strip_review_properties)
from .review import classify_review_lane, list_cases, review_card
from .runs import load_receipts
from .storage import atomic_write_text, file_lock, read_json, resolve_relative
from .upgrade_resolution import upgrade_case_projection


PROJECTION_VERSION = "1.2.0"
FLAT_REVIEW_START = "# llm-wiki:review-properties:start"
FLAT_REVIEW_END = "# llm-wiki:review-properties:end"
FLAT_UI_START = "<!-- llm-wiki:review-ui:start -->"
FLAT_UI_END = "<!-- llm-wiki:review-ui:end -->"
ACTIVE_STATUSES = {"awaiting_review", "deferred", "stale", "failed"}
HUMAN_FIELDS = {
    "review_action",
    "decision_scope",
    "memory_preference",
    "review_feedback",
    "review_rationale",
    "contradiction_resolution",
}


class ReviewProjectionError(ValueError):
    pass


def _review_path(root: Path, value: str) -> Path:
    """Keep Review reads and derived writes in their lexical, non-link subtree."""
    root = root.resolve()
    rel = Path(value)
    allowed = rel.parts and (rel.parts[0] == 'Review' or value.startswith(DURABLE_REVIEW_CASES_DIR + '/'))
    if rel.is_absolute() or '..' in rel.parts or not allowed:
        raise ReviewProjectionError('unsafe Review path')
    path = root
    for part in rel.parts:
        path = path / part
        if path.is_symlink():
            raise ReviewProjectionError(f'Review symlinks are unsupported: {value}')
    return path


def _retain_before_remove(root: Path, path: Path, digest: str) -> bool:
    """Atomically retain local bytes before derived cleanup; never unlink them.

    Retained files are inert local copies, excluded from the Inbox. A racing
    writer's bytes remain recoverable even if its open handle survives rename.
    """
    rel = path.relative_to(root).as_posix()
    path = _review_path(root, rel)
    if not path.is_file() or content_sha256(path.read_bytes()) != digest:
        return False
    retained = _review_path(root, f'Review/.retained/{uuid.uuid4().hex}/{path.name}')
    retained.parent.mkdir(parents=True, exist_ok=False)
    os.replace(path, retained)
    if retained.is_symlink() or content_sha256(retained.read_bytes()) != digest:
        # A changed input never overwrites a newer file. link is exclusive.
        try:
            os.link(retained, path)
        except FileExistsError:
            pass
        return False
    return True


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )


def _yaml_scalar(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    return json.dumps(str(value), ensure_ascii=False)


def _normalized_scalar(value: Any) -> Any:
    if value == [] or value is None:
        return None
    if not isinstance(value, (str, int, float, bool)):
        raise ReviewProjectionError("Review control must be a scalar")
    return value


def _latest_proposal(
    root: Path,
    case: Dict[str, Any],
    proposal_id: Optional[str] = None,
) -> Dict[str, Any]:
    revisions = case.get("proposal_revisions", [])
    selected = proposal_id or (revisions[-1] if revisions else None)
    if not selected:
        if case.get("case_type") == "upgrade_collision":
            migration = upgrade_case_projection(root, case)
            merge = (migration.get("artifacts") or {}).get("merge") or {}
            content = merge.get("text")
            candidate_id = migration.get("merge_candidate_id")
            if isinstance(content, str) and isinstance(candidate_id, str):
                return {
                    "proposal_id": candidate_id,
                    "content_sha256": merge.get("sha256"),
                    "goal": "Prepare a human-approved migration merge",
                    "source_refs": [
                        ref
                        for ref in (
                            (
                                migration.get("artifacts", {})
                                .get(name, {})
                                .get("ref")
                            )
                            for name in ("base", "mine", "v2")
                        )
                        if isinstance(ref, str)
                    ],
                    "dependencies": [case.get("target")],
                    "agent": {
                        "integration": "deterministic-migration-review",
                        "model": "none",
                    },
                    "changes": [
                        {
                            "operation": "replace",
                            "path": case.get("target"),
                            "content": content,
                        }
                    ],
                    "upgrade_merge": True,
                }
        return {}
    return read_json(
        review_case_path(
            root,
            case["case_id"],
            "proposals",
            selected,
            "proposal.json",
        )
    )


def _machine_fields(
    root: Path,
    case: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    proposal = _latest_proposal(root, case)
    candidate_origins = []
    for change in proposal.get("changes", []):
        content = change.get("content")
        if not isinstance(content, str):
            continue
        frontmatter, _ = parse_frontmatter(content)
        origin = frontmatter.get("origin")
        if origin in {"human", "ai", "mixed", "external"}:
            candidate_origins.append(origin)
    fields = {
        "projection_version": PROJECTION_VERSION,
        "case_id": case["case_id"],
        "case_revision": int(case["case_revision"]),
        "case_etag": case["etag"],
        "review_domain": case.get("review_domain", "wiki"),
        "case_type": case["case_type"],
        "review_status": case["status"],
        "priority": case.get("priority", "normal"),
        "target": case.get("target", ""),
        "candidate_origin": (
            candidate_origins[0]
            if len(set(candidate_origins)) == 1
            else "mixed"
            if candidate_origins
            else "unknown"
        ),
        "reason_codes": list(case.get("reason_codes", [])),
        "proposal_id": proposal.get("proposal_id"),
        "proposal_sha256": proposal.get("content_sha256"),
    }
    changes = proposal.get("changes") or []
    page_plan = proposal.get("page_plan") or []
    first_page = page_plan[0] if page_plan and isinstance(page_plan[0], dict) else {}
    proposed_note_type = first_page.get("note_type")
    if not proposed_note_type and changes and isinstance(changes[0].get("content"), str):
        proposed_frontmatter, _ = parse_frontmatter(changes[0]["content"])
        proposed_note_type = proposed_frontmatter.get("type")
    fields["proposed_note_type"] = proposed_note_type
    fields["proposed_operation"] = (
        changes[0].get("operation") if changes else None
    )
    fields["review_lane"] = classify_review_lane(case, proposal)
    fields["projection_sha256"] = content_sha256(fields)
    return fields, proposal


def _working_rel(case_id: str, target: str) -> str:
    return f"Review/Working/{case_id}/proposed/{target}"


def _editable_changes(proposal: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [
        change
        for change in proposal.get("changes", [])
        if change.get("operation") in {"create", "replace"}
        and isinstance(change.get("path"), str)
        and isinstance(change.get("content"), str)
    ]


REVIEW_PROPERTIES = HUMAN_FIELDS | {
    'projection_version', 'projection_sha256', 'case_id', 'case_revision',
    'case_etag', 'review_domain', 'case_type', 'review_status', 'priority',
    'target', 'candidate_origin', 'proposed_note_type', 'proposed_operation',
    'review_lane', 'reason_codes', 'proposal_id', 'proposal_sha256',
}


def _flat_editable_change(proposal: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    editable = _editable_changes(proposal)
    if len(editable) == 1 and len(proposal.get("changes", [])) == 1:
        try:
            fields, _ = parse_review_frontmatter(editable[0]['content'])
        except ValueError:
            return None
        if not REVIEW_PROPERTIES.intersection(fields):
            return editable[0]
    return None


def _projection_filename(case: Dict[str, Any], proposal: Dict[str, Any]) -> str:
    change = _flat_editable_change(proposal)
    if change and case.get("case_type") != "upgrade_collision":
        stem = re.sub(
            r"[^a-zA-Z0-9._-]+",
            "-",
            Path(change["path"]).stem,
        ).strip("-._") or "review"
        return f"{stem}--{case['case_id'][-8:]}.md"
    return f"{case['case_id']}.md"


def _find_projection_path(
    root: Path,
    case: Dict[str, Any],
    proposal: Optional[Dict[str, Any]] = None,
) -> Path:
    root = root.resolve()
    inbox = _review_path(root, "Review/Inbox")
    expected = inbox / _projection_filename(
        case,
        proposal if proposal is not None else _latest_proposal(root, case),
    )
    _review_path(root, expected.relative_to(root).as_posix())
    if expected.is_file():
        return expected
    legacy = inbox / f"{case['case_id']}.md"
    _review_path(root, legacy.relative_to(root).as_posix())
    if legacy.is_file():
        return legacy
    if inbox.exists():
        for candidate in sorted(inbox.glob("*.md")):
            _review_path(root, candidate.relative_to(root).as_posix())
            try:
                fields, _ = parse_frontmatter(
                    candidate.read_text(encoding="utf-8")
                )
            except OSError:
                continue
            if fields.get("case_id") == case["case_id"]:
                return candidate
    return expected


def review_projection_path(root: Path, case: Dict[str, Any]) -> str:
    """Return the current vault-relative Markdown projection for a case."""

    return _find_projection_path(root.resolve(), case).relative_to(
        root.resolve()
    ).as_posix()


def _machine_property_lines(machine: Dict[str, Any]) -> List[str]:
    # Put the small human control surface first in Obsidian Properties. The
    # remaining fields preserve the revision-safe projection contract but are
    # not the user's normal path.
    lines = [
        FLAT_REVIEW_START,
        'review_action: "none"',
        "review_feedback: null",
        "review_rationale: null",
        'decision_scope: "current"',
        'memory_preference: "default"',
        "contradiction_resolution: null",
    ]
    for key in (
        "projection_version",
        "projection_sha256",
        "case_id",
        "case_revision",
        "case_etag",
        "review_domain",
        "case_type",
        "review_status",
        "priority",
        "target",
        "candidate_origin",
        "proposed_note_type",
        "proposed_operation",
        "review_lane",
    ):
        lines.append(f"{key}: {_yaml_scalar(machine[key])}")
    lines.append("reason_codes:")
    for code in machine["reason_codes"]:
        lines.append(f"  - {_yaml_scalar(code)}")
    lines.extend(
        [
            f"proposal_id: {_yaml_scalar(machine['proposal_id'])}",
            f"proposal_sha256: {_yaml_scalar(machine['proposal_sha256'])}",
            FLAT_REVIEW_END,
        ]
    )
    return lines


def _render_flat_review_note(
    case: Dict[str, Any],
    machine: Dict[str, Any],
    proposal: Dict[str, Any],
) -> str:
    change = _flat_editable_change(proposal)
    if not change:
        raise ReviewProjectionError("flat review requires one editable change")
    content = change["content"]
    if not content.startswith("---\n"):
        raise ReviewProjectionError("flat review content requires frontmatter")
    closing = content.find("\n---\n", 4)
    if closing < 0:
        raise ReviewProjectionError("flat review content frontmatter is not closed")
    properties = "\n".join(_machine_property_lines(machine))
    frontmatter = content[:4] + properties + "\n" + content[4:]
    card = review_card(case, proposal)
    attention = card["attention"]
    recommendation = card["recommendation"]
    ui_lines = [
            FLAT_UI_START,
    ]
    if card.get("confirmation"):
        ui_lines.extend(
            [
                "> [!success] Last decision recorded",
                f"> **{card['confirmation']['headline']}** — {card['confirmation']['detail']}",
                "",
            ]
        )
    ui_lines.extend([
            "> [!warning] Review before adding to the Wiki",
            f"> **Why paused: {attention['headline']}**",
            f"> {attention['detail']}",
            ">",
            f"> **{card['question']}**",
            f"> **{recommendation['headline']}**",
            f"> {recommendation['detail']}",
    ])
    if card.get("uncertainty"):
        ui_lines.append(f"> **Uncertainty:** {card['uncertainty']}")
    if card.get("evidence_summary"):
        evidence_summary = card["evidence_summary"]
        ui_lines.extend(
            [
                ">",
                (
                    "> **Verified evidence:** "
                    f"{int(evidence_summary.get('verified_claims', 0))} claim(s) "
                    f"backed by {int(evidence_summary.get('verified_evidence', 0))} "
                    "excerpt(s) checked against captured original sources."
                ),
                "> The originating research report provides context; it is not the factual source.",
            ]
        )
    if card.get("overlap_candidates"):
        candidates = ", ".join(
            f"`{path}`" for path in card["overlap_candidates"]
        )
        ui_lines.append(
            "> **Possible overlap:** Consider updating an existing page "
            f"instead of creating another: {candidates}"
        )
    if card.get("choices"):
        ui_lines.extend(
            [
                ">",
                "> **Choose one:**",
                *[
                    (
                        f"> - **{choice['label']}:** "
                        f"{choice['description']} "
                        + (
                            f"Set `contradiction_resolution` to `{choice['id']}` "
                            if card.get("choice_type") == "contradiction"
                            else ""
                        )
                        + "Set `review_action` to `"
                        + (
                            choice["id"]
                            if card.get("choice_type") == "overlap"
                            else choice["action"]
                        )
                        + "`."
                    )
                    for choice in card["choices"]
                ],
            ]
        )
    ui_lines.extend(
        [
            "> Edit this proposed page directly if needed. Then use the review controls in Properties.",
            "> Approval applies the exact page you reviewed after hashes and schema are checked again.",
            "",
            "<details><summary>Advanced review details</summary>",
            "",
            f"- Case: `{case['case_id']}`",
            f"- Revision: `{case['case_revision']}`",
            f"- Reason: `{', '.join(case.get('reason_codes', []) or ['REVIEW_REQUIRED'])}`",
            f"- Target: `{change['path']}`",
            "",
            "</details>",
            FLAT_UI_END,
        ]
    )
    ui = "\n".join(ui_lines)
    insertion = frontmatter.find("\n---\n", 4) + len("\n---\n")
    return frontmatter[:insertion] + "\n" + ui + "\n" + frontmatter[insertion:].lstrip("\n")


def _strip_flat_review_controls(content: str, expected: str) -> str:
    reserved = REVIEW_PROPERTIES
    stripped = strip_review_properties(content, reserved)
    ui_pattern = re.compile(
        rf"\n{re.escape(FLAT_UI_START)}\n.*?\n{re.escape(FLAT_UI_END)}\n?",
        re.DOTALL,
    )
    actual_ui = ui_pattern.findall(stripped)
    expected_ui = ui_pattern.findall(expected)
    if len(actual_ui) != 1 or actual_ui != expected_ui:
        raise ReviewProjectionError('Review guidance was edited; preserve it with review repair before deciding')
    return ui_pattern.sub("\n", stripped, count=1)


def render_review_note(
    root: Path,
    case: Dict[str, Any],
) -> str:
    machine, proposal = _machine_fields(root, case)
    card = review_card(case, proposal)
    if (
        _flat_editable_change(proposal)
        and case.get("case_type") != "upgrade_collision"
    ):
        return _render_flat_review_note(case, machine, proposal)
    lines = ["---"]
    for key in (
        "projection_version",
        "projection_sha256",
        "case_id",
        "case_revision",
        "case_etag",
        "review_domain",
        "case_type",
        "review_status",
        "priority",
        "target",
        "candidate_origin",
        "proposed_note_type",
        "proposed_operation",
        "review_lane",
    ):
        lines.append(f"{key}: {_yaml_scalar(machine[key])}")
    lines.append("reason_codes:")
    for code in machine["reason_codes"]:
        lines.append(f"  - {_yaml_scalar(code)}")
    upgrade_case = case.get("case_type") == "upgrade_collision"
    confirmation_lines = []
    if card.get("confirmation"):
        confirmation_lines = [
            "> [!success] Last decision recorded",
            f"> **{card['confirmation']['headline']}** — {card['confirmation']['detail']}",
            "",
        ]
    lines.extend(
        [
            f"proposal_id: {_yaml_scalar(machine['proposal_id'])}",
            f"proposal_sha256: {_yaml_scalar(machine['proposal_sha256'])}",
            'review_action: "none"',
            'decision_scope: "current"',
            'memory_preference: "default"',
            "review_feedback: null",
            "review_rationale: null",
            "contradiction_resolution: null",
            "---",
            "",
            (
                f"# Migration review: "
                f"{case.get('target') or case['case_id']}"
                if upgrade_case
                else
                f"# Molecular candidate: "
                f"{case.get('target') or case['case_id']}"
                if case.get("review_domain") == "molecular_zettelkasten"
                else f"# Review: {case.get('target') or case['case_id']}"
            ),
            "",
            *confirmation_lines,
            "> [!warning] Needs your decision",
            "> Edit only the human-controlled properties above. The librarian validates every change before applying it.",
            f"> **Why paused: {card['attention']['headline']}**",
            f"> {card['attention']['detail']}",
            ">",
            f"> **{card['question']}**",
            f"> **{card['recommendation']['headline']}**",
            f"> {card['recommendation']['detail']}",
            "",
            f"- Type: `{case['case_type']}`",
            (
                "- Review area: `Molecular Zettelkasten Candidates`"
                if case.get("review_domain") == "molecular_zettelkasten"
                else "- Review area: `Wiki Review`"
            ),
            f"- Status: `{case['status']}`",
            f"- Priority: `{case.get('priority', 'normal')}`",
            f"- Case revision: `{case['case_revision']}`",
            f"- New evidence: `{int(case.get('new_evidence_count', 0))}`",
            "",
            (
                "## Why this promotion needs review"
                if case.get("review_domain") == "molecular_zettelkasten"
                else "## Why this needs review"
            ),
            "",
            "- " + ", ".join(case.get("reason_codes", []) or ["Review required"]),
        ]
    )
    editable = _editable_changes(proposal)
    if editable:
        lines.extend(
            [
                "",
                (
                    "## Proposed Molecular Zettelkasten files"
                    if case.get("review_domain")
                    == "molecular_zettelkasten"
                    else "## Proposed Wiki files"
                ),
                "",
            ]
        )
        for change in editable:
            rel = _working_rel(case["case_id"], change["path"])
            lines.append(f"- [[{rel[:-3] if rel.endswith('.md') else rel}]]")
    if upgrade_case:
        migration = upgrade_case_projection(root, case)
        artifacts = migration.get("artifacts") or {}
        lines.extend(
            [
                "",
                "## Three-way migration evidence",
                "",
                (
                    "- This file is binary. It cannot be merged safely; "
                    "choose `keep_mine` or `use_v2` (Use update in the Rail)."
                    if migration.get("binary")
                    else (
                        "- Compare the preserved v1 base, your customized "
                        "version, and the packaged v2 version."
                    )
                ),
            ]
        )
        for name, label in (
            ("base", "Base"),
            ("mine", "Mine"),
            ("v2", "v2"),
        ):
            ref = (artifacts.get(name) or {}).get("ref")
            if isinstance(ref, str):
                lines.append(
                    f"- {label}: `{ref}`"
                )
    contradiction = (case.get("payload") or {}).get("contradiction") or {}
    choices = contradiction.get("resolution_choices", [])
    if choices:
        lines.extend(["", "## Contradiction choices", ""])
        lines.extend(f"- `{choice}`" for choice in choices)
    if card.get("choice_type") == "overlap":
        lines.extend(["", "## Possible overlap choices", ""])
        for choice in card["choices"]:
            instruction = f"Set `review_action` to `{choice['id']}`."
            if choice["id"] == "update_existing" and not choice.get("target"):
                instruction += " Name the selected candidate in `review_feedback`."
            lines.append(
                f"- **{choice['label']}:** {choice['description']} {instruction}"
            )
    lines.extend(
        [
            "",
            "## What happens next",
            "",
            (
                "Set `review_action` to `keep_mine`, `use_v2` (Use update), "
                "`prepare_merge`, or `defer`. `prepare_merge` creates an "
                "editable working candidate; after editing it, use "
                "`prepare_merge` once more to freeze the candidate, then "
                "`approve` to apply the reviewed merge. Binary files cannot "
                "be merged. Every write is hash-locked and backed up."
                if upgrade_case
                else
                "Set `review_action` to `approve`, `modify`, `reject`, or "
                "`defer`. Use `modify` after editing the proposed file. "
                "Approval promotes approved Wiki knowledge into the optional "
                "Molecular Zettelkasten; it is not a Wiki-admission decision. "
                "The next librarian preflight or Review sync validates the "
                "case revision, hashes, and your allowlisted input."
                if case.get("review_domain") == "molecular_zettelkasten"
                else (
                    "Set `review_action` to `approve`, `modify`, `reject`, or "
                    "`defer`. Use `modify` after editing a proposed Wiki file. "
                    "The next librarian preflight or Review sync validates "
                    "the case revision, hashes, and your allowlisted input."
                )
            ),
            "",
            "%% This note is a generated control projection. Canonical records remain in .wanderloots-llm-wiki/durable/. %%",
            "",
        ]
    )
    return "\n".join(lines)


def parse_review_note(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        raise ReviewProjectionError(f"missing Review projection: {path.name}")
    try:
        frontmatter, _ = parse_review_frontmatter(path.read_bytes().decode("utf-8"))
    except ValueError as exc:
        raise ReviewProjectionError(f"{path.name}: {exc}") from exc
    result = dict(frontmatter)
    for key in (
        "proposal_id",
        "proposal_sha256",
        "review_feedback",
        "review_rationale",
        "contradiction_resolution",
        "proposed_note_type",
        "proposed_operation",
    ):
        result[key] = _normalized_scalar(result.get(key))
    for key in HUMAN_FIELDS:
        if result.get(key) is not None and not isinstance(result[key], str):
            raise ReviewProjectionError(f"{path.name}: {key} must be a string or null")
    revision = result.get('case_revision')
    if type(revision) is not int and not (isinstance(revision, str) and re.fullmatch(r'[0-9]+', revision)):
        raise ReviewProjectionError(f"{path.name}: case_revision must be an integer")
    if isinstance(result.get("case_revision"), bool):
        raise ReviewProjectionError(f"{path.name}: case_revision must be an integer")
    try:
        result["case_revision"] = int(result.get("case_revision"))
    except (TypeError, ValueError) as exc:
        raise ReviewProjectionError(
            f"{path.name}: case_revision must be an integer"
        ) from exc
    if not isinstance(result.get("reason_codes"), list):
        raise ReviewProjectionError(f"{path.name}: reason_codes must be a list")
    return result


def _machine_matches(
    root: Path,
    case: Dict[str, Any],
    note: Dict[str, Any],
) -> bool:
    expected, _ = _machine_fields(root, case)
    return content_sha256({key: note.get(key) for key in expected}) == content_sha256(expected)


def _has_human_control_input(note: Dict[str, Any]) -> bool:
    return any(
        [
            note.get("review_action") not in {None, "none"},
            note.get("decision_scope") not in {None, "current"},
            note.get("memory_preference") not in {None, "default"},
            bool(note.get("review_feedback")),
            bool(note.get("review_rationale")),
            bool(note.get("contradiction_resolution")),
        ]
    )


def review_interaction_guard(
    root: Path,
    case: Dict[str, Any],
) -> Dict[str, Any]:
    """Describe whether unsynced Markdown input must temporarily own a case."""

    root = root.resolve()
    available = {
        "locked": False,
        "owner": None,
        "state": "available",
        "message": None,
        "paths": [],
    }
    if case.get("status") not in ACTIVE_STATUSES:
        return available

    proposal = _latest_proposal(root, case)
    note_path = _find_projection_path(root, case, proposal)
    if not note_path.is_file():
        return available
    note_rel = note_path.relative_to(root).as_posix()
    try:
        note = parse_review_note(note_path)
    except (OSError, ValueError, ReviewProjectionError) as exc:
        return {
            "locked": True,
            "owner": "obsidian",
            "state": "markdown_invalid",
            "message": (
                "The Obsidian Review note is invalid. Repair or refresh it "
                "before using rail controls."
            ),
            "paths": [note_rel],
            "detail": str(exc),
        }

    if not _machine_matches(root, case, note):
        return {
            "locked": True,
            "owner": "obsidian",
            "state": "markdown_stale",
            "message": (
                "The Obsidian Review note no longer matches the canonical "
                "case. Sync or refresh it before using rail controls."
            ),
            "paths": [note_rel],
        }

    proposal = _latest_proposal(root, case, note.get("proposal_id"))
    try:
        edits, missing = _proposal_edits(root, case, proposal)
    except (OSError, ValueError) as exc:
        return {'locked': True, 'owner': 'obsidian', 'state': 'markdown_invalid',
                'message': 'Preserve and repair the changed Review guidance before deciding.',
                'paths': [note_rel], 'detail': str(exc)}
    if missing:
        return {
            "locked": True,
            "owner": "obsidian",
            "state": "markdown_incomplete",
            "message": (
                "An Obsidian working file is missing. Sync or refresh the "
                "Review projection before using rail controls."
            ),
            "paths": sorted({note_rel, *missing}),
        }

    pending_fields = sorted(
        key
        for key in HUMAN_FIELDS
        if (
            (key == "review_action" and note.get(key) not in {None, "none"})
            or (
                key == "decision_scope"
                and note.get(key) not in {None, "current"}
            )
            or (
                key == "memory_preference"
                and note.get(key) not in {None, "default"}
            )
            or (
                key
                not in {
                    "review_action",
                    "decision_scope",
                    "memory_preference",
                }
                and bool(note.get(key))
            )
        )
    )
    if pending_fields or edits:
        return {
            "locked": True,
            "owner": "obsidian",
            "state": "markdown_pending",
            "message": (
                "Obsidian edits are waiting for librarian sync. Rail "
                "controls are paused so the two review surfaces cannot race."
            ),
            "paths": sorted(
                {
                    note_rel,
                    *(edit["working_path"] for edit in edits),
                }
            ),
            "pending_fields": pending_fields,
            "working_edits": sorted(edit["target"] for edit in edits),
            "input_hashes": review_input_hashes(root, case),
        }
    return available


def _proposal_edits(
    root: Path,
    case: Dict[str, Any],
    proposal: Dict[str, Any],
) -> Tuple[List[Dict[str, Any]], List[str]]:
    edits = []
    missing = []
    flat_change = (
        _flat_editable_change(proposal)
        if case.get("case_type") != "upgrade_collision"
        else None
    )
    projection_path = _find_projection_path(root, case, proposal)
    projection_is_flat = bool(
        flat_change
        and projection_path.is_file()
        and _machine_matches(root, case, parse_review_note(projection_path))
    )
    for change in _editable_changes(proposal):
        if flat_change is change and projection_is_flat:
            working = projection_path
            working_rel = working.relative_to(root).as_posix()
        else:
            working_rel = _working_rel(case["case_id"], change["path"])
            working = _review_path(root, working_rel)
        if not working.is_file():
            missing.append(working_rel)
            continue
        current = working.read_bytes().decode("utf-8")
        if flat_change is change and projection_is_flat:
            current = _strip_flat_review_controls(current, render_review_note(root, case))
        if content_sha256(current) == content_sha256(change["content"]) or formatting_equivalent(current, change["content"]):
            continue
        before_frontmatter = parse_review_frontmatter(change['content'])[0] if change['content'].startswith('---\n') else {}
        after_frontmatter = parse_review_frontmatter(current)[0] if current.startswith('---\n') else {}
        changed_fields = sorted(
            key
            for key in set(before_frontmatter) | set(after_frontmatter)
            if before_frontmatter.get(key) != after_frontmatter.get(key)
        )
        edits.append(
            {
                "target": change["path"],
                "working_path": working_rel,
                "before_sha256": content_sha256(change["content"]),
                "after_sha256": content_sha256(current),
                "changed_frontmatter_fields": changed_fields,
                "content": current,
            }
        )
    return edits, missing


def _human_edit(
    edits: List[Dict[str, Any]],
    note: Dict[str, Any],
    action: str,
) -> Optional[Dict[str, Any]]:
    if not edits:
        return None
    return {
        "actor_type": "human",
        "changed_paths": sorted(edit["target"] for edit in edits),
        "changed_frontmatter_fields": {
            edit["target"]: edit["changed_frontmatter_fields"]
            for edit in edits
        },
        "before_hashes": {
            edit["target"]: edit["before_sha256"] for edit in edits
        },
        "after_hashes": {
            edit["target"]: edit["after_sha256"] for edit in edits
        },
        "structural_summary": [
            (
                f"Human edited proposed Wiki file {edit['target']}"
                + (
                    "; frontmatter: "
                    + ", ".join(edit["changed_frontmatter_fields"])
                    if edit["changed_frontmatter_fields"]
                    else "; body content changed"
                )
            )
            for edit in edits
        ],
        "diff_excerpts": [],
        "text_egress_permitted": False,
        "feedback": note.get("review_feedback"),
        "rationale": note.get("review_rationale"),
        "scope": note.get("decision_scope", "current"),
        "outcome": (
            "approved_exact_human_edit"
            if action == "approve"
            else "replacement_proposal_requested"
        ),
        "reason_codes": ["HUMAN_EDIT_CAPTURED"],
    }


def _replacement_proposal_from_edits(
    proposal: Dict[str, Any],
    edits: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Bind exact human edits into a fresh, mixed-origin proposal revision."""

    replacement = deepcopy(proposal)
    replacement.pop("proposal_id", None)
    replacement.pop("content_sha256", None)
    by_target = {edit["target"]: edit for edit in edits}
    for change in replacement.get("changes", []):
        edit = by_target.get(change.get("path"))
        if edit:
            change["content"] = replace_frontmatter_scalar(
                edit["content"],
                "origin",
                "mixed",
            )
    return replacement


def prepare_markdown_revision(
    root: Path,
    case: Dict[str, Any],
) -> Dict[str, Any]:
    """Prepare one explicit canonical revision from an edited Obsidian note.

    This performs the same hash and projection checks used by `review sync`,
    but it never approves or applies the edited content. The caller must pass
    the returned replacement proposal through the normal Modify decision path.
    """

    root = root.resolve()
    input_hashes = review_input_hashes(root, case)
    proposal = _latest_proposal(root, case)
    projection_path = _find_projection_path(root, case, proposal)
    note = parse_review_note(projection_path)
    if not _machine_matches(root, case, note):
        raise ReviewProjectionError(
            "Obsidian Review note no longer matches the canonical revision"
        )
    proposal = _latest_proposal(root, case, note.get("proposal_id"))
    edits, missing = _proposal_edits(root, case, proposal)
    if missing:
        raise ReviewProjectionError(
            "proposed working file is missing: " + ", ".join(missing)
        )
    if not edits:
        raise ReviewProjectionError(
            "no edited proposal content is waiting in Obsidian"
        )
    if review_input_hashes(root, case) != input_hashes:
        raise ReviewProjectionError("Review input changed while preparing revision")
    return {
        "case": case,
        "action": "modify",
        "feedback": note.get("review_feedback")
        or "Prepared from an explicit Obsidian edit.",
        "rationale": note.get("review_rationale"),
        "scope": note.get("decision_scope", "current"),
        "memory_preference": note.get("memory_preference", "default"),
        "replacement_proposal": _replacement_proposal_from_edits(
            proposal,
            edits,
        ),
        "human_edit": _human_edit(edits, note, "modify"),
        "projection_path": projection_path.relative_to(root).as_posix(),
        "input_hashes": input_hashes,
    }


def collect_review_actions(root: Path) -> Dict[str, Any]:
    actions = []
    issues = []
    root = root.resolve()
    cases = {case["case_id"]: case for case in list_cases(root)}
    inbox = _review_path(root, "Review/Inbox")
    if not inbox.exists():
        return {"actions": [], "issues": []}
    for path in sorted(inbox.glob("*.md")):
        if path.name == "index.md":
            continue
        try:
            _review_path(root, path.relative_to(root).as_posix())
            control_digest = content_sha256(path.read_bytes())
            note = parse_review_note(path)
            case_id = note.get("case_id")
            case = cases.get(case_id)
            if not case:
                raise ReviewProjectionError(
                    f"{path.name}: canonical case does not exist"
                )
            if case.get("status") not in ACTIVE_STATUSES:
                continue
            if not _machine_matches(root, case, note):
                raise ReviewProjectionError(
                    f"{path.name}: case revision, ETag, target, or proposal hash changed"
                )
            input_hashes = review_input_hashes(root, case)
            if input_hashes.get(path.relative_to(root).as_posix()) != control_digest:
                raise ReviewProjectionError("Review controls changed while collecting the action")
            presented_action = note.get("review_action", "none")
            overlap_aliases = {
                "update_existing": "modify",
                "reject_preserve": "reject",
                "create_separate": "approve",
                "decide_later": "defer",
            }
            has_overlap = "POSSIBLE_PAGE_OVERLAP" in set(
                case.get("reason_codes", [])
            )
            allowed_actions = (
                {
                    "none",
                    "approve",
                    "keep_mine",
                    "use_v2",
                    "prepare_merge",
                    "defer",
                }
                if case.get("case_type") == "upgrade_collision"
                else {
                    "none",
                    "approve",
                    "modify",
                    "reject",
                    "reject_preserve",
                    "defer",
                    *(
                        overlap_aliases
                        if has_overlap
                        else set()
                    ),
                }
            )
            if presented_action not in allowed_actions:
                raise ReviewProjectionError(
                    f"{path.name}: unsupported review_action {presented_action!r}"
                )
            action = overlap_aliases.get(
                presented_action,
                presented_action,
            )
            if action == "none":
                continue
            if (
                case.get("case_type") == "contradiction"
                and action in {"approve", "modify"}
                and not note.get("contradiction_resolution")
            ):
                raise ReviewProjectionError(
                    f"{path.name}: contradiction approval or revision requires "
                    "contradiction_resolution"
                )
            scope = note.get("decision_scope", "current")
            if scope not in {"current", "topic", "source_type", "vault", "global"}:
                raise ReviewProjectionError(
                    f"{path.name}: unsupported decision_scope {scope!r}"
                )
            memory_preference = note.get("memory_preference", "default")
            if memory_preference not in {"default", "skip"}:
                raise ReviewProjectionError(
                    f"{path.name}: unsupported memory_preference {memory_preference!r}"
                )
            proposal = _latest_proposal(root, case, note.get("proposal_id"))
            feedback = note.get("review_feedback")
            if presented_action == "update_existing":
                candidates = list(proposal.get("overlap_candidates", []))
                if len(candidates) == 1:
                    feedback = (
                        f"Update the existing Wiki page `{candidates[0]}` "
                        "instead of creating a separate page."
                    )
                elif not feedback or not any(
                    candidate in feedback for candidate in candidates
                ):
                    raise ReviewProjectionError(
                        f"{path.name}: update_existing requires review_feedback "
                        "that names one current overlap candidate"
                    )
            edits, missing = _proposal_edits(root, case, proposal)
            if missing:
                raise ReviewProjectionError(
                    f"{path.name}: proposed working file is missing: {', '.join(missing)}"
                )
            expected_edit_action = (
                "prepare_merge"
                if case.get("case_type") == "upgrade_collision"
                else "modify"
            )
            if edits and action not in {expected_edit_action, "approve"} and presented_action != "reject_preserve":
                raise ReviewProjectionError(
                    f"{path.name}: edited proposed files require "
                    f"review_action: approve or {expected_edit_action}"
                )
            replacement = None
            if action in {"approve", "modify"} and edits:
                # A substantive human rewrite of an agent proposal is mixed
                # authorship. Exact edit hashes remain in `human_edit`.
                replacement = _replacement_proposal_from_edits(
                    proposal,
                    edits,
                )
            if review_input_hashes(root, case) != input_hashes:
                raise ReviewProjectionError("Review input changed while collecting the action")
            actions.append(
                {
                    "case": case,
                    "action": action,
                    "feedback": feedback,
                    "rationale": note.get("review_rationale"),
                    "contradiction_resolution": note.get(
                        "contradiction_resolution"
                    ),
                    "scope": scope,
                    "memory_preference": memory_preference,
                    "replacement_proposal": replacement,
                    "human_edit": _human_edit(edits, note, action),
                    "preserve_draft": presented_action == "reject_preserve",
                    "input_hashes": input_hashes,
                    "upgrade_merge_content": (
                        edits[0]["content"]
                        if (
                            case.get("case_type")
                            == "upgrade_collision"
                            and action == "prepare_merge"
                            and edits
                        )
                        else None
                    ),
                    "projection_path": path.relative_to(root).as_posix(),
                }
            )
        except (OSError, ValueError, ReviewProjectionError) as exc:
            issues.append({"path": path.relative_to(root).as_posix(), "error": str(exc)})
    return {"actions": actions, "issues": issues}


def consume_review_input(root: Path, pending: Dict[str, Any]) -> List[str]:
    """Consume only the full-file bytes collected for this exact decision."""
    root = root.resolve()
    preserved = []
    for rel, digest in pending.get("input_hashes", {}).items():
        path = _review_path(root, rel)
        if path.is_file() and not _retain_before_remove(root, path, digest):
            preserved.append(rel)
    base = _review_path(root, f'Review/Working/{pending["case"]["case_id"]}')
    if base.exists():
        for directory in sorted((path for path in base.rglob("*") if path.is_dir()), reverse=True):
            if not any(directory.iterdir()):
                directory.rmdir()
        if not any(base.iterdir()):
            base.rmdir()
    return preserved


def review_input_hashes(root: Path, case: Dict[str, Any]) -> Dict[str, str]:
    """Capture only canonical projection/working paths, never caller paths."""
    root = root.resolve()
    proposal = _latest_proposal(root, case)
    projection = _find_projection_path(root, case, proposal)
    paths = [projection]
    flat = _flat_editable_change(proposal) if case.get("case_type") != "upgrade_collision" else None
    for change in _editable_changes(proposal):
        if change is not flat:
            paths.append(_review_path(root, _working_rel(case["case_id"], change["path"])))
    return {path.relative_to(root).as_posix(): content_sha256(path.read_bytes()) for path in paths if path.is_file()}


def snapshot_review_draft(root: Path, case: Dict[str, Any], expected: Optional[Dict[str, str]] = None) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Prepare an exact local archive inside the canonical decision transaction."""
    root = root.resolve()
    hashes = review_input_hashes(root, case)
    if not hashes or (expected is not None and hashes != expected):
        raise ReviewProjectionError("local Review input changed; inspect the current draft again")
    files, changes = [], []
    for index, (rel, digest) in enumerate(sorted(hashes.items())):
        source = _review_path(root, rel)
        payload = source.read_bytes()
        if content_sha256(payload) != digest:
            raise ReviewProjectionError("local Review input changed while preserving it")
        archive = review_case_path(root, case["case_id"], "drafts", digest, f"{index}-{source.name}")
        archive_rel = archive.relative_to(root).as_posix()
        archive = _review_path(root, archive_rel)
        if archive.exists() and archive.read_bytes() != payload:
            raise ReviewProjectionError("the preserved draft archive has changed; inspect it before retrying")
        files.append({"source_path": rel, "sha256": digest, "archive_path": archive_rel})
        if not archive.exists():
            changes.append({"operation": "create", "path": archive_rel, "content": payload.decode("utf-8"), "base_sha256": None})
    return {"type": "preserved_rejected_draft", "case_revision": case["case_revision"], "files": files}, changes


def _unmodified_projection(root: Path, path: Path, case: Dict[str, Any]) -> bool:
    """Prove an old projection is generated-only before refresh or cleanup."""
    try:
        content = path.read_bytes().decode("utf-8")
        note = parse_review_note(path)
        if note.get("case_id") != case["case_id"] or _has_human_control_input(note):
            return False
        if (
            note.get("proposal_id") not in case.get("proposal_revisions", [])
            or not 1 <= note["case_revision"] <= case["case_revision"]
        ):
            return False
        original = _latest_proposal(root, case, note.get("proposal_id"))
        if note.get("proposal_sha256") != original.get("content_sha256"):
            return False
        prior_case = deepcopy(case)
        prior_case.update({"case_revision": note["case_revision"], "etag": note["case_etag"], "status": note["review_status"], "priority": note["priority"], "reason_codes": note["reason_codes"]})
        prior_case["proposal_revisions"] = [original["proposal_id"]]
        prior_case.pop("decision", None)
        payload = prior_case.setdefault("payload", {})
        payload.pop("modification_request", None)
        # A generated decision banner is part of the full-note proof. Recover
        # only its canonical same-case decision, never infer it from local UI.
        decisions = _review_path(root, review_case_path(
            root, case["case_id"], "decisions"
        ).relative_to(root).as_posix())
        matches = []
        metadata = {
            "kit_version", "schema_version", "protocol_version", "policy_version",
            "decision_id", "decided_at", "source_receipts", "replay_fixture",
            "idempotency_key",
        }
        for path in sorted(decisions.glob("decision_*.json")):
            decision = read_json(_review_path(root, path.relative_to(root).as_posix()))
            if not isinstance(decision, dict) or type(decision.get("case_revision")) is not int:
                return False
            if decision.get("case_revision") != note["case_revision"] - 1:
                continue
            digest = content_sha256({k: v for k, v in decision.items() if k not in metadata})
            if (
                decision.get("case_id") != case["case_id"]
                or decision.get("idempotency_key") != digest
                or decision.get("decision_id") != f"decision_{digest[:24]}"
                or path.stem != decision["decision_id"]
                or (
                    decision.get("replacement_proposal_id") is not None
                    and decision["replacement_proposal_id"] != original["proposal_id"]
                )
            ):
                return False
            matches.append(decision)
        if len(matches) > 1:
            return False
        if matches:
            decision = matches[0]
            prior_case["decision"] = decision
            if decision["action"] == "modify" and not decision.get("replacement_proposal_id"):
                payload["modification_request"] = {
                    "decision_id": decision["decision_id"],
                    "feedback": decision.get("feedback"),
                    "rationale": decision.get("rationale"),
                    "requested_at": decision["decided_at"],
                }
        return formatting_equivalent(content, render_review_note(root, prior_case))
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _archived_input_matches(root: Path, path: Path, case: Dict[str, Any]) -> bool:
    rel = path.relative_to(root).as_posix()
    digest = content_sha256(_review_path(root, rel).read_bytes())
    for item in ((case.get('decision') or {}).get('draft_disposition') or {}).get('files', []):
        if item.get('source_path') == rel and item.get('sha256') == digest:
            archive = _review_path(root, item.get('archive_path', ''))
            if archive.is_file() and content_sha256(archive.read_bytes()) == digest:
                return True
    return False


def _write_if_changed(path: Path, content: str) -> bool:
    if path.is_file() and path.read_bytes().decode("utf-8") == content:
        return False
    atomic_write_text(path, content)
    return True



def _refresh_projection(root: Path, path: Path, content: str, expected_digest: Optional[str]) -> bool:
    path = _review_path(root, path.relative_to(root).as_posix())
    if expected_digest is not None:
        if not _retain_before_remove(root, path, expected_digest):
            return False
    elif path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        # Exclusive publication never overwrites a new editor save after move.
        with path.open('xb') as handle:
            handle.write(content.encode('utf-8'))
    except FileExistsError:
        return False
    return True

def _generated_projection_case_id(path: Path) -> Optional[str]:
    """Return the case ID only for a recognizable generated projection."""

    if not path.is_file():
        return None
    try:
        frontmatter, _ = parse_frontmatter(path.read_bytes().decode("utf-8"))
    except OSError:
        return None
    case_id = frontmatter.get("case_id")
    version = frontmatter.get("projection_version")
    if (
        isinstance(case_id, str)
        and case_id.startswith("case_")
        and isinstance(version, str)
    ):
        return case_id
    return None


def _delete_expected_working_files(
    root: Path,
    case: Dict[str, Any],
) -> int:
    removed = 0
    for proposal_id in case.get("proposal_revisions", []):
        proposal = _latest_proposal(root, case, proposal_id)
        for change in _editable_changes(proposal):
            path = _review_path(
                root,
                _working_rel(case["case_id"], change["path"]),
            )
            if path.is_file() and (formatting_equivalent(path.read_bytes().decode("utf-8"), change["content"]) or _archived_input_matches(root, path, case)):
                removed += int(_retain_before_remove(root, path, content_sha256(path.read_bytes())))
    if case.get("case_type") == "upgrade_collision":
        proposal = _latest_proposal(root, case)
        for change in _editable_changes(proposal):
            path = _review_path(
                root,
                _working_rel(case["case_id"], change["path"]),
            )
            if path.is_file() and (formatting_equivalent(path.read_bytes().decode("utf-8"), change["content"]) or _archived_input_matches(root, path, case)):
                removed += int(_retain_before_remove(root, path, content_sha256(path.read_bytes())))
    base = _review_path(root, f'Review/Working/{case["case_id"]}')
    if base.exists():
        for directory in sorted(
            (path for path in base.rglob("*") if path.is_dir()),
            reverse=True,
        ):
            if not any(directory.iterdir()):
                directory.rmdir()
        if not any(base.iterdir()):
            base.rmdir()
    return removed


def _resolved_rollups(root: Path, cases: Iterable[Dict[str, Any]]) -> Dict[str, str]:
    receipts = list(load_receipts(root).values())
    latest_by_case: Dict[str, Dict[str, Any]] = {}
    for receipt in receipts:
        case_id = receipt.get("case_id")
        if not case_id:
            continue
        current = latest_by_case.get(case_id)
        if current is None or receipt.get("finished_at", "") > current.get(
            "finished_at", ""
        ):
            latest_by_case[case_id] = receipt
    grouped: Dict[str, List[Tuple[Dict[str, Any], Dict[str, Any]]]] = {}
    for case in cases:
        if case.get("status") != "resolved":
            continue
        receipt = latest_by_case.get(case["case_id"])
        if not receipt:
            continue
        month = receipt.get("finished_at", "")[:7]
        if len(month) == 7:
            grouped.setdefault(month, []).append((case, receipt))
    rollups = {}
    for month, records in grouped.items():
        lines = [
            "---",
            'type: "Review Rollup"',
            'status: "resolved"',
            f"month: {_yaml_scalar(month)}",
            "generated: true",
            "---",
            "",
            f"# Resolved Review — {month}",
            "",
            "> [!info] Rebuildable history",
            "> This compact view is generated from durable receipts. `Wiki/log.md` remains the permanent human-readable activity log.",
            "",
        ]
        for case, receipt in sorted(
            records,
            key=lambda item: item[1].get("finished_at", ""),
            reverse=True,
        ):
            decision = case.get("decision") or {}
            lines.append(
                f"- {receipt.get('finished_at', '')} — `{decision.get('action', 'resolved')}` "
                f"— `{case.get('target', case['case_id'])}` — receipt `{receipt['receipt_id']}`"
            )
        lines.append("")
        rollups[f"Review/Resolved/{month}.md"] = "\n".join(lines)
    return rollups


def rebuild_review_projection(root: Path) -> Dict[str, Any]:
    root = root.resolve()
    changed = 0
    removed = 0
    stale = []
    cases = list_cases(root)
    with file_lock(root, "review-projection"):
        inbox = _review_path(root, "Review/Inbox")
        working = _review_path(root, "Review/Working")
        resolved = _review_path(root, "Review/Resolved")
        for directory in (inbox, resolved):
            directory.mkdir(parents=True, exist_ok=True)

        active_ids = set()
        active_projection_paths = set()
        for case in cases:
            case_id = case["case_id"]
            proposal = _latest_proposal(root, case)
            note_path = _find_projection_path(root, case, proposal)
            if case.get("status") not in ACTIVE_STATUSES:
                if note_path.is_file():
                    if _unmodified_projection(root, note_path, case) or _archived_input_matches(root, note_path, case):
                        removed += int(_retain_before_remove(root, note_path, content_sha256(note_path.read_bytes())))
                    else:
                        stale.append(note_path.relative_to(root).as_posix())
                removed += _delete_expected_working_files(root, case)
                continue
            active_ids.add(case_id)
            active_projection_paths.add(note_path.resolve())
            machine, proposal = _machine_fields(root, case)
            current_note = None
            refresh_digest = content_sha256(note_path.read_bytes()) if note_path.is_file() else None
            if note_path.is_file():
                try:
                    current_note = parse_review_note(note_path)
                except ReviewProjectionError:
                    current_note = None
            note_is_current = bool(
                current_note and _machine_matches(root, case, current_note)
            )
            if note_is_current:
                # Preserve allowlisted human controls and feedback until the
                # importer consumes them. Re-rendering a current case would
                # silently reset `review_action` to none.
                pass
            elif note_path.is_file() and not _unmodified_projection(root, note_path, case):
                # Unknown or changed local bytes belong to the person.
                stale.append(note_path.relative_to(root).as_posix())
            else:
                refreshed = _refresh_projection(root, note_path, render_review_note(root, case), refresh_digest)
                changed += int(refreshed)
                if not refreshed:
                    stale.append(note_path.relative_to(root).as_posix())

            flat_change = (
                _flat_editable_change(proposal)
                if case.get("case_type") != "upgrade_collision"
                else None
            )
            for change in _editable_changes(proposal):
                if flat_change is change:
                    continue
                working_path = _review_path(
                    root,
                    _working_rel(case_id, change["path"]),
                )
                working_digest = content_sha256(working_path.read_bytes()) if working_path.is_file() else None
                if working_path.is_file():
                    existing = working_path.read_bytes().decode("utf-8")
                    if existing == change["content"]:
                        continue
                    if content_sha256(existing) != content_sha256(change["content"]):
                        if note_is_current:
                            continue
                        stale.append(working_path.relative_to(root).as_posix())
                        continue
                refreshed = _refresh_projection(root, working_path, change['content'], working_digest)
                changed += int(refreshed)
                if not refreshed:
                    stale.append(working_path.relative_to(root).as_posix())

        for note_path in sorted(inbox.glob("*.md")):
            _review_path(root, note_path.relative_to(root).as_posix())
            generated_case_id = _generated_projection_case_id(note_path)
            if (
                generated_case_id
                and (
                    generated_case_id not in active_ids
                    or note_path.resolve() not in active_projection_paths
                )
            ):
                owner = next((case for case in cases if case["case_id"] == generated_case_id), None)
                if owner and (_unmodified_projection(root, note_path, owner) or _archived_input_matches(root, note_path, owner)):
                    removed += int(_retain_before_remove(root, note_path, content_sha256(note_path.read_bytes())))
                else:
                    stale.append(note_path.relative_to(root).as_posix())

        desired_rollups = _resolved_rollups(root, cases)
        for rel, content in desired_rollups.items():
            changed += int(_write_if_changed(_review_path(root, rel), content))
        for rollup in sorted(resolved.glob("????-??.md")):
            rel = rollup.relative_to(root).as_posix()
            if rel not in desired_rollups:
                _retain_before_remove(root, rollup, content_sha256(rollup.read_bytes()))
                removed += 1

    return {
        "projected_at": _utc_now(),
        "active_cases": len(active_ids),
        "changed_files": changed,
        "removed_files": removed,
        "stale_human_inputs": sorted(set(stale)),
    }


def prepare_review_repair(root: Path, case_id: str) -> Dict[str, Any]:
    """Preview preservation plus regeneration; canonical case stays unchanged."""
    from .decisions import load_case
    root = root.resolve()
    case = load_case(root, case_id)
    if case.get('status') not in ACTIVE_STATUSES:
        raise ReviewProjectionError('only active Review projections can be repaired')
    hashes = review_input_hashes(root, case)
    if not hashes:
        raise ReviewProjectionError('there is no local Review input to preserve')
    projection = _find_projection_path(root, case)
    stable = {'case_id': case_id, 'case_revision': case['case_revision'],
              'case_etag': case['etag'], 'input_hashes': hashes,
              'projection_path': projection.relative_to(root).as_posix(),
              'replacement_sha256': content_sha256(render_review_note(root, case))}
    return {**stable, 'plan_sha256': content_sha256(stable),
            'instruction': 'Confirm this plan to preserve every local input before regenerating the Review projection.'}


def apply_review_repair(root: Path, recorder: Any, case_id: str, confirmed_plan: str) -> Dict[str, Any]:
    from .apply import apply_changes_with_checkpoint, index_receipt
    from .decisions import load_case
    from .transactions import finalize_transaction
    root = root.resolve()
    plan = prepare_review_repair(root, case_id)
    if plan['plan_sha256'] != confirmed_plan:
        raise ReviewProjectionError('Review repair preview changed; inspect the current plan again')
    case = load_case(root, case_id)
    disposition, changes = snapshot_review_draft(root, case, plan['input_hashes'])
    disposition['type'] = 'preserved_projection_repair'
    rel = plan['projection_path']
    changes.append({'operation': 'replace', 'path': rel,
                    'content': render_review_note(root, case),
                    'base_sha256': plan['input_hashes'][rel]})
    # Coupled working drafts remain local and archived. No candidate prose is
    # applied and no decision is inferred from malformed controls.
    if review_input_hashes(root, case) != plan['input_hashes']:
        raise ReviewProjectionError('Review input changed while preparing repair')
    checkpoint, git = apply_changes_with_checkpoint(
        root, recorder, changes, 'pass', allowed_paths=[rel], allowed_dirty_paths=[rel])
    receipt = recorder.finalize('pass', [], case_id=case_id,
        affected_paths=[change['path'] for change in changes],
        transaction={**checkpoint, 'phase': 'finalized'}, git=git,
        operation={'type': 'review_projection_repair', 'plan_sha256': confirmed_plan,
                   'draft_disposition': disposition})
    index_receipt(root, receipt)
    finalized = finalize_transaction(root, recorder.run_id)
    return {'outcome': 'repaired', 'case_id': case_id, 'draft_disposition': disposition,
            'receipt': receipt, 'checkpoint': finalized}
