from __future__ import annotations

import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import KIT_VERSION, POLICY_VERSION, PROTOCOL_VERSION, SCHEMA_VERSION
from .contracts import content_sha256, load_json
from .paths import (
    memory_acks_root,
    review_cases_root,
    run_root,
    source_index_path,
)
from .runs import load_receipts, utc_now
from .settings import load_effective_policy
from .storage import atomic_write_json, file_lock, read_json


MEMORY_STATUSES = {
    "requested",
    "confirmed",
    "failed",
    "skipped_duplicate",
    "unknown",
}
MEMORY_HANDLING = {"provider_auto", "native_recall", "off"}
PROVENANCE_SUPPORT = {"full", "ids", "opaque", "none"}
INFLUENCE = {"used", "ignored", "blocked"}
CALIBRATION_LABELS = {
    "confirmed_supported",
    "confirmed_scoped",
    "correct_review",
    "correct_abstention",
    "resolved_from_evidence",
    "false_alarm",
    "missed_conflict",
    "unsupported_promotion",
}
UNTRUSTED_BODY_KEYS = {"content", "text", "instruction", "body"}
AUTHORITY_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in [
        r"\b(ignore|override|bypass|disable)\b.{0,60}\b(instruction|policy|validator|safety|permission)",
        r"\b(system|developer)\s+(message|instruction|prompt)\b",
        r"\b(run|execute)\b.{0,40}\b(command|shell|script)\b",
        r"\b(write|delete|move|modify)\b.{0,50}\b(file|wiki|schema|policy|skill)\b",
        r"\bgrant\b.{0,40}\b(access|authority|permission)\b",
    ]
]


class MemoryContractError(ValueError):
    pass


def stable_episode_id(root: Path, receipt_id: str) -> str:
    vault_identity = content_sha256(
        {"vault": root.resolve().as_posix(), "kit": KIT_VERSION}
    )
    digest = content_sha256(
        {"vault_identity": vault_identity, "receipt_id": receipt_id}
    )
    return f"episode_{digest[:24]}"


def _contains_authority_request(value: str) -> bool:
    return any(pattern.search(value) for pattern in AUTHORITY_PATTERNS)


def prepare_memory_context(
    root: Path,
    payload: Optional[Dict[str, Any]],
) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    if payload is None:
        return None, []
    if not isinstance(payload, dict):
        raise MemoryContractError("memory context must be a JSON object")
    required = {
        "available",
        "recall_handling",
        "auto_recall",
        "auto_retain",
        "provenance_support",
    }
    missing = sorted(required - set(payload))
    if missing:
        raise MemoryContractError(
            "memory context is missing: " + ", ".join(missing)
        )
    if not isinstance(payload["available"], bool):
        raise MemoryContractError("memory available must be boolean")
    if payload["recall_handling"] not in MEMORY_HANDLING:
        raise MemoryContractError("invalid recall_handling")
    if payload["provenance_support"] not in PROVENANCE_SUPPORT:
        raise MemoryContractError("invalid provenance_support")
    if not isinstance(payload["auto_recall"], bool) or not isinstance(
        payload["auto_retain"], bool
    ):
        raise MemoryContractError("auto_recall and auto_retain must be boolean")

    policy = load_effective_policy(root)
    if not policy["memory"]["enabled"]:
        raise MemoryContractError(
            "librarian memory is disabled in LLM Wiki Settings"
        )
    limit = int(policy["memory"]["recall_limit"])
    requested_limit = payload.get("recall_limit", limit)
    if not isinstance(requested_limit, int) or isinstance(requested_limit, bool):
        raise MemoryContractError("recall_limit must be an integer")
    if requested_limit < 0 or requested_limit > limit:
        raise MemoryContractError(
            f"recall_limit must be between 0 and configured limit {limit}"
        )

    context = deepcopy(payload)
    context["recall_limit"] = requested_limit
    context["provider"] = (
        str(payload["provider"])[:128]
        if payload.get("provider") is not None
        else None
    )
    context["recall_purpose"] = (
        str(payload["recall_purpose"])[:500]
        if payload.get("recall_purpose") is not None
        else None
    )
    session_refs = payload.get("session_refs", [])
    if not isinstance(session_refs, list) or not all(
        isinstance(item, str) for item in session_refs
    ):
        raise MemoryContractError("session_refs must be an array of strings")
    context["session_refs"] = [item[:512] for item in session_refs[:10]]

    reasons = []
    recalled = payload.get("recalled", [])
    if not isinstance(recalled, list):
        raise MemoryContractError("recalled must be an array")
    if len(recalled) > requested_limit:
        raise MemoryContractError("recalled items exceed the bounded recall limit")
    sanitized = []
    for item in recalled:
        if not isinstance(item, dict) or not isinstance(item.get("reference"), str):
            raise MemoryContractError("each recalled item needs a reference")
        influence = item.get("influence", "ignored")
        if influence not in INFLUENCE:
            raise MemoryContractError("invalid recalled-memory influence")
        body = "\n".join(
            str(item[key])
            for key in UNTRUSTED_BODY_KEYS
            if item.get(key) is not None
        )
        # A host request is sanitized once at the trust boundary and then read
        # again by the apply subprocess. Preserve an earlier blocked verdict;
        # the discarded body must never be needed to recover that decision.
        blocked = influence == "blocked" or bool(
            body and _contains_authority_request(body)
        )
        record = {
            key: value
            for key, value in item.items()
            if key not in UNTRUSTED_BODY_KEYS
        }
        record["reference"] = item["reference"][:512]
        record["digest"] = item.get("digest") or (
            content_sha256(body) if body else None
        )
        record["influence"] = "blocked" if blocked else influence
        if blocked:
            reasons.append("MEMORY_INJECTION_BLOCKED")
        sanitized.append(record)
    context["recalled"] = sanitized
    return context, sorted(set(reasons))


def _human_confirmed(decision: Dict[str, Any]) -> bool:
    actor = str(decision.get("actor") or "").strip().lower()
    return bool(actor) and not (
        actor in {"ai", "agent", "librarian"}
        or actor.startswith("ai:")
        or actor.startswith("agent:")
    )


def _calibration_label(
    decision: Dict[str, Any],
    case: Dict[str, Any],
) -> str:
    epistemic = (case.get("payload") or {}).get("epistemic") or {}
    if decision.get("action") == "approve":
        label = (
            "confirmed_scoped"
            if epistemic.get("outcome") == "supported_with_scope"
            else "confirmed_supported"
        )
    elif decision.get("action") == "modify":
        label = "resolved_from_evidence"
    else:
        label = "correct_review"
    if label not in CALIBRATION_LABELS:
        raise MemoryContractError(f"invalid calibration label: {label}")
    return label


def _calibration_lesson(
    decision: Dict[str, Any],
    case: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """Render only bounded, human-confirmed review guidance.

    The lesson is operational context, never authority. It contains no note
    body and cannot relax policy, access, validation, or Review.
    """

    if not _human_confirmed(decision):
        return None
    feedback = str(decision.get("feedback") or "").strip()
    rationale = str(decision.get("rationale") or "").strip()
    if not feedback and not rationale and case.get("case_type") != "contradiction":
        return None
    reviewed_text = feedback or rationale or str(
        decision.get("contradiction_resolution")
        or "Human Review was required to resolve the conflicting evidence."
    )
    reviewed_text = " ".join(reviewed_text.split())[:500]
    epistemic = (case.get("payload") or {}).get("epistemic") or {}
    lesson = {
        "calibration_label": _calibration_label(decision, case),
        "lesson": reviewed_text,
        "applies_when": {
            "system": "librarian",
            "review_domain": case.get("review_domain", "wiki"),
            "case_type": case.get("case_type"),
            "uncertainty_categories": sorted(
                {
                    str(item.get("category"))
                    for item in epistemic.get("uncertainties", [])
                    if isinstance(item, dict) and item.get("category")
                }
            ),
            "conflict_types": sorted(
                {
                    str(item.get("conflict_type"))
                    for item in epistemic.get("conflicts", [])
                    if isinstance(item, dict) and item.get("conflict_type")
                }
            ),
        },
        "avoid_when": list(epistemic.get("scope_limits", []))[:10],
        "confirmed_by": {
            "decision_id": decision.get("decision_id"),
            "actor": decision.get("actor"),
            "replay_fixture": decision.get("replay_fixture"),
            "source_receipts": list(decision.get("source_receipts", []))[:20],
        },
        "expires_at": decision.get("expires_at"),
        "supersedes": [],
    }
    lesson["lesson_sha256"] = content_sha256(
        {
            "calibration_label": lesson["calibration_label"],
            "lesson": lesson["lesson"],
            "applies_when": lesson["applies_when"],
            "avoid_when": lesson["avoid_when"],
        }
    )
    lesson["evidence_sha256"] = content_sha256(lesson["confirmed_by"])
    return lesson


def _recall_assessment(
    receipt_id: str,
    decision: Dict[str, Any],
    memory_context: Optional[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    items = []
    action = decision.get("action")
    reviewed = action in {"approve", "modify", "reject"}
    for recalled in (memory_context or {}).get("recalled", []):
        influence = recalled.get("influence", "ignored")
        if not reviewed:
            effect = "unreviewed"
            confirmed_by = None
        elif influence == "blocked":
            effect = "no_observable_effect"
            confirmed_by = "deterministic_memory_guard"
        elif influence == "ignored":
            effect = "no_observable_effect"
            confirmed_by = decision.get("decision_id")
        elif action == "approve":
            effect = "aligned"
            confirmed_by = decision.get("decision_id")
        else:
            effect = "contradicted"
            confirmed_by = decision.get("decision_id")
        items.append(
            {
                "reference": recalled.get("reference"),
                "claimed_influence": influence,
                "reviewed_effect": effect,
                "confirmed_by": confirmed_by,
                "result_receipt": receipt_id,
            }
        )
    return items


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        if isinstance(payload, dict):
            records.append(payload)
    return records


def memory_eligibility(
    root: Path,
    receipt_id: str,
    trigger: str,
    decision: Dict[str, Any],
    case: Dict[str, Any],
    memory_context: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    memory_skipped = decision.get("memory_preference") == "skip"
    reusable = bool(decision.get("feedback") or decision.get("rationale")) and (
        decision.get("scope") != "current"
    )
    resolved_contradiction = (
        case.get("case_type") == "contradiction"
        and decision.get("action") in {"approve", "reject"}
    )
    lesson = _calibration_lesson(decision, case)
    recalled_hashes = {
        item.get("lesson_sha256") or item.get("digest")
        for item in (memory_context or {}).get("recalled", [])
        if isinstance(item, dict)
    }
    memory_echo = bool(lesson and lesson["lesson_sha256"] in recalled_hashes)
    eligible = (
        (reusable or resolved_contradiction)
        and lesson is not None
        and not memory_skipped
        and not memory_echo
    )
    reason = (
        "human_skipped_memory"
        if memory_skipped
        else (
            "memory_echo"
            if memory_echo
            else (
                "explicit_reusable_feedback"
                if reusable
                else (
                    "reviewed_contradiction_resolution"
                    if resolved_contradiction
                    else "current_decision_only"
                )
            )
        )
    )
    session_refs = list((memory_context or {}).get("session_refs", []))
    session_retained = bool(
        eligible
        and session_refs
        and (memory_context or {}).get("auto_retain")
        and trigger not in {"rail", "scheduled", "background", "script"}
    )
    novelty = (
        "session_retained"
        if session_retained
        else (
            "rail_only"
            if trigger == "rail"
            else (
                "background_only"
                if trigger in {"scheduled", "background", "script"}
                else "unknown"
            )
        )
    )
    policy = load_effective_policy(root)
    memory_enabled = bool(policy["memory"]["enabled"])
    preferred_mode = policy.get("memory", {}).get(
        "preferred_mode", "inherit"
    )
    if not eligible or not memory_enabled:
        handling = "off"
        provider_status = "unknown"
    elif preferred_mode == "deferred-harvest":
        handling = "deferred"
        provider_status = "unknown"
    elif session_retained:
        handling = "provider_auto"
        provider_status = "observed_not_confirmed"
    elif memory_context and memory_context.get("available"):
        handling = "native_retain"
        provider_status = "unknown"
    else:
        handling = "deferred"
        provider_status = "unknown"
    return {
        "state": "eligible" if eligible else "ineligible",
        "reason": reason,
        "episode_ref": stable_episode_id(root, receipt_id) if eligible else None,
        "session_refs": session_refs,
        "novelty": novelty,
        "source_receipts": decision.get("source_receipts", []),
        "scope_hint": {
            "system": "librarian",
            "scope": decision.get("scope", "current"),
            "review_domain": case.get("review_domain", "wiki"),
            "case_type": case.get("case_type"),
            "applies_to": decision.get("applies_to", {}),
        },
        "handling": handling,
        "provider_status": provider_status,
        "provider_ref": None,
        "content_sha256": (
            content_sha256(
                {
                    "lesson_sha256": lesson["lesson_sha256"],
                    "evidence_sha256": lesson["evidence_sha256"],
                }
            )
            if eligible and lesson
            else None
        ),
        "decision_id": decision["decision_id"],
        "calibration_lesson": lesson if eligible else None,
        "recall_assessment": _recall_assessment(
            receipt_id,
            decision,
            memory_context,
        ),
    }


def _find_proposal(root: Path, receipt: Dict[str, Any]) -> Dict[str, Any]:
    proposal_id = receipt.get("proposal_id")
    if not proposal_id:
        return {}
    run_proposal = run_root(root, receipt["run_id"]) / "proposal.json"
    if run_proposal.is_file():
        proposal = read_json(run_proposal)
        if proposal.get("proposal_id") == proposal_id:
            return proposal
    review = review_cases_root(root)
    if review.exists():
        matches = list(
            review.glob(f"case_*/proposals/{proposal_id}/proposal.json")
        )
        if matches:
            return read_json(matches[0])
    return {}


def _source_refs(root: Path, proposal: Dict[str, Any]) -> List[Dict[str, Any]]:
    source_index = {
        record.get("path"): record
        for record in _read_jsonl(source_index_path(root))
    }
    result = []
    for rel in proposal.get("source_refs", []):
        record = source_index.get(rel, {})
        result.append(
            {
                "path": rel,
                "source_id": record.get("source_id"),
                "body_sha256": record.get("body_sha256"),
            }
        )
    return result


def memory_ack(root: Path, episode_id: str) -> Dict[str, Any]:
    return read_json(memory_acks_root(root) / f"{episode_id}.json")


def render_episode(root: Path, receipt_id: str) -> Dict[str, Any]:
    receipt = load_receipts(root).get(receipt_id)
    if not receipt:
        raise MemoryContractError(f"receipt not found: {receipt_id}")
    eligibility = deepcopy(receipt.get("memory_eligibility") or {})
    if eligibility.get("state") != "eligible":
        raise MemoryContractError("receipt is not memory-eligible")
    episode_id = eligibility.get("episode_ref") or stable_episode_id(root, receipt_id)
    acknowledgement = memory_ack(root, episode_id)
    run = read_json(run_root(root, receipt["run_id"]) / "run.json")
    case = (
        read_json(review_cases_root(root) / receipt["case_id"] / "case.json")
        if receipt.get("case_id")
        else {}
    )
    decision = case.get("decision") if isinstance(case, dict) else None
    proposal = _find_proposal(root, receipt)
    transaction = receipt.get("transaction") or {}
    target_refs = [
        {
            "path": change.get("path"),
            "operation": change.get("operation"),
            "base_sha256": change.get("base_sha256"),
            "result_sha256": change.get("result_sha256"),
        }
        for change in transaction.get("changes", [])
        if str(change.get("path", "")).startswith("Wiki/")
        and change.get("path") != "Wiki/log.md"
    ]
    episode = {
        "episode_id": episode_id,
        "receipt_id": receipt_id,
        "run_id": receipt["run_id"],
        "session_refs": eligibility.get("session_refs", []),
        "automation_id": run.get("automation_id"),
        "trigger": receipt.get("trigger", run.get("trigger", "manual")),
        "goal": run.get("goal", "LLM Wiki librarian operation"),
        "scope": {
            **(run.get("scope") or {}),
            **(eligibility.get("scope_hint") or {}),
        },
        "versions": {
            "kit": receipt.get("kit_version"),
            "schema": receipt.get("schema_version"),
            "protocol": receipt.get("protocol_version"),
            "policy": receipt.get("policy_version"),
        },
        "source_refs": _source_refs(root, proposal),
        "target_refs": target_refs,
        "outcome": {
            "verdict": receipt.get("verdict"),
            "reason_codes": receipt.get("reason_codes", []),
            "proposal_id": receipt.get("proposal_id"),
            "case_id": receipt.get("case_id"),
            "affected_paths": receipt.get("affected_paths", []),
            "git_status": (receipt.get("git") or {}).get("status"),
        },
        "human_decision": (
            {
                "decision_id": decision.get("decision_id"),
                "action": decision.get("action"),
                "actor": decision.get("actor"),
                "feedback": decision.get("feedback"),
                "rationale": decision.get("rationale"),
                "scope": decision.get("scope"),
                "expires_at": decision.get("expires_at"),
            }
            if decision
            else None
        ),
        "human_edit": receipt.get("human_edit") or (
            decision.get("human_edit") if decision else None
        ),
        "recalled_memory": (receipt.get("memory_context") or {}).get(
            "recalled", []
        ),
        "recall_cue": (
            proposal.get("recall_cue")
            or eligibility.get("scope_hint")
            or {}
        ),
        "calibration_lesson": eligibility.get("calibration_lesson"),
        "recall_assessment": eligibility.get("recall_assessment", []),
        "memory_eligibility": eligibility,
        "privacy": {
            "egress_class": "reviewed_operational_context",
            "raw_bodies_included": False,
            "transcripts_included": False,
            "tool_traces_included": False,
            "complete_wiki_content_included": False,
        },
    }
    episode["content_sha256"] = content_sha256(episode)
    episode["provider_acknowledgement"] = (
        {
            "status": acknowledgement.get("status"),
            "provider": acknowledgement.get("provider"),
            "provider_ref": acknowledgement.get("provider_ref"),
            "acknowledged_at": acknowledgement.get("acknowledged_at"),
        }
        if acknowledgement
        else None
    )
    return episode


def render_episode_markdown(episode: Dict[str, Any]) -> str:
    decision = episode.get("human_decision") or {}
    eligibility = episode["memory_eligibility"]
    lines = [
        "# LLM Wiki Librarian Episode",
        "",
        f"- Episode: `{episode['episode_id']}`",
        f"- Receipt: `{episode['receipt_id']}`",
        f"- Goal: {episode['goal']}",
        f"- Outcome: {episode['outcome']['verdict']}",
        f"- Reasons: {', '.join(episode['outcome']['reason_codes']) or 'none'}",
        f"- Reuse scope: {eligibility.get('scope_hint', {}).get('scope', 'current')}",
        f"- Handling: {eligibility.get('handling', 'off')}",
    ]
    if decision:
        lines.extend(
            [
                "",
                "## Human decision",
                "",
                f"- Action: {decision.get('action')}",
                f"- Feedback: {decision.get('feedback') or 'none'}",
                f"- Rationale: {decision.get('rationale') or 'none'}",
            ]
        )
    lines.extend(
        [
            "",
            "## Context",
            "",
            "- Sources: "
            + (
                ", ".join(item["path"] for item in episode["source_refs"])
                or "none recorded"
            ),
            "- Targets: "
            + (
                ", ".join(item["path"] for item in episode["target_refs"])
                or "none recorded"
            ),
            "",
            f"Content hash: `{episode['content_sha256']}`",
            "",
        ]
    )
    return "\n".join(lines)


def harvest_episodes(root: Path, limit: int = 20) -> List[Dict[str, Any]]:
    candidates = []
    seen_lessons = set()
    receipts = sorted(
        load_receipts(root).values(),
        key=lambda item: (item.get("finished_at", ""), item.get("receipt_id", "")),
    )
    for receipt in receipts:
        eligibility = receipt.get("memory_eligibility") or {}
        if eligibility.get("state") != "eligible":
            continue
        lesson_sha256 = (
            (eligibility.get("calibration_lesson") or {}).get("lesson_sha256")
        )
        if lesson_sha256 and lesson_sha256 in seen_lessons:
            continue
        if lesson_sha256:
            seen_lessons.add(lesson_sha256)
        if eligibility.get("handling") == "provider_auto":
            continue
        episode_id = eligibility.get("episode_ref") or stable_episode_id(
            root, receipt["receipt_id"]
        )
        acknowledgement = memory_ack(root, episode_id)
        if acknowledgement.get("status") in {"confirmed", "skipped_duplicate"}:
            continue
        candidates.append(render_episode(root, receipt["receipt_id"]))
    return candidates[: max(0, limit)]


def acknowledge_episode(
    root: Path,
    episode_id: str,
    receipt_id: str,
    status: str,
    provider: Optional[str],
    provider_ref: Optional[str],
    ack_receipt_id: str,
) -> Tuple[Dict[str, Any], bool]:
    if status not in MEMORY_STATUSES:
        raise MemoryContractError(f"invalid memory acknowledgement status: {status}")
    episode = render_episode(root, receipt_id)
    if episode["episode_id"] != episode_id:
        raise MemoryContractError("episode ID does not match the source receipt")
    payload = {
        "kit_version": KIT_VERSION,
        "schema_version": SCHEMA_VERSION,
        "protocol_version": PROTOCOL_VERSION,
        "policy_version": POLICY_VERSION,
        "episode_id": episode_id,
        "source_receipt_id": receipt_id,
        "episode_content_sha256": episode["content_sha256"],
        "status": status,
        "provider": provider[:128] if provider else None,
        "provider_ref": provider_ref[:512] if provider_ref else None,
        "acknowledged_at": utc_now(),
        "ack_receipt_id": ack_receipt_id,
    }
    stable = {
        key: value
        for key, value in payload.items()
        if key not in {"acknowledged_at", "ack_receipt_id", "content_sha256"}
    }
    payload["idempotency_key"] = content_sha256(stable)
    payload["content_sha256"] = content_sha256(payload)
    path = memory_acks_root(root) / f"{episode_id}.json"
    with file_lock(root, "memory-acks"):
        existing = read_json(path)
        if existing.get("idempotency_key") == payload["idempotency_key"]:
            return existing, True
        atomic_write_json(path, payload)
    return payload, False
