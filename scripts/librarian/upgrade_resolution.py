from __future__ import annotations

import base64
import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List, Optional

from .contracts import content_sha256
from .paths import (
    DURABLE_UPGRADE_MANIFESTS_DIR,
    receipt_path,
    review_case_path,
    review_case_rel,
    upgrade_manifest_root,
)
from .review import list_cases, utc_now
from .storage import (
    atomic_write_text,
    file_lock,
    read_json,
    resolve_relative,
)
from .transactions import file_sha256


UPGRADE_ACTIONS = {
    "approve",
    "defer",
    "keep_mine",
    "prepare_merge",
    "use_v2",
}


def _decision_error(message: str) -> Exception:
    from .decisions import DecisionError

    return DecisionError(message)


def _artifact_path(root: Path, case: Dict[str, Any], ref: str) -> Path:
    path = resolve_relative(root, ref).resolve()
    case_root = review_case_path(root, case["case_id"]).resolve()
    try:
        path.relative_to(case_root)
    except ValueError as exc:
        raise _decision_error(
            "upgrade artifact escaped its Review case"
        ) from exc
    if not path.is_file():
        raise _decision_error(f"upgrade artifact is missing: {ref}")
    return path


def _artifact_bytes(
    root: Path,
    case: Dict[str, Any],
    field: str,
) -> bytes:
    ref = (case.get("payload") or {}).get(field)
    if not isinstance(ref, str) or not ref:
        raise _decision_error(f"upgrade case is missing {field}")
    return _artifact_path(root, case, ref).read_bytes()


def _content_change(
    root: Path,
    rel: str,
    content: bytes,
) -> Dict[str, Any]:
    target = resolve_relative(root, rel)
    change: Dict[str, Any] = {
        "operation": "replace" if target.is_file() else "create",
        "path": rel,
        "base_sha256": file_sha256(target),
    }
    try:
        change["content"] = content.decode("utf-8")
    except UnicodeDecodeError:
        change["content_base64"] = base64.b64encode(content).decode("ascii")
    return change


def _expected_hash(case: Dict[str, Any], name: str) -> Optional[str]:
    payload = case.get("payload") or {}
    declared = payload.get(f"{name}_sha256")
    if isinstance(declared, str) and declared:
        return declared
    source = {
        "base": "upgrade:base",
        "candidate": "upgrade:candidate",
    }.get(name)
    legacy_source = {
        "base": "upgrade:v1-base",
        "candidate": "upgrade:v2-candidate",
    }.get(name)
    if source:
        for evidence in case.get("evidence", []):
            if evidence.get("source") in {source, legacy_source}:
                anchor = evidence.get("anchor")
                return anchor if isinstance(anchor, str) else None
    if name == "user":
        return (case.get("target_base_hashes") or {}).get(case.get("target"))
    return None


def _verify_hash(
    content: bytes,
    expected: Optional[str],
    label: str,
) -> None:
    if expected and content_sha256(content) != expected:
        raise _decision_error(
            f"{label} changed after the migration case was prepared"
        )


def _verify_target(root: Path, case: Dict[str, Any]) -> str:
    from .decisions import StaleDecision

    target = case.get("target")
    if not isinstance(target, str) or not target:
        raise _decision_error("upgrade case has no target")
    expected = (case.get("target_base_hashes") or {}).get(target)
    current = file_sha256(resolve_relative(root, target))
    if current != expected:
        raise StaleDecision(
            f"{case['case_id']}: {target} changed after migration review began"
        )
    return target


def upgrade_case_projection(
    root: Path,
    case: Dict[str, Any],
) -> Dict[str, Any]:
    """Return bounded migration evidence and the current merge candidate."""

    payload = case.get("payload") or {}
    artifacts: Dict[str, Dict[str, Any]] = {}
    binary = False
    for name, field in (
        ("base", "base_ref"),
        ("mine", "user_ref"),
        ("v2", "candidate_ref"),
        ("merge", "merge_candidate_ref"),
    ):
        ref = payload.get(field)
        if not isinstance(ref, str) or not ref:
            continue
        path = _artifact_path(root, case, ref)
        content = path.read_bytes()
        try:
            text = content.decode("utf-8")
            is_binary = False
        except UnicodeDecodeError:
            text = None
            is_binary = True
            binary = True
        artifacts[name] = {
            "ref": ref,
            "sha256": content_sha256(content),
            "size_bytes": len(content),
            "binary": is_binary,
            "text": text,
        }
    merge = artifacts.get("merge") or {}
    return {
        "upgrade_id": payload.get("upgrade_id"),
        "reason": payload.get("reason"),
        "artifacts": artifacts,
        "binary": binary,
        "merge_candidate_id": payload.get("merge_candidate_id"),
        "merge_candidate_state": payload.get("merge_candidate_state"),
        "merge_ready": (
            payload.get("merge_candidate_state") == "ready"
            and bool(merge)
        ),
        "actions": {
            "keep_mine": True,
            "use_v2": "v2" in artifacts,
            "prepare_merge": not binary,
            "approve": (
                payload.get("merge_candidate_state") == "ready"
                and bool(merge)
            ),
            "defer": True,
        },
    }


def migration_status(
    root: Path,
    upgrade_id: Optional[str] = None,
) -> Dict[str, Any]:
    root = root.resolve()
    manifests = root / DURABLE_UPGRADE_MANIFESTS_DIR
    candidates: List[Dict[str, Any]] = []
    if manifests.exists():
        for path in sorted(manifests.glob("upgrade_*/manifest.json")):
            manifest = read_json(path)
            if not manifest:
                continue
            if upgrade_id and manifest.get("upgrade_id") != upgrade_id:
                continue
            candidates.append(manifest)
    if not candidates:
        return {
            "upgrade_id": upgrade_id,
            "status": "not_needed",
            "prompt_pending": False,
            "total": 0,
            "active": 0,
            "resolved": 0,
            "cases": [],
        }
    manifest = sorted(
        candidates,
        key=lambda item: item.get("created_at", ""),
    )[-1]
    selected = manifest["upgrade_id"]
    cases = [
        case
        for case in list_cases(root)
        if case.get("case_type") == "upgrade_collision"
        and (case.get("payload") or {}).get("upgrade_id") == selected
    ]
    active = [
        case
        for case in cases
        if case.get("status") != "resolved"
    ]
    session = read_json(
        upgrade_manifest_root(root, selected) / "review-session.json"
    )
    rolled_back = (
        upgrade_manifest_root(root, selected) / "rollback.json"
    ).is_file()
    deferred_install = manifest.get("deferred_install") is True
    applied = manifest.get("phase") == "applied"
    if rolled_back:
        status = "rolled_back"
    elif deferred_install and not applied and not active:
        status = "ready_to_install"
    elif not cases:
        status = "not_needed"
    elif not active:
        status = "complete"
    elif len(active) == len(cases):
        status = "pending"
    else:
        status = "in_progress"
    prompt_pending = bool(
        active
        and session.get("prompt_status", "pending") == "pending"
    )
    return {
        "upgrade_id": selected,
        "from_version": manifest.get("from_version"),
        "to_version": manifest.get("to_version"),
        "status": status,
        "prompt_pending": prompt_pending,
        "prompt_status": session.get("prompt_status", "pending"),
        "prompt_choice": session.get("prompt_choice"),
        "total": len(cases),
        "active": len(active),
        "resolved": len(cases) - len(active),
        "cases": [case["case_id"] for case in active],
        "completion_report": (
            f"{DURABLE_UPGRADE_MANIFESTS_DIR}/{selected}/resolution.json"
            if (
                upgrade_manifest_root(root, selected) / "resolution.json"
            ).is_file()
            else None
        ),
    }


CONSOLIDATION_CHOICES = {"review", "keep", "later"}


def consolidation_offer(root: Path, migration: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Offer a move only after a completed eligible upgrade at the vault root."""
    from . import KIT_VERSION
    from .locations import resolve_locations
    from .organization import pending_organization

    upgrade_id = migration.get("upgrade_id")
    if (
        migration.get("from_version") not in {"2.0.5", "2.1.0"}
        or migration.get("to_version") != "2.1.1"
        or KIT_VERSION != "2.1.1"
        or migration.get("status") == "rolled_back"
        or not isinstance(upgrade_id, str)
        or not re.fullmatch(r"upgrade_[0-9a-f]{24}", upgrade_id)
    ):
        return None
    locations = resolve_locations(root)
    if locations.library_only or locations.library_relative != "." or pending_organization(root):
        return None

    state_dir = upgrade_manifest_root(root, upgrade_id)
    manifest = read_json(state_dir / "manifest.json")
    receipt_id = manifest.get("receipt_id")
    if manifest.get("phase") != "applied" or not isinstance(receipt_id, str) or not re.fullmatch(r"receipt_[0-9a-f]{32}", receipt_id):
        return None
    receipt = read_json(receipt_path(root, receipt_id))
    operation = receipt.get("operation") or {}
    if (
        receipt.get("receipt_id") != receipt_id
        or receipt.get("verdict") != "pass"
        or (receipt.get("transaction") or {}).get("phase") != "finalized"
        or receipt.get("content_sha256") != content_sha256({k: v for k, v in receipt.items() if k != "content_sha256"})
        or operation.get("type") != "upgrade"
        or operation.get("upgrade_id") != upgrade_id
        or operation.get("from_version") != migration["from_version"]
        or operation.get("to_version") != migration["to_version"]
    ):
        return None

    choice = read_json(state_dir / "review-session.json").get("consolidation_choice")
    return {
        "upgrade_id": upgrade_id,
        "vault": str(locations.vault_root),
        "current_folder": str(locations.library_root),
        "choice": choice if isinstance(choice, str) and choice in CONSOLIDATION_CHOICES else None,
    }


def acknowledge_consolidation(root: Path, upgrade_id: str, choice: str) -> Dict[str, Any]:
    if not isinstance(choice, str) or choice not in CONSOLIDATION_CHOICES:
        raise ValueError("Choose Review consolidation, Keep current folders, or Later.")
    with file_lock(root, "migration-review"):
        offer = consolidation_offer(root, migration_status(root))
        if not offer or offer["upgrade_id"] != upgrade_id:
            raise ValueError("This upgrade or Library location changed. Reopen Studio to check the current folders.")
        path = upgrade_manifest_root(root, upgrade_id) / "review-session.json"
        state = read_json(path)
        state["consolidation_choice"] = choice
        state.pop("content_sha256", None)
        state["content_sha256"] = content_sha256(state)
        atomic_write_text(path, json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    return {**offer, "choice": choice}


def acknowledge_migration(
    root: Path,
    upgrade_id: str,
    choice: str,
) -> Dict[str, Any]:
    if choice not in {"review_now", "later"}:
        raise ValueError("migration prompt choice must be review_now or later")
    root = root.resolve()
    location = upgrade_manifest_root(root, upgrade_id) / "review-session.json"
    if not location.is_file():
        raise ValueError(f"migration review session not found: {upgrade_id}")
    with file_lock(root, "migration-review"):
        state = read_json(location)
        state["prompt_status"] = "acknowledged"
        state["prompt_choice"] = choice
        state["prompt_acknowledged_at"] = utc_now()
        state.pop("content_sha256", None)
        state["content_sha256"] = content_sha256(state)
        atomic_write_text(
            location,
            json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True)
            + "\n",
        )
    return migration_status(root, upgrade_id)


def _complete_migration_if_ready(
    root: Path,
    upgrade_id: str,
) -> Dict[str, Any]:
    status = migration_status(root, upgrade_id)
    if status["status"] != "complete":
        return status
    from .cli import doctor_report

    doctor = doctor_report(root, "filesystem")
    now = utc_now()
    report = {
        "upgrade_id": upgrade_id,
        "completed_at": now,
        "status": "complete" if doctor["ok"] else "doctor_failed",
        "resolved_cases": status["resolved"],
        "active_cases": status["active"],
        "doctor": doctor,
    }
    report["content_sha256"] = content_sha256(report)
    session_path = (
        upgrade_manifest_root(root, upgrade_id) / "review-session.json"
    )
    report_path = upgrade_manifest_root(root, upgrade_id) / "resolution.json"
    with file_lock(root, "migration-review"):
        session = read_json(session_path)
        session.update(
            {
                "status": report["status"],
                "completed_at": now,
                "prompt_status": "acknowledged",
            }
        )
        session.pop("content_sha256", None)
        session["content_sha256"] = content_sha256(session)
        atomic_write_text(
            session_path,
            json.dumps(
                session,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n",
        )
        atomic_write_text(
            report_path,
            json.dumps(
                report,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n",
        )
    return migration_status(root, upgrade_id)


def resolve_upgrade_case(
    root: Path,
    recorder,
    case: Dict[str, Any],
    expected_revision: int,
    expected_etag: Optional[str],
    action: str,
    actor: str,
    *,
    feedback: Optional[str] = None,
    rationale: Optional[str] = None,
    scope: str = "current",
    expires_at: Optional[str] = None,
    client_idempotency_key: Optional[str] = None,
    context_reason_codes: Optional[List[str]] = None,
    memory_preference: str = "default",
    human_edit: Optional[Dict[str, Any]] = None,
    upgrade_merge_content: Optional[str] = None,
) -> Dict[str, Any]:
    from .decisions import (
        DecisionError,
        StaleDecision,
        _apply_decision_only,
        _decision_payload,
        _review_changes,
        _updated_case,
    )

    if case.get("case_type") != "upgrade_collision":
        raise DecisionError("upgrade resolution requires an upgrade collision")
    if case.get("case_revision") != expected_revision:
        raise StaleDecision(
            f"{case['case_id']}: expected revision {expected_revision}, "
            f"current revision is {case.get('case_revision')}"
        )
    if expected_etag is not None and case.get("etag") != expected_etag:
        raise StaleDecision(f"{case['case_id']}: ETag changed")
    if case.get("status") == "resolved":
        raise StaleDecision(f"{case['case_id']}: case is already resolved")
    if memory_preference not in {"default", "skip"}:
        raise DecisionError(
            f"unsupported memory preference: {memory_preference}"
        )

    # Backward-compatible interpretation of the old generic controls.
    action = {
        "reject": "keep_mine",
        "modify": "prepare_merge",
    }.get(action, action)
    if action not in UPGRADE_ACTIONS:
        raise DecisionError(f"unsupported migration action: {action}")
    payload = case.get("payload") or {}
    upgrade_id = payload.get("upgrade_id")
    if not isinstance(upgrade_id, str) or not upgrade_id:
        raise DecisionError("upgrade case has no upgrade_id")
    redundant_current_preserve = False
    try:
        target = _verify_target(root, case)
    except StaleDecision:
        if not (
            actor == "deterministic-upgrader"
            and action == "keep_mine"
            and payload.get("base_sha256")
            and payload.get("base_sha256") == payload.get("candidate_sha256")
        ):
            raise
        base = _artifact_bytes(root, case, "base_ref")
        candidate = _artifact_bytes(root, case, "candidate_ref")
        _verify_hash(base, payload.get("base_sha256"), "upgrade base")
        _verify_hash(
            candidate,
            payload.get("candidate_sha256"),
            "shipped update candidate",
        )
        if base != candidate:
            raise DecisionError(
                "redundant migration cleanup requires an unchanged update"
            )
        target = case.get("target")
        if not isinstance(target, str) or not target:
            raise DecisionError("upgrade case has no target")
        if not resolve_relative(root, target).is_file():
            raise StaleDecision(
                f"{case['case_id']}: {target} was removed after migration review began"
            )
        redundant_current_preserve = True

    merge_content: Optional[bytes] = None
    replacement_id = None
    if action == "prepare_merge":
        try:
            mine = _artifact_bytes(root, case, "user_ref")
            v2 = _artifact_bytes(root, case, "candidate_ref")
            mine.decode("utf-8")
            v2.decode("utf-8")
        except (UnicodeDecodeError, ValueError) as exc:
            raise DecisionError(
                "binary migration collisions cannot be merged; "
                "choose Keep mine or Use update"
            ) from exc
        merge_content = (
            upgrade_merge_content.encode("utf-8")
            if upgrade_merge_content is not None
            else mine
        )
        replacement_id = f"merge_{content_sha256(merge_content)[:24]}"

    decision = _decision_payload(
        root,
        case,
        action,
        actor,
        feedback,
        rationale,
        scope,
        expires_at,
        replacement_id,
        client_idempotency_key,
        None,
        memory_preference,
        human_edit,
    )
    reason_codes = set(context_reason_codes or [])
    changes: List[Dict[str, Any]] = []
    prepared = deepcopy(case)

    if action == "prepare_merge":
        assert merge_content is not None
        mine = _artifact_bytes(root, case, "user_ref")
        v2 = _artifact_bytes(root, case, "candidate_ref")
        merge_ref = review_case_rel(
            case["case_id"],
            "merge",
            "merged.txt",
        )
        state = (
            "draft"
            if merge_content == mine
            else "ready"
        )
        prepared.setdefault("payload", {}).update(
            {
                "merge_candidate_ref": merge_ref,
                "merge_candidate_id": replacement_id,
                "merge_candidate_sha256": content_sha256(merge_content),
                "merge_candidate_state": state,
                "merge_candidate_updated_at": decision["decided_at"],
                "merge_candidate_actor": actor,
                "merge_matches_mine": merge_content == mine,
                "merge_matches_v2": merge_content == v2,
            }
        )
        updated = _updated_case(prepared, decision, "awaiting_review")
        changes.append(_content_change(root, merge_ref, merge_content))
        changes.extend(_review_changes(root, case, updated, decision))
        reason_codes.add("UPGRADE_MERGE_PREPARED")
        verdict = "held"
        terminal = "held"
        summary = f"Prepared migration merge for {target}"
    elif action == "defer":
        updated = _updated_case(prepared, decision, "deferred")
        changes.extend(_review_changes(root, case, updated, decision))
        reason_codes.add("DECISION_DEFERRED")
        verdict = "held"
        terminal = "deferred"
        summary = f"Deferred migration choice for {target}"
    else:
        mine = _artifact_bytes(root, case, "user_ref")
        _verify_hash(mine, _expected_hash(case, "user"), "user version")
        deferred_install = payload.get("deferred_install") is True
        if action == "keep_mine":
            if redundant_current_preserve:
                selected = resolve_relative(root, target).read_bytes()
                selected_ref = review_case_rel(
                    case["case_id"],
                    "merge",
                    "current-at-resolution.txt",
                )
                changes.append(_content_change(root, selected_ref, selected))
                prepared.setdefault("payload", {})[
                    "redundant_case_cleanup"
                ] = {
                    "basis": "base_equals_candidate",
                    "original_user_sha256": content_sha256(mine),
                    "current_user_sha256": content_sha256(selected),
                    "current_ref": selected_ref,
                }
            else:
                selected = mine
                selected_ref = payload.get("user_ref")
            resolution = "kept_mine"
            reason_codes.add("UPGRADE_USER_VERSION_KEPT")
        elif action == "use_v2":
            selected = _artifact_bytes(root, case, "candidate_ref")
            selected_ref = payload.get("candidate_ref")
            _verify_hash(
                selected,
                _expected_hash(case, "candidate"),
                "shipped update candidate",
            )
            resolution = "used_v2"
            reason_codes.add(
                "UPGRADE_INSTALL_SELECTION_RECORDED"
                if deferred_install
                else "UPGRADE_V2_ADOPTED"
            )
            if not deferred_install:
                changes.append(_content_change(root, target, selected))
        else:
            if payload.get("merge_candidate_state") != "ready":
                raise DecisionError(
                    "Approve is available only after a merged candidate "
                    "has been prepared and reviewed"
                )
            selected = _artifact_bytes(
                root,
                case,
                "merge_candidate_ref",
            )
            selected_ref = payload.get("merge_candidate_ref")
            _verify_hash(
                selected,
                payload.get("merge_candidate_sha256"),
                "merged candidate",
            )
            v2 = _artifact_bytes(root, case, "candidate_ref")
            if selected == mine:
                raise DecisionError(
                    "the merged candidate equals Mine; choose Keep mine"
                )
            if selected == v2:
                raise DecisionError(
                    "the merged candidate equals the shipped file; choose Use update"
                )
            resolution = "merged"
            reason_codes.add(
                "UPGRADE_INSTALL_SELECTION_RECORDED"
                if deferred_install
                else "UPGRADE_MERGE_APPLIED"
            )
            if not deferred_install:
                changes.append(_content_change(root, target, selected))
        prepared.setdefault("payload", {})["resolution"] = {
            "action": resolution,
            "actor": actor,
            "decided_at": decision["decided_at"],
            "before_sha256": content_sha256(mine),
            "after_sha256": content_sha256(selected),
            "selected_ref": selected_ref,
            "deferred_until_install": deferred_install,
        }
        updated = _updated_case(prepared, decision, "resolved")
        changes.extend(_review_changes(root, case, updated, decision))
        verdict = "pass"
        terminal = "resolved"
        summary = (
            f"Selected migration choice for Install on {target}: {resolution}"
            if deferred_install
            else f"Resolved migration choice for {target}: {resolution}"
        )

    receipt, checkpoint = _apply_decision_only(
        root,
        recorder,
        case,
        decision,
        changes,
        verdict,
        sorted(reason_codes),
        summary,
        terminal,
        replacement_id,
        allowed_paths=[change["path"] for change in changes],
    )
    migration = _complete_migration_if_ready(root, upgrade_id)
    return {
        "case": updated,
        "decision": decision,
        "proposal": None,
        "validation": {
            "valid": True,
            "migration_action": action,
            "target_hash_locked": not redundant_current_preserve,
            "current_target_preserved": redundant_current_preserve,
        },
        "receipt": receipt,
        "checkpoint": checkpoint,
        "migration": migration,
    }


def rollback_migration(
    root: Path,
    upgrade_id: str,
) -> Dict[str, Any]:
    from .upgrade import rollback_upgrade

    return rollback_upgrade(root.resolve(), root.resolve(), upgrade_id)
