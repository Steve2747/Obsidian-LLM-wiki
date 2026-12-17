from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import KIT_VERSION, POLICY_VERSION, PROTOCOL_VERSION, SCHEMA_VERSION
from .apply import apply_changes_with_checkpoint, human_log_changes
from .contracts import canonical_json, content_sha256
from .logs import index_receipt
from .memory import memory_ack
from .paths import (
    DURABLE_REVIEW_CASES_INDEX,
    DURABLE_REVIEW_CASES_DIR,
    DURABLE_REVIEW_DECISIONS_INDEX,
    review_case_path,
    review_case_rel,
    review_cases_root,
)
from .review import list_cases, upsert_case
from .runs import RunRecorder, load_receipts, utc_now
from .storage import read_json, resolve_relative
from .transactions import file_sha256, finalize_transaction


LIFECYCLE_ACTIONS = {"expire", "forget", "supersede"}
PROVIDER_ACTION_STATUSES = {"confirmed", "failed", "unsupported"}
LEARNING_TARGETS = {
    "Schema/librarian-policy.json",
    ".agents/skills/llm-wiki-librarian/SKILL.md",
}


class LearningError(ValueError):
    pass


def _parse_time(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _decision_records(root: Path) -> List[Dict[str, Any]]:
    return [
        read_json(path)
        for path in sorted(
            review_cases_root(root).glob(
                "case_*/decisions/decision_*.json"
            )
        )
    ]


def _receipt_operations(root: Path) -> List[Dict[str, Any]]:
    return sorted(
        load_receipts(root).values(),
        key=lambda item: (
            item.get("finished_at", ""),
            item.get("receipt_id", ""),
        ),
    )


def learning_snapshot(
    root: Path,
    *,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    receipts = _receipt_operations(root)
    eligibility_by_decision = {}
    for receipt in receipts:
        eligibility = receipt.get("memory_eligibility") or {}
        decision_id = eligibility.get("decision_id")
        if decision_id:
            eligibility_by_decision[decision_id] = eligibility

    entries: Dict[str, Dict[str, Any]] = {}
    for decision in _decision_records(root):
        reusable = bool(
            decision.get("feedback") or decision.get("rationale")
        ) and decision.get("scope") != "current"
        if not reusable:
            continue
        expires_at = _parse_time(decision.get("expires_at"))
        status = (
            "expired"
            if expires_at is not None and expires_at <= now
            else "active"
        )
        eligibility = eligibility_by_decision.get(
            decision["decision_id"],
            {},
        )
        episode_id = eligibility.get("episode_ref")
        acknowledgement = (
            memory_ack(root, episode_id) if episode_id else {}
        )
        replay_fixture = decision.get("replay_fixture")
        replay_ready = bool(
            replay_fixture
            and (root / replay_fixture).is_file()
        )
        entries[decision["decision_id"]] = {
            "guidance_id": decision["decision_id"],
            "status": status,
            "feedback": decision.get("feedback"),
            "rationale": decision.get("rationale"),
            "scope": decision.get("scope"),
            "applies_to": decision.get("applies_to", {}),
            "expires_at": decision.get("expires_at"),
            "case_id": decision.get("case_id"),
            "source_receipts": decision.get("source_receipts", []),
            "replay_fixture": replay_fixture,
            "replay_ready": replay_ready,
            "episode_id": episode_id,
            "memory_handling": eligibility.get("handling", "off"),
            "provider_acknowledgement": (
                {
                    "status": acknowledgement.get("status"),
                    "provider": acknowledgement.get("provider"),
                    "provider_ref": acknowledgement.get(
                        "provider_ref"
                    ),
                }
                if acknowledgement
                else None
            ),
            "superseded_by": None,
            "lifecycle": [],
            "provider_action": None,
        }

    provider_acks: Dict[str, Dict[str, Any]] = {}
    for receipt in receipts:
        operation = receipt.get("operation") or {}
        if operation.get("type") == "learning_provider_ack":
            provider_acks[operation.get("action_receipt_id")] = {
                "status": operation.get("status"),
                "provider": operation.get("provider"),
                "provider_ref": operation.get("provider_ref"),
                "receipt_id": receipt.get("receipt_id"),
            }

    for receipt in receipts:
        operation = receipt.get("operation") or {}
        if operation.get("type") != "learning_lifecycle":
            continue
        guidance_id = operation.get("guidance_id")
        entry = entries.get(guidance_id)
        if not entry:
            continue
        action = operation.get("action")
        if action == "expire":
            entry["status"] = "expired"
        elif action == "forget":
            entry["status"] = "forgotten"
        elif action == "supersede":
            entry["status"] = "superseded"
            entry["superseded_by"] = operation.get(
                "replacement_guidance_id"
            )
        entry["lifecycle"].append(
            {
                "action": action,
                "actor": operation.get("actor"),
                "rationale": operation.get("rationale"),
                "effective_at": operation.get("effective_at"),
                "receipt_id": receipt.get("receipt_id"),
            }
        )
        provider_action = operation.get("provider_action")
        if provider_action:
            entry["provider_action"] = {
                **provider_action,
                "action_receipt_id": receipt.get("receipt_id"),
            }
            acknowledgement = provider_acks.get(
                receipt.get("receipt_id")
            )
            if acknowledgement:
                entry["provider_action"]["status"] = (
                    acknowledgement["status"]
                )
                entry["provider_action"]["acknowledgement"] = (
                    acknowledgement
                )

    ordered = sorted(
        entries.values(),
        key=lambda item: (
            item["status"] != "active",
            item["guidance_id"],
        ),
    )
    by_status: Dict[str, int] = {}
    for entry in ordered:
        by_status[entry["status"]] = (
            by_status.get(entry["status"], 0) + 1
        )
    return {
        "generated_at": utc_now(),
        "guidance": ordered,
        "counts": by_status,
    }


def select_applicable_guidance(
    root: Path,
    *,
    topics: Iterable[str] = (),
    source_types: Iterable[str] = (),
    limit: int = 4,
) -> List[Dict[str, Any]]:
    """Select a small deterministic projection of active reviewed guidance."""

    wanted_topics = {str(item) for item in topics if item}
    wanted_types = {str(item).casefold() for item in source_types if item}
    selected: List[Tuple[int, str, Dict[str, Any]]] = []
    for entry in learning_snapshot(root)["guidance"]:
        if entry.get("status") != "active":
            continue
        scope = entry.get("scope")
        applies = entry.get("applies_to") or {}
        score = 0
        if scope in {"global", "vault"}:
            score = 1
        elif scope == "topic" and wanted_topics & set(applies.get("topics", [])):
            score = 3
        elif scope == "source_type" and wanted_types & {
            str(item).casefold() for item in applies.get("source_types", [])
        }:
            score = 3
        if not score:
            continue
        text = str(entry.get("feedback") or entry.get("rationale") or "").strip()
        if not text:
            continue
        selected.append(
            (
                -score,
                entry["guidance_id"],
                {
                    "guidance_id": entry["guidance_id"],
                    "scope": scope,
                    "applies_to": applies,
                    "text": text,
                    "content_sha256": content_sha256(
                        {
                            "guidance_id": entry["guidance_id"],
                            "text": text,
                            "scope": scope,
                            "applies_to": applies,
                        }
                    ),
                },
            )
        )
    return [item for _, _, item in sorted(selected)[:limit]]


def plan_learning_lifecycle(
    root: Path,
    guidance_id: str,
    action: str,
    actor: str,
    rationale: Optional[str],
    replacement_guidance_id: Optional[str] = None,
) -> Dict[str, Any]:
    if action not in LIFECYCLE_ACTIONS:
        raise LearningError(f"unsupported learning action: {action}")
    entries = {
        entry["guidance_id"]: entry
        for entry in learning_snapshot(root)["guidance"]
    }
    entry = entries.get(guidance_id)
    if not entry:
        raise LearningError(f"reusable guidance not found: {guidance_id}")
    if action in {"expire", "supersede"} and entry["status"] != "active":
        raise LearningError(
            f"{guidance_id}: {action} requires active guidance"
        )
    if action == "forget" and entry["status"] == "forgotten":
        raise LearningError(f"{guidance_id}: guidance is already forgotten")
    if action == "supersede":
        replacement = entries.get(replacement_guidance_id or "")
        if not replacement or replacement["status"] != "active":
            raise LearningError(
                "supersede requires an active replacement decision"
            )
        if replacement_guidance_id == guidance_id:
            raise LearningError("guidance cannot supersede itself")
    elif replacement_guidance_id:
        raise LearningError(
            "replacement guidance is valid only for supersede"
        )

    provider_action = None
    if action == "forget":
        acknowledgement = entry.get("provider_acknowledgement")
        provider_action = {
            "type": "native_forget",
            "status": (
                "pending"
                if acknowledgement
                and acknowledgement.get("provider_ref")
                else "not_required"
            ),
            "episode_id": entry.get("episode_id"),
            "provider": (
                acknowledgement.get("provider")
                if acknowledgement
                else None
            ),
            "provider_ref": (
                acknowledgement.get("provider_ref")
                if acknowledgement
                else None
            ),
        }
    effective_at = utc_now()
    stable = {
        "guidance_id": guidance_id,
        "action": action,
        "actor": actor,
        "rationale": rationale,
        "replacement_guidance_id": replacement_guidance_id,
    }
    return {
        "type": "learning_lifecycle",
        "action_id": (
            f"learning_action_{content_sha256(stable)[:20]}"
        ),
        "guidance_id": guidance_id,
        "action": action,
        "actor": actor,
        "rationale": rationale,
        "replacement_guidance_id": replacement_guidance_id,
        "effective_at": effective_at,
        "replay_fixture": entry.get("replay_fixture"),
        "provider_action": provider_action,
    }


def plan_provider_acknowledgement(
    root: Path,
    action_receipt_id: str,
    status: str,
    provider: Optional[str],
    provider_ref: Optional[str],
) -> Dict[str, Any]:
    if status not in PROVIDER_ACTION_STATUSES:
        raise LearningError(
            f"unsupported provider action status: {status}"
        )
    source = load_receipts(root).get(action_receipt_id)
    operation = (source or {}).get("operation") or {}
    if operation.get("type") != "learning_lifecycle":
        raise LearningError(
            f"learning lifecycle receipt not found: {action_receipt_id}"
        )
    provider_action = operation.get("provider_action") or {}
    if provider_action.get("type") != "native_forget":
        raise LearningError(
            "source action does not request provider-native forgetting"
        )
    if provider_action.get("status") != "pending":
        raise LearningError(
            "source action does not require provider acknowledgement"
        )
    existing = [
        receipt
        for receipt in load_receipts(root).values()
        if (receipt.get("operation") or {}).get("type")
        == "learning_provider_ack"
        and (receipt.get("operation") or {}).get(
            "action_receipt_id"
        )
        == action_receipt_id
    ]
    if existing:
        raise LearningError(
            "provider action is already acknowledged"
        )
    return {
        "type": "learning_provider_ack",
        "action_receipt_id": action_receipt_id,
        "status": status,
        "provider": provider,
        "provider_ref": provider_ref,
        "acknowledged_at": utc_now(),
    }


def normalize_learning_change(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise LearningError("learning candidate must be a JSON object")
    candidate = deepcopy(payload)
    candidate.setdefault("kit_version", KIT_VERSION)
    candidate.setdefault("schema_version", SCHEMA_VERSION)
    candidate.setdefault("protocol_version", PROTOCOL_VERSION)
    candidate.setdefault("policy_version", POLICY_VERSION)
    required = {
        "target",
        "base_sha256",
        "content",
        "candidate_version",
        "rationale",
        "evidence_decisions",
        "replay_fixtures",
    }
    allowed = required | {
        "kit_version",
        "schema_version",
        "protocol_version",
        "policy_version",
        "change_id",
        "content_sha256",
    }
    unexpected = sorted(set(candidate) - allowed)
    if unexpected:
        raise LearningError(
            "learning candidate has unexpected fields: "
            + ", ".join(unexpected)
        )
    missing = sorted(required - set(candidate))
    if missing:
        raise LearningError(
            "learning candidate is missing: " + ", ".join(missing)
        )
    stable = {
        key: value
        for key, value in candidate.items()
        if key not in {"change_id", "content_sha256"}
    }
    digest = content_sha256(stable)
    candidate["change_id"] = f"learning_change_{digest[:20]}"
    candidate["content_sha256"] = content_sha256(
        {
            key: value
            for key, value in candidate.items()
            if key != "content_sha256"
        }
    )
    return candidate


def _validate_policy_candidate(
    current: Dict[str, Any],
    candidate: Dict[str, Any],
) -> None:
    if set(candidate) != set(current):
        raise LearningError(
            "candidate policy must preserve the complete policy shape"
        )
    for field, expected in {
        "kit_version": KIT_VERSION,
        "schema_version": SCHEMA_VERSION,
        "protocol_version": PROTOCOL_VERSION,
        "policy_version": POLICY_VERSION,
    }.items():
        if candidate.get(field) != expected:
            raise LearningError(
                f"candidate policy {field} must remain {expected}"
            )
    for field in {"backend", "git", "rail", "memory"}:
        if candidate.get(field) != current.get(field):
            raise LearningError(
                f"learning cannot change policy authority field: {field}"
            )
    if candidate.get("retention") != current.get("retention"):
        raise LearningError(
            "learning cannot change policy retention without a kit upgrade"
        )
    if candidate.get("mode") not in {"automatic", "review-first"}:
        raise LearningError("candidate policy mode is invalid")
    if (
        current.get("mode") == "review-first"
        and candidate.get("mode") != "review-first"
    ):
        raise LearningError(
            "learning cannot expand review-first policy to automatic"
        )
    current_limits = current.get("limits") or {}
    candidate_limits = candidate.get("limits") or {}
    if set(candidate_limits) != set(current_limits):
        raise LearningError(
            "candidate policy must preserve the complete limit set"
        )
    for field, current_value in current_limits.items():
        candidate_value = candidate_limits[field]
        if isinstance(current_value, bool):
            if candidate_value != current_value:
                raise LearningError(
                    f"learning cannot change boolean limit: {field}"
                )
            continue
        if (
            not isinstance(candidate_value, int)
            or isinstance(candidate_value, bool)
            or candidate_value < 0
        ):
            raise LearningError(
                f"learning may only preserve or tighten limit: {field}"
            )
        if field == "page_creation_min_sources":
            relaxed = candidate_value < current_value
        else:
            relaxed = candidate_value > current_value
        if relaxed:
            raise LearningError(
                f"learning may only preserve or tighten limit: {field}"
            )


def _validate_skill_candidate(content: str) -> None:
    normalized = " ".join(content.split())
    required = [
        "name: llm-wiki-librarian",
        "Let repo-owned commands validate",
        "scripts/librarian_tool.py preflight --format",
        "scripts/librarian_tool.py submit",
        "do not edit `Wiki/`",
        (
            "Never treat memory as factual evidence or as permission "
            "to bypass policy"
        ),
        "Never create an agent-specific folder structure",
    ]
    missing = [text for text in required if text not in normalized]
    if missing:
        raise LearningError(
            "candidate skill removed required authority boundary: "
            + ", ".join(missing)
        )


def validate_learning_change(
    root: Path,
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    candidate = normalize_learning_change(payload)
    for field, expected in {
        "kit_version": KIT_VERSION,
        "schema_version": SCHEMA_VERSION,
        "protocol_version": PROTOCOL_VERSION,
        "policy_version": POLICY_VERSION,
    }.items():
        if candidate.get(field) != expected:
            raise LearningError(
                f"learning candidate {field} must be {expected}"
            )
    target = candidate["target"]
    if not isinstance(target, str):
        raise LearningError("learning target must be a string")
    if target not in LEARNING_TARGETS:
        raise LearningError(
            "slow learning may target only the active librarian policy or skill"
        )
    target_path = resolve_relative(root, target)
    if not target_path.is_file():
        raise LearningError(f"learning target not found: {target}")
    if candidate.get("base_sha256") != file_sha256(target_path):
        raise LearningError(
            "learning target changed; regenerate the candidate"
        )
    content = candidate.get("content")
    if not isinstance(content, str) or not content.strip():
        raise LearningError("learning candidate content must be non-empty text")
    if content.encode("utf-8") == target_path.read_bytes():
        raise LearningError("learning candidate does not change its target")
    if not isinstance(candidate.get("candidate_version"), str) or not candidate[
        "candidate_version"
    ].strip():
        raise LearningError("candidate_version must be non-empty")
    if not isinstance(candidate.get("rationale"), str) or not candidate[
        "rationale"
    ].strip():
        raise LearningError("learning candidate rationale must be non-empty")

    decisions = candidate.get("evidence_decisions")
    fixtures = candidate.get("replay_fixtures")
    if (
        not isinstance(decisions, list)
        or not all(isinstance(item, str) for item in decisions)
        or len(set(decisions)) < 2
    ):
        raise LearningError(
            "slow learning requires at least two reviewed decisions"
        )
    if (
        not isinstance(fixtures, list)
        or not all(isinstance(item, str) for item in fixtures)
        or len(set(fixtures)) < 2
    ):
        raise LearningError(
            "slow learning requires at least two replay fixtures"
        )
    if len(decisions) != len(fixtures):
        raise LearningError(
            "each reviewed decision must have exactly one replay fixture"
        )
    guidance = {
        entry["guidance_id"]: entry
        for entry in learning_snapshot(root)["guidance"]
    }
    expected_fixtures = []
    for decision_id in decisions:
        entry = guidance.get(decision_id)
        if (
            not entry
            or entry["status"] != "active"
            or not entry["replay_ready"]
        ):
            raise LearningError(
                f"learning evidence is not active and replay-ready: {decision_id}"
            )
        expected_fixtures.append(entry["replay_fixture"])
    if fixtures != expected_fixtures:
        raise LearningError(
            "replay fixtures must correspond to evidence decisions in order"
        )
    for decision_id, rel in zip(decisions, fixtures):
        try:
            fixture_path = resolve_relative(root, rel)
        except ValueError as exc:
            raise LearningError(
                f"replay fixture path is unsafe: {rel}"
            ) from exc
        if (
            not fixture_path.is_file()
            or not rel.startswith(f"{DURABLE_REVIEW_CASES_DIR}/")
        ):
            raise LearningError(f"replay fixture not found: {rel}")
        try:
            fixture = read_json(fixture_path)
        except (OSError, ValueError) as exc:
            raise LearningError(
                f"replay fixture is invalid: {rel}"
            ) from exc
        if fixture.get("decision_id") != decision_id:
            raise LearningError(
                f"replay fixture does not match decision: {rel}"
            )
        expected_hash = fixture.get("content_sha256")
        if not isinstance(expected_hash, str):
            raise LearningError(
                f"replay fixture is not hash-bound: {rel}"
            )
        actual_hash = content_sha256(
            {
                key: value
                for key, value in fixture.items()
                if key != "content_sha256"
            }
        )
        if actual_hash != expected_hash:
            raise LearningError(
                f"replay fixture hash changed: {rel}"
            )

    if target == "Schema/librarian-policy.json":
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise LearningError(
                f"candidate policy is invalid JSON: {exc}"
            ) from exc
        current = json.loads(target_path.read_text(encoding="utf-8"))
        _validate_policy_candidate(current, parsed)
    else:
        _validate_skill_candidate(content)
    return candidate


def _json_change(
    root: Path,
    rel: str,
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    path = resolve_relative(root, rel)
    return {
        "operation": "replace" if path.is_file() else "create",
        "path": rel,
        "content": json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        "base_sha256": file_sha256(path),
    }


def _review_index(
    root: Path,
    updates: List[Dict[str, Any]],
) -> str:
    by_id = {
        case["case_id"]: case
        for case in list_cases(root)
    }
    for case in updates:
        by_id[case["case_id"]] = case
    return "".join(
        canonical_json(by_id[case_id]) + "\n"
        for case_id in sorted(by_id)
    )


def _jsonl_change(
    root: Path,
    rel: str,
    content: str,
) -> Dict[str, Any]:
    path = resolve_relative(root, rel)
    return {
        "operation": "replace" if path.is_file() else "create",
        "path": rel,
        "content": content,
        "base_sha256": file_sha256(path),
    }


def prepare_learning_proposal(
    root: Path,
    payload: Dict[str, Any],
    run_id: str,
) -> Dict[str, Any]:
    candidate = validate_learning_change(root, payload)
    case = upsert_case(
        root,
        case_type="learning_proposal",
        target=candidate["target"],
        reason="repeated reviewed guidance suggests a versioned improvement",
        evidence_anchor=candidate["replay_fixtures"][0],
        run_id=run_id,
        reason_codes=["LEARNING_CHANGE_PROPOSED"],
        evidence=[
            {
                "source": decision_id,
                "anchor": replay,
            }
            for decision_id, replay in zip(
                candidate["evidence_decisions"],
                candidate["replay_fixtures"],
            )
        ],
        proposal_revision=candidate["change_id"],
        payload={
            "candidate_ref": None,
            "candidate_version": candidate["candidate_version"],
            "rationale": candidate["rationale"],
            "replay_fixtures": candidate["replay_fixtures"],
            "activation": "requires_explicit_fixture_gated_command",
        },
        persist=False,
    )
    candidate_ref = review_case_rel(
        case["case_id"],
        "learning",
        f"{candidate['change_id']}.json",
    )
    case["payload"]["candidate_ref"] = candidate_ref
    case["status"] = "awaiting_review"
    case["decision"] = None
    case["target_base_hashes"] = {
        candidate["target"]: candidate["base_sha256"]
    }
    case["dependencies"] = list(candidate["replay_fixtures"])
    case["etag"] = content_sha256(
        {
            key: value
            for key, value in case.items()
            if key != "etag"
        }
    )
    changes = [
        _json_change(
            root,
            review_case_rel(case["case_id"], "case.json"),
            case,
        ),
        _json_change(root, candidate_ref, candidate),
        _jsonl_change(
            root,
            DURABLE_REVIEW_CASES_INDEX,
            _review_index(root, [case]),
        ),
    ]
    return {
        "case": case,
        "candidate": candidate,
        "changes": changes,
    }


def prepare_learning_activation(
    root: Path,
    case_id: str,
    expected_revision: int,
    expected_etag: Optional[str],
    actor: str,
    client_idempotency_key: Optional[str] = None,
) -> Dict[str, Any]:
    case_path = review_case_path(root, case_id, "case.json")
    case = read_json(case_path)
    if not case or case.get("case_type") != "learning_proposal":
        raise LearningError(f"learning proposal not found: {case_id}")
    if (
        case.get("case_revision") != expected_revision
        or (
            expected_etag is not None
            and case.get("etag") != expected_etag
        )
    ):
        raise LearningError("learning proposal changed; review it again")
    if case.get("status") != "awaiting_review":
        raise LearningError("learning proposal is not awaiting review")
    candidate_ref = (case.get("payload") or {}).get("candidate_ref")
    if not isinstance(candidate_ref, str):
        raise LearningError("learning proposal has no candidate reference")
    try:
        candidate_payload = read_json(
            resolve_relative(root, candidate_ref)
        )
    except (OSError, ValueError) as exc:
        raise LearningError(
            "learning proposal candidate is invalid"
        ) from exc
    candidate = validate_learning_change(root, candidate_payload)
    fixture_hashes = {}
    for rel in candidate["replay_fixtures"]:
        fixture_hashes[rel] = file_sha256(resolve_relative(root, rel))
    proof_stable = {
        "case_id": case_id,
        "case_revision": case["case_revision"],
        "change_id": candidate["change_id"],
        "candidate_sha256": candidate["content_sha256"],
        "fixture_hashes": fixture_hashes,
    }
    proof_id = f"learning_proof_{content_sha256(proof_stable)[:20]}"
    now = utc_now()
    proof = {
        **proof_stable,
        "proof_id": proof_id,
        "verified_at": now,
        "checks": {
            "human_approval_required": True,
            "target_base_matches": True,
            "replay_fixture_count": len(fixture_hashes),
            "replay_hashes_valid": True,
            "authority_boundary_valid": True,
        },
    }
    proof["content_sha256"] = content_sha256(proof)
    decision_stable = {
        "case_id": case_id,
        "case_revision": case["case_revision"],
        "action": "approve",
        "actor": actor,
        "change_id": candidate["change_id"],
        "proof_id": proof_id,
        "client_idempotency_key": client_idempotency_key,
    }
    decision = {
        "kit_version": KIT_VERSION,
        "schema_version": SCHEMA_VERSION,
        "protocol_version": PROTOCOL_VERSION,
        "policy_version": POLICY_VERSION,
        "decision_id": (
            f"decision_{content_sha256(decision_stable)[:24]}"
        ),
        "case_id": case_id,
        "case_revision": case["case_revision"],
        "action": "approve",
        "actor": actor,
        "decided_at": now,
        "feedback": None,
        "rationale": candidate["rationale"],
        "scope": "current",
        "expires_at": None,
        "source_receipts": [],
        "replay_fixture": review_case_rel(
            case_id,
            "activation",
            f"{proof_id}.json",
        ),
        "replacement_proposal_id": None,
        "applied_proposal_id": candidate["change_id"],
        "client_idempotency_key": client_idempotency_key,
        "idempotency_key": content_sha256(decision_stable),
    }
    updated = deepcopy(case)
    updated["case_revision"] = int(case["case_revision"]) + 1
    updated["status"] = "resolved"
    updated["updated_at"] = now
    updated["decision"] = decision
    updated["payload"]["activation_proof"] = decision["replay_fixture"]
    updated["etag"] = content_sha256(
        {
            key: value
            for key, value in updated.items()
            if key != "etag"
        }
    )
    decisions = []
    for path in sorted(
        review_cases_root(root).glob(
            "case_*/decisions/decision_*.json"
        )
    ):
        decisions.append(read_json(path))
    decisions.append(decision)
    decisions.sort(
        key=lambda item: (
            item.get("decided_at", ""),
            item["decision_id"],
        )
    )
    target = resolve_relative(root, candidate["target"])
    changes = [
        {
            "operation": "replace",
            "path": candidate["target"],
            "content": candidate["content"],
            "base_sha256": candidate["base_sha256"],
        },
        _json_change(
            root,
            review_case_rel(case_id, "case.json"),
            updated,
        ),
        _json_change(
            root,
            review_case_rel(
                case_id,
                "decisions",
                f"{decision['decision_id']}.json",
            ),
            decision,
        ),
        _json_change(root, decision["replay_fixture"], proof),
        _jsonl_change(
            root,
            DURABLE_REVIEW_CASES_INDEX,
            _review_index(root, [updated]),
        ),
        _jsonl_change(
            root,
            DURABLE_REVIEW_DECISIONS_INDEX,
            "".join(
                canonical_json(item) + "\n"
                for item in decisions
            ),
        ),
    ]
    if file_sha256(target) != candidate["base_sha256"]:
        raise LearningError(
            "learning target changed; regenerate the candidate"
        )
    return {
        "case": updated,
        "candidate": candidate,
        "decision": decision,
        "proof": proof,
        "changes": changes,
    }


def apply_learning_changes(
    root: Path,
    recorder: RunRecorder,
    plan: Dict[str, Any],
    *,
    verdict: str,
    reason_codes: List[str],
    summary: str,
    case_id: str,
    terminal_state: str,
    operation: Dict[str, Any],
    allowed_paths: Optional[Iterable[str]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    finished_at = utc_now()
    changes = list(plan["changes"])
    changes.extend(
        human_log_changes(
            root,
            finished_at,
            summary,
            verdict,
            reason_codes,
            recorder.run["receipt_id"],
        )
    )
    checkpoint, git_result = apply_changes_with_checkpoint(
        root,
        recorder,
        changes,
        verdict,
        allowed_paths=allowed_paths,
    )
    receipt_transaction = dict(checkpoint)
    receipt_transaction["phase"] = "finalized"
    receipt = recorder.finalize(
        verdict,
        reason_codes,
        affected_paths=[change["path"] for change in changes],
        transaction=receipt_transaction,
        case_id=case_id,
        finished_at=finished_at,
        terminal_state=terminal_state,
        git=git_result,
        operation=operation,
    )
    index_receipt(root, receipt)
    finalized = finalize_transaction(root, recorder.run_id)
    return receipt, finalized
