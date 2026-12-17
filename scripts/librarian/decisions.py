from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import KIT_VERSION, POLICY_VERSION, PROTOCOL_VERSION, SCHEMA_VERSION
from .apply import (
    apply_changes_with_checkpoint,
    apply_validated_proposal,
    human_log_changes,
)
from .contracts import canonical_json, content_sha256
from .frontmatter import parse_frontmatter
from .logs import index_receipt
from .memory import memory_eligibility
from .paths import (
    DURABLE_REVIEW_CASES_INDEX,
    DURABLE_REVIEW_DECISIONS_INDEX,
    review_case_path,
    review_case_rel,
    review_cases_root,
)
from .proposals import normalize_proposal, validate_proposal
from .review import (
    contradiction_resolution_choices,
    decision_confirmation,
    list_cases,
)
from .runs import RunRecorder, load_receipts, utc_now
from .storage import read_json, resolve_relative
from .transactions import (
    file_sha256,
    finalize_transaction,
)


ACTIONS = {
    "approve",
    "modify",
    "reject",
    "defer",
    "keep_mine",
    "prepare_merge",
    "use_v2",
}
NON_APPROVABLE_CODES = {
    "INVALID_METADATA",
    "SOURCE_NOT_FOUND",
    "TARGET_REVISION_CHANGED",
    "VALIDATION_FAILED",
    "MOLECULAR_LINEAGE_REQUIRED",
    "MOLECULAR_SOURCE_REQUIRED",
    "MOLECULAR_DUPLICATE",
    "MOLECULAR_CYCLE",
    "MOLECULAR_ORPHAN",
    "MOLECULAR_EMPTY_SYNTHESIS",
}
CURRENT_VALIDATION_BLOCK_CODES = {"SOURCE_DRIFT"}


class DecisionError(RuntimeError):
    pass


class StaleDecision(DecisionError):
    pass


def _case_path(root: Path, case_id: str) -> Path:
    if not case_id.startswith("case_") or "/" in case_id:
        raise DecisionError("invalid review case ID")
    return review_case_path(root, case_id, "case.json")


def load_case(root: Path, case_id: str) -> Dict[str, Any]:
    case = read_json(_case_path(root, case_id))
    if not case:
        raise DecisionError(f"review case not found: {case_id}")
    return case


def _load_proposal(root: Path, case: Dict[str, Any], proposal_id: Optional[str] = None) -> Dict[str, Any]:
    revisions = case.get("proposal_revisions", [])
    selected = proposal_id or (revisions[-1] if revisions else None)
    if not selected:
        raise DecisionError(f"{case['case_id']}: no proposal revision is available")
    path = review_case_path(
        root,
        case["case_id"],
        "proposals",
        selected,
        "proposal.json",
    )
    proposal = read_json(path)
    if not proposal:
        raise DecisionError(f"{case['case_id']}: proposal revision not found: {selected}")
    return proposal


def _source_receipts(root: Path, case: Dict[str, Any]) -> List[str]:
    run_ids = set(case.get("originating_runs", []))
    return sorted(
        receipt["receipt_id"]
        for receipt in load_receipts(root).values()
        if receipt.get("run_id") in run_ids
    )


def _guidance_applicability(
    case: Dict[str, Any],
    proposal: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    topics = set()
    source_types = set()
    for source in (proposal or {}).get("source_refs", []):
        parts = Path(str(source)).parts
        if len(parts) > 2 and parts[0] == "Raw":
            source_types.add(parts[1].casefold())
    for change in (proposal or {}).get("changes", []):
        content = change.get("content")
        if not isinstance(content, str):
            continue
        metadata, _ = parse_frontmatter(content)
        for topic in metadata.get("topics", []):
            if isinstance(topic, str):
                topics.add(topic.strip("[]").split("|", 1)[0])
    return {
        "review_domain": case.get("review_domain", "wiki"),
        "case_type": case.get("case_type"),
        "topics": sorted(item for item in topics if item),
        "source_types": sorted(source_types),
    }


def _decision_payload(
    root: Path,
    case: Dict[str, Any],
    action: str,
    actor: str,
    feedback: Optional[str],
    rationale: Optional[str],
    scope: str,
    expires_at: Optional[str],
    replacement_proposal_id: Optional[str],
    client_idempotency_key: Optional[str],
    contradiction_resolution: Optional[str],
    memory_preference: str,
    human_edit: Optional[Dict[str, Any]],
    proposal: Optional[Dict[str, Any]] = None,
    draft_disposition: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if action not in ACTIONS:
        raise DecisionError(f"unsupported decision action: {action}")
    decided_at = utc_now()
    actor_type = (
        "unknown"
        if actor == "unknown"
        else "ai"
        if actor in {"librarian-agent", "deterministic-upgrader", "ai"}
        or actor.startswith(("ai:", "agent:"))
        else "human"
    )
    stable = {
        "case_id": case["case_id"],
        "case_revision": case["case_revision"],
        "action": action,
        "actor": actor,
        "actor_type": actor_type,
        "actor_role": (
            "revision_submitter"
            if action == "modify" and replacement_proposal_id
            else "deterministic_resolver"
            if actor == "deterministic-upgrader"
            else "reviewer"
        ),
        "feedback": feedback,
        "rationale": rationale,
        "contradiction_resolution": contradiction_resolution,
        "memory_preference": memory_preference,
        "scope": scope,
        "expires_at": expires_at,
        "replacement_proposal_id": replacement_proposal_id,
        "client_idempotency_key": client_idempotency_key,
        "human_edit": human_edit,
        "draft_disposition": draft_disposition,
        "applies_to": _guidance_applicability(case, proposal),
    }
    digest = content_sha256(stable)
    return {
        "kit_version": KIT_VERSION,
        "schema_version": SCHEMA_VERSION,
        "protocol_version": PROTOCOL_VERSION,
        "policy_version": POLICY_VERSION,
        "decision_id": f"decision_{digest[:24]}",
        **stable,
        "decided_at": decided_at,
        "source_receipts": _source_receipts(root, case),
        "replay_fixture": None,
        "idempotency_key": digest,
    }


def _replay_fixture(
    case: Dict[str, Any],
    decision: Dict[str, Any],
    proposal: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    if not (decision.get("feedback") or decision.get("rationale")):
        return None
    proposal_id = (proposal or {}).get("proposal_id")
    proposal_sha256 = (proposal or {}).get("content_sha256")
    stable = {
        "decision_id": decision["decision_id"],
        "case_id": case["case_id"],
        "case_revision": case["case_revision"],
        "proposal_id": proposal_id,
        "proposal_sha256": proposal_sha256,
    }
    replay_id = f"replay_{content_sha256(stable)[:24]}"
    rel = review_case_rel(case["case_id"], "replay", f"{replay_id}.json")
    decision["replay_fixture"] = rel
    fixture = {
        "kit_version": KIT_VERSION,
        "schema_version": SCHEMA_VERSION,
        "protocol_version": PROTOCOL_VERSION,
        "replay_id": replay_id,
        "decision_id": decision["decision_id"],
        "case_id": case["case_id"],
        "case_revision": case["case_revision"],
        "created_at": decision["decided_at"],
        "action": decision["action"],
        "feedback": decision.get("feedback"),
        "rationale": decision.get("rationale"),
        "scope": decision.get("scope", "current"),
        "applies_to": decision.get("applies_to", {}),
        "source_receipts": decision.get("source_receipts", []),
        "proposal_ref": (
            review_case_rel(
                case["case_id"],
                "proposals",
                proposal_id,
                "proposal.json",
            )
            if proposal_id
            else None
        ),
        "proposal_sha256": proposal_sha256,
        "expected": {
            "human_action": decision["action"],
            "case_type": case["case_type"],
            "reason_codes": case.get("reason_codes", []),
        },
        "privacy": {
            "raw_bodies_duplicated": False,
            "wiki_bodies_duplicated": False,
            "proposal_body_duplicated": False,
        },
    }
    fixture["content_sha256"] = content_sha256(fixture)
    return fixture


def _append_human_verification(
    content: str,
    actor: str,
    decision_id: str,
    decided_at: str,
) -> str:
    lines = content.splitlines()
    if not lines or lines[0] != "---":
        raise DecisionError("approved note is missing frontmatter")
    try:
        frontmatter_end = lines[1:].index("---") + 1
    except ValueError as exc:
        raise DecisionError("approved note frontmatter is not closed") from exc
    verified_index = next(
        (index for index in range(1, frontmatter_end) if lines[index].startswith("verified:")),
        None,
    )
    if verified_index is None:
        raise DecisionError("approved note is missing verified metadata")
    verified_raw = lines[verified_index].split(":", 1)[1].strip()
    if verified_raw == "[]":
        lines[verified_index] = "verified:"
    elif verified_raw:
        raise DecisionError("approved note verified metadata must be a list")
    insert_at = verified_index + 1
    while insert_at < frontmatter_end:
        line = lines[insert_at]
        if line and not line.startswith((" ", "\t")):
            break
        insert_at += 1
    lines[insert_at:insert_at] = [
        f"  - by: {json.dumps('human:' + actor, ensure_ascii=False)}",
        f"    at: {json.dumps(decided_at)}",
        f"    decision: {json.dumps(decision_id)}",
    ]
    result = "\n".join(lines)
    return result + ("\n" if content.endswith("\n") else "")


def _approved_proposal(
    original: Dict[str, Any],
    recorder: RunRecorder,
    actor: str,
    decision_id: str,
    decided_at: str,
) -> Dict[str, Any]:
    proposal = deepcopy(original)
    proposal.pop("proposal_id", None)
    proposal.pop("content_sha256", None)
    proposal["run_id"] = recorder.run_id
    proposal["created_at"] = decided_at
    proposal["mode"] = "automatic"
    proposal["approved_from_proposal_id"] = original["proposal_id"]
    for change in proposal["changes"]:
        if change["operation"] in {"create", "replace"} and change["path"].endswith(".md"):
            change["content"] = _append_human_verification(
                change["content"],
                actor,
                decision_id,
                decided_at,
            )
    return normalize_proposal(proposal)


def _updated_case(
    case: Dict[str, Any],
    decision: Dict[str, Any],
    status: str,
    proposal_id: Optional[str] = None,
) -> Dict[str, Any]:
    updated = deepcopy(case)
    updated["case_revision"] = int(case["case_revision"]) + 1
    updated["status"] = status
    updated["updated_at"] = decision["decided_at"]
    updated["decision"] = decision
    if proposal_id and proposal_id not in updated.get("proposal_revisions", []):
        updated.setdefault("proposal_revisions", []).append(proposal_id)
    updated["etag"] = content_sha256({key: value for key, value in updated.items() if key != "etag"})
    return updated


def _json_change(root: Path, rel: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    target = resolve_relative(root, rel)
    return {
        "operation": "replace" if target.exists() else "create",
        "path": rel,
        "content": json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        "base_sha256": file_sha256(target),
    }


def _jsonl_change(root: Path, rel: str, records: List[Dict[str, Any]]) -> Dict[str, Any]:
    target = resolve_relative(root, rel)
    content = "".join(canonical_json(record) + "\n" for record in records)
    return {
        "operation": "replace" if target.exists() else "create",
        "path": rel,
        "content": content,
        "base_sha256": file_sha256(target),
    }


def _decision_records(root: Path, pending: Dict[str, Any]) -> List[Dict[str, Any]]:
    records = []
    for path in sorted(
        review_cases_root(root).glob("case_*/decisions/decision_*.json")
    ):
        records.append(read_json(path))
    records = [record for record in records if record.get("decision_id") != pending["decision_id"]]
    records.append(pending)
    return sorted(records, key=lambda item: (item["decided_at"], item["decision_id"]))


def _case_records_with_updates(
    root: Path,
    pending_cases: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    updates = {
        pending["case_id"]: pending
        for pending in pending_cases
    }
    records = []
    for path in sorted(review_cases_root(root).glob("case_*/case.json")):
        record = read_json(path)
        records.append(updates.pop(record.get("case_id"), record))
    records.extend(updates.values())
    return sorted(records, key=lambda item: item["case_id"])


def _case_records(root: Path, pending: Dict[str, Any]) -> List[Dict[str, Any]]:
    return _case_records_with_updates(root, [pending])


def _changed_wiki_paths(proposal: Dict[str, Any]) -> set:
    paths = set()
    for change in proposal.get("changes", []):
        rel = change.get("path")
        if isinstance(rel, str) and rel.startswith("Wiki/"):
            paths.add(rel)
        destination = change.get("to")
        if isinstance(destination, str) and destination.startswith("Wiki/"):
            paths.add(destination)
    return paths


def _shares_unchanged_frozen_batch(
    root: Path,
    approved_case: Dict[str, Any],
    candidate: Dict[str, Any],
    decision: Dict[str, Any],
) -> bool:
    """Return true for untouched siblings from one semantic batch snapshot.

    A frozen batch is generated as one coordinated semantic plan. Applying an
    ordinary member must not invalidate its independently reviewable siblings
    merely because that same plan updates a shared dependency. Human-edited or
    regenerated revisions still invalidate dependents normally.
    """

    if decision.get("human_edit"):
        return False
    try:
        approved_proposal = _load_proposal(root, approved_case)
        candidate_proposal = _load_proposal(root, candidate)
    except DecisionError:
        return False
    approved_run = str(approved_proposal.get("run_id") or "")
    candidate_run = str(candidate_proposal.get("run_id") or "")
    return bool(
        approved_run.startswith("run_semantic_")
        and approved_run == candidate_run
        and approved_proposal.get("work_contract_id")
        == candidate_proposal.get("work_contract_id")
    )


def _dependent_case_updates(
    root: Path,
    approved_case: Dict[str, Any],
    decision: Dict[str, Any],
    proposal: Dict[str, Any],
) -> List[Dict[str, Any]]:
    changed_paths = _changed_wiki_paths(proposal)
    if not changed_paths:
        return []
    updates = []
    for candidate in list_cases(root):
        if candidate["case_id"] == approved_case["case_id"]:
            continue
        if candidate.get("status") in {"resolved", "stale", "failed"}:
            continue
        tracked_paths = set(candidate.get("dependencies", []))
        tracked_paths.update((candidate.get("target_base_hashes") or {}).keys())
        affected = sorted(changed_paths & tracked_paths)
        if not affected:
            continue
        if _shares_unchanged_frozen_batch(
            root,
            approved_case,
            candidate,
            decision,
        ):
            continue
        updated = deepcopy(candidate)
        updated["case_revision"] = int(candidate["case_revision"]) + 1
        updated["status"] = "stale"
        updated["updated_at"] = decision["decided_at"]
        updated["reason_codes"] = sorted(
            set(updated.get("reason_codes", []))
            | {"DEPENDENCY_REVALIDATION_REQUIRED"}
        )
        updated.setdefault("payload", {})["dependency_revalidation"] = {
            "caused_by_case_id": approved_case["case_id"],
            "decision_id": decision["decision_id"],
            "changed_paths": affected,
            "at": decision["decided_at"],
        }
        updated["etag"] = content_sha256(
            {key: value for key, value in updated.items() if key != "etag"}
        )
        updates.append(updated)
    return updates


def _review_changes(
    root: Path,
    case: Dict[str, Any],
    updated_case: Dict[str, Any],
    decision: Dict[str, Any],
    proposal: Optional[Dict[str, Any]] = None,
    validation: Optional[Dict[str, Any]] = None,
    related_case_updates: Optional[List[Dict[str, Any]]] = None,
    replay_fixture: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    case_id = case["case_id"]
    related_case_updates = related_case_updates or []
    changes = [
        _json_change(root, review_case_rel(case_id, "case.json"), updated_case),
        _json_change(
            root,
            review_case_rel(
                case_id,
                "decisions",
                f"{decision['decision_id']}.json",
            ),
            decision,
        ),
    ]
    changes.extend(
        _json_change(
            root,
            review_case_rel(related["case_id"], "case.json"),
            related,
        )
        for related in related_case_updates
    )
    if replay_fixture is not None:
        changes.append(
            _json_change(
                root,
                decision["replay_fixture"],
                replay_fixture,
            )
        )
    if proposal is not None:
        base = review_case_rel(
            case_id,
            "proposals",
            proposal["proposal_id"],
        )
        changes.extend(
            [
                _json_change(root, f"{base}/proposal.json", proposal),
                _json_change(
                    root,
                    f"{base}/validation.json",
                    {
                        key: value
                        for key, value in (validation or {}).items()
                        if key != "proposal"
                    },
                ),
            ]
        )
    changes.extend(
        [
            _jsonl_change(
                root,
                DURABLE_REVIEW_DECISIONS_INDEX,
                _decision_records(root, decision),
            ),
            _jsonl_change(
                root,
                DURABLE_REVIEW_CASES_INDEX,
                _case_records_with_updates(
                    root,
                    [updated_case, *related_case_updates],
                ),
            ),
        ]
    )
    return changes


def _stale_case_changes(
    root: Path,
    case: Dict[str, Any],
    updated_case: Dict[str, Any],
) -> List[Dict[str, Any]]:
    return [
        _json_change(
            root,
            review_case_rel(case["case_id"], "case.json"),
            updated_case,
        ),
        _jsonl_change(
            root,
            DURABLE_REVIEW_CASES_INDEX,
            _case_records(root, updated_case),
        ),
    ]


def _apply_decision_only(
    root: Path,
    recorder: RunRecorder,
    case: Dict[str, Any],
    decision: Dict[str, Any],
    changes: List[Dict[str, Any]],
    verdict: str,
    reason_codes: List[str],
    summary: str,
    terminal_state: str,
    proposal_id: Optional[str] = None,
    allowed_paths: Optional[List[str]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    finished_at = utc_now()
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
        memory_eligibility=memory_eligibility(
            root,
            recorder.run["receipt_id"],
            recorder.run["trigger"],
            decision,
            case,
            recorder.run.get("memory_context"),
        ),
        proposal_id=proposal_id,
        case_id=case["case_id"],
        finished_at=finished_at,
        terminal_state=terminal_state,
        git=git_result,
        human_edit=decision.get("human_edit"),
    )
    index_receipt(root, receipt)
    finalized = finalize_transaction(root, recorder.run_id)
    return receipt, finalized


def _apply_stale_hold(
    root: Path,
    recorder: RunRecorder,
    case: Dict[str, Any],
    updated_case: Dict[str, Any],
    reason_codes: List[str],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    finished_at = utc_now()
    changes = _stale_case_changes(root, case, updated_case)
    changes.extend(
        human_log_changes(
            root,
            finished_at,
            f"Marked Review case {case['case_id']} stale after revalidation",
            "held",
            reason_codes,
            recorder.run["receipt_id"],
        )
    )
    checkpoint, git_result = apply_changes_with_checkpoint(
        root,
        recorder,
        changes,
        "held",
    )
    receipt_transaction = dict(checkpoint)
    receipt_transaction["phase"] = "finalized"
    receipt = recorder.finalize(
        "held",
        reason_codes,
        affected_paths=[change["path"] for change in changes],
        transaction=receipt_transaction,
        case_id=case["case_id"],
        finished_at=finished_at,
        terminal_state="held",
        git=git_result,
    )
    index_receipt(root, receipt)
    finalized = finalize_transaction(root, recorder.run_id)
    return receipt, finalized


def _confirmed_result(result: Dict[str, Any]) -> Dict[str, Any]:
    case = result.get("case") or {}
    if case:
        result["confirmation"] = decision_confirmation(
            case,
            result.get("receipt"),
            result.get("proposal"),
        )
    return result


def _approval_blocking_codes(validation: Dict[str, Any]) -> List[str]:
    current_issue_codes = {
        str(issue.get("code"))
        for issue in validation.get("issues", [])
        if isinstance(issue, dict)
    }
    access = validation.get("access", {})
    access_denials = (
        set(access.get("reason_codes", [])) - {"ACCESS_ALLOWED"}
        if access.get("allow") is False else set()
    )
    return sorted(
        (set(validation.get("reason_codes", [])) & NON_APPROVABLE_CODES)
        | (current_issue_codes & CURRENT_VALIDATION_BLOCK_CODES)
        | access_denials
    )


def _stale_approval_result(
    root: Path,
    recorder: RunRecorder,
    case: Dict[str, Any],
    proposal: Dict[str, Any],
    validation: Dict[str, Any],
    actor: str,
) -> Dict[str, Any]:
    blocking = _approval_blocking_codes(validation)
    stale_case = deepcopy(case)
    stale_case["case_revision"] = int(case["case_revision"]) + 1
    stale_case["status"] = "stale"
    stale_case["updated_at"] = utc_now()
    stale_case.setdefault("payload", {})["stale_action"] = {
        "action": "approve",
        "actor": actor,
        "at": stale_case["updated_at"],
        "reason_codes": blocking or ["VALIDATION_FAILED"],
    }
    stale_case["etag"] = content_sha256(
        {key: value for key, value in stale_case.items() if key != "etag"}
    )
    receipt, checkpoint = _apply_stale_hold(
        root,
        recorder,
        case,
        stale_case,
        blocking or ["VALIDATION_FAILED"],
    )
    return _confirmed_result({
        "error": (
            f"{case['case_id']}: approval requires a fresh proposal "
            f"({', '.join(blocking or ['validation'])})"
        ),
        "stale": True,
        "case": stale_case,
        "decision": None,
        "proposal": proposal,
        "validation": validation,
        "receipt": receipt,
        "checkpoint": checkpoint,
    })


def decide_case(
    root: Path,
    recorder: RunRecorder,
    case_id: str,
    expected_revision: int,
    expected_etag: Optional[str],
    action: str,
    actor: str,
    feedback: Optional[str] = None,
    rationale: Optional[str] = None,
    scope: str = "current",
    expires_at: Optional[str] = None,
    replacement_proposal: Optional[Dict[str, Any]] = None,
    client_idempotency_key: Optional[str] = None,
    context_reason_codes: Optional[List[str]] = None,
    contradiction_resolution: Optional[str] = None,
    memory_preference: str = "default",
    human_edit: Optional[Dict[str, Any]] = None,
    upgrade_merge_content: Optional[str] = None,
    preserve_draft: bool = False,
    expected_input_hashes: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    if type(expected_revision) is not int:
        raise StaleDecision("expected revision must be an integer")
    case = load_case(root, case_id)
    if (
        case.get("case_type") == "upgrade_collision"
        and (case.get("payload") or {}).get("upgrade_id")
    ):
        from .upgrade_resolution import resolve_upgrade_case
        from .review_projection import review_input_hashes
        if expected_input_hashes is not None and review_input_hashes(root, case) != expected_input_hashes:
            raise StaleDecision("local Review input changed; inspect the current draft again")

        return _confirmed_result(
            resolve_upgrade_case(
                root,
                recorder,
                case,
                expected_revision,
                expected_etag,
                action,
                actor,
                feedback=feedback,
                rationale=rationale,
                scope=scope,
                expires_at=expires_at,
                client_idempotency_key=client_idempotency_key,
                context_reason_codes=context_reason_codes,
                memory_preference=memory_preference,
                human_edit=human_edit,
                upgrade_merge_content=upgrade_merge_content,
            )
        )
    if case["case_revision"] != expected_revision:
        raise StaleDecision(
            f"{case_id}: expected revision {expected_revision}, current revision is {case['case_revision']}"
        )
    if expected_etag is not None and case.get("etag") != expected_etag:
        raise StaleDecision(f"{case_id}: ETag changed")
    if case["status"] == "resolved":
        raise StaleDecision(f"{case_id}: case is already resolved")
    if case["status"] == "stale" and action == "approve":
        raise StaleDecision(
            f"{case_id}: dependency or target changed; prepare and review a fresh proposal"
        )
    if memory_preference not in {"default", "skip"}:
        raise DecisionError(
            f"unsupported memory preference: {memory_preference}"
        )
    if (
        case.get("case_type") == "contradiction"
        and action in {"approve", "modify"}
        and contradiction_resolution is None
    ):
        raise DecisionError(
            "contradiction approval or revision requires a current typed resolution"
        )
    if contradiction_resolution is not None:
        if case.get("case_type") != "contradiction":
            raise DecisionError(
                "contradiction resolution is valid only for contradiction cases"
            )
        choices = contradiction_resolution_choices(case)
        if contradiction_resolution not in choices:
            raise DecisionError(
                "contradiction resolution is not one of the current case choices"
            )
    if case.get("case_type") == "learning_proposal":
        if action == "approve":
            raise DecisionError(
                "learning proposals require the explicit fixture-gated "
                "`librarian learning activate` command"
            )

    from .review_projection import review_interaction_guard, review_input_hashes, snapshot_review_draft
    if expected_input_hashes is not None and review_input_hashes(root, case) != expected_input_hashes:
        raise StaleDecision("local Review input changed; inspect the current draft again")
    draft_disposition, draft_changes = None, []
    if action == 'reject' and not preserve_draft:
        guard = review_interaction_guard(root, case)
        if guard.get('working_edits'):
            raise DecisionError('the local draft was edited; use --preserve-draft with reject or review_action: reject_preserve')
        if guard.get('locked') and guard.get('state') != 'markdown_pending':
            raise StaleDecision('preserve and repair the local Review projection before rejecting')
    if preserve_draft:
        if action != "reject":
            raise DecisionError("preserving a rejected draft requires action reject")
        guard = review_interaction_guard(root, case)
        if guard.get("locked") and guard.get("state") != "markdown_pending":
            raise StaleDecision("repair the current local Review identity before preserving and rejecting")
        draft_disposition, draft_changes = snapshot_review_draft(root, case, expected_input_hashes)

    proposal = None
    validation = None
    if action in {"approve", "modify"}:
        if replacement_proposal is not None:
            replacement = deepcopy(replacement_proposal)
            replacement.pop("proposal_id", None)
            replacement.pop("content_sha256", None)
            replacement["run_id"] = recorder.run_id
            replacement["created_at"] = utc_now()
            replacement["mode"] = "review-first"
            proposal = normalize_proposal(replacement)
            validation = validate_proposal(root, proposal)
            if not validation["valid"]:
                raise DecisionError("replacement proposal failed deterministic validation")

    replay_proposal = proposal
    if replay_proposal is None:
        try:
            replay_proposal = _load_proposal(root, case)
        except DecisionError:
            replay_proposal = None
    decision = _decision_payload(
        root,
        case,
        action,
        actor,
        feedback,
        rationale,
        scope,
        expires_at,
        proposal["proposal_id"] if proposal else None,
        client_idempotency_key,
        contradiction_resolution,
        memory_preference,
        human_edit,
        replay_proposal,
        draft_disposition,
    )
    replay_fixture = _replay_fixture(
        case,
        decision,
        replay_proposal,
    )

    if action == "approve":
        original = proposal or _load_proposal(root, case)
        validation = validate_proposal(root, original)
        if not validation["valid"] or _approval_blocking_codes(validation):
            return _stale_approval_result(
                root,
                recorder,
                case,
                original,
                validation,
                actor,
            )
        proposal = _approved_proposal(
            original,
            recorder,
            actor,
            decision["decision_id"],
            decision["decided_at"],
        )
        decision["applied_proposal_id"] = proposal["proposal_id"]
        validation = validate_proposal(
            root,
            proposal,
            allow_approved_molecular_synthesis=True,
        )
        if not validation["valid"] or _approval_blocking_codes(validation):
            return _stale_approval_result(
                root,
                recorder,
                case,
                proposal,
                validation,
                actor,
            )
        updated_case = _updated_case(case, decision, "resolved", proposal["proposal_id"])
        dependent_updates = _dependent_case_updates(
            root,
            case,
            decision,
            proposal,
        )
        changes = _review_changes(
            root,
            case,
            updated_case,
            decision,
            proposal,
            validation,
            dependent_updates,
            replay_fixture,
        )
        reason_codes = sorted(
            (
                set(validation["reason_codes"])
                | {"DECISION_APPROVED"}
                | (
                    {"DEPENDENCY_REVALIDATION_REQUIRED"}
                    if dependent_updates
                    else set()
                )
                | set(context_reason_codes or [])
            )
            - {"REVIEW_REQUIRED", "DESTRUCTIVE_CHANGE"}
        )
        if expected_input_hashes is not None and review_input_hashes(root, case) != expected_input_hashes:
            raise StaleDecision("local Review input changed before approval; nothing was applied")
        receipt, checkpoint = apply_validated_proposal(
            root,
            recorder,
            proposal,
            reason_codes,
            extra_changes=changes,
            case_id=case_id,
            memory_eligibility=memory_eligibility(
                root,
                recorder.run["receipt_id"],
                recorder.run["trigger"],
                decision,
                case,
                recorder.run.get("memory_context"),
            ),
            human_edit=decision.get("human_edit"),
            summary=f"Approved and applied Review case {case_id}",
        )
        return _confirmed_result({
            "case": updated_case,
            "decision": decision,
            "proposal": proposal,
            "validation": validation,
            "receipt": receipt,
            "checkpoint": checkpoint,
            "revalidated_cases": dependent_updates,
        })

    status = {
        "modify": "awaiting_review",
        "reject": "resolved",
        "defer": "deferred",
    }[action]
    updated_case = _updated_case(
        case,
        decision,
        status,
        proposal["proposal_id"] if proposal else None,
    )
    if action == "modify" and proposal is not None:
        payload = updated_case.setdefault("payload", {})
        completed_request = payload.pop("modification_request", None)
        if completed_request:
            payload["last_completed_modification_request"] = {
                **completed_request,
                "replacement_proposal_id": proposal["proposal_id"],
                "replacement_submitted_by": actor,
                "replacement_submitted_at": decision["decided_at"],
            }
    if action == "modify" and proposal is None:
        updated_case.setdefault("payload", {})["modification_request"] = {
            "decision_id": decision["decision_id"],
            "feedback": feedback,
            "rationale": rationale,
            "requested_at": decision["decided_at"],
        }
    changes = _review_changes(
        root,
        case,
        updated_case,
        decision,
        proposal,
        validation,
        replay_fixture=replay_fixture,
    )
    changes.extend(draft_changes)
    if expected_input_hashes is not None and review_input_hashes(root, case) != expected_input_hashes:
        raise StaleDecision("local Review input changed before decision; nothing was discarded")
    reason_code = {
        "modify": "DECISION_MODIFIED",
        "reject": "DECISION_REJECTED",
        "defer": "DECISION_DEFERRED",
    }[action]
    verdict = "held" if action in {"modify", "defer"} else "pass"
    terminal = {
        "modify": "held",
        "reject": "rejected",
        "defer": "deferred",
    }[action]
    receipt, checkpoint = _apply_decision_only(
        root,
        recorder,
        case,
        decision,
        changes,
        verdict,
        sorted({reason_code, *(context_reason_codes or [])}),
        f"{action.title()} Review case {case_id}",
        terminal,
        proposal["proposal_id"] if proposal else None,
    )
    return _confirmed_result({
        "case": updated_case,
        "decision": decision,
        "proposal": proposal,
        "validation": validation,
        "receipt": receipt,
        "checkpoint": checkpoint,
    })
