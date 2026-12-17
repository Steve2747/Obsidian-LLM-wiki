from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Optional

from . import KIT_VERSION, PROTOCOL_VERSION, SCHEMA_VERSION
from .contracts import content_sha256
from .frontmatter import parse_frontmatter
from .paths import review_case_path, review_cases_root
from .storage import atomic_write_json, file_lock, read_json


class StaleCaseError(RuntimeError):
    pass


EXCEPTION_REVIEW_CODES = {
    "CONFLICT_DETECTED",
    "DESTRUCTIVE_CHANGE",
    "POSSIBLE_PAGE_OVERLAP",
    "RESTRICTED_SOURCE",
    "SOURCE_DRIFT",
    "TARGET_REVISION_CHANGED",
}


def classify_review_lane(
    case: Dict[str, Any],
    proposal: Optional[Dict[str, Any]] = None,
) -> str:
    """Derive a calm review lane from existing canonical metadata.

    Lanes are projections, not new authorities: Exception contains warnings or
    non-standard case types; Contextual contains updates and higher-context
    durable page roles; Standard contains unflagged new foundational pages.
    """

    proposal = proposal or {}
    reason_codes = set(case.get("reason_codes", []))
    if (
        case.get("status") in {"stale", "failed"}
        or case.get("case_type") != "proposal"
        or reason_codes & EXCEPTION_REVIEW_CODES
    ):
        return "exception"
    changes = proposal.get("changes") or []
    operation = changes[0].get("operation") if changes else None
    page_plan = proposal.get("page_plan") or []
    page = page_plan[0] if page_plan and isinstance(page_plan[0], dict) else {}
    note_type = str(page.get("note_type") or "").casefold()
    if not note_type and changes and isinstance(changes[0].get("content"), str):
        frontmatter, _ = parse_frontmatter(changes[0]["content"])
        note_type = str(frontmatter.get("type") or "").casefold()
    evidence_sources = {
        anchor.get("source_ref")
        for anchor in page.get("evidence_anchors", [])
        if isinstance(anchor, dict) and anchor.get("source_ref")
    }
    if (
        operation == "replace"
        or note_type in {"topic", "comparison", "project"}
        or (note_type == "guide" and len(evidence_sources) > 1)
    ):
        return "contextual"
    return "standard"


def contradiction_resolution_choices(
    case: Dict[str, Any],
    contradiction: Optional[Dict[str, Any]] = None,
) -> set[str]:
    """Return the canonical human choices available for a contradiction.

    Older cases retain their recorded choices. Cases with two explicit claims
    also receive the current low-load A/B resolution vocabulary so every
    projection can select either claim without inventing frontend-only state.
    """

    payload = contradiction or (
        (case.get("payload") or {}).get("contradiction") or {}
    )
    choices = set(payload.get("resolution_choices", []))
    if case.get("case_type") == "contradiction":
        choices.update(
            {"keep_both", "not_a_contradiction", "decide_later"}
        )
        if len(payload.get("claims") or []) >= 2:
            choices.update({"prefer_claim_a", "prefer_claim_b"})
    return choices


def _human_path(path: str) -> str:
    words = Path(path).stem.replace("-", " ").strip().split()
    acronyms = {
        "ai": "AI",
        "api": "API",
        "llm": "LLM",
        "ui": "UI",
        "ux": "UX",
    }
    return " ".join(acronyms.get(word.casefold(), word.title()) for word in words)


def _review_attention(
    case: Dict[str, Any],
    overlap_candidates: List[str],
    uncertainty: str,
) -> Dict[str, str]:
    """Return the single most useful explanation for why review paused."""

    case_type = case.get("case_type", "proposal")
    status = case.get("status")
    reason_codes = set(case.get("reason_codes", []))
    if status == "stale":
        return {
            "kind": "stale",
            "headline": "Approval expired",
            "detail": "The proposal or its evidence changed. Review a fresh revision before applying it.",
        }
    if (case.get("payload") or {}).get("modification_request"):
        return {
            "kind": "revision_requested",
            "headline": "Revision requested",
            "detail": "The Wiki is unchanged while the librarian prepares a new proposal.",
        }
    if case_type == "upgrade_collision":
        return {
            "kind": "upgrade_collision",
            "headline": "Your file and the shipped update both changed",
            "detail": (
                "Compare the exact versions. Only incompatible overlapping "
                "edits are sent here."
            ),
        }
    if case_type == "contradiction" or "CONFLICT_DETECTED" in reason_codes:
        return {
            "kind": "contradiction",
            "headline": "Possible contradiction",
            "detail": "The cited claims may disagree and need human judgment.",
        }
    if case_type == "destructive_change" or "DESTRUCTIVE_CHANGE" in reason_codes:
        return {
            "kind": "destructive_change",
            "headline": "This could remove or replace knowledge",
            "detail": "Review the exact change before allowing it into the Wiki.",
        }
    if overlap_candidates:
        first = overlap_candidates[0]
        extra = len(overlap_candidates) - 1
        detail = f"Compare the proposal with `{first}` before creating another page."
        if extra:
            noun = "match" if extra == 1 else "matches"
            verb = "is" if extra == 1 else "are"
            detail += f" {extra} other possible {noun} {verb} listed in details."
        return {
            "kind": "possible_overlap",
            "headline": f"Possible match: {_human_path(first)}",
            "detail": detail,
        }
    if "RESTRICTED_SOURCE" in reason_codes:
        return {
            "kind": "restricted_source",
            "headline": "This source requires review",
            "detail": "Confirm that the proposed use is appropriate before applying it.",
        }
    if reason_codes & {"SOURCE_DRIFT", "TARGET_REVISION_CHANGED"}:
        return {
            "kind": "changed_input",
            "headline": "The source or Wiki page changed",
            "detail": "Review the current revision before applying the proposal.",
        }
    if uncertainty:
        return {
            "kind": "uncertainty",
            "headline": "The librarian is uncertain",
            "detail": uncertainty,
        }
    return {
        "kind": "review_required",
        "headline": "Human approval is required",
        "detail": "Nothing enters the Wiki until you approve the exact proposal.",
    }


def _review_lens(
    case: Dict[str, Any],
    proposal: Dict[str, Any],
    overlap_candidates: List[str],
) -> str:
    """Choose a presentation lens without changing canonical case semantics."""

    case_type = case.get("case_type", "proposal")
    if case_type == "contradiction":
        return "contradiction"
    if case_type == "upgrade_collision":
        return "upgrade"
    if overlap_candidates:
        return "overlap"
    molecular_lenses = {
        "molecular_atom": "atom",
        "molecular_molecule": "molecule",
        "molecular_alloy": "alloy",
        "molecular_connection": "molecule",
        "molecular_orphan": "orphan",
    }
    if case_type in molecular_lenses:
        return molecular_lenses[case_type]
    changes = proposal.get("changes", [])
    if len(changes) > 1:
        return "document"
    operation = changes[0].get("operation") if changes else None
    return "update" if operation in {"replace", "move", "delete"} else "create"


def _review_flow(
    case: Dict[str, Any],
    proposal: Dict[str, Any],
    attention: Dict[str, str],
    summary: str,
    uncertainty: str,
    lens: str,
) -> Dict[str, Dict[str, str]]:
    """Project one readable reason chain from existing proposal and case data."""

    page_plan = proposal.get("page_plan") or []
    first_page = page_plan[0] if page_plan and isinstance(page_plan[0], dict) else {}
    rationale = str(
        first_page.get("rationale")
        or proposal.get("rationale")
        or summary
        or "The librarian found a bounded knowledge change worth reviewing."
    ).strip()
    evidence_summary = (case.get("payload") or {}).get("evidence_summary") or {}
    research_evidence_detail = None
    if evidence_summary:
        research_evidence_detail = (
            f"{int(evidence_summary.get('verified_claims', 0))} claim(s) are "
            f"backed by {int(evidence_summary.get('verified_evidence', 0))} "
            "verified excerpt(s) from captured original sources. The report "
            "organizes the research but is not treated as factual evidence."
        )
    risk_by_kind = {
        "stale": "An old approval could otherwise authorize evidence or wording you did not review.",
        "contradiction": "Collapsing the claims into one answer could erase important scope, timing, or source differences.",
        "possible_overlap": "A second page could fragment one concept and make future retrieval less reliable.",
        "destructive_change": "Approved knowledge could be removed or replaced without the intended human judgment.",
        "changed_input": "The Wiki could apply a decision made against an earlier source or page revision.",
        "uncertainty": "The proposal may overstate what the available evidence supports.",
        "restricted_source": "The Wiki could retain material whose use or authority has not been confirmed.",
        "revision_requested": "Applying the earlier wording would ignore the requested human correction.",
        "upgrade_collision": "A silent replacement could overwrite a member's customization.",
    }
    if lens in {"atom", "molecule", "alloy", "orphan"}:
        default_risk = (
            "Promoting a weak restatement or connection could make the knowledge map grow "
            "without improving human understanding."
        )
    elif lens == "create":
        default_risk = "A plausible but poorly scoped interpretation could become trusted Wiki knowledge."
    elif lens in {"update", "document"}:
        default_risk = "The Wiki could keep an outdated, incomplete, or overbroad claim."
    else:
        default_risk = "The Wiki could preserve the wrong interpretation or lose useful context."
    if attention.get("kind") == "uncertainty":
        risk_by_kind["uncertainty"] = default_risk

    suggestion_by_lens = {
        "create": "Review the rendered page, its rationale, and its sources before creating it.",
        "update": "Compare the current and proposed wording, then approve, request a revision, defer, or reject.",
        "document": "Review the affected document sections together before allowing the bounded update.",
        "contradiction": "Keep the useful claims with context, request a clearer resolution, or defer the decision.",
        "overlap": "Choose whether to update the closest page, create a distinct page, or defer.",
        "atom": "Promote the Atom, rewrite it in your own words, defer it, or reject it.",
        "molecule": "Approve the connection, request a revision, defer it, or reject it.",
        "alloy": "Review the component knowledge and intended output before approving the synthesis.",
        "orphan": "Review the suggested neighbor and relationship before connecting the note.",
        "upgrade": (
            "Compare your current file with the shipped update. Keep yours, "
            "use the update, prepare a merge, or defer."
        ),
    }
    return {
        "trigger": {
            "label": "Review trigger",
            "headline": attention["headline"],
            "detail": attention["detail"],
        },
        "evidence": {
            "label": "Evidence",
            "headline": "What the librarian found",
            "detail": research_evidence_detail or summary or rationale,
        },
        "risk": {
            "label": "Risk",
            "headline": "Why your decision matters",
            "detail": risk_by_kind.get(attention.get("kind"), default_risk),
        },
        "suggestion": {
            "label": "Suggestion",
            "headline": "A safe next step",
            "detail": suggestion_by_lens.get(
                lens,
                "Review the exact proposal and choose the outcome that preserves your intent.",
            ),
        },
    }


def _review_recommendation(
    proposal: Dict[str, Any],
    summary: str,
    lens: str,
) -> Dict[str, str]:
    """Explain the librarian's affirmative case without claiming authority.

    Review-first mode should say both why the system paused and why the
    proposal may be worth accepting. This projection reuses the bounded page
    plan; it does not add a second model call or a new decision field.
    """

    page_plan = proposal.get("page_plan") or []
    first_page = page_plan[0] if page_plan and isinstance(page_plan[0], dict) else {}
    rationale = str(
        first_page.get("rationale")
        or proposal.get("rationale")
        or summary
        or "The proposal captures a source-grounded knowledge change for human review."
    ).strip()
    page_kind = str(first_page.get("note_type") or "concept").strip().lower()
    if page_kind not in {
        "concept",
        "entity",
        "topic",
        "comparison",
        "project",
        "guide",
    }:
        page_kind = "page"
    headline_by_lens = {
        "create": f"The librarian found a distinct, reusable {page_kind}",
        "update": "The librarian found evidence that may improve this page",
        "document": "The librarian found related changes that belong together",
        "overlap": "The proposal may add useful knowledge, but its best home is unclear",
        "contradiction": "Both claims may contain useful context that needs human judgment",
        "atom": "This idea may be useful enough to practice and reuse",
        "molecule": "This connection may improve how the ideas are understood together",
        "alloy": "This synthesis may create a useful output from approved knowledge",
        "orphan": "This idea may become more useful when connected to a clear neighbor",
        "upgrade": "The update contains a real change that overlaps your customization",
    }
    return {
        "label": "Why it may belong",
        "headline": headline_by_lens.get(
            lens,
            "The librarian found a source-grounded change worth considering",
        ),
        "detail": rationale,
    }


def _decision_options(
    case: Dict[str, Any],
    proposal: Dict[str, Any],
    lens: str,
    choices: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Describe canonical decisions in human language for every projection."""

    if case.get("status") == "stale":
        return [
            {"id": "refresh", "label": "Prepare fresh review", "action": "modify", "tone": "revise", "description": "Recheck the current source and Wiki state, then prepare a new revision."},
            {"id": "defer", "label": "Defer", "action": "defer", "tone": "defer", "description": "Leave the Wiki unchanged and return later."},
            {"id": "reject", "label": "Reject", "action": "reject", "tone": "reject", "description": "Close this stale proposal without changing approved knowledge."},
        ]
    if choices:
        tone_by_action = {
            "approve": "approve",
            "modify": "revise",
            "defer": "defer",
            "reject": "reject",
        }
        normalized = []
        for choice in choices:
            option = {
                **choice,
                "tone": tone_by_action.get(choice.get("action"), "neutral"),
            }
            if choice.get("action") == "defer":
                option["label"] = "Defer"
                option["description"] = "Leave the Wiki unchanged and return later."
            normalized.append(option)
        return normalized
    if case.get("case_type") == "upgrade_collision":
        return [
            {"id": "keep_mine", "label": "Keep mine", "action": "keep_mine", "tone": "approve", "description": "Keep your current customized file."},
            {"id": "use_v2", "label": "Use update", "action": "use_v2", "tone": "revise", "description": "Replace it with the reviewed shipped file."},
            {"id": "defer", "label": "Defer", "action": "defer", "tone": "defer", "description": "Leave the current file unchanged and decide later."},
        ]
    if lens == "atom":
        return [
            {"id": "approve", "label": "Promote Atom", "action": "approve", "tone": "approve", "description": "Promote the exact reviewed AI-authored Atom."},
            {"id": "rewrite", "label": "Rewrite in my words", "action": "modify", "tone": "rewrite", "description": "Create a mixed-origin revision from your explanation, then review it again."},
            {"id": "defer", "label": "Defer", "action": "defer", "tone": "defer", "description": "Keep it as a candidate for later."},
            {"id": "reject", "label": "Reject", "action": "reject", "tone": "reject", "description": "Close this candidate without changing approved knowledge."},
        ]
    approve_label = {
        "create": "Create page",
        "update": "Approve update",
        "document": "Approve changes",
        "molecule": "Approve connection",
        "alloy": "Approve synthesis",
        "orphan": "Connect notes",
    }.get(lens, "Approve")
    return [
        {"id": "approve", "label": approve_label, "action": "approve", "tone": "approve", "description": "Apply only the exact reviewed revision after revalidation."},
        {"id": "modify", "label": "Request revision", "action": "modify", "tone": "revise", "description": "Keep approved knowledge unchanged and ask for a bounded revision."},
        {"id": "defer", "label": "Defer", "action": "defer", "tone": "defer", "description": "Leave this proposal in Review and decide later."},
        {"id": "reject", "label": "Reject", "action": "reject", "tone": "reject", "description": "Close this proposal without changing the Wiki."},
    ]


def decision_confirmation(
    case: Dict[str, Any],
    receipt: Optional[Dict[str, Any]] = None,
    proposal: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Describe a recorded decision without creating a second source of truth."""

    receipt = receipt or {}
    proposal = proposal or {}
    review_domain = case.get("review_domain", "wiki")
    knowledge_surface = (
        "Molecular Zettelkasten"
        if review_domain == "molecular_zettelkasten"
        else "Wiki"
    )
    if case.get("status") == "stale":
        return {
            "kind": "stale",
            "headline": "Approval expired—review again",
            "detail": f"The {knowledge_surface} was not changed.",
            "wiki_changed": False,
            "receipt_id": receipt.get("receipt_id"),
            "paths": [],
        }
    decision = case.get("decision") or {}
    action = decision.get("action")
    if not action:
        return None
    case_type = case.get("case_type")
    paths = sorted(
        {
            str(change.get("path"))
            for change in proposal.get("changes", [])
            if str(change.get("path", "")).startswith("Wiki/")
        }
    )
    if not paths:
        paths = sorted(
            str(path)
            for path in receipt.get("affected_paths", [])
            if str(path).startswith("Wiki/")
        )
    if case_type == "upgrade_collision":
        if action == "keep_mine":
            return {
                "kind": "kept_existing",
                "headline": "Kept your version",
                "detail": "No v2 replacement was applied.",
                "wiki_changed": False,
                "receipt_id": receipt.get("receipt_id"),
                "paths": [],
            }
        if action == "prepare_merge":
            return {
                "kind": "revision_requested",
                "headline": "Merge preparation requested",
                "detail": "Your existing file is unchanged while the merge is prepared.",
                "wiki_changed": False,
                "receipt_id": receipt.get("receipt_id"),
                "paths": [],
            }
        if action in {"approve", "use_v2"}:
            return {
                "kind": "applied",
                "headline": "Upgrade choice applied",
                "detail": "The reviewed file choice was applied.",
                "wiki_changed": True,
                "receipt_id": receipt.get("receipt_id"),
                "paths": paths,
            }
    if action == "approve" and review_domain == "molecular_zettelkasten":
        return {
            "kind": "applied",
            "headline": "Approved and promoted",
            "detail": "The reviewed Molecular candidate was promoted.",
            "wiki_changed": True,
            "receipt_id": receipt.get("receipt_id"),
            "paths": paths,
        }
    if action in {"approve", "use_v2"}:
        return {
            "kind": "applied",
            "headline": "Approved and applied to the Wiki",
            "detail": "The reviewed change was applied.",
            "wiki_changed": True,
            "receipt_id": receipt.get("receipt_id"),
            "paths": paths,
        }
    if action in {"modify", "prepare_merge"}:
        if decision.get("replacement_proposal_id"):
            return {
                "kind": "revision_ready",
                "headline": "Revision ready for review",
                "detail": f"The {knowledge_surface} is unchanged until you approve the revised proposal.",
                "wiki_changed": False,
                "receipt_id": receipt.get("receipt_id"),
                "paths": paths,
            }
        return {
            "kind": "revision_requested",
            "headline": "Revision requested",
            "detail": f"The {knowledge_surface} is unchanged while the librarian prepares a new proposal.",
            "wiki_changed": False,
            "receipt_id": receipt.get("receipt_id"),
            "paths": [],
        }
    if action == "defer":
        return {
            "kind": "deferred",
            "headline": "Saved for later",
            "detail": f"The {knowledge_surface} is unchanged and this remains in Review.",
            "wiki_changed": False,
            "receipt_id": receipt.get("receipt_id"),
            "paths": [],
        }
    if action in {"reject", "keep_mine"}:
        return {
            "kind": "rejected",
            "headline": "Rejected",
            "detail": f"The {knowledge_surface} is unchanged.",
            "wiki_changed": False,
            "receipt_id": receipt.get("receipt_id"),
            "paths": [],
        }
    return None


def review_card(
    case: Dict[str, Any],
    proposal: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build the shared human-facing review summary for every surface."""

    proposal = proposal or {}
    changes = proposal.get("changes", [])
    target = (
        changes[0].get("path") if changes else None
    ) or case.get("target") or "Unknown target"
    title = None
    page_plan = proposal.get("page_plan") or []
    if page_plan and isinstance(page_plan[0], dict):
        title = page_plan[0].get("title")
    if not title and changes and isinstance(changes[0].get("content"), str):
        heading = re.search(
            r"^#\s+(.+?)\s*$",
            changes[0]["content"],
            re.MULTILINE,
        )
        title = heading.group(1).strip() if heading else None
    if not title:
        title = Path(str(target)).stem.replace("-", " ").strip().title()
    case_type = case.get("case_type", "proposal")
    review_domain = case.get("review_domain", "wiki")
    question = {
        "contradiction": "These sources may disagree. What should the Wiki say?",
        "upgrade_collision": "Which version should this upgrade keep?",
        "destructive_change": "Should this destructive change be allowed?",
        "learning_proposal": "Should this reviewed guidance become active?",
    }.get(case_type, "Should this proposed page enter the Wiki?")
    if review_domain == "molecular_zettelkasten":
        question = {
            "molecular_atom": "Should this idea become an Atom?",
            "molecular_molecule": "Should this connection become a Molecule?",
            "molecular_alloy": "Should this synthesis become an Alloy?",
            "molecular_connection": "Should these ideas be connected?",
            "molecular_orphan": "Where should this disconnected idea belong?",
        }.get(case_type, "Should this candidate enter the Molecular Zettelkasten?")
    summary = str(proposal.get("goal") or "").strip()
    if page_plan and isinstance(page_plan[0], dict):
        summary = str(page_plan[0].get("summary") or summary).strip()
    if len(changes) > 1:
        summary = f"{len(changes)} related files will be changed together. {summary}".strip()
    uncertainty = " ".join(
        str(page.get("uncertainty") or "").strip()
        for page in page_plan
        if isinstance(page, dict) and str(page.get("uncertainty") or "").strip()
    )
    lineage = proposal.get("evidence_lineage") or (
        case.get("payload") or {}
    ).get("evidence_lineage") or {}
    evidence_items = []
    if isinstance(lineage, dict):
        claim_statements = {
            str(item.get("claim_id")): str(item.get("statement") or "").strip()
            for item in lineage.get("claims", [])
            if isinstance(item, dict) and item.get("claim_id")
        }
        for item in lineage.get("evidence", []):
            if not isinstance(item, dict):
                continue
            excerpt = " ".join(str(item.get("exact_excerpt") or "").split())
            used_by_claims = [
                claim_statements.get(str(claim_id), "")
                for claim_id in item.get("origin_claim_ids", [])
            ]
            evidence_items.append(
                {
                    "source": item.get("source_ref"),
                    "source_title": item.get("source_title") or _human_path(
                        str(item.get("source_ref") or "Source")
                    ),
                    "excerpt": (
                        excerpt[:237] + "..." if len(excerpt) > 240 else excerpt
                    ),
                    "full_excerpt": excerpt,
                    "anchor": item.get("anchor"),
                    "source_locator": item.get("source_locator"),
                    "claim_statements": [
                        statement for statement in used_by_claims if statement
                    ],
                    "relation": item.get("relation"),
                    "status": item.get("verification_status"),
                }
            )
    evidence_summary = (case.get("payload") or {}).get("evidence_summary")
    if not isinstance(evidence_summary, dict) and isinstance(lineage, dict) and lineage:
        evidence_summary = {
            "verified_claims": len(lineage.get("claim_refs", [])),
            "verified_evidence": len(lineage.get("evidence", [])),
            "status": "verified",
            "origin_report_ref": proposal.get("origin_report_ref"),
        }
    actions = ["approve", "reject", "defer"]
    advanced_actions = ["modify"]
    choices: List[Dict[str, Any]] = []
    contradiction = (
        proposal.get("contradiction")
        or (case.get("payload") or {}).get("contradiction")
        or {}
    )
    available_choices = contradiction_resolution_choices(
        case,
        contradiction,
    )
    standard_choices = {
        "keep_both",
        "not_a_contradiction",
        "decide_later",
    }
    if case_type == "contradiction" and standard_choices <= available_choices:
        claims = contradiction.get("claims") or []
        choices = [
            {
                "id": "keep_both",
                "label": "Keep both",
                "action": "approve",
                "description": (
                    "Keep both claims visible as contested or scoped knowledge."
                ),
            },
        ]
        for claim_id, label, index in (
            ("prefer_claim_a", "Prefer Claim A", 0),
            ("prefer_claim_b", "Prefer Claim B", 1),
        ):
            if claim_id not in available_choices or index >= len(claims):
                continue
            claim_text = str(claims[index].get("text") or "").strip()
            choices.append(
                {
                    "id": claim_id,
                    "label": label,
                    "action": "modify",
                    "description": (
                        f"Revise the proposal around this claim: {claim_text}"
                        if claim_text
                        else f"Revise the proposal so {label.lower()} is retained."
                    ),
                    "feedback": (
                        f"Revise the contradiction proposal to prefer Claim {'A' if index == 0 else 'B'} "
                        "while preserving the rejected claim's source and explaining why it should not control the Wiki conclusion."
                    ),
                }
            )
        choices.extend(
            [
            {
                "id": "not_a_contradiction",
                "label": "Not a contradiction",
                "action": "modify",
                "description": (
                    "Ask the librarian to explain how the claims can coexist, "
                    "then review the revision."
                ),
            },
            {
                "id": "decide_later",
                "label": "Decide later",
                "action": "defer",
                "description": "Leave the Wiki unchanged and return later.",
            },
            ]
        )
    overlap_candidates = list(proposal.get("overlap_candidates", []))
    if overlap_candidates and not choices:
        selected = overlap_candidates[0] if len(overlap_candidates) == 1 else None
        choices = [
            {
                "id": "update_existing",
                "label": (
                    f"Update {_human_path(selected)}"
                    if selected
                    else "Choose an existing page"
                ),
                "action": "modify",
                "description": (
                    f"Revise the proposal so it updates `{selected}`, then review it again."
                    if selected
                    else "Choose which possible Wiki page should be updated, then review the revision."
                ),
                "target": selected,
                "feedback": (
                    f"Update the existing Wiki page `{selected}` instead of creating a separate page."
                    if selected
                    else None
                ),
            },
            {
                "id": "create_separate",
                "label": "Create separate page",
                "action": "approve",
                "description": "Apply this proposal as a distinct Wiki page.",
                "target": str(target),
            },
            {
                "id": "decide_later",
                "label": "Decide later",
                "action": "defer",
                "description": "Leave the Wiki unchanged and return later.",
            },
        ]
    if case_type == "upgrade_collision":
        actions = ["keep_mine", "use_v2", "defer"]
        advanced_actions = ["prepare_merge", "approve"]
        if not summary:
            summary = (
                "Your current file and the shipped update contain overlapping "
                "changes that could not be merged safely."
            )
    attention = _review_attention(
        case,
        overlap_candidates,
        uncertainty,
    )
    lens = _review_lens(case, proposal, overlap_candidates)
    if review_domain == "wiki" and case_type not in {
        "contradiction",
        "upgrade_collision",
        "destructive_change",
        "learning_proposal",
    }:
        page_plan = proposal.get("page_plan") or []
        first_page = (
            page_plan[0]
            if page_plan and isinstance(page_plan[0], dict)
            else {}
        )
        page_kind = str(first_page.get("note_type") or "concept").strip().lower()
        if page_kind not in {
            "concept",
            "entity",
            "topic",
            "comparison",
            "project",
            "guide",
        }:
            page_kind = "page"
        question = {
            "update": "Should this update improve the existing Wiki page?",
            "document": "Should these related changes be applied together?",
            "overlap": "Should this update an existing page or create a separate one?",
            "create": f"Does this source-grounded {page_kind} belong in your Wiki?",
        }.get(lens, question)
    return {
        "title": str(title),
        "question": question,
        "summary": summary or "Review the proposed change and its sources.",
        "target": str(target),
        "lens": lens,
        "change_count": len(changes),
        "source_count": len(proposal.get("source_refs", [])),
        "evidence_summary": evidence_summary,
        "evidence_items": evidence_items,
        "actions": actions,
        "advanced_actions": advanced_actions,
        "choices": choices,
        "decision_options": _decision_options(
            case,
            proposal,
            lens,
            choices,
        ),
        "choice_type": (
            "contradiction"
            if case_type == "contradiction" and choices
            else "overlap"
            if overlap_candidates and choices
            else None
        ),
        "attention": attention,
        "recommendation": _review_recommendation(
            proposal,
            summary,
            lens,
        ),
        "decision_flow": _review_flow(
            case,
            proposal,
            attention,
            summary,
            uncertainty,
            lens,
        ),
        "confirmation": decision_confirmation(case, proposal=proposal),
        "uncertainty": uncertainty or None,
        "overlap_candidates": overlap_candidates,
    }


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def issue_fingerprint(case_type: str, target: str, reason: str, evidence_anchor: str) -> str:
    normalized = {
        "case_type": case_type.strip().lower(),
        "target": target.strip(),
        "reason": " ".join(reason.lower().split()),
        "evidence_anchor": evidence_anchor.strip(),
    }
    return content_sha256(normalized)


def _deduplicate_objects(values: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    result = []
    for value in values:
        digest = content_sha256(value)
        if digest in seen:
            continue
        seen.add(digest)
        result.append(value)
    return result


def upsert_case(
    root: Path,
    case_type: str,
    target: str,
    reason: str,
    evidence_anchor: str,
    run_id: str,
    reason_codes: Iterable[str],
    evidence: Iterable[Dict[str, Any]],
    proposal_revision: Optional[str] = None,
    expected_revision: Optional[int] = None,
    payload: Optional[Dict[str, Any]] = None,
    review_domain: Optional[str] = None,
    persist: bool = True,
) -> Dict[str, Any]:
    resolved_domain = review_domain or (
        "molecular_zettelkasten"
        if case_type.startswith("molecular_")
        else "wiki"
    )
    if resolved_domain not in {"wiki", "molecular_zettelkasten"}:
        raise ValueError(f"unsupported review domain: {resolved_domain}")
    fingerprint = issue_fingerprint(case_type, target, reason, evidence_anchor)
    case_id = f"case_{fingerprint[:20]}"
    case_path = review_case_path(root, case_id, "case.json")
    now = utc_now()
    with file_lock(root, "review-cases"):
        current = read_json(case_path)
        if current:
            revision = int(current["case_revision"])
            if expected_revision is not None and revision != expected_revision:
                raise StaleCaseError(
                    f"{case_id}: expected revision {expected_revision}, current revision is {revision}"
                )
            current["case_revision"] = revision + 1
            current["review_domain"] = current.get(
                "review_domain",
                resolved_domain,
            )
            if current["review_domain"] != resolved_domain:
                raise ValueError(
                    f"{case_id}: review domain cannot change"
                )
            current["updated_at"] = now
            current["originating_runs"] = sorted(set(current.get("originating_runs", [])) | {run_id})
            current["reason_codes"] = sorted(set(current.get("reason_codes", [])) | set(reason_codes))
            previous_evidence = list(current.get("evidence", []))
            current["evidence"] = _deduplicate_objects(
                previous_evidence + list(evidence)
            )
            current.setdefault(
                "initial_evidence_count",
                len(previous_evidence),
            )
            current["new_evidence_count"] = max(
                0,
                len(current["evidence"])
                - int(current["initial_evidence_count"]),
            )
            if proposal_revision:
                current["proposal_revisions"] = list(current.get("proposal_revisions", []))
                if proposal_revision not in current["proposal_revisions"]:
                    current["proposal_revisions"].append(proposal_revision)
                    if current["status"] == "resolved":
                        # New work sharing an issue fingerprint needs a fresh
                        # exact decision; durable prior decisions stay intact.
                        current["status"] = "awaiting_review"
                        current["decision"] = None
            if payload:
                current["payload"] = payload
            case = current
        else:
            if expected_revision not in {None, 0}:
                raise StaleCaseError(f"{case_id}: does not exist at expected revision {expected_revision}")
            case = {
                "kit_version": KIT_VERSION,
                "schema_version": SCHEMA_VERSION,
                "protocol_version": PROTOCOL_VERSION,
                "case_id": case_id,
                "review_domain": resolved_domain,
                "case_type": case_type,
                "target": target,
                "issue_fingerprint": fingerprint,
                "case_revision": 1,
                "status": "awaiting_review",
                "created_at": now,
                "updated_at": now,
                "target_base_hashes": {},
                "proposal_revisions": [proposal_revision] if proposal_revision else [],
                "originating_runs": [run_id],
                "reason_codes": sorted(set(reason_codes)),
                "dependencies": [],
                "evidence": _deduplicate_objects(evidence),
                "initial_evidence_count": 0,
                "new_evidence_count": 0,
                "priority": "normal",
                "decision": None,
                "payload": payload or {},
            }
            case["initial_evidence_count"] = len(case["evidence"])
        etag_payload = {key: value for key, value in case.items() if key != "etag"}
        case["etag"] = content_sha256(etag_payload)
        if persist:
            atomic_write_json(case_path, case)
    return case


def list_cases(root: Path) -> List[Dict[str, Any]]:
    cases_root = review_cases_root(root)
    if not cases_root.exists():
        return []
    cases = []
    for path in sorted(cases_root.glob("case_*/case.json")):
        cases.append(read_json(path))
    return cases
