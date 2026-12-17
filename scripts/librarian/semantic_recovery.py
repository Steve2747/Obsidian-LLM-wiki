"""Explicit, hash-bound renewal of one exhausted structural correction epoch."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from .contracts import content_sha256, load_json
from .paths import RUNTIME_DIR
from .preflight import run_preflight, semantic_runtime_path
from .runs import RunRecorder
from .logs import index_receipt
from .storage import atomic_write_json, file_lock


def marker_path(root: Path, contract: Dict[str, Any], assignment: Dict[str, Any]) -> Path:
    return semantic_runtime_path(root, f"{RUNTIME_DIR}/semantic-validation/{contract['contract_id']}-{assignment['assignment_id']}.json")


def correction_exhausted(root: Path, contract: Dict[str, Any], assignment: Dict[str, Any]) -> bool:
    path = marker_path(root, contract, assignment)
    if not path.is_file():
        return False
    marker = load_json(path)
    from . import SEMANTIC_VALIDATOR_VERSION
    return marker.get("semantic_validator_version") == SEMANTIC_VALIDATOR_VERSION and int(marker.get("attempt_count", 0)) >= 2


def preview_renewal(root: Path, assignment_id: str, *, max_sources: int | None = None, reconcile_uncovered: bool = False) -> Dict[str, Any]:
    root = root.resolve()
    preflight = run_preflight(root, max_sources=max_sources, reconcile_uncovered=reconcile_uncovered)
    if preflight["verdict"] == "blocked":
        raise ValueError("; ".join((preflight.get("work_contract") or {}).get("diagnostics", [])) or "Preflight is blocked; retain the saved input and inspect preflight")
    contract = (preflight.get("work_contract") or {}).get("semantic") or {}
    assignment = next((item for item in contract.get("assignments", []) if item["assignment_id"] == assignment_id), None)
    if not assignment or (preflight.get("work_contract") or {}).get("review_sync_required"):
        raise ValueError("The assignment is stale or Review reconciliation is required; resolve preflight first")
    path = marker_path(root, contract, assignment)
    if not correction_exhausted(root, contract, assignment):
        raise ValueError("Only an exhausted current-validator correction can be renewed")
    marker = load_json(path)
    if int(marker.get("renewal_count", 0)) >= 1:
        raise ValueError("This frozen assignment already used its one explicit renewal")
    expected_resume = f"{RUNTIME_DIR}/semantic-input/resume-{assignment_id}.json"
    if marker["semantic_input_path"] != expected_resume:
        raise ValueError("Preserved semantic input path does not match this frozen assignment; retain it and diagnose before renewal")
    resume_path = semantic_runtime_path(root, expected_resume)
    resume = load_json(resume_path)
    if content_sha256(resume) != marker["semantic_input_sha256"]:
        raise ValueError("Preserved semantic input changed; retain it and diagnose before renewal")
    plan = {
        "operation": "renew_structural_correction",
        "preflight_id": preflight["preflight_id"],
        "input_fingerprint": preflight["input_fingerprint"],
        "contract_id": contract["contract_id"],
        "assignment_id": assignment_id,
        "marker_path": path.relative_to(root).as_posix(),
        "marker_sha256": content_sha256(path.read_bytes()),
        "semantic_input_path": marker["semantic_input_path"],
        "semantic_input_sha256": marker["semantic_input_sha256"],
        "new_submission_limit": 2,
        "maximum_renewals": 1,
        "instruction": "After diagnosing the reported fields, confirm this exact plan. Retain the saved input and correct structural fields only; all live evidence and Review guards still apply.",
    }
    plan["plan_id"] = content_sha256(plan)
    return plan


def renew_correction(root: Path, assignment_id: str, plan_id: str, actor: str, **options: Any) -> Dict[str, Any]:
    root = root.resolve()
    if not actor.startswith("human:") or not actor[len("human:"):].strip():
        raise ValueError("Explicit renewal requires an attributed human actor")
    for rel in (f"{RUNTIME_DIR}/locks/semantic-validation.lock", f"{RUNTIME_DIR}/locks/semantic-validation.claim"):
        semantic_runtime_path(root, rel)
    with file_lock(root, "semantic-validation", blocking=False):
        plan = preview_renewal(root, assignment_id, **options)
        if plan["plan_id"] != plan_id:
            raise ValueError("Renewal plan is stale or does not match the exact reviewed plan")
        marker_file = semantic_runtime_path(root, plan["marker_path"])
        marker = load_json(marker_file)
        recorder = RunRecorder.start(root, goal="explicitly renew exhausted structural correction", invoker={"agent": actor, "integration": "semantic-recovery", "model": "none"}, scope={"eligible_inputs": [plan["semantic_input_path"]], "targets": [plan["marker_path"]], "explicit_exclusions": ["Raw, Wiki and Review mutation"]})
        receipt = recorder.finalize("pass", ["VALIDATION_PASSED"], operation={"type": "semantic_correction_renewal", "plan": plan, "actor": actor})
        index_receipt(root, receipt, project_member_surfaces=False)
        # Audit first: an interruption before the runtime update leaves an
        # exhausted marker and safe retry. No source or proposal is rewritten.
        marker.update({"renewal_count": 1, "renewal_epoch_start": len(marker.get("failed_semantic_sha256", [])), "attempt_count": 0, "renewal_receipt_id": receipt["receipt_id"]})
        atomic_write_json(marker_file, marker)
        return {"outcome": "correction_renewed", "receipt_id": receipt["receipt_id"], "plan_id": plan_id, "assignment_id": assignment_id, "submission_limit": 2}
