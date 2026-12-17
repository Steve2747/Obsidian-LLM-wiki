from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import POLICY_VERSION, SCHEMA_VERSION, SEMANTIC_VALIDATOR_VERSION
from .apply import (
    StageValidationError,
    applied_receipt_for_proposal,
    apply_held_proposal,
    apply_logged_operation,
    apply_no_page_disposition,
    apply_source_scan,
    apply_validated_proposal,
)
from .adoption import (
    ROOT_MOLECULAR,
    V1_MANAGED_WIKI,
    adoption_registry,
    deregister_adoption,
    discover_molecular_adoption_roots,
    inspect_adoption,
    register_adoption,
)
from .capabilities import capability_profile
from .contracts import (
    ContractError,
    content_sha256,
    load_json,
    validate_contract_bundle,
)
from .decisions import DecisionError, StaleDecision, decide_case
from .git_backend import GitCheckpointError, GitStateUnsafe
from .gardening import (
    GARDEN_DEFAULT_REVIEW_CAPACITY,
    advance_managed_garden_batch,
    prepare_garden_request,
    prepare_managed_garden_batch,
)
from .expansion_packs import ExpansionPackError, inspect_expansion_pack
from .learning import (
    LearningError,
    apply_learning_changes,
    learning_snapshot,
    plan_learning_lifecycle,
    plan_provider_acknowledgement,
    prepare_learning_activation,
    prepare_learning_proposal,
)
from .knowledge_systems import (
    EXPLAINED_INTENTS,
    explain_note_access,
    model_egress_evidence,
)
from .knowledge_index import (
    KnowledgeIndexError,
    project_knowledge_opportunities,
    query_knowledge_index,
    rebuild_collection_segment,
    rebuild_knowledge_index,
)
from .layout import (
    layout_apply,
    layout_bootstrap_available,
    layout_plan,
    layout_recover,
    layout_report,
)
from .logs import index_receipt
from .memory import (
    MEMORY_STATUSES,
    MemoryContractError,
    acknowledge_episode,
    harvest_episodes,
    memory_ack,
    prepare_memory_context,
    render_episode,
    render_episode_markdown,
)
from .memory_readiness import (
    MemoryReadinessError,
    memory_readiness,
    record_memory_readiness,
)
from .knowledge import (
    KnowledgeProjectionError,
    import_bundle as import_knowledge_bundle,
    projection_status,
)
from .molecular import (
    lint_molecular_notes,
    molecular_status,
    project_molecular_surfaces,
)
from .paths import (
    RUNTIME_DIR,
    checkpoint_path,
    receipt_path,
    review_case_path,
    source_index_path,
)
from .product_update import ProductUpdateError, ProductUpdateService
from .librarian_component import (
    COMPONENT_ID as LIBRARIAN_COMPONENT_ID,
    LibrarianComponentError,
    LibrarianComponentOperationError,
    LibrarianComponentService,
)
from .proposals import (
    SemanticBatchValidationError,
    build_semantic_proposal,
    normalize_proposal,
    validate_semantic_epistemic,
    validate_semantic_batch_plan,
    validate_semantic_structure,
    validate_no_page_disposition,
    validate_proposal,
)
from .preflight import run_preflight, semantic_runtime_path
from .review import (
    classify_review_lane,
    issue_fingerprint,
    list_cases,
    review_card,
    upsert_case,
)
from .review_projection import (
    collect_review_actions,
    consume_review_input,
    rebuild_review_projection,
)
from .rail import status_markdown
from .runs import RunRecorder, load_receipts, utc_now
from .settings import load_effective_policy, settings_report
from .obsidian_surface import update_home_status
from .sources import scan_source_state
from .status import status_snapshot
from .storage import LockUnavailable, UnsafePathError, atomic_write_json, file_lock, resolve_relative
from .support import SupportBundleError, create_support_bundle
from .transactions import (
    BaseRevisionChanged,
    FINAL_PHASES,
    RECOVERABLE_PHASES,
    RecoveryConflict,
    TransactionError,
    incomplete_transactions,
    recover_transaction,
)
from .undo import UndoError, undo_receipt


def _checkpoint_failure_context(
    root: Path,
    recorder: RunRecorder,
    case: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Report the persisted own checkpoint without changing recovery authority."""

    checkpoint = None
    try:
        rel = checkpoint_path(root, recorder.run_id).relative_to(root).as_posix()
        path = resolve_relative(root, rel)
        candidate = load_json(path) if path.is_file() else None
        if (
            isinstance(candidate, dict)
            and candidate.get("run_id") == recorder.run_id
            and isinstance(candidate.get("phase"), str)
        ):
            checkpoint = candidate
    except (OSError, ValueError):
        # Preserve the original checkpoint error if its evidence is unreadable.
        pass
    phase = (checkpoint or {}).get("phase")
    terminal_unverified = False
    if phase == "committed":
        try:
            terminal_unverified = receipt_path(root, recorder.run["receipt_id"]).is_file()
        except OSError:
            terminal_unverified = True
    if terminal_unverified:
        required, action = True, "status"
    elif phase in RECOVERABLE_PHASES:
        required, action = True, "recover"
    elif phase in FINAL_PHASES:
        required, action = False, "preflight"
    else:
        required, action = None, "status"
    argv = [
        sys.executable, str(root / "scripts/librarian_tool.py"),
        "--root", str(root), action,
    ]
    if action == "recover":
        argv.extend(["--run", recorder.run_id])
    argv.extend(["--format", "json"])
    context = {
        "checkpoint": checkpoint,
        "recovery": {
            "required": required, "run_id": recorder.run_id,
            "action": action, "argv": argv,
        },
    }
    if terminal_unverified:
        context["recovery"].update({
            "blocked": True,
            "reason": (
                "The terminal receipt checkpoint may already exist, but its completion "
                "and user-index reconciliation are unverified. Preserve current commits "
                "and staging; automatic recovery is refused"
            ),
        })
    if case is not None:
        context["case"] = None
        try:
            rel = review_case_path(root, case["case_id"], "case.json").relative_to(root).as_posix()
            path = resolve_relative(root, rel)
            persisted = load_json(path) if path.is_file() else None
            if isinstance(persisted, dict) and persisted.get("case_id") == case["case_id"]:
                context["case"] = persisted
        except (OSError, ValueError):
            pass
    return context


def _record_unexpected_failure(
    root: Path,
    recorder: RunRecorder,
    *,
    proposal_id: str | None = None,
    case_id: str | None = None,
    reason_codes: List[str] | None = None,
    operation: Dict[str, Any] | None = None,
) -> Dict[str, Any] | None:
    """Close a run after an unexpected adapter or checkpoint failure.

    Transaction code performs its own compensation. This helper prevents a
    compensated failure from remaining forever as an apparently active rail
    run, while preserving the original exception for the caller.
    """

    target = receipt_path(root, recorder.run["receipt_id"])
    if target.is_file():
        return load_json(target)
    if operation and operation.get("type") == "git_checkpoint_failure":
        context = _checkpoint_failure_context(root, recorder)
        if context.get("checkpoint") is None:
            operation = {**operation, "recovery_action": "not_started"}
    try:
        receipt = recorder.finalize(
            "failed",
            reason_codes or ["VALIDATION_FAILED"],
            proposal_id=proposal_id,
            case_id=case_id,
            operation=operation or {"type": "unexpected_failure"},
        )
        index_receipt(root, receipt)
        return receipt
    except Exception:
        # Never replace the original failure with diagnostics cleanup.
        return None


def _semantic_error_path(message: str) -> str:
    lowered = message.casefold()
    if "knowledge_candidates" in lowered or "knowledge coverage" in lowered:
        return "$.knowledge_candidates"
    if "topic pages require" in lowered:
        return "$.pages[*]"
    if "source_coverage" in lowered:
        return "$.source_coverage"
    if "evidence anchor" in lowered or "evidence_anchors" in lowered:
        return "$.pages[*].evidence_anchors"
    if "one-line title" in lowered or "page title" in lowered:
        return "$.pages[*].title"
    if "related_page_titles" in lowered:
        return "$.pages[*].related_page_titles"
    if "related_paths" in lowered:
        return "$.pages[*].related_paths"
    if "section_updates" in lowered:
        return "$.pages[*].section_updates"
    if "sections" in lowered:
        return "$.pages[*].sections"
    if "page needs a rationale" in lowered:
        return "$.pages[*].rationale"
    if "requires a rationale" in lowered:
        return "$.rationale"
    return "$"


def _semantic_validation_failure(root: Path, **kwargs: Any) -> Dict[str, Any]:
    _semantic_validation_paths(root, kwargs["semantic_contract"], kwargs["assignment"])
    with file_lock(root, "semantic-validation"):
        return _record_semantic_validation_failure(root, **kwargs)


def _semantic_validation_paths(root: Path, semantic_contract: Dict[str, Any], assignment: Dict[str, Any]) -> tuple:
    for suffix in ("lock", "claim"):
        semantic_runtime_path(root, f"{RUNTIME_DIR}/locks/semantic-validation.{suffix}")
    marker = semantic_runtime_path(root, f"{RUNTIME_DIR}/semantic-validation/{semantic_contract['contract_id']}-{assignment['assignment_id']}.json")
    resume = semantic_runtime_path(root, f"{RUNTIME_DIR}/semantic-input/resume-{assignment['assignment_id']}.json")
    return marker, resume


def _record_semantic_validation_failure(
    root: Path,
    *,
    preflight_id: str,
    semantic_contract: Dict[str, Any],
    assignment: Dict[str, Any],
    semantic: Dict[str, Any],
    error: Exception,
) -> Dict[str, Any]:
    """Return one precise, bounded formatting-repair opportunity.

    The marker is runtime-only. No Wiki, Review, source index, receipt, or Git
    state is changed by a failed validation or its permitted correction.
    """

    marker_path, resume_path = _semantic_validation_paths(root, semantic_contract, assignment)
    prior: Dict[str, Any] = {}
    if marker_path.is_file():
        try:
            prior = load_json(marker_path)
        except (OSError, ValueError, json.JSONDecodeError):
            prior = {}
    validator_upgraded = (
        int(prior.get("semantic_validator_version", 1))
        < SEMANTIC_VALIDATOR_VERSION
    )
    failed_hashes = [] if validator_upgraded else [
        item
        for item in prior.get("failed_semantic_sha256", [])
        if isinstance(item, str)
    ]
    semantic_hash = content_sha256(semantic)
    epoch_start = 0 if validator_upgraded else int(prior.get("renewal_epoch_start", 0))
    idempotent_replay = semantic_hash in failed_hashes[epoch_start:]
    if not idempotent_replay:
        failed_hashes.append(semantic_hash)
    attempt_count = len(failed_hashes) - epoch_start
    repair_allowed = attempt_count == 1
    resume_rel = (
        f"{RUNTIME_DIR}/semantic-input/"
        f"resume-{assignment['assignment_id']}.json"
    )
    atomic_write_json(resume_path, semantic)
    reported = getattr(error, "validation_errors", None)
    if not isinstance(reported, list) or not reported:
        message = str(error)
        reported = [
            {
                "path": _semantic_error_path(message),
                "message": message,
            }
        ]
    validation_errors = [
        {
            "path": str(item.get("path") or "$"),
            "message": str(item.get("message") or error),
            "repairable": repair_allowed,
        }
        for item in reported
        if isinstance(item, dict)
    ]
    atomic_write_json(
        marker_path,
        {
            "semantic_validator_version": SEMANTIC_VALIDATOR_VERSION,
            "contract_id": semantic_contract["contract_id"],
            "assignment_id": assignment["assignment_id"],
            "preflight_id": preflight_id,
            "input_fingerprint": semantic.get("input_fingerprint"),
            "attempt_count": attempt_count,
            "failed_semantic_sha256": failed_hashes,
            "semantic_input_sha256": semantic_hash,
            "semantic_input_path": resume_rel,
            "validation_errors": validation_errors,
            "renewal_count": int(prior.get("renewal_count", 0)),
            "renewal_epoch_start": epoch_start,
            "renewal_receipt_id": prior.get("renewal_receipt_id"),
        },
    )
    return {
        "outcome": "invalid_semantic_input",
        "error": str(error),
        "validation_errors": validation_errors,
        "repair": {
            "allowed": repair_allowed,
            "attempts_remaining": 1 if repair_allowed else 0,
            "scope": "structure_only",
            "idempotent_replay": idempotent_replay,
            "instruction": (
                "Correct all reported fields against the compact submission "
                "contract; open diagnostic_schema_ref only if the reported "
                "fields remain unclear. Keep all identifiers and bounded paths "
                "unchanged, and submit once more."
                if repair_allowed
                else "Stop. The single bounded structural correction has already been used."
            ),
        },
        "resume": {
            "available": repair_allowed,
            "semantic_input_path": resume_rel,
            "semantic_input_sha256": semantic_hash,
            "requires_source_reread": False,
            "instruction": (
                "Reuse this preserved semantic input and correct only the reported "
                "structural fields. Submit revalidates the live preflight identifiers "
                "and fingerprint before any Review or Wiki write."
            ),
        },
        "preflight_id": preflight_id,
    }


def _clear_semantic_validation_marker(
    root: Path,
    semantic_contract: Dict[str, Any],
    assignment: Dict[str, Any],
) -> None:
    _semantic_validation_paths(root, semantic_contract, assignment)
    with file_lock(root, "semantic-validation"):
        marker, resume = _semantic_validation_paths(root, semantic_contract, assignment)
        marker.unlink(missing_ok=True)
        resume.unlink(missing_ok=True)
from .upgrade import (
    UpgradeError,
    apply_molecular_v1_upgrade,
    apply_upgrade,
    plan_molecular_v1_upgrade,
    plan_upgrade,
    rollback_upgrade,
    upgrade_plan_sha256,
)


def add_librarian_parser(subparsers) -> None:
    parser = subparsers.add_parser("librarian", help="run the v2 Agentic Librarian harness")
    add_librarian_actions(parser)


def add_librarian_actions(parser: argparse.ArgumentParser) -> None:
    """Attach v2 actions to either the legacy shim or dedicated launcher."""
    actions = parser.add_subparsers(dest="librarian_command", required=True)

    attachment = actions.add_parser("attach", help="preview attachment of a separate verified fresh LLM Wiki to an existing vault")
    attachment.add_argument("action", choices=["preview", "apply", "recover", "rollback"])
    attachment.add_argument("--target-vault", required=True)
    attachment.add_argument("--destination", default="LLM Wiki")
    attachment.add_argument("--obsidian-config-dir", required=True, help="actual host config directory; it is preserved")
    attachment.add_argument("--component-sha256", help="declared fresh-component descriptor SHA-256")
    attachment.add_argument("--quiesced", action="store_true")
    attachment.add_argument("--plan-file", help="exact reviewed JSON file, or - for stdin")
    attachment.add_argument("--plan-id")

    organization = actions.add_parser("organization", help="review structural consolidation/import independently of knowledge Review")
    organization.add_argument("action", choices=["preview", "apply", "recover", "rollback", "check", "repair-preview", "setup-preview", "cleanup-preview"])
    organization.add_argument("--component", choices=["garden","molecular"])
    organization.add_argument("--choice", choices=["create","connect","skip"])
    organization.add_argument("--home")
    organization.add_argument("--operation", choices=["vault_rename", "library_consolidation", "library_relocation", "library_reconnect", "notes_copy", "notes_move"], default="notes_copy")
    organization.add_argument("--destination")
    organization.add_argument("--source-vault")
    organization.add_argument("--source-root", action="append", default=[])
    organization.add_argument("--remap-references", action="store_true")
    organization.add_argument("--quiesced", action="store_true", help="confirm local hydrated files, closed writers and paused sync on every device")
    organization.add_argument("--plan-file", help="Library-relative reviewed JSON plan, or - to read exact plan from stdin")
    organization.add_argument("--plan-id", help="exact reviewed SHA-256 identifier")
    locations = actions.add_parser("locations", help="show separate vault/Library/host locations")
    locations.add_argument("--format", choices=["json", "text"], default="json")
    isolation = actions.add_parser("isolation", help="preview or explicitly launch a verified Library-only maintenance runtime")
    isolation.add_argument("action", choices=["status", "preview", "apply"])
    isolation.add_argument("--image", default="python:3.11-slim")
    isolation.add_argument("--maintenance", choices=["doctor", "preflight"], default="preflight")
    isolation.add_argument("--plan-id")
    doctor = actions.add_parser("doctor", help="validate librarian contracts and capabilities")
    doctor.add_argument("--format", choices=["text", "json"], default="text")
    doctor.add_argument(
        "--recover",
        action="store_true",
        help="explicitly compensate or finish all safe incomplete transactions",
    )
    doctor.add_argument(
        "--support-bundle",
        help=(
            "write a redacted diagnostic ZIP outside the vault; "
            "the destination must not already exist"
        ),
    )
    _add_backend_arguments(doctor)

    layout = actions.add_parser(
        "layout",
        help="check or safely restore fixed kit-owned folders at the vault root",
    )
    layout_actions = layout.add_subparsers(dest="layout_command", required=True)
    layout_check = layout_actions.add_parser("check", help="read-only layout check")
    layout_check.add_argument("--format", choices=["text", "json"], default="text")
    layout_repair = layout_actions.add_parser(
        "repair", help="preview or explicitly apply one exact layout repair"
    )
    layout_repair.add_argument(
        "--component",
        action="append",
        choices=["Schema", "automation", "docs", "rail", "scripts"],
    )
    layout_repair.add_argument("--apply", action="store_true")
    layout_repair.add_argument("--plan-id")
    layout_repair.add_argument("--format", choices=["text", "json"], default="text")
    layout_recovery = layout_actions.add_parser(
        "recover", help="resume an interrupted, already-confirmed repair"
    )
    layout_recovery.add_argument("--format", choices=["text", "json"], default="text")

    scan = actions.add_parser("scan", help="hash Raw sources and report deterministic deltas")
    scan.add_argument("--format", choices=["text", "json"], default="text")
    scan.add_argument("--no-update", action="store_true", help="do not update the source index")
    scan.add_argument(
        "--trigger",
        choices=["interactive", "rail", "scheduled", "background", "manual", "script"],
        default="manual",
    )
    _add_backend_arguments(scan)

    preflight = actions.add_parser(
        "preflight",
        help="hash bounded inputs and report whether a host should run the librarian",
    )
    preflight.add_argument(
        "--format",
        choices=["text", "json", "agent-json"],
        default="text",
    )
    preflight.add_argument("--automation-id")
    preflight.add_argument("--max-sources", type=int, help="narrow the frozen source batch within the policy file limit; repeat this option on submit")
    preflight.add_argument("--reconcile-uncovered", action="store_true", help="explicitly include registered unchanged sources without coverage or canonical disposition; repeat this option on submit")
    preflight.add_argument(
        "--trigger",
        choices=["interactive", "scheduled", "manual", "script"],
        default="manual",
    )
    preflight.add_argument(
        "--edit-actor",
        choices=["human", "ai", "mixed", "external", "unknown"],
        default="unknown",
        help=(
            "explicit host attribution for direct edits since the last "
            "acknowledged Librarian observation"
        ),
    )
    _add_backend_arguments(preflight)

    semantic_recovery = actions.add_parser("semantic-recovery", help="preview or explicitly renew one exhausted structural correction without changing sources")
    semantic_recovery.add_argument("action", choices=["preview", "renew"])
    semantic_recovery.add_argument("--assignment-id", required=True)
    semantic_recovery.add_argument("--plan-id")
    semantic_recovery.add_argument("--actor")
    semantic_recovery.add_argument("--max-sources", type=int)
    semantic_recovery.add_argument("--reconcile-uncovered", action="store_true")

    complete = actions.add_parser(
        "complete",
        help=(
            "synchronize Review input and run one deterministic terminal "
            "doctor, lint, receipt, and no-work check"
        ),
    )
    complete.add_argument(
        "--format", choices=["text", "json", "agent-json"], default="text"
    )
    _add_backend_arguments(complete)

    garden = actions.add_parser(
        "garden",
        help=(
            "scan one bounded opportunity, or explicitly stage a managed-Wiki "
            "batch, through the ordinary review workflow"
        ),
    )
    garden.add_argument("--target", help="optional exact Wiki Markdown path")
    garden.add_argument(
        "--collection",
        help=(
            "exact managed Wiki collection ID for batch preparation; required "
            "when more than one managed Wiki collection is enabled"
        ),
    )
    garden.add_argument(
        "--intent",
        choices=["connect", "grow", "consolidate", "archive"],
        default="connect",
        help="bounded Garden intention (default: connect)",
    )
    garden.add_argument(
        "--prepare-batch",
        action="store_true",
        help=(
            "explicitly scan the complete eligible managed Wiki pool and "
            "stage the first independently reviewable child request"
        ),
    )
    garden.add_argument(
        "--next",
        action="store_true",
        help="explicitly stage the next child of a previously prepared Garden batch",
    )
    garden.add_argument(
        "--review-capacity",
        type=int,
        default=GARDEN_DEFAULT_REVIEW_CAPACITY,
        help=(
            "maximum child requests to prepare by default (default: "
            + str(GARDEN_DEFAULT_REVIEW_CAPACITY)
            + ")"
        ),
    )
    garden.add_argument(
        "--exhaustive",
        action="store_true",
        help=(
            "explicitly prepare every qualifying child request; each remains "
            "sequential and subject to the normal pending-Review limit"
        ),
    )
    garden.add_argument("--format", choices=["text", "json"], default="text")
    _add_backend_arguments(garden)

    submit = actions.add_parser(
        "submit",
        help=(
            "build and execute one canonical proposal from bounded semantic "
            "input"
        ),
    )
    semantic_source = submit.add_mutually_exclusive_group(required=True)
    submit.add_argument("--max-sources", type=int)
    submit.add_argument("--reconcile-uncovered", action="store_true")
    semantic_source.add_argument(
        "--semantic-input",
        help="vault-relative semantic proposal JSON path",
    )
    semantic_source.add_argument(
        "--stdin",
        action="store_true",
        help="read one semantic proposal JSON object from standard input",
    )
    semantic_source.add_argument(
        "--request-stdin",
        action="store_true",
        help=(
            "read a semantic_proposal plus optional memory_context envelope "
            "from standard input; intended for trusted host adapters"
        ),
    )
    submit.add_argument(
        "--prepare-only",
        action="store_true",
        help="build and validate the proposal without executing it",
    )
    submit.add_argument(
        "--trigger",
        choices=["interactive", "scheduled", "manual", "script"],
        default="manual",
    )
    submit.add_argument(
        "--format",
        choices=["text", "json", "agent-json"],
        default="text",
    )
    _add_memory_context_argument(submit)
    _add_backend_arguments(submit)

    validate = actions.add_parser("validate", help="validate a typed librarian proposal")
    validate.add_argument("--proposal", required=True, help="vault-relative proposal JSON path")
    validate.add_argument("--format", choices=["text", "json"], default="text")
    _add_memory_context_argument(validate)
    _add_backend_arguments(validate)

    apply = actions.add_parser("apply", help="stage, validate, and apply an eligible proposal")
    apply.add_argument("--proposal", required=True, help="vault-relative proposal JSON path")
    apply.add_argument("--format", choices=["text", "json"], default="text")
    _add_memory_context_argument(apply)
    _add_backend_arguments(apply)

    decide = actions.add_parser(
        "decide",
        help=(
            "record a Review decision; migration cases additionally support "
            "keep_mine, use_v2, and prepare_merge"
        ),
    )
    decide.add_argument("--case", required=True, help="stable Review case ID")
    decide.add_argument(
        "--action",
        required=True,
        choices=[
            "approve",
            "modify",
            "reject",
            "defer",
            "keep_mine",
            "use_v2",
            "prepare_merge",
        ],
    )
    decide.add_argument("--expected-revision", required=True, type=int)
    decide.add_argument("--etag", help="optional case ETag for stale-action protection")
    decide.add_argument(
        "--actor",
        default="unknown",
        help=(
            "explicit decision actor; Rail supplies human and semantic "
            "revision submission supplies librarian-agent"
        ),
    )
    feedback_source = decide.add_mutually_exclusive_group()
    feedback_source.add_argument("--feedback")
    feedback_source.add_argument(
        "--feedback-file",
        help=(
            "vault-relative UTF-8 feedback file; safer than interpolating "
            "human text into a shell command"
        ),
    )
    decide.add_argument("--rationale")
    decide.add_argument("--preserve-draft", action="store_true", help="archive exact local Review bytes before rejecting")
    decide.add_argument(
        "--contradiction-resolution",
        help="typed resolution from the current contradiction payload",
    )
    decide.add_argument(
        "--memory-preference",
        choices=["default", "skip"],
        default="default",
        help="allow normal eligibility handling or explicitly skip memory",
    )
    decide.add_argument(
        "--scope",
        choices=["current", "topic", "source_type", "vault", "global"],
        default="current",
    )
    decide.add_argument("--expires-at")
    decide.add_argument("--replacement-proposal", help="required JSON path for modify")
    decide.add_argument(
        "--merge-candidate",
        help=(
            "vault-relative UTF-8 file containing a prepared migration merge; "
            "valid only with prepare_merge"
        ),
    )
    decide.add_argument("--idempotency-key", help="stable host action key")
    decide.add_argument(
        "--format",
        choices=["text", "json", "agent-json"],
        default="text",
    )
    _add_memory_context_argument(decide)
    _add_backend_arguments(decide)

    review = actions.add_parser(
        "review",
        help="project or safely import the Obsidian Markdown Review Inbox",
    )
    review_actions = review.add_subparsers(
        dest="review_command",
        required=True,
    )
    review_project = review_actions.add_parser(
        "project",
        help="rebuild the bounded Markdown Inbox from canonical cases",
    )
    review_project.add_argument(
        "--format", choices=["text", "json"], default="text"
    )
    _add_backend_arguments(review_project)
    review_repair = review_actions.add_parser('repair', help='preserve local bytes and regenerate a damaged Review projection')
    review_repair.add_argument('--case', required=True)
    review_repair.add_argument('--confirm-plan', help='exact plan_sha256 from the repair preview')
    review_repair.add_argument('--format', choices=['text', 'json'], default='json')
    _add_backend_arguments(review_repair)
    review_sync = review_actions.add_parser(
        "sync",
        help="validate and apply allowlisted Markdown Review decisions",
    )
    review_sync.add_argument("--actor", default="obsidian")
    review_sync.add_argument(
        "--format", choices=["text", "json"], default="text"
    )
    _add_memory_context_argument(review_sync)
    _add_backend_arguments(review_sync)

    undo = actions.add_parser("undo", help="reverse an unchanged automatic promotion")
    undo.add_argument("--receipt", required=True, help="receipt ID of the automatic apply")
    undo.add_argument("--format", choices=["text", "json"], default="text")
    _add_backend_arguments(undo)

    status = actions.add_parser("status", help="show Raw, Review, Wiki, and receipt state")
    status.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    _add_backend_arguments(status)

    settings = actions.add_parser(
        "settings",
        help="validate user settings and refresh the Obsidian Home status",
    )
    settings.add_argument("--format", choices=["text", "json"], default="text")
    _add_backend_arguments(settings)

    access = actions.add_parser(
        "access",
        help="explain what Librarian policy permits for one exact note",
    )
    access_actions = access.add_subparsers(
        dest="access_command", required=True
    )
    access_check = access_actions.add_parser(
        "check",
        help=(
            "check discovery, local read, indexing, model use, advice, "
            "proposal, and apply through the shared access evaluator"
        ),
    )
    access_check.add_argument("--path", required=True)
    access_check.add_argument(
        "--intent",
        choices=["all", *EXPLAINED_INTENTS],
        default="all",
    )
    access_check.add_argument(
        "--format", choices=["text", "json"], default="text"
    )

    knowledge_index = actions.add_parser(
        "index",
        help="rebuild or query the local collection-aware knowledge index",
    )
    index_actions = knowledge_index.add_subparsers(
        dest="index_command", required=True
    )
    index_rebuild = index_actions.add_parser(
        "rebuild",
        help=(
            "refresh rebuildable local segments; disabled collections "
            "perform no scan or write"
        ),
    )
    index_rebuild.add_argument("--collection")
    index_rebuild.add_argument("--max-files", type=int, default=500)
    index_rebuild.add_argument(
        "--format", choices=["text", "json"], default="text"
    )
    index_query = index_actions.add_parser(
        "query",
        help="search current local segments with deterministic ranking",
    )
    index_query.add_argument("--query", required=True)
    index_query.add_argument("--limit", type=int, default=10)
    index_query.add_argument("--hops", type=int, choices=[0, 1, 2], default=1)
    index_query.add_argument(
        "--format", choices=["text", "json"], default="text"
    )

    adviser = actions.add_parser("adviser", help="Knowledge Adviser: bounded source/claim context, without writing human notes")
    adviser.add_argument("--request", choices=["sources", "claim"], required=True)
    adviser.add_argument("--question", required=True)
    adviser.add_argument("--path", action="append", default=[])
    adviser.add_argument("--processing", choices=["local", "model"], default="model",
                         help="Model-safe context by default; local is only for a human local terminal/UI")
    adviser.add_argument("--memory-egress", action="store_true")
    adviser.add_argument("--format", choices=["text", "json"], default="text")

    explore = actions.add_parser(
        "explore",
        help="view bounded connection advice without changing notes",
    )
    explore_actions = explore.add_subparsers(
        dest="explore_command", required=True
    )
    for action in ("list", "refresh"):
        explore_parser = explore_actions.add_parser(
            action,
            help=(
                "read current zero-call opportunities"
                if action == "list"
                else "explicitly refresh local segments, then project advice"
            ),
        )
        explore_parser.add_argument("--collection")
        explore_parser.add_argument("--limit", type=int, default=12)
        if action == "refresh":
            explore_parser.add_argument("--max-files", type=int, default=500)
        explore_parser.add_argument(
            "--format", choices=["text", "json"], default="text"
        )

    pack = actions.add_parser(
        "pack",
        help=(
            "validate a checksummed declarative expansion manifest; "
            "no executable loader or installer is available"
        ),
    )
    pack_actions = pack.add_subparsers(dest="pack_command", required=True)
    pack_inspect = pack_actions.add_parser(
        "inspect",
        help="dry-run contribution boundaries and collisions without writes",
    )
    pack_inspect.add_argument("--manifest", required=True)
    pack_inspect.add_argument(
        "--format", choices=["text", "json"], default="text"
    )

    recover = actions.add_parser(
        "recover", help="safely finish or compensate interrupted transactions"
    )
    recover_targets = recover.add_mutually_exclusive_group(required=True)
    recover_targets.add_argument("--run", help="specific interrupted run ID")
    recover_targets.add_argument(
        "--all", action="store_true", help="recover every incomplete run"
    )
    recover_targets.add_argument("--checkpoint-receipt", help="explicitly complete only an unchanged uncheckpointed held Review queue")
    recover.add_argument("--preview", action="store_true", help="read-only exact queue-checkpoint recovery preview")
    recover.add_argument("--plan-file", help="exact reviewed Library-relative JSON plan, or - for stdin")
    recover.add_argument("--plan-id", help="explicitly confirm the exact recovery preview hash")
    recover.add_argument("--format", choices=["text", "json"], default="text")
    _add_backend_arguments(recover)

    episode = actions.add_parser(
        "episode", help="render a bounded provider-neutral memory episode"
    )
    episode_actions = episode.add_subparsers(
        dest="episode_command", required=True
    )
    episode_render = episode_actions.add_parser(
        "render", help="render one eligible receipt as JSON or Markdown"
    )
    episode_render.add_argument("--receipt", required=True)
    episode_render.add_argument(
        "--format", choices=["json", "markdown"], default="json"
    )

    memory = actions.add_parser(
        "memory", help="harvest or acknowledge optional native memory work"
    )
    memory_actions = memory.add_subparsers(
        dest="memory_command", required=True
    )
    memory_check = memory_actions.add_parser(
        "check",
        help=(
            "record or report one provider-neutral read-only "
            "memory readiness result"
        ),
    )
    memory_check.add_argument(
        "--context",
        help=(
            "optional vault-relative sanitized host readiness JSON; "
            "never a provider response, credential, command, or endpoint"
        ),
    )
    memory_check.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
    )
    harvest = memory_actions.add_parser(
        "harvest", help="list eligible episodes not confirmed by a provider"
    )
    harvest.add_argument("--limit", type=int, default=20)
    harvest.add_argument(
        "--format", choices=["text", "json"], default="text"
    )
    acknowledge = memory_actions.add_parser(
        "acknowledge", help="record a provider-native retention result"
    )
    acknowledge.add_argument("--receipt", required=True)
    acknowledge.add_argument("--episode", required=True)
    acknowledge.add_argument("--status", choices=sorted(MEMORY_STATUSES), required=True)
    acknowledge.add_argument("--provider")
    acknowledge.add_argument("--provider-ref")
    acknowledge.add_argument(
        "--format", choices=["text", "json"], default="text"
    )

    knowledge = actions.add_parser(
        "knowledge",
        help="import exported provider knowledge as immutable Raw snapshots",
    )
    knowledge_actions = knowledge.add_subparsers(
        dest="knowledge_command", required=True
    )
    knowledge_import = knowledge_actions.add_parser(
        "import",
        help="validate an explicit generic or Hindsight-shaped export file",
    )
    knowledge_import.add_argument("--input", required=True, help="JSON export path")
    knowledge_import.add_argument(
        "--adapter", choices=["generic", "hindsight"], default="generic"
    )
    knowledge_import.add_argument("--dry-run", action="store_true")
    knowledge_import.add_argument(
        "--trigger", choices=["interactive", "scheduled", "manual", "script"], default="manual"
    )
    knowledge_import.add_argument(
        "--format", choices=["text", "json"], default="text"
    )
    _add_backend_arguments(knowledge_import)
    knowledge_status = knowledge_actions.add_parser(
        "status", help="show captured exports without contacting a provider"
    )
    knowledge_status.add_argument(
        "--format", choices=["text", "json"], default="text"
    )
    _add_backend_arguments(knowledge_status)

    molecular = actions.add_parser(
        "molecular",
        help="inspect or project the optional Molecular Zettelkasten",
    )
    molecular_actions = molecular.add_subparsers(
        dest="molecular_command",
        required=True,
    )
    molecular_status_parser = molecular_actions.add_parser(
        "status",
        help="report optionality and graph counts without work when disabled",
    )
    molecular_status_parser.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
    )
    molecular_project = molecular_actions.add_parser(
        "project",
        help="create missing Home, Base, and index projections when enabled",
    )
    molecular_project.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
    )
    molecular_lint = molecular_actions.add_parser(
        "lint",
        help="validate enabled v2 notes while preserving untouched v1 notes",
    )
    molecular_lint.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
    )

    adopt = actions.add_parser(
        "adopt",
        help=(
            "inspect or register an existing released v1 Wiki or Molecular "
            "folder without moving its notes"
        ),
    )
    adopt_actions = adopt.add_subparsers(
        dest="adopt_command", required=True
    )
    adopt_list = adopt_actions.add_parser(
        "list", help="list explicit collection registrations"
    )
    adopt_list.add_argument(
        "--format", choices=["text", "json"], default="text"
    )
    adopt_discover = adopt_actions.add_parser(
        "discover-molecular",
        help="find Molecular folder conventions without opening note bodies",
    )
    adopt_discover.add_argument("--scope", default=".")
    adopt_discover.add_argument(
        "--format", choices=["text", "json"], default="text"
    )
    for action in ("inspect", "register"):
        parser = adopt_actions.add_parser(
            action,
            help=(
                "preview a read-only registration"
                if action == "inspect"
                else "record an explicit non-destructive registration"
            ),
        )
        parser.add_argument(
            "--kind",
            choices=["v1-wiki", "molecular"],
            required=True,
        )
        parser.add_argument("--root", dest="source_root", default=".")
        parser.add_argument(
            "--enable-creation",
            action="store_true",
            help=(
                "also confirm user-initiated Obsidian creation inside a "
                "selected Molecular root"
            ),
        )
        parser.add_argument(
            "--format", choices=["text", "json"], default="text"
        )
    adopt_remove = adopt_actions.add_parser(
        "deregister",
        help="remove only a hidden registration; never delete its notes",
    )
    adopt_remove.add_argument("--registration-id", required=True)
    adopt_remove.add_argument(
        "--format", choices=["text", "json"], default="text"
    )

    learning = actions.add_parser(
        "learning",
        help="inspect or manage reusable receipt-backed librarian guidance",
    )
    learning_actions = learning.add_subparsers(
        dest="learning_command",
        required=True,
    )
    learning_list = learning_actions.add_parser(
        "list",
        help="rebuild reusable guidance from decisions and receipts",
    )
    learning_list.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
    )
    _add_backend_arguments(learning_list)
    learning_manage = learning_actions.add_parser(
        "manage",
        help="expire, forget, or supersede reusable guidance",
    )
    learning_manage.add_argument("--decision", required=True)
    learning_manage.add_argument(
        "--action",
        required=True,
        choices=["expire", "forget", "supersede"],
    )
    learning_manage.add_argument("--replacement-decision")
    learning_manage.add_argument("--actor", default="human")
    learning_manage.add_argument("--rationale")
    learning_manage.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
    )
    _add_backend_arguments(learning_manage)
    learning_propose = learning_actions.add_parser(
        "propose",
        help=(
            "create a Review case for a replay-backed policy or skill "
            "candidate without activating it"
        ),
    )
    learning_propose.add_argument(
        "--candidate",
        required=True,
        help="vault-relative learning candidate JSON path",
    )
    learning_propose.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
    )
    _add_backend_arguments(learning_propose)
    learning_activate = learning_actions.add_parser(
        "activate",
        help=(
            "explicitly activate an unchanged Review candidate after "
            "frozen replay and authority checks"
        ),
    )
    learning_activate.add_argument("--case", required=True)
    learning_activate.add_argument(
        "--expected-revision",
        required=True,
        type=int,
    )
    learning_activate.add_argument("--etag")
    learning_activate.add_argument("--actor", default="human")
    learning_activate.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
    )
    _add_backend_arguments(learning_activate)
    learning_ack = learning_actions.add_parser(
        "acknowledge",
        help="record a provider-native forget or invalidation result",
    )
    learning_ack.add_argument("--receipt", required=True)
    learning_ack.add_argument(
        "--status",
        required=True,
        choices=["confirmed", "failed", "unsupported"],
    )
    learning_ack.add_argument("--provider")
    learning_ack.add_argument("--provider-ref")
    learning_ack.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
    )
    _add_backend_arguments(learning_ack)

    upgrade = actions.add_parser(
        "upgrade", help="plan or apply a declared non-destructive kit update"
    )
    upgrade.add_argument(
        "--source",
        help="v2 expansion root; defaults to the repository containing this command",
    )
    upgrade_action = upgrade.add_mutually_exclusive_group(required=True)
    upgrade_action.add_argument("--dry-run", action="store_true")
    upgrade_action.add_argument("--apply", action="store_true")
    upgrade_action.add_argument(
        "--rollback",
        metavar="UPGRADE_ID",
        help="safely compensate one previously applied upgrade",
    )
    upgrade.add_argument("--plan-sha256", help="require the exact executable preview identity before apply")
    upgrade.add_argument("--format", choices=["text", "json"], default="text")

    update = actions.add_parser(
        "update", help="use the shared verified product-update service"
    )
    update_actions = update.add_subparsers(dest="update_command", required=True)
    for name, help_text in (
        ("status", "show restart-safe product-update state"),
        ("check", "verify the stable signed channel"),
        ("authorize", "authorize, download, verify, and stage the checked release"),
        ("stage", "authorize, download, verify, and stage the checked release"),
        ("stage-local", "verify and stage a selected ZIP against the checked release"),
        ("cancel", "cancel an in-process authorization without retaining a grant"),
        ("preview", "freeze the exact upgrade plan and prepare collision Review"),
        ("install", "explicitly install the approved frozen plan"),
        ("rollback", "roll back the last receipt-backed product update"),
        ("snapshots", "list known restorable vault snapshots"),
        ("restore", "restore a snapshot to a new vault copy"),
        ("resume", "clear the rejected-release hold explicitly"),
    ):
        action_parser = update_actions.add_parser(name, help=help_text)
        action_parser.add_argument(
            "--format", choices=["text", "json"], default="text"
        )
    update_actions.choices["install"].add_argument(
        "--skip-vault-snapshot",
        action="store_true",
        help="install without the default-recommended pre-install vault snapshot",
    )
    update_actions.choices["stage-local"].add_argument(
        "--package",
        type=Path,
        required=True,
        help="member-provided signed release ZIP",
    )
    update_actions.choices["install"].add_argument(
        "--snapshot-directory",
        type=Path,
        help="outside-vault directory for the pre-install snapshot",
    )
    restore_source = update_actions.choices["restore"].add_mutually_exclusive_group(
        required=True
    )
    restore_source.add_argument("--snapshot-id")
    restore_source.add_argument("--snapshot", type=Path)
    update_actions.choices["restore"].add_argument("--destination", type=Path)

    expansions = actions.add_parser(
        "expansions",
        help="inspect or set up the included Librarian through the shared expansion lifecycle",
    )
    expansion_actions = expansions.add_subparsers(
        dest="expansion_command", required=True
    )
    for name, help_text in (
        ("status", "show the Librarian profile, compatibility, health, and available actions"),
        ("preview", "preview the exact Hermes profile operation without changing it"),
        ("apply", "apply one exact preview after explicit plan-ID consent"),
        ("rollback-preview", "preview receipt-backed Librarian rollback"),
        ("rollback", "apply one exact rollback preview after explicit consent"),
    ):
        action_parser = expansion_actions.add_parser(name, help=help_text)
        action_parser.add_argument("--format", choices=["text", "json"], default="text")
    expansion_actions.choices["preview"].add_argument(
        "--action",
        choices=["install", "update", "repair", "adopt"],
        default="install",
    )
    expansion_actions.choices["apply"].add_argument(
        "--action",
        choices=["install", "update", "repair", "adopt"],
        help="repeat the previewed action; required for explicit unmanaged-profile adoption",
    )
    expansion_actions.choices["apply"].add_argument("--plan-id", required=True)
    expansion_actions.choices["rollback"].add_argument("--plan-id", required=True)

    molecular_upgrade = actions.add_parser(
        "molecular-upgrade",
        help=(
            "inspect or optionally add Molecular Zettelkasten v2 compatibility "
            "to a confirmed v1 collection"
        ),
    )
    molecular_upgrade.add_argument(
        "--source",
        required=True,
        help="trusted public Molecular Zettelkasten v2 kit root",
    )
    molecular_upgrade.add_argument(
        "--scope-root",
        default=".",
        help="confirmed Molecular v1 root inside this vault",
    )
    molecular_upgrade.add_argument(
        "--asset",
        action="append",
        default=[],
        help="optional v2 asset path to overlay; repeat for each selected asset",
    )
    molecular_upgrade.add_argument(
        "--assets-only",
        action="store_true",
        help="skip the optional additive Zettelkasten property patch",
    )
    molecular_upgrade_action = molecular_upgrade.add_mutually_exclusive_group(
        required=True
    )
    molecular_upgrade_action.add_argument("--dry-run", action="store_true")
    molecular_upgrade_action.add_argument("--apply", action="store_true")
    molecular_upgrade_action.add_argument(
        "--rollback",
        metavar="UPGRADE_ID",
        help="safely compensate one applied Molecular profile upgrade",
    )
    molecular_upgrade.add_argument(
        "--format", choices=["text", "json"], default="text"
    )


def _add_backend_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--backend",
        choices=["auto", "filesystem", "obsidian-cli"],
        default=None,
        help="vault-access capability; auto defaults to the contained filesystem backend",
    )
    parser.add_argument(
        "--safe-wrapper",
        help="path to obsidian-safe; required for explicit Obsidian CLI access",
    )


def _add_memory_context_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--memory-context",
        help=(
            "vault-relative JSON capability/recall declaration; recalled bodies "
            "are scanned then excluded from receipts"
        ),
    )


def _memory_context(
    root: Path,
    args: argparse.Namespace,
) -> tuple:
    rel = getattr(args, "memory_context", None)
    if not rel:
        return None, []
    payload = load_json(resolve_relative(root, rel))
    return prepare_memory_context(root, payload)


def _proposal_run_contract(
    root: Path,
    proposal: Dict[str, Any],
) -> Dict[str, Any]:
    source_refs = [
        item
        for item in proposal.get("source_refs", [])
        if isinstance(item, str)
    ]
    targets = [
        change.get("path")
        for change in proposal.get("changes", [])
        if isinstance(change, dict)
        and isinstance(change.get("path"), str)
    ]
    target_revisions = {
        item.get("path"): item.get("sha256")
        for item in proposal.get("base_targets", [])
        if isinstance(item, dict)
        and isinstance(item.get("path"), str)
    }
    source_index = source_index_path(root)
    return {
        "scope": {
            "eligible_inputs": sorted(
                set(
                    source_refs
                    + [
                        "Schema/**",
                        "Wiki/catalog.jsonl",
                        "Wiki/index.md",
                        "Wiki/log.md",
                    ]
                )
            ),
            "explicit_exclusions": [
                "paths outside the vault root",
                "policy-restricted paths and sources",
                "Raw bodies in receipts, events, support bundles, or memory episodes",
            ],
            "targets": sorted(set(targets)),
        },
        "revisions": {
            "policy": POLICY_VERSION,
            "schema": SCHEMA_VERSION,
            "source_index_sha256": (
                content_sha256(source_index.read_bytes())
                if source_index.is_file()
                else None
            ),
            "targets": target_revisions,
        },
        "host_context": {
            "proposal_run_id": proposal.get("run_id"),
            "proposal_agent": proposal.get("agent", {}),
            "usage": proposal.get("model_usage"),
            "usage_measurement": proposal.get("usage_measurement"),
            "context_budget": proposal.get("context_budget"),
            "model_egress": proposal.get("model_egress"),
        },
    }


def _semantic_input(root: Path, args: argparse.Namespace) -> Dict[str, Any]:
    if args.stdin or args.request_stdin:
        raw = sys.stdin.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError("semantic proposal input exceeds 2 MB")
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError("semantic proposal input must be a JSON object")
        if args.request_stdin:
            if not (
                set(payload) <= {"semantic_proposal", "memory_context"}
                and "semantic_proposal" in payload
                and isinstance(payload["semantic_proposal"], dict)
            ):
                raise ValueError(
                    "semantic request must contain semantic_proposal and may "
                    "contain memory_context"
                )
            memory_payload = payload.get("memory_context")
            if memory_payload is not None:
                memory_context, _ = prepare_memory_context(
                    root,
                    memory_payload,
                )
                memory_rel = (
                    f"{RUNTIME_DIR}/semantic-memory-contexts/"
                    f"{content_sha256(memory_context)}.json"
                )
                atomic_write_json(
                    resolve_relative(root, memory_rel),
                    memory_context,
                )
                args.memory_context = memory_rel
            return payload["semantic_proposal"]
        return payload
    return load_json(resolve_relative(root, args.semantic_input))


def _compact_submit_result(
    proposal: Dict[str, Any],
    result: Dict[str, Any],
) -> Dict[str, Any]:
    receipt = result.get("receipt") or {}
    validation = result.get("validation") or {}
    case = result.get("case") or {}
    verdict = receipt.get("verdict")
    outcome = {
        "pass": "promoted",
        "held": "queued_for_review",
        "failed": "failed",
    }.get(verdict, "replayed" if result.get("idempotent_replay") else "unknown")
    return {
        "outcome": outcome,
        "proposal_id": proposal["proposal_id"],
        "target": proposal["changes"][0]["path"],
        "validation": {
            "valid": validation.get("valid"),
            "auto_eligible": validation.get("auto_eligible"),
            "reason_codes": validation.get(
                "reason_codes",
                receipt.get("reason_codes", []),
            ),
            "issue_count": len(validation.get("issues", [])),
        },
        "case": (
            {
                "case_id": case.get("case_id"),
                "case_type": case.get("case_type"),
                "status": case.get("status"),
                "case_revision": case.get("case_revision"),
            }
            if case
            else None
        ),
        "review": review_card(case, proposal) if case else None,
        "review_lane": classify_review_lane(case, proposal) if case else None,
        "confirmation": result.get("confirmation"),
        "receipt": {
            "receipt_id": receipt.get("receipt_id"),
            "verdict": verdict,
            "reason_codes": receipt.get("reason_codes", []),
            "affected_paths": receipt.get("affected_paths", []),
            "usage_context": receipt.get("usage_context") or {
                "measurement": {
                    "source": "not_reported",
                    "assignment_estimate_is_total_provider_usage": False,
                }
            },
        },
        "checkpoint_phase": (
            (result.get("checkpoint") or {}).get("phase")
            or (
                None if result.get("error")
                else (receipt.get("transaction") or {}).get("phase")
            )
        ),
        "recovery": result.get("recovery"),
        "idempotent_replay": bool(result.get("idempotent_replay")),
        "error": result.get("error"),
    }


def _source_coverage_summary(records: Any) -> Dict[str, Any]:
    counts: Dict[str, int] = {}
    if isinstance(records, list):
        for item in records:
            if not isinstance(item, dict):
                continue
            status = item.get("status")
            if isinstance(status, str):
                counts[status] = counts.get(status, 0) + 1
    return {"total": sum(counts.values()), "counts": counts}


def _knowledge_coverage_summary(records: Any) -> Dict[str, Any]:
    dispositions: Dict[str, int] = {}
    types: Dict[str, int] = {}
    if isinstance(records, list):
        for item in records:
            if not isinstance(item, dict):
                continue
            disposition = item.get("disposition")
            candidate_type = item.get("candidate_type")
            if isinstance(disposition, str):
                dispositions[disposition] = dispositions.get(disposition, 0) + 1
            if isinstance(candidate_type, str):
                types[candidate_type] = types.get(candidate_type, 0) + 1
    return {
        "total": sum(dispositions.values()),
        "dispositions": dispositions,
        "types": types,
    }


def _semantic_model_egress(
    root: Path,
    policy: Dict[str, Any],
    assignment: Dict[str, Any],
    semantic: Dict[str, Any],
) -> Dict[str, Any]:
    attestation = semantic.get("model_egress_attestation")
    sent_paths = (
        attestation.get("sent_paths")
        if isinstance(attestation, dict)
        else None
    )
    requested = assignment.get("read_paths", [])
    return model_egress_evidence(
        root,
        policy["knowledge_systems"],
        requested,
        requested_paths=requested,
        host_sent_paths=sent_paths,
        external_model_processing=policy.get("privacy", {}).get(
            "external_model_processing", "allow"
        ),
    )


def _review_batch_summary(results: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    held = [item for item in results if item.get("case") and item.get("review")]
    if len(held) < 2:
        return None
    standard = [
        item
        for item in held
        if item.get("review_lane") == "standard"
    ]
    return {
        "question": f"{len(held)} proposals are ready. How would you like to review them?",
        "choices": [
            {
                "id": "approve_routine",
                "label": "Approve standard",
                "description": (
                    f"Apply {len(standard)} unflagged new foundational proposal"
                    f"{'s' if len(standard) != 1 else ''} through their existing "
                    "revision-checked decisions. Contextual and Exception work stays held."
                ),
                "enabled": bool(standard),
            },
            {
                "id": "review_individually",
                "label": "Review individually",
                "description": "Show each exact proposal before deciding.",
                "enabled": True,
            },
            {
                "id": "review_later",
                "label": "Later",
                "description": "Leave every proposal safely in Review.",
                "enabled": True,
            },
            {
                "id": "open_obsidian",
                "label": "Open in Obsidian",
                "description": "Use the synchronized flat Review notes.",
                "enabled": True,
            },
        ],
        "cases": [
            {
                "case_id": item["case"]["case_id"],
                "case_revision": item["case"]["case_revision"],
                "proposal_id": item["proposal_id"],
                "title": item["review"]["title"],
                "review_lane": item.get("review_lane"),
                "standard": item in standard,
                "routine": item in standard,
            }
            for item in held
        ],
    }


def _reason_messages(root: Path, codes: List[str]) -> List[Dict[str, str]]:
    registry = load_json(root / "Schema" / "librarian-reason-codes.json")["codes"]
    return [
        {
            "code": code,
            "severity": registry.get(code, {}).get("severity", "info"),
            "message": registry.get(code, {}).get("message", code),
        }
        for code in codes
    ]


def doctor_report(
    root: Path,
    requested_backend: str = "auto",
    safe_wrapper: str | None = None,
) -> Dict[str, Any]:
    layout = layout_report(root) if layout_bootstrap_available(root) else None
    if layout is not None and not layout["core_ready"]:
        return {
            "ok": False,
            "active_backend": None,
            "capabilities": {},
            "checks": {
                "layout": {
                    "ok": False,
                    "issues": [
                        item
                        for item in layout["components"]
                        if item["required"] and item["status"] != "healthy"
                    ],
                    "recovery_command": layout["recovery_command"],
                }
            },
        }
    from .organization import pending_organization
    pending = pending_organization(root)
    contract_issues = validate_contract_bundle(root)
    capabilities = capability_profile(root, requested_backend, safe_wrapper)
    required = ["Raw", "Wiki", "Schema", "scripts"]
    missing = [path for path in required if not (root / path).is_dir()]
    incomplete = sorted(
        checkpoint["run_id"]
        for checkpoint in incomplete_transactions(root)
    )
    settings = settings_report(root)
    effective_policy = load_effective_policy(root)
    readiness = memory_readiness(root)
    checks = {
        **({"layout": {"ok": True, **layout}} if layout is not None else {}),
        "contracts": {"ok": not contract_issues, "issues": contract_issues},
        "folders": {"ok": not missing, "missing": missing},
        "filesystem_backend": {
            "ok": capabilities["filesystem"]["available"],
            **capabilities["filesystem"],
        },
        "obsidian_cli": {
            "ok": capabilities["obsidian_cli"]["available"]
            and capabilities["obsidian_cli"]["target_reachable"] is not False,
            **capabilities["obsidian_cli"],
        },
        "backend_selection": {"ok": capabilities["selection_ok"]},
        "incomplete_runs": {"ok": not incomplete and not pending, "run_ids": incomplete, "organization": pending},
        "settings": {
            "ok": True,
            "valid": settings["valid"],
            "warning": not settings["valid"],
            "issues": settings["issues"],
            "ignored": settings["ignored"],
        },
        "knowledge_access": {
            "ok": True,
            "evaluator": "shared-knowledge-policy",
            "policy_hash": effective_policy["knowledge_systems"][
                "policy_hash"
            ],
            "collection_count": len(
                effective_policy["knowledge_systems"].get("collections", [])
            ),
            "external_model_processing": effective_policy.get(
                "privacy", {}
            ).get("external_model_processing", "allow"),
            "guarantee_scope": (
                "Agentic Librarian operations only; exact path decisions use "
                "the same evaluator as access check, Rail, proposal, and apply."
            ),
        },
        "memory_readiness": {
            "ok": True,
            "warning": readiness["status"]
            in {"degraded", "unavailable"},
            **readiness,
        },
    }
    return {
        "ok": all(
            detail["ok"]
            for name, detail in checks.items()
            if name != "obsidian_cli" or capabilities["obsidian_cli"]["required"]
        ),
        "active_backend": capabilities["active_backend"],
        "capabilities": capabilities,
        "checks": checks,
    }


def _receipt_integrity_report(root: Path) -> Dict[str, Any]:
    issues = []
    receipts = load_receipts(root)
    for receipt_id, receipt in receipts.items():
        expected = receipt.get("content_sha256")
        actual = content_sha256(
            {key: value for key, value in receipt.items() if key != "content_sha256"}
        )
        if receipt_id != receipt.get("receipt_id"):
            issues.append(f"receipt key mismatch: {receipt_id}")
        if expected != actual:
            issues.append(f"receipt hash mismatch: {receipt_id}")
        phase = (receipt.get("transaction") or {}).get("phase")
        if phase not in {"finalized", "committed", "compensated"}:
            issues.append(f"receipt transaction is not terminal: {receipt_id}")
    return {
        "ok": not issues,
        "count": len(receipts),
        "issues": issues,
    }


def _completion_subprocess(
    root: Path,
    arguments: List[str],
) -> Dict[str, Any]:
    completed = subprocess.run(
        [
            sys.executable,
            str(root / "scripts" / "librarian_tool.py"),
            "--root",
            str(root),
            *arguments,
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        payload: Any = json.loads(completed.stdout)
    except json.JSONDecodeError:
        payload = completed.stdout.strip()[:2000]
    return {
        "ok": completed.returncode == 0,
        "exit_code": completed.returncode,
        "result": payload,
        "diagnostic": completed.stderr.strip()[:2000] or None,
    }


def _completion_maintenance_check(
    root: Path,
    command: str,
) -> Dict[str, Any]:
    completed = subprocess.run(
        [
            sys.executable,
            str(root / "scripts" / "wiki_tool.py"),
            "--root",
            str(root),
            command,
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    return {
        "ok": completed.returncode == 0,
        "exit_code": completed.returncode,
        "summary": completed.stdout.strip()[:4000],
        "diagnostic": completed.stderr.strip()[:2000] or None,
    }


def completion_report(
    root: Path,
    *,
    requested_backend: str = "auto",
) -> Dict[str, Any]:
    """Finish deterministic housekeeping and verify the terminal state once."""

    review_sync = _completion_subprocess(
        root,
        # Review decisions originate in the human-facing Obsidian surface. The
        # agent may invoke this deterministic synchronizer, but it must not
        # claim authorship of the person's decision.
        ["review", "sync", "--actor", "obsidian", "--format", "json"],
    )
    doctor = doctor_report(root, requested_backend=requested_backend)
    wiki_lint = _completion_maintenance_check(root, "lint")
    source_lint = _completion_maintenance_check(root, "source-lint")
    receipts = _receipt_integrity_report(root)
    unresolved_cases = [
        {
            "case_id": case.get("case_id"),
            "status": case.get("status"),
        }
        for case in list_cases(root)
        if case.get("status") != "resolved"
    ]
    review_cases = {
        "ok": not unresolved_cases,
        "count": len(unresolved_cases),
        "cases": unresolved_cases,
    }
    preflight = run_preflight(
        root,
        trigger="script",
        backend=(doctor.get("active_backend") or "filesystem"),
    )
    checks_ok = bool(
        review_sync["ok"]
        and review_cases["ok"]
        and doctor["ok"]
        and wiki_lint["ok"]
        and source_lint["ok"]
        and receipts["ok"]
    )
    outcome = (
        "complete"
        if checks_ok and preflight["verdict"] == "no_work"
        else "action_required"
    )
    return {
        "outcome": outcome,
        "ok": outcome == "complete",
        "model_calls": 0,
        "memory_calls": 0,
        "review_sync": review_sync,
        "review_cases": review_cases,
        "doctor": doctor,
        "wiki_lint": wiki_lint,
        "source_lint": source_lint,
        "receipts": receipts,
        "final_preflight": {
            key: preflight.get(key)
            for key in (
                "preflight_id",
                "verdict",
                "reason_codes",
                "model_calls",
                "memory_calls",
            )
        },
    }


def _persist_agent_output(
    root: Path,
    name: str,
    payload: Dict[str, Any],
) -> str:
    rel = f"{RUNTIME_DIR}/agent-output/{name}.json"
    atomic_write_json(resolve_relative(root, rel), payload)
    return rel


def _print_json_payload(payload: Any, *, compact: bool = False) -> None:
    """Emit machine transport without spending context on indentation."""

    options: Dict[str, Any] = {
        "ensure_ascii": False,
        "sort_keys": True,
    }
    if compact:
        options["separators"] = (",", ":")
    else:
        options["indent"] = 2
    print(json.dumps(payload, **options))


def _agent_preflight_output(root: Path, output: Dict[str, Any]) -> Dict[str, Any]:
    if output["verdict"] == "blocked":
        # A blocked runtime layout must not write its transport payload through
        # the same unsafe scratch tree. Its bounded diagnostics fit inline.
        return output
    full_ref = _persist_agent_output(
        root,
        f"preflight-{output['preflight_id']}",
        output,
    )
    compact = {
        key: output.get(key)
        for key in (
            "preflight_id",
            "checked_at",
            "verdict",
            "reason_codes",
            "input_fingerprint",
            "changes",
            "model_calls",
            "memory_calls",
        )
    }
    compact["full_result_ref"] = full_ref
    contract = output.get("work_contract")
    if not isinstance(contract, dict):
        compact["work_contract"] = contract
        return compact
    semantic = contract.get("semantic") or {}
    assignments = []
    assignment_fields = (
        "assignment_id",
        "builder_mode",
        "source_state",
        "source_refs",
        "source_records",
        "read_paths",
        "candidate_existing_paths",
        "relevant_context_paths",
        "context_candidates",
        "expandable_context_paths",
        "expandable_evidence_refs",
        "required_entity_candidates",
        "allowed_actions",
        "max_pages",
        "target",
        "operation",
        "review_case_id",
        "review_case_revision",
        "review_feedback",
        "revision_base",
        "research_package",
        "editorial_profile",
        "template_contracts",
        "applicable_guidance",
        "context_budget",
        "reason_codes",
    )
    for assignment_index, assignment in enumerate(
        semantic.get("assignments", [])
    ):
        item = {
            key: assignment.get(key)
            for key in assignment_fields
            if assignment.get(key) is not None
        }
        canonical_submission = dict(assignment.get("submission") or {})
        stub = canonical_submission.get("semantic_stub") or {}
        related_paths = list(assignment.get("relevant_context_paths", []))
        topic_paths = [
            path for path in related_paths if path.startswith("Wiki/Topics/")
        ]
        submission = {
            "semantic_stub": stub,
            "fill_blank_fields_only": True,
            "semantic_contract": {
                "disposition": "propose_pages|no_page",
                "epistemic_outcome": (
                    "supported|supported_with_scope|needs_review|abstain"
                ),
                "scope_limits_rule": (
                    "non-empty only for supported_with_scope; otherwise []"
                ),
                "context_decision": "used|relate|declined",
                "context_decision_rule": (
                    "used/relate paths must be opened and included in "
                    "consulted_context_paths; unopened candidates are declined"
                ),
                "uncertainty_stub": {
                    "category": (
                        "evidence_gap|ambiguity|temporal|scope|terminology|"
                        "source_quality|other"
                    ),
                    "statement": "",
                    "material": False,
                    "source_refs": [],
                    "affected_paths": [],
                    "resolution": {
                        "action": (
                            "use_allowed_context|request_source|"
                            "request_human_decision|cannot_resolve"
                        ),
                        "resolved": False,
                        "rationale": "",
                        "context_paths": [],
                    },
                },
                "uncertainty_resolution_rule": (
                    "Only use_allowed_context can set resolved=true, with a "
                    "consulted context_path; all other actions require false."
                ),
            },
            "page_contract": {
                "maximum": int(assignment.get("max_pages", 5)),
                "actions": list(assignment.get("allowed_actions", [])),
                "create_types": [
                    "concept",
                    "entity",
                    "topic",
                    "comparison",
                    "project",
                    "guide",
                ],
                "update_paths": list(
                    assignment.get("candidate_existing_paths", [])
                ),
                "related_paths": related_paths,
                "related_page_titles_rule": (
                    "Same-batch create titles only; put existing Wiki pages "
                    "in related_paths; updates normally use []."
                ),
                "topic_paths": topic_paths,
                "evidence_sources": list(assignment.get("source_refs", [])),
                "update_rule": (
                    "section_updates append by default; mode=replace requires "
                    "replacement_reason; full-page rewrites also require "
                    "update_scope=full_rewrite and full_rewrite_reason"
                ),
            },
            "page_stub": {
                "action": "",
                "note_type": "",
                "title": "",
                "existing_path": "update only",
                "rationale": "",
                "summary": "create only",
                "sections": [
                    {"heading": "create only", "markdown": ""}
                ],
                "section_updates": [
                    {
                        "heading": "update only",
                        "markdown": "",
                        "mode": "append|replace",
                        "replacement_reason": "required only for replace",
                    }
                ],
                "related_paths": [],
                "related_page_titles": [],
                "topics": [],
                "evidence_anchors": [
                    {"source_ref": "", "anchor": "exact excerpt"}
                ],
            },
            "diagnostic_schema_ref": {
                "path": full_ref,
                "json_pointer": (
                    "/work_contract/semantic/assignments/"
                    + str(assignment_index)
                    + "/submission/response_schema"
                ),
                "open_only_after_validation_error": True,
            },
        }
        if assignment.get("builder_mode") == "semantic_batch_plan":
            submission["batch_stubs"] = {
                "knowledge_candidate": {
                    "label": "",
                    "candidate_type": (
                        "concept|entity|topic|relationship|synthesis"
                    ),
                    "significance": "central_to_source|recurring_across_sources",
                    "evidence_source_refs": [],
                    "disposition": (
                        "proposed_page|covered_by_page|deferred"
                    ),
                    "disposition_rule": (
                        "Map each pages[] item to one proposed_page candidate. "
                        "covered_by_page is an extra absorbed candidate; "
                        "deferred omits page_title."
                    ),
                    "page_title": (
                        "include only for proposed_page or covered_by_page; "
                        "omit for deferred"
                    ),
                    "entity_kind": (
                        "entity candidates only: agent|person|organization|"
                        "project|product|tool|model|standard|place|other"
                    ),
                    "attribution_roles": (
                        "entity candidates only: copy all roles from the "
                        "matching required_entity_candidate"
                    ),
                    "rationale": "",
                },
                "candidate_page_type_rule": (
                    "concept=Concept; entity=Entity; topic=Topic; "
                    "synthesis=Guide/Comparison/Project; "
                    "relationship=covered/deferred."
                ),
                "required_entity_rule": (
                    "Account for every required_entity_candidate, even when "
                    "deferred: copy its label, all source_refs into "
                    "evidence_source_refs, all roles into attribution_roles, "
                    "and entity_kind_hint into entity_kind. Attribution alone "
                    "does not require a page."
                ),
                "source_coverage": {
                    "source_ref": "",
                    "status": (
                        "supports_page|duplicate|deferred|out_of_scope"
                    ),
                    "rationale": "",
                },
            }
        item["submission"] = submission
        assignments.append(item)
    compact["work_contract"] = {
        key: value
        for key, value in contract.items()
        if key != "semantic"
    }
    compact["work_contract"]["semantic"] = {
        key: value
        for key, value in semantic.items()
        if key != "assignments"
    }
    compact["work_contract"]["semantic"]["assignments"] = assignments
    return compact


def _agent_submit_output(root: Path, output: Dict[str, Any]) -> Dict[str, Any]:
    ref_seed = str(output.get("preflight_id") or content_sha256(output)[:24])
    full_ref = _persist_agent_output(
        root,
        f"submit-{ref_seed}-{content_sha256(output)[:12]}",
        output,
    )

    def compact_item(item: Dict[str, Any]) -> Dict[str, Any]:
        review = item.get("review") or {}
        attention = review.get("attention") or {}
        compact_item_payload = {
            key: item.get(key)
            for key in (
                "outcome",
                "proposal_id",
                "target",
                "validation",
                "case",
                "review_lane",
                "confirmation",
                "receipt",
                "diagnostic",
            )
            if item.get(key) is not None
        }
        compact_item_payload["review_summary"] = (
            {
                "title": review.get("title"),
                "question": review.get("question"),
                "attention": attention.get("headline"),
            }
            if review
            else None
        )
        return compact_item_payload

    compact = {
        key: output.get(key)
        for key in (
            "preflight_id",
            "work_contract_id",
            "outcome",
            "proposal_count",
            "source_coverage",
            "knowledge_coverage",
            "source_disposition",
            "progress",
        )
        if output.get(key) is not None
    }
    if isinstance(output.get("proposals"), list):
        compact["proposals"] = [compact_item(item) for item in output["proposals"]]
    else:
        compact.update(compact_item(output))
    review_queued = output.get("outcome") == "queued_for_review" or any(
        isinstance(item, dict) and item.get("outcome") == "queued_for_review"
        for item in output.get("proposals", [])
    )
    if review_queued:
        compact["agent_turn_terminal"] = True
        compact["next_action"] = "await_human_review"
    compact["full_result_ref"] = full_ref
    return compact


def _agent_decision_output(root: Path, output: Dict[str, Any]) -> Dict[str, Any]:
    decision = output.get("decision") or {}
    case = output.get("case") or {}
    receipt = output.get("receipt") or {}
    full_ref = _persist_agent_output(
        root,
        f"decision-{decision.get('decision_id') or content_sha256(output)[:24]}",
        output,
    )
    return {
        "error": output.get("error"),
        "stale": output.get("stale", False),
        "case": {
            key: case.get(key)
            for key in ("case_id", "status", "case_revision", "etag")
        }
        if case
        else None,
        "decision": {
            key: decision.get(key)
            for key in (
                "decision_id",
                "action",
                "actor",
                "actor_type",
                "actor_role",
            )
        }
        if decision
        else None,
        "confirmation": output.get("confirmation"),
        "receipt": {
            key: receipt.get(key)
            for key in ("receipt_id", "verdict", "reason_codes")
        }
        if receipt
        else None,
        "full_result_ref": full_ref,
    }


def _print_doctor(report: Dict[str, Any]) -> None:
    for name, detail in report["checks"].items():
        status = "warn" if detail.get("warning") else "ok" if detail["ok"] else (
            "optional"
            if name == "obsidian_cli" and not detail.get("required")
            else "fail"
        )
        print(f"[{status}] {name}")
        for issue in detail.get("issues", []):
            print(f"  - {issue}")
        for missing in detail.get("missing", []):
            print(f"  - missing: {missing}")
        for run_id in detail.get("run_ids", []):
            print(f"  - incomplete: {run_id}")
        if name == "memory_readiness":
            print(
                f"  - {detail.get('provider') or 'none'}: "
                f"{detail.get('status')} "
                f"({detail.get('check_scope')})"
            )
    print(f"active_backend={report['active_backend']}")


def _print_scan(root: Path, payload: Dict[str, Any], receipt: Dict[str, Any]) -> None:
    counts = payload["counts"]
    print(
        " ".join(
            [
                f"new={counts.get('new', 0)}",
                f"new_version={counts.get('new_version', 0)}",
                f"drift={counts.get('drift', 0)}",
                f"removed={counts.get('removed', 0)}",
                f"unchanged={counts.get('unchanged', 0)}",
            ]
        )
    )
    for reason in _reason_messages(root, payload["reason_codes"]):
        print(f"[{reason['severity']}] {reason['code']} - {reason['message']}")
    print(f"verdict={receipt['verdict']}")
    print(f"receipt_id={receipt['receipt_id']}")


def _print_status(payload: Dict[str, Any]) -> None:
    layers = payload["layers"]
    print(
        f"Raw/Bronze={layers['raw']['count']} "
        f"Review/Silver={layers['review']['count']} "
        f"Wiki/Gold={layers['wiki']['count']}"
    )
    waiting = payload["review"]["by_status"]
    if waiting:
        print("review=" + " ".join(f"{key}:{value}" for key, value in sorted(waiting.items())))
    print(f"receipts={payload['receipts']['count']}")
    verification = payload.get("verification", {}).get("counts", {})
    if verification:
        print(
            "verification="
            + " ".join(
                f"{key}:{verification.get(key, 0)}"
                for key in ("current", "stale", "legacy", "unverified")
            )
        )


def _case_type(reason_codes: List[str]) -> str:
    if "CONFLICT_DETECTED" in reason_codes:
        return "contradiction"
    if "UPGRADE_COLLISION" in reason_codes:
        return "upgrade_collision"
    if "DESTRUCTIVE_CHANGE" in reason_codes:
        return "destructive_change"
    if "POLICY_SCOPE_EXCEEDED" in reason_codes:
        return "policy_hold"
    return "proposal"


def _proposal_case_type(
    proposal: Dict[str, Any],
    reason_codes: List[str],
) -> str:
    if proposal.get("review_domain") != "molecular_zettelkasten":
        return _case_type(reason_codes)
    note_type = str(
        (proposal.get("molecular") or {}).get("note_type", "")
    ).lower()
    return {
        "atom": "molecular_atom",
        "molecule": "molecular_molecule",
        "alloy": "molecular_alloy",
    }.get(note_type, "molecular_connection")


def _log_terminal_or_finalize(
    root: Path,
    recorder: RunRecorder,
    verdict: str,
    reason_codes: List[str],
    summary: str,
    case_id: str | None = None,
    terminal_state: str | None = None,
    operation: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    try:
        receipt, _ = apply_logged_operation(
            root,
            recorder,
            verdict,
            reason_codes,
            summary,
            case_id=case_id,
            terminal_state=terminal_state,
            operation=operation,
        )
        return receipt
    except GitCheckpointError:
        return recorder.finalize(
            verdict,
            reason_codes,
            case_id=case_id,
            terminal_state=terminal_state,
            operation=operation,
        )


def _hold_validation(
    root: Path,
    recorder: RunRecorder,
    validation: Dict[str, Any],
) -> Dict[str, Any] | None:
    proposal = validation["proposal"]
    first_change = proposal["changes"][0]
    evidence = [
        {
            "source": item.get("source_ref"),
            "anchor": item.get("anchor"),
            **(
                {"evidence_id": item["evidence_id"]}
                if item.get("evidence_id")
                else {}
            ),
            **(
                {"claim_id": item["claim_id"]}
                if item.get("claim_id")
                else {}
            ),
            **(
                {"verification_status": item["verification_status"]}
                if item.get("verification_status")
                else {}
            ),
        }
        for item in proposal.get("evidence_anchors", [])
        if isinstance(item, dict)
    ]
    if not evidence:
        evidence = [
            {"source": source, "anchor": source}
            for source in proposal.get("source_refs", [])
        ]
    hold_codes = [
        code
        for code in validation["reason_codes"]
        if code not in {"VALIDATION_PASSED"}
    ]
    case_type = _proposal_case_type(proposal, hold_codes)
    target = first_change["path"]
    anchor = evidence[0]["anchor"] if evidence else target
    fingerprint = issue_fingerprint(
        case_type,
        target,
        hold_codes[0] if hold_codes else "review required",
        anchor,
    )
    existing = next(
        (item for item in list_cases(root) if item["issue_fingerprint"] == fingerprint),
        None,
    )
    policy = load_effective_policy(root)
    active_count = len(
        [item for item in list_cases(root) if item.get("status") != "resolved"]
    )
    high_risk = {
        "CONFLICT_DETECTED",
        "UNCERTAINTY_REVIEW_REQUIRED",
        "PROMPT_INJECTION_DETECTED",
        "RESTRICTED_SOURCE",
        "SOURCE_DRIFT",
        "DESTRUCTIVE_CHANGE",
    }
    if (
        existing is None
        and active_count >= policy["limits"]["max_pending_review_cases"]
        and not (set(hold_codes) & high_risk)
    ):
        validation["reason_codes"] = sorted(
            set(validation["reason_codes"]) | {"REVIEW_BACKLOG_LIMIT"}
        )
        return None
    case = upsert_case(
        root,
        case_type=case_type,
        target=target,
        reason=hold_codes[0] if hold_codes else "review required",
        evidence_anchor=anchor,
        run_id=recorder.run_id,
        reason_codes=hold_codes or ["REVIEW_REQUIRED"],
        evidence=evidence,
        proposal_revision=proposal["proposal_id"],
        payload={
            "proposal_id": proposal["proposal_id"],
            "validation_reason_codes": validation["reason_codes"],
            **(
                {
                    "evidence_summary": {
                        "verified_claims": len(
                            proposal["evidence_lineage"].get("claim_refs", [])
                        ),
                        "verified_evidence": len(
                            proposal["evidence_lineage"].get("evidence", [])
                        ),
                        "status": "verified",
                        "origin_report_ref": proposal.get("origin_report_ref"),
                    },
                    "evidence_lineage": proposal["evidence_lineage"],
                }
                if isinstance(proposal.get("evidence_lineage"), dict)
                else {}
            ),
            **(
                {"contradiction": proposal["contradiction"]}
                if proposal.get("contradiction")
                else {}
            ),
            **(
                {"epistemic": proposal["epistemic"]}
                if isinstance(proposal.get("epistemic"), dict)
                else {}
            ),
        },
        review_domain=proposal.get("review_domain", "wiki"),
        persist=False,
    )
    case["target_base_hashes"] = {
        item["path"]: item.get("sha256")
        for item in proposal.get("base_targets", [])
        if isinstance(item, dict) and isinstance(item.get("path"), str)
    }
    case["dependencies"] = list(proposal.get("dependencies", []))
    case["etag"] = content_sha256(
        {key: value for key, value in case.items() if key != "etag"}
    )
    return case


def _recover_incomplete_runs(
    root: Path,
    run_ids: List[str],
    policy: Dict[str, Any],
    capabilities: Dict[str, Any],
) -> List[Dict[str, Any]]:
    known = {
        checkpoint["run_id"]: checkpoint
        for checkpoint in incomplete_transactions(root)
    }
    results = []
    for run_id in run_ids:
        if run_id not in known:
            results.append(
                {
                    "run_id": run_id,
                    "ok": False,
                    "error": "run is not an incomplete transaction",
                }
            )
            continue
        owned_run_path = checkpoint_path(root, run_id).parents[1] / "runs" / run_id / "run.json"
        owned_run = load_json(owned_run_path) if owned_run_path.is_file() else {}
        if (owned_run.get("scope") or {}).get("queue_checkpoint_completion"):
            try:
                checkpoint = recover_transaction(root, run_id)
                results.append({"run_id": run_id, "ok": True, "checkpoint": checkpoint,
                                "queue_unchanged": True, "checkpoint_completion": "owned intent compensated only; fresh exact preview required"})
            except (GitCheckpointError, TransactionError) as exc:
                results.append({"run_id": run_id, "ok": False, "error": str(exc)})
            continue
        recorder = RunRecorder.start(
            root,
            goal=f"recover interrupted librarian transaction {run_id}",
            mode=policy["mode"],
            trigger="manual",
            backend=capabilities["active_backend"],
            invoker=capabilities["invocation"],
        )
        try:
            checkpoint = recover_transaction(root, run_id)
            try:
                receipt, _ = apply_logged_operation(
                    root,
                    recorder,
                    "pass",
                    ["TRANSACTION_RECOVERED"],
                    (
                        f"Recovered interrupted librarian run {run_id} "
                        f"by {checkpoint.get('recovery_action') or 'safe finalization'}"
                    ),
                    operation={
                        "type": "recover",
                        "of_run": run_id,
                        "recovery_action": checkpoint.get("recovery_action"),
                    },
                )
            except GitCheckpointError:
                receipt = recorder.finalize(
                    "pass",
                    ["TRANSACTION_RECOVERED"],
                    operation={
                        "type": "recover",
                        "of_run": run_id,
                        "recovery_action": checkpoint.get("recovery_action"),
                    },
                )
                index_receipt(root, receipt)
            results.append(
                {
                    "run_id": run_id,
                    "ok": True,
                    "checkpoint": checkpoint,
                    "receipt": receipt,
                }
            )
        except (RecoveryConflict, TransactionError) as exc:
            receipt = recorder.finalize(
                "failed",
                ["RECOVERY_CONFLICT"],
                operation={"type": "recover", "of_run": run_id},
            )
            index_receipt(root, receipt)
            results.append(
                {
                    "run_id": run_id,
                    "ok": False,
                    "error": str(exc),
                    "receipt": receipt,
                }
            )
    return results


def run_librarian(args: argparse.Namespace, root: Path) -> int:
    if args.librarian_command == "attach":
        from .fresh_attachment import attachment_service, preview_attachment
        try:
            service = attachment_service(Path(args.target_vault), args.destination, args.obsidian_config_dir)
            if args.action == "preview":
                output = preview_attachment(service, root, args.component_sha256, quiesced=args.quiesced)[0]
            elif args.action == "apply":
                if not args.plan_file or not args.plan_id or not args.component_sha256:
                    raise ValueError("Apply requires the reviewed plan, exact plan ID and descriptor hash")
                plan = json.load(sys.stdin) if args.plan_file == "-" else load_json(Path(args.plan_file).expanduser())
                if plan.get("plan_id") != args.plan_id or plan.get("fresh_component_sha256") != args.component_sha256 or plan.get("source_vault") != str(root.resolve()):
                    raise ValueError("Fresh component or plan identity changed")
                output = service.apply(plan)
            else:
                state = service._state(args.plan_id)
                plan = state["plan"]
                if plan.get("operation") != "library_attach" or plan.get("destination") != args.destination or plan.get("obsidian_config_dir") != args.obsidian_config_dir:
                    raise ValueError("Recovery target does not match the saved fresh attachment")
                output = service.recover(args.plan_id) if args.action == "recover" else service.rollback(args.plan_id,quiesced=args.quiesced)
            print(json.dumps(output, indent=2))
            return 0
        except (ValueError, OSError, TransactionError, KeyError) as exc:
            print(json.dumps({"status": "blocked", "error": str(exc)}))
            return 1
    from .locations import resolve_locations, LocationError
    vault_argument = root
    try:
        root = resolve_locations(root).library_root
    except (LocationError, OSError, ValueError) as exc:
        print(json.dumps({"status": "blocked", "error": str(exc)}))
        return 1
    command = args.librarian_command
    if command in {"locations", "isolation"}:
        from .isolation import isolation_status, preview_runtime, launch_runtime
        try:
            output = resolve_locations(root).report() if command == "locations" else isolation_status(root) if args.action == "status" else preview_runtime(root, image=args.image, action=args.maintenance) if args.action == "preview" else launch_runtime(root, args.plan_id, image=args.image, action=args.maintenance)
            print(json.dumps(output, indent=2))
            return 0
        except (ValueError, OSError) as exc:
            print(json.dumps({"status": "setup_required", "protected": False, "error": str(exc)}))
            return 1
    from .isolation import require_runtime
    try:
        require_runtime(root)
    except ValueError as exc:
        print(json.dumps({"status": "setup_required", "protected": False, "error": str(exc)}))
        return 1
    if command == "organization":
        from .organization import OrganizationService
        try:
            service = OrganizationService(vault_argument)
            if args.action == "cleanup-preview":
                if not args.plan_id:raise ValueError('Select the exact completed migration plan ID')
                output=service.preview_cleanup(args.plan_id,quiesced=args.quiesced)
            elif args.action == "setup-preview":
                output=service.preview_component(args.component,args.choice,destination=args.destination,home=args.home,quiesced=args.quiesced)
            elif args.action == "check":
                output = service.connection_check(selected_paths=args.source_root, plan_id=args.plan_id)[0]
            elif args.action == "repair-preview":
                output = service.preview_connection_repair(selected_paths=args.source_root, plan_id=args.plan_id, quiesced=args.quiesced)[0]
            elif args.action == "preview":
                output = service.preview(args.operation, destination=args.destination or ("LLM Wiki" if args.operation=="library_consolidation" else "Human/Notes"), source_vault=args.source_vault, source_roots=args.source_root, remap=args.remap_references, quiesced=args.quiesced)
            elif args.action == "apply":
                if not args.plan_file or not args.plan_id:
                    raise ValueError("Apply requires the reviewed plan file and exact plan ID")
                plan = json.load(sys.stdin) if args.plan_file == "-" else load_json(resolve_relative(root, args.plan_file))
                if plan.get("plan_id") != args.plan_id:
                    raise ValueError("Plan ID does not match reviewed file")
                output = service.apply(plan)
            else:
                output = service.recover(args.plan_id) if args.action == "recover" else service.rollback(args.plan_id)
            print(json.dumps(output, indent=2))
            return 0
        except (ValueError, OSError, TransactionError) as exc:
            print(json.dumps({"status": "blocked", "error": str(exc)}))
            return 1
    from .organization import pending_organization
    pending = pending_organization(root)
    if pending and command not in {'doctor', 'preflight'}:
        print(json.dumps({'status':'blocked','error':'Recover interrupted organization before maintenance','organization':pending}))
        return 1
    if command == "adviser":
        from .adviser import prepare_advice
        try:
            output = prepare_advice(root, request=args.request, question=args.question, paths=args.path,
                                    processing=args.processing, memory_egress=args.memory_egress)
        except (ValueError, OSError) as exc:
            print(json.dumps({"role": "Knowledge Adviser", "status": "blocked", "error": str(exc)}))
            return 1
        if args.format == "json":
            print(json.dumps(output, ensure_ascii=False, indent=2))
        else:
            print(f"Knowledge Adviser — {output['request']}: {output['status']}")
            for item in output["consulted"]:
                print(f"\n{item['path']} ({item['kind']})")
                for passage in item["passages"]:
                    print(f"  Line {passage['line']}: {passage['text']}")
            for question in output["questions"]:
                print(f"\n{question}")
            print("\n" + output["limits"])
        return 0
    if command == "expansions":
        try:
            service = LibrarianComponentService(root)
            action = args.expansion_command
            if action == "status":
                output = service.status()
            elif action == "preview":
                output = service.preview(LIBRARIAN_COMPONENT_ID, args.action)
            elif action == "apply":
                output = service.apply(
                    LIBRARIAN_COMPONENT_ID,
                    args.plan_id,
                    requested_action=args.action,
                )
            elif action == "rollback-preview":
                output = service.preview_rollback(LIBRARIAN_COMPONENT_ID)
            else:
                output = service.rollback(LIBRARIAN_COMPONENT_ID, args.plan_id)
        except LibrarianComponentOperationError as exc:
            payload = exc.to_dict()
            if args.format == "json":
                print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
            else:
                print("error=" + str(exc))
                if payload.get("operation_result"):
                    print("operation_status=" + str(payload["operation_result"]["status"]))
            return 1
        except (LibrarianComponentError, OSError, RuntimeError, ValueError) as exc:
            if args.format == "json":
                print(json.dumps({"error": str(exc)}, ensure_ascii=False, sort_keys=True))
            else:
                print("error=" + str(exc))
            return 1
        if args.format == "json":
            print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            if action == "status":
                component = (output.get("components") or [{}])[0]
                print("component=" + str(component.get("component_id", LIBRARIAN_COMPONENT_ID)))
                print("status=" + str(component.get("status", "unavailable")))
                print("compatibility=" + str(component.get("compatibility", {}).get("status", "unknown")))
                print("installed_version=" + str(component.get("installed_version") or "none"))
                print("available_version=" + str(component.get("available_version") or "unknown"))
                connection=output.get('connection',{})
                print('connection=' + str(connection.get('connection_state','unknown')))
                print('connection_message=' + str(connection.get('message','')))
                print('model_access=' + str(connection.get('model_access','not_tested')))
                print('model_configuration=' + str(connection.get('model_configuration_state','unknown')))
                for row in connection.get('readiness',{}).get('checks',[]):
                    print(str(row.get('consumer')) + '=' + str(row.get('status')) + ' ' + str(row.get('path',row.get('relative_path',''))))
                cwd=connection.get('readiness',{}).get('profile',{}).get('cwd',{})
                print('profile_cwd=' + str(cwd.get('status','unknown')) + ' ' + str(cwd.get('reason','')))
                for required in connection.get('readiness',{}).get('manual_actions',[]):print('manual_action=' + required)
            else:
                print("status=" + str(output.get("status", output.get("action", "previewed"))))
                if output.get("plan_id"):
                    print("plan_id=" + str(output["plan_id"]))
                if output.get("message"):
                    print("message=" + str(output["message"]))
        return 0
    if command == "update":
        try:
            service = ProductUpdateService(root)
            action = args.update_command
            if action == "status":
                output = service.status()
            elif action == "check":
                output = service.check()
            elif action in {"authorize", "stage"}:
                output = service.authorize_and_stage()
            elif action == "stage-local":
                output = service.stage_local_package(args.package)
            elif action == "cancel":
                output = service.cancel_authorization()
            elif action == "preview":
                output = service.preview()
            elif action == "install":
                output = service.install(
                    create_snapshot=not getattr(args, "skip_vault_snapshot", False),
                    snapshot_directory=getattr(args, "snapshot_directory", None),
                )
            elif action == "rollback":
                output = service.rollback()
            elif action == "snapshots":
                output = service.snapshots()
            elif action == "restore":
                output = service.restore_snapshot(
                    snapshot_id=getattr(args, "snapshot_id", None),
                    snapshot_path=getattr(args, "snapshot", None),
                    destination=getattr(args, "destination", None),
                )
            else:
                output = service.resume()
        except ProductUpdateError as exc:
            if args.format == "json":
                print(json.dumps({"error": str(exc)}, ensure_ascii=False, sort_keys=True))
            else:
                print("error=" + str(exc))
            return 1
        if args.format == "json":
            print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            status = service.status()
            print("phase=" + str(status["session"].get("phase", "idle")))
            print("installed_version=" + status["installed_version"])
            if status.get("offer"):
                print("target_version=" + str(status["offer"].get("version")))
            if status.get("staged"):
                print("package_sha256=" + str(status["staged"].get("package_sha256")))
            receipt = output.get("receipt") if isinstance(output, dict) else None
            if isinstance(receipt, dict):
                print("receipt_id=" + str(receipt.get("receipt_id")))
        return 0
    if command == "layout":
        try:
            if args.layout_command == "check":
                output = layout_report(root)
            elif args.layout_command == "recover":
                output = layout_recover(root)
            elif args.apply:
                if not args.plan_id:
                    raise RuntimeError(
                        "--apply requires the exact --plan-id from the repair preview"
                    )
                output = layout_apply(root, args.plan_id, args.component)
            else:
                output = layout_plan(root, args.component)
        except (RuntimeError, OSError, ValueError, json.JSONDecodeError) as exc:
            print("error=" + str(exc))
            return 1
        if args.format == "json":
            print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
        elif args.layout_command == "check":
            print("layout=" + ("healthy" if output["ok"] else "needs_attention"))
            for item in output["components"]:
                if item["status"] != "healthy":
                    print(f"{item['component']}={item['status']}")
            if not output["ok"]:
                print("recovery_command=" + output["recovery_command"])
        elif args.layout_command == "repair" and not args.apply:
            print("plan_id=" + output["plan_id"])
            print("moves=" + str(len(output["moves"])))
            print("blocked=" + str(len(output["blocked"])))
            print("apply_command=" + output["apply_command"])
        else:
            print("layout=healthy")
            if output.get("receipt"):
                print("receipt_id=" + output["receipt"]["receipt_id"])
        if args.layout_command == "check":
            return 0 if output["ok"] else 2
        return 0
    if command == "molecular-upgrade":
        source = Path(args.source).expanduser().resolve()
        try:
            if args.rollback:
                output = rollback_upgrade(root, source, args.rollback)
            else:
                plan = plan_molecular_v1_upgrade(
                    root,
                    source,
                    scope_root=args.scope_root,
                    include_metadata=not args.assets_only,
                    asset_paths=args.asset,
                    dry_run=bool(args.dry_run),
                )
                output = (
                    {"idempotent_replay": False, "plan": plan}
                    if args.dry_run
                    else apply_molecular_v1_upgrade(root, source, plan)
                )
        except UpgradeError as exc:
            print(f"error={exc}")
            return 1
        if args.format == "json":
            print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            if args.rollback:
                print(f"upgrade_id={output['upgrade_id']}")
                print(
                    "receipt_id=" + str(output["receipt"]["receipt_id"])
                )
                print(
                    "idempotent_replay="
                    + str(output.get("idempotent_replay", False)).lower()
                )
                return 0
            planned = output["plan"]["operations"]
            counts: Dict[str, int] = {}
            for operation in planned:
                action = operation["action"]
                counts[action] = counts.get(action, 0) + 1
            print(" ".join(f"{action}={count}" for action, count in sorted(counts.items())))
            print(f"upgrade_id={output['plan']['upgrade_id']}")
            if not args.dry_run:
                print(
                    f"review_cases={len(output['cases'])} "
                    f"receipt_id={output['receipt']['receipt_id']}"
                )
        return 0
    if command == "upgrade":
        source = (
            Path(args.source).expanduser().resolve()
            if args.source
            else Path(__file__).resolve().parents[2]
        )
        try:
            if args.rollback:
                output = rollback_upgrade(
                    root,
                    source,
                    args.rollback,
                )
            else:
                plan = plan_upgrade(root, source, dry_run=bool(args.dry_run))
                if args.plan_sha256 and (not args.apply or upgrade_plan_sha256(plan) != args.plan_sha256):
                    raise UpgradeError("Upgrade preview changed; inspect a fresh preview before applying")
                output = (
                    {"idempotent_replay": False, "plan": plan, "plan_sha256": upgrade_plan_sha256(plan)}
                    if args.dry_run
                    else apply_upgrade(root, source, plan)
                )
        except UpgradeError as exc:
            print(f"error={exc}")
            return 1
        if args.format == "json":
            print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            if args.rollback:
                print(f"upgrade_id={output['upgrade_id']}")
                print(f"receipt_id={output['receipt']['receipt_id']}")
            else:
                planned = output["plan"]["operations"]
                counts: Dict[str, int] = {}
                for operation in planned:
                    action = operation["action"]
                    counts[action] = counts.get(action, 0) + 1
                print(
                    " ".join(
                        f"{action}={count}"
                        for action, count in sorted(counts.items())
                    )
                )
                print(f"upgrade_id={output['plan']['upgrade_id']}")
                if not args.dry_run:
                    print(
                        f"review_cases={len(output['cases'])} "
                        f"receipt_id={output['receipt']['receipt_id']}"
                    )
        return 0
    if command == "pack":
        try:
            output = inspect_expansion_pack(
                root,
                Path(args.manifest),
            )
        except ExpansionPackError as exc:
            print("error=" + str(exc))
            return 1
        if args.format == "json":
            print(
                json.dumps(
                    output,
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )
            )
        else:
            print(
                "valid="
                + str(output["valid"]).lower()
                + " contributions="
                + str(len(output["plan"]))
                + " collisions="
                + str(output["collision_count"])
                + " writes=0 executable_loader=false"
            )
            for issue in output["issues"]:
                print("issue=" + issue)
        return 0 if output["valid"] else 1
    if command == "doctor":
        initial_layout = (
            layout_report(root) if layout_bootstrap_available(root) else None
        )
        requested_backend = getattr(args, "backend", None) or "auto"
        recovery = []
        if args.recover:
            if initial_layout is not None and not initial_layout["core_ready"]:
                print(
                    "error=restore the canonical vault layout before recovering "
                    "ordinary Librarian transactions"
                )
                return 1
            policy = load_effective_policy(root)
            requested_backend = getattr(args, "backend", None) or policy["backend"]
            capabilities = capability_profile(
                root, requested_backend, getattr(args, "safe_wrapper", None)
            )
            if not capabilities["selection_ok"]:
                raise RuntimeError(
                    "requested vault-access backend is unavailable or unsafe"
                )
            recovery = _recover_incomplete_runs(
                root,
                [
                    checkpoint["run_id"]
                    for checkpoint in incomplete_transactions(root)
                ],
                policy,
                capabilities,
            )
        payload = doctor_report(root, requested_backend, args.safe_wrapper)
        if args.recover:
            payload["recovery"] = recovery
            payload["ok"] = payload["ok"] and all(
                item["ok"] for item in recovery
            )
        if args.support_bundle:
            if initial_layout is not None and not initial_layout["core_ready"]:
                payload["support_bundle_error"] = (
                    "restore the canonical vault layout before creating a support bundle"
                )
                payload["ok"] = False
            else:
                try:
                    payload["support_bundle"] = create_support_bundle(
                        root,
                        Path(args.support_bundle),
                        payload,
                    )
                except SupportBundleError as exc:
                    payload["support_bundle_error"] = str(exc)
                    payload["ok"] = False
        if args.format == "json":
            print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            _print_doctor(payload)
            if payload.get("support_bundle"):
                bundle = payload["support_bundle"]
                print(f"support_bundle={bundle['path']}")
                print(f"support_bundle_sha256={bundle['sha256']}")
            if payload.get("support_bundle_error"):
                print(f"[fail] support_bundle: {payload['support_bundle_error']}")
        return 0 if payload["ok"] else 1
    initial_layout = (
        layout_report(root) if layout_bootstrap_available(root) else None
    )
    if initial_layout is not None and not initial_layout["core_ready"]:
        print("error=canonical vault layout requires repair")
        print("recovery_command=" + initial_layout["recovery_command"])
        return 2
    policy = load_effective_policy(root)
    requested_backend = getattr(args, "backend", None) or policy["backend"]
    capabilities = capability_profile(
        root,
        requested_backend,
        getattr(args, "safe_wrapper", None),
    )
    if command == "access":
        explanation = explain_note_access(
            root,
            policy["knowledge_systems"],
            args.path,
            external_model_processing=policy.get("privacy", {}).get(
                "external_model_processing", "allow"
            ),
        )
        if args.intent != "all":
            explanation["decisions"] = {
                args.intent: explanation["decisions"][args.intent]
            }
        if args.format == "json":
            print(
                json.dumps(
                    explanation,
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )
            )
        else:
            print("path=" + explanation["path"])
            for intent, decision in explanation["decisions"].items():
                print(
                    f"{intent}="
                    + ("allowed" if decision["allow"] else "denied")
                    + " reasons="
                    + ",".join(decision["reason_codes"])
                )
            print("scope=" + explanation["guarantee_scope"])
        return 0
    if command == "index":
        try:
            if args.index_command == "rebuild":
                if args.collection:
                    output = rebuild_collection_segment(
                        root,
                        policy["knowledge_systems"],
                        args.collection,
                        max_files=args.max_files,
                        external_model_processing=policy.get(
                            "privacy", {}
                        ).get("external_model_processing", "allow"),
                    )
                else:
                    output = rebuild_knowledge_index(
                        root,
                        policy["knowledge_systems"],
                        max_files_per_collection=args.max_files,
                        external_model_processing=policy.get(
                            "privacy", {}
                        ).get("external_model_processing", "allow"),
                    )
            else:
                output = query_knowledge_index(
                    root,
                    policy["knowledge_systems"],
                    args.query,
                    limit=args.limit,
                    hops=args.hops,
                )
        except KnowledgeIndexError as exc:
            print("error=" + str(exc))
            return 1
        if args.format == "json":
            print(
                json.dumps(
                    output,
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )
            )
        elif args.index_command == "rebuild":
            segments = output.get("segments", [output])
            for segment in segments:
                stats = segment.get("stats", {})
                print(
                    "collection="
                    + str(segment.get("collection_id"))
                    + " scanned="
                    + str(stats.get("scanned", 0))
                    + " indexed="
                    + str(stats.get("indexed", 0))
                    + (
                        " skipped=" + str(segment["skipped"])
                        if segment.get("skipped")
                        else ""
                    )
                )
        else:
            print("results=" + str(len(output["results"])))
            for result in output["results"]:
                print(
                    f"{result['collection_id']} {result['path']} "
                    f"score={result['score']:.8f}"
                )
        return 0
    if command == "explore":
        segments = None
        try:
            if args.explore_command == "refresh":
                external = policy.get("privacy", {}).get(
                    "external_model_processing", "allow"
                )
                if args.collection:
                    segments = [
                        rebuild_collection_segment(
                            root,
                            policy["knowledge_systems"],
                            args.collection,
                            max_files=args.max_files,
                            external_model_processing=external,
                        )
                    ]
                else:
                    rebuilt = rebuild_knowledge_index(
                        root,
                        policy["knowledge_systems"],
                        max_files_per_collection=args.max_files,
                        external_model_processing=external,
                    )
                    segments = rebuilt["segments"]
            output = project_knowledge_opportunities(
                root,
                policy["knowledge_systems"],
                segments=segments,
                collection_id=args.collection,
                limit=args.limit,
            )
        except KnowledgeIndexError as exc:
            print("error=" + str(exc))
            return 1
        if args.format == "json":
            print(
                json.dumps(
                    output,
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )
            )
        else:
            print(
                "opportunities="
                + str(output["counts"]["returned"])
                + " model_calls=0 review_cases=0"
            )
            for item in output["opportunities"]:
                paths = ",".join(
                    subject["path"] for subject in item["subjects"]
                )
                print(
                    f"{item['opportunity_id']} {item['kind']} "
                    f"paths={paths} guidance={item['guidance']}"
                )
        return 0
    if command == "settings":
        report = settings_report(root)
        effective = load_effective_policy(root)
        output = {
            "settings": report,
            "effective": {
                "promotion_mode": effective["mode"],
                "review_surface": effective["user_settings"]["review_surface"],
                "automation_preference": effective["user_settings"][
                    "automation_preference"
                ],
                "git_checkpoints": bool(effective.get("git", {}).get("enabled")),
                "memory_enabled": bool(effective.get("memory", {}).get("enabled")),
                "memory_mode": effective["user_settings"]["memory_mode"],
                "external_model_processing": effective.get("privacy", {}).get(
                    "external_model_processing"
                ),
                "memory_text_egress": effective.get("privacy", {}).get(
                    "memory_text_egress"
                ),
            },
            "home": update_home_status(root),
        }
        if args.format == "json":
            print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print(f"settings={'valid' if report['valid'] else 'warnings'}")
            for issue in report["issues"]:
                print(f"warning={issue}")
            for key, value in output["effective"].items():
                print(f"{key}={str(value).lower() if isinstance(value, bool) else value}")
            if output["home"].get("issue"):
                print(f"home_warning={output['home']['issue']}")
        return 0
    if command == "garden":
        if not capabilities["selection_ok"]:
            raise RuntimeError(
                "requested vault-access backend is unavailable or unsafe"
            )
        if args.prepare_batch and args.next:
            raise RuntimeError("garden --prepare-batch and --next cannot be combined")
        if args.next and (args.target or args.collection or args.exhaustive):
            raise RuntimeError(
                "garden --next does not accept --target, --collection, or --exhaustive"
            )
        if args.prepare_batch and args.target:
            raise RuntimeError(
                "batch preparation scans the complete eligible pool; omit --target"
            )
        if args.collection and not args.prepare_batch:
            raise RuntimeError("garden --collection requires --prepare-batch")
        if args.exhaustive and not args.prepare_batch:
            raise RuntimeError("garden --exhaustive requires --prepare-batch")
        if args.review_capacity < 1:
            raise RuntimeError("garden --review-capacity must be positive")
        if args.next:
            scan = advance_managed_garden_batch(root)
        elif args.prepare_batch:
            scan = prepare_managed_garden_batch(
                root,
                policy["knowledge_systems"],
                intent=args.intent,
                review_capacity=args.review_capacity,
                exhaustive=args.exhaustive,
                collection_id=args.collection,
                external_model_processing=policy.get("privacy", {}).get(
                    "external_model_processing", "allow"
                ),
            )
        else:
            scan = prepare_garden_request(
                root, target=args.target, intent=args.intent
            )
        if scan["verdict"] == "no_work":
            output = scan
        elif scan["verdict"] == "blocked":
            output = scan
        else:
            output = run_preflight(
                root,
                trigger="manual",
                backend=capabilities["active_backend"],
            )
            garden_scan = {
                "request_id": scan["request"]["request_id"],
                "target": scan["request"]["target"],
                "intent": scan["request"]["intent"],
                "candidate_paths": scan["request"]["candidate_paths"],
                "model_calls": 0,
            }
            if scan.get("manifest"):
                garden_scan["manifest_id"] = scan["manifest"]["manifest_id"]
                garden_scan["batch_child_id"] = scan["request"].get(
                    "batch_child_id"
                )
                garden_scan["batch_total"] = scan["request"].get("batch_total")
                output["garden_batch"] = {
                    "manifest_id": scan["manifest"]["manifest_id"],
                    "collection_id": scan["manifest"]["collection_id"],
                    "complete_pool": scan["manifest"]["complete_pool"],
                    "findings": scan["manifest"]["findings"],
                    "review_capacity": scan["manifest"]["review_capacity"],
                    "exhaustive": scan["manifest"]["exhaustive"],
                    "sequential_consumption": scan["manifest"][
                        "sequential_consumption"
                    ],
                }
            output["garden_scan"] = garden_scan
        if args.format == "json":
            print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print(f"verdict={output['verdict']}")
            if output.get("garden_scan"):
                print(f"target={output['garden_scan']['target']}")
                print(
                    "candidates="
                    + str(len(output["garden_scan"]["candidate_paths"]))
                )
                if output.get("garden_batch"):
                    print(
                        "batch=" + output["garden_batch"]["manifest_id"]
                        + " sequential=true"
                    )
            elif output.get("reason"):
                print(f"reason={output['reason']}")
        return {"no_work": 0, "work_required": 2, "blocked": 4}[
            output["verdict"]
        ]
    if command == "complete":
        if not capabilities["selection_ok"]:
            raise RuntimeError(
                "requested vault-access backend is unavailable or unsafe"
            )
        output = completion_report(
            root,
            requested_backend=capabilities["requested_backend"],
        )
        if args.format == "agent-json":
            full_ref = _persist_agent_output(
                root,
                "completion-" + content_sha256(output)[:16],
                output,
            )
            output = {
                "outcome": output["outcome"],
                "ok": output["ok"],
                "model_calls": 0,
                "memory_calls": 0,
                "review_applied": len(
                    ((output.get("review_sync") or {}).get("result") or {}).get(
                        "applied", []
                    )
                ),
                "checks": {
                    "review_cases": bool(
                        (output.get("review_cases") or {}).get("ok")
                    ),
                    "doctor": bool((output.get("doctor") or {}).get("ok")),
                    "wiki_lint": bool((output.get("wiki_lint") or {}).get("ok")),
                    "source_lint": bool((output.get("source_lint") or {}).get("ok")),
                    "receipts": bool((output.get("receipts") or {}).get("ok")),
                    "final_preflight": (
                        (output.get("final_preflight") or {}).get("verdict")
                    ),
                },
                "full_result_ref": full_ref,
            }
        if args.format in {"json", "agent-json"}:
            _print_json_payload(output, compact=args.format == "agent-json")
        else:
            print(f"outcome={output['outcome']}")
            print(f"ok={str(output['ok']).lower()}")
        return 0 if output["ok"] else 4
    if command == "semantic-recovery":
        from .semantic_recovery import preview_renewal, renew_correction
        try:
            options = {"max_sources": args.max_sources, "reconcile_uncovered": args.reconcile_uncovered}
            if args.action == "preview":
                output = preview_renewal(root, args.assignment_id, **options)
            else:
                if not args.plan_id or not args.actor:
                    raise ValueError("Renew requires the exact preview plan ID and attributed human actor")
                output = renew_correction(root, args.assignment_id, args.plan_id, args.actor, **options)
            _print_json_payload(output)
            return 0
        except (ValueError, OSError, LockUnavailable) as exc:
            _print_json_payload({"outcome": "blocked", "error": str(exc)})
            return 4
    if command == "preflight":
        if not capabilities["selection_ok"]:
            raise RuntimeError(
                "requested vault-access backend is unavailable or unsafe"
            )
        output = run_preflight(
            root,
            automation_id=args.automation_id,
            trigger=args.trigger,
            backend=capabilities["active_backend"],
            edit_actor=args.edit_actor,
            max_sources=args.max_sources,
            reconcile_uncovered=args.reconcile_uncovered,
        )
        if args.format == "agent-json":
            output = _agent_preflight_output(root, output)
        if args.format in {"json", "agent-json"}:
            _print_json_payload(output, compact=args.format == "agent-json")
        else:
            print(f"verdict={output['verdict']}")
            print(f"preflight_id={output['preflight_id']}")
            print(f"input_fingerprint={output['input_fingerprint']}")
            for layer, paths in output["changes"].items():
                print(f"{layer}={len(paths)}")
            print("reason_codes=" + ",".join(output["reason_codes"]))
            for diagnostic in (output.get("work_contract") or {}).get("diagnostics", []):
                print(f"error={diagnostic}")
        verdict = output["verdict"]
        if args.format == "agent-json" and verdict == "work_required":
            # Agent JSON is a transport response. Work-required is expected
            # lifecycle state, not a command failure.
            return 0
        return {"no_work": 0, "work_required": 2, "blocked": 4}[verdict]
    if command == "submit":
        agent_json = args.format == "agent-json"
        if agent_json:
            args.format = "json"
        if not capabilities["selection_ok"]:
            raise RuntimeError(
                "requested vault-access backend is unavailable or unsafe"
            )
        preflight = run_preflight(
            root,
            trigger=args.trigger,
            backend=capabilities["active_backend"],
            max_sources=args.max_sources,
            reconcile_uncovered=args.reconcile_uncovered,
        )
        if preflight["verdict"] != "work_required":
            output = {
                "outcome": preflight["verdict"],
                "preflight_id": preflight["preflight_id"],
                "reason_codes": preflight["reason_codes"],
                "model_calls": 0,
                "memory_calls": 0,
                "diagnostics": (preflight.get("work_contract") or {}).get("diagnostics", []),
            }
            if args.format == "json":
                print(
                    json.dumps(
                        output,
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    )
                )
            else:
                print(f"outcome={output['outcome']}")
                for diagnostic in output["diagnostics"]:
                    print(f"error={diagnostic}")
            return 0 if preflight["verdict"] == "no_work" else 4
        try:
            semantic = _semantic_input(root, args)
        except (
            json.JSONDecodeError,
            OSError,
            UnsafePathError,
            ValueError,
        ) as exc:
            print(f"error={exc}")
            return 1
        contract = preflight["work_contract"]
        if contract.get("review_sync_required"):
            output = {
                "outcome": "action_required",
                "required_action": "review_sync",
                "preflight_id": preflight["preflight_id"],
                "reason_codes": preflight["reason_codes"],
            }
            if args.format == "json":
                print(
                    json.dumps(
                        output,
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    )
                )
            else:
                print("outcome=action_required")
                print("required_action=review_sync")
            return 4
        if (
            semantic.get("preflight_id") != preflight["preflight_id"]
            or semantic.get("input_fingerprint")
            != preflight["input_fingerprint"]
        ):
            output = {
                "outcome": "stale_contract",
                "preflight_id": preflight["preflight_id"],
                "input_fingerprint": preflight["input_fingerprint"],
                "reason_codes": ["TARGET_REVISION_CHANGED"],
            }
            if args.format == "json":
                print(
                    json.dumps(
                        output,
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    )
                )
            else:
                print("outcome=stale_contract")
            return 4
        semantic_contract = contract.get("semantic") or {}
        assignment = next(
            (
                item
                for item in semantic_contract.get("assignments", [])
                if item.get("assignment_id")
                == semantic.get("assignment_id")
            ),
            None,
        )
        if not assignment:
            output = {
                "outcome": "contract_blocked",
                "preflight_id": preflight["preflight_id"],
                "blockers": semantic_contract.get("blockers", []),
            }
            if args.format == "json":
                print(
                    json.dumps(
                        output,
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    )
                )
            else:
                print("outcome=contract_blocked")
            return 4
        from .semantic_recovery import correction_exhausted
        if correction_exhausted(root, semantic_contract, assignment):
            _print_json_payload({"outcome": "correction_exhausted", "assignment_id": assignment["assignment_id"], "required_action": "semantic-recovery preview", "instruction": "Retain the preserved input. Diagnose the reported fields and explicitly confirm a bounded renewal before any further submission."})
            return 4
        try:
            validate_semantic_structure(semantic, assignment)
        except SemanticBatchValidationError as exc:
            output = _semantic_validation_failure(
                root,
                preflight_id=preflight["preflight_id"],
                semantic_contract=semantic_contract,
                assignment=assignment,
                semantic=semantic,
                error=exc,
            )
            if args.format == "json":
                _print_json_payload(output, compact=agent_json)
            else:
                print(f"error={exc}")
            return 1
        if assignment.get("builder_mode") == "semantic_batch_plan":
            try:
                validate_semantic_batch_plan(root, semantic, contract)
            except (UnsafePathError, ValueError) as exc:
                output = _semantic_validation_failure(
                    root,
                    preflight_id=preflight["preflight_id"],
                    semantic_contract=semantic_contract,
                    assignment=assignment,
                    semantic=semantic,
                    error=exc,
                )
                if args.format == "json":
                    print(
                        json.dumps(
                            output,
                            ensure_ascii=False,
                            indent=2,
                            sort_keys=True,
                        )
                    )
                else:
                    print(f"error={exc}")
                return 1
        if (
            assignment.get("builder_mode") in {
                "semantic_page_plan",
                "semantic_batch_plan",
            }
            and semantic.get("disposition") == "no_page"
        ):
            try:
                assignment = validate_no_page_disposition(
                    root,
                    semantic,
                    contract,
                )
            except (UnsafePathError, ValueError) as exc:
                output = _semantic_validation_failure(
                    root,
                    preflight_id=preflight["preflight_id"],
                    semantic_contract=semantic_contract,
                    assignment=assignment,
                    semantic=semantic,
                    error=exc,
                )
                if args.format == "json":
                    print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
                else:
                    print(f"error={exc}")
                return 1
            _clear_semantic_validation_marker(root, semantic_contract, assignment)
            if args.prepare_only:
                output = {
                    "outcome": "prepared_no_page",
                    "preflight_id": preflight["preflight_id"],
                    "work_contract_id": semantic_contract["contract_id"],
                    "source_refs": assignment["source_refs"],
                    "rationale": semantic["rationale"].strip(),
                }
                if args.format == "json":
                    print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
                else:
                    print("outcome=prepared_no_page")
                return 0
            recorder = RunRecorder.start(
                root,
                goal="record bounded semantic no-page disposition",
                mode=policy["mode"],
                trigger=args.trigger,
                backend=capabilities["active_backend"],
                invoker={
                    **capabilities["invocation"],
                    "model": (
                        semantic.get("model")
                        or capabilities["invocation"].get("model")
                    ),
                },
                scope={
                    "eligible_inputs": assignment["source_refs"],
                    "explicit_exclusions": ["Wiki mutation"],
                    "targets": [],
                },
                host_context={
                    "usage": semantic.get("usage"),
                    "usage_measurement": {
                        "source": (
                            "host_reported"
                            if isinstance(semantic.get("usage"), dict)
                            else "not_reported"
                        ),
                        "assignment_estimate_is_total_provider_usage": False,
                    },
                    "context_budget": assignment.get("context_budget"),
                    "model_egress": _semantic_model_egress(
                        root, policy, assignment, semantic
                    ),
                },
            )
            coverage = semantic.get("source_coverage", [])
            terminal_sources = [
                item["source_ref"]
                for item in coverage
                if isinstance(item, dict)
                and item.get("status") in {"duplicate", "out_of_scope"}
            ]
            recorded_sources = (
                terminal_sources
                if assignment.get("builder_mode") == "semantic_batch_plan"
                else assignment["source_refs"]
            )
            try:
                epistemic = validate_semantic_epistemic(
                    semantic,
                    assignment,
                )
                receipt, checkpoint = apply_no_page_disposition(
                    root,
                    recorder,
                    recorded_sources,
                    semantic["rationale"],
                    epistemic=epistemic,
                    source_hashes={ref: assignment["source_hashes"][ref] for ref in recorded_sources},
                    progress={
                        "assignment_source_hashes": assignment["source_hashes"],
                        "terminal_source_count": len(recorded_sources),
                        "deferred_source_count": len(assignment["source_refs"]) - len(recorded_sources),
                        "zero_progress": not recorded_sources,
                    },
                )
            except Exception:
                _record_unexpected_failure(root, recorder)
                raise
            output = {
                "outcome": "no_page_recorded",
                "preflight_id": preflight["preflight_id"],
                "work_contract_id": semantic_contract["contract_id"],
                "target": None,
                "case": None,
                "receipt": {
                    "receipt_id": receipt["receipt_id"],
                    "verdict": receipt["verdict"],
                    "reason_codes": receipt["reason_codes"],
                    "affected_paths": receipt["affected_paths"],
                },
                "checkpoint_phase": checkpoint.get("phase"),
                "progress": receipt["operation"].get("progress"),
                "source_coverage": _source_coverage_summary(coverage),
                "knowledge_coverage": _knowledge_coverage_summary(
                    semantic.get("knowledge_candidates", [])
                ),
            }
            if args.format == "json":
                print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
            else:
                print("outcome=no_page_recorded")
                print(f"receipt_id={receipt['receipt_id']}")
            return 0
        semantic_run_id = (
            "run_semantic_"
            + content_sha256(
                {
                    "contract_id": semantic_contract["contract_id"],
                    "semantic": semantic,
                }
            )[:24]
        )
        pages = semantic.get("pages") if isinstance(semantic.get("pages"), list) else []
        semantic_variants = [semantic]
        if len(pages) > 1 and not semantic.get("contradiction"):
            semantic_variants = [
                {**semantic, "pages": [page]}
                for page in sorted(
                    pages,
                    key=lambda item: (
                        item.get("action") != "update",
                        str(item.get("title") or "").casefold(),
                    ),
                )
            ]
        proposals = []
        build_errors = []
        semantic_created_at = utc_now()
        for page_index, variant in enumerate(semantic_variants):
            try:
                proposals.append(build_semantic_proposal(
                    root,
                    variant,
                    contract,
                    run_id=semantic_run_id,
                    created_at=semantic_created_at,
                    invoker={
                        **capabilities["invocation"],
                        "model": (
                            semantic.get("model")
                            or capabilities["invocation"].get("model")
                        ),
                    },
                    batch_pages=pages,
                ))
            except (UnsafePathError, ValueError) as exc:
                reported = getattr(exc, "validation_errors", None)
                if isinstance(reported, list) and reported:
                    for item in reported:
                        path = str(item.get("path") or "$")
                        if len(semantic_variants) > 1:
                            path = f"$.pages[{page_index}]" + (
                                path[1:] if path.startswith("$") else ""
                            )
                        build_errors.append(
                            {
                                "path": path,
                                "message": str(item.get("message") or exc),
                            }
                        )
                else:
                    message = str(exc)
                    path = _semantic_error_path(message)
                    if path.startswith("$.pages[*]"):
                        path = path.replace(
                            "$.pages[*]", f"$.pages[{page_index}]", 1
                        )
                    elif len(semantic_variants) > 1:
                        path = f"$.pages[{page_index}]"
                    build_errors.append({"path": path, "message": message})
        if build_errors:
            exc = SemanticBatchValidationError(build_errors)
            output = _semantic_validation_failure(
                root,
                preflight_id=preflight["preflight_id"],
                semantic_contract=semantic_contract,
                assignment=assignment,
                semantic=semantic,
                error=exc,
            )
            if args.format == "json":
                print(
                    json.dumps(
                        output,
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    )
                )
            else:
                print(f"error={exc}")
            return 1
        validations = [validate_proposal(root, proposal) for proposal in proposals]
        pre_review_issues = [
            issue
            for validation in validations
            for issue in validation.get("issues", [])
            if issue.get("code")
            in {"INVALID_METADATA", "SOURCE_NOT_FOUND", "VALIDATION_FAILED"}
        ]
        if pre_review_issues:
            output = {
                "outcome": "invalid_proposal",
                "preflight_id": preflight["preflight_id"],
                "work_contract_id": semantic_contract["contract_id"],
                "validation_errors": pre_review_issues,
                "review_created": False,
                "wiki_changed": False,
                "instruction": (
                    "Correct the reported semantic field or user-owned template, "
                    "then resubmit against the current preflight contract."
                ),
            }
            if args.format == "json":
                print(
                    json.dumps(
                        output,
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    )
                )
            else:
                print("outcome=invalid_proposal")
                for issue in pre_review_issues:
                    print(
                        "error="
                        + str(issue.get("path") or "proposal")
                        + ": "
                        + str(issue.get("message") or issue.get("code"))
                    )
            return 1
        _clear_semantic_validation_marker(root, semantic_contract, assignment)
        proposal_rels = [
            (
                f"{RUNTIME_DIR}/semantic-proposals/"
                f"{proposal['proposal_id']}.json"
            )
            for proposal in proposals
        ]
        for proposal_rel, proposal in zip(proposal_rels, proposals):
            atomic_write_json(resolve_relative(root, proposal_rel), proposal)
        if args.prepare_only:
            prepared = [
                {
                    "proposal_path": proposal_rel,
                    "proposal": proposal,
                    "validation": {
                        key: value
                        for key, value in validation.items()
                        if key != "proposal"
                    },
                }
                for proposal_rel, proposal, validation in zip(
                    proposal_rels,
                    proposals,
                    validations,
                )
            ]
            output = (
                {
                    "outcome": (
                        "prepared"
                        if validations[0]["valid"]
                        else "invalid"
                    ),
                    **prepared[0],
                }
                if len(prepared) == 1
                else {
                    "outcome": (
                        "prepared"
                        if all(item["valid"] for item in validations)
                        else "invalid"
                    ),
                    "proposal_count": len(prepared),
                    "proposals": prepared,
                }
            )
            if args.format == "json":
                print(
                    json.dumps(
                        output,
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    )
                )
            else:
                print(f"outcome={output['outcome']}")
                for item in prepared:
                    print(f"proposal_id={item['proposal']['proposal_id']}")
                    print(f"proposal_path={item['proposal_path']}")
            return 0 if all(item["valid"] for item in validations) else 1
        compact_results = []
        return_codes = []
        for proposal, proposal_rel in zip(proposals, proposal_rels):
            review_case_id = proposal.get("review_case_id")
            if review_case_id:
                current_case = next(
                    (
                        case
                        for case in list_cases(root)
                        if case["case_id"] == review_case_id
                    ),
                    None,
                )
                if current_case is None:
                    print(f"error=review case is no longer active: {review_case_id}")
                    return 1
                child = [
                    sys.executable,
                    str(root / "scripts" / "librarian_tool.py"),
                    "--root",
                    str(root),
                    "decide",
                    "--case",
                    review_case_id,
                    "--action",
                    "modify",
                    "--expected-revision",
                    str(proposal["review_case_revision"]),
                    "--etag",
                    str(proposal.get("review_case_etag") or ""),
                    "--actor",
                    "librarian-agent",
                    "--replacement-proposal",
                    proposal_rel,
                    "--memory-preference",
                    "skip",
                    "--idempotency-key",
                    (
                        f"semantic-refresh:{review_case_id}:"
                        f"{proposal['review_case_revision']}:"
                        f"{proposal['proposal_id']}"
                    ),
                    "--format",
                    "json",
                    "--backend",
                    requested_backend,
                ]
            else:
                child = [
                    sys.executable,
                    str(root / "scripts" / "librarian_tool.py"),
                    "--root",
                    str(root),
                    "apply",
                    "--proposal",
                    proposal_rel,
                    "--format",
                    "json",
                    "--backend",
                    requested_backend,
                ]
            if getattr(args, "safe_wrapper", None):
                child.extend(["--safe-wrapper", args.safe_wrapper])
            if getattr(args, "memory_context", None):
                child.extend(["--memory-context", args.memory_context])
            environment = os.environ.copy()
            environment["LLM_WIKI_TRIGGER"] = args.trigger
            completed = subprocess.run(
                child,
                cwd=root,
                input="",
                capture_output=True,
                text=True,
                check=False,
                timeout=int(policy["limits"]["max_runtime_seconds"]),
                env=environment,
            )
            try:
                result = json.loads(completed.stdout)
            except json.JSONDecodeError:
                print(
                    "error=proposal execution returned invalid JSON: "
                    + (completed.stderr.strip() or completed.stdout[:500])
                )
                return 1
            compact = _compact_submit_result(proposal, result)
            if completed.stderr.strip():
                compact["diagnostic"] = completed.stderr.strip()[:2000]
            compact_results.append(compact)
            return_codes.append(completed.returncode)
            if completed.returncode not in {0, 3}:
                break
        source_disposition = None
        if (
            assignment.get("builder_mode") == "semantic_batch_plan"
            and all(code in {0, 3} for code in return_codes)
        ):
            coverage = semantic.get("source_coverage", [])
            terminal_coverage = [
                item
                for item in coverage
                if isinstance(item, dict)
                and item.get("status") in {"duplicate", "out_of_scope"}
            ]
            if terminal_coverage:
                disposition_recorder = RunRecorder.start(
                    root,
                    goal="record cross-source batch dispositions",
                    mode=policy["mode"],
                    trigger=args.trigger,
                    backend=capabilities["active_backend"],
                    invoker={
                        **capabilities["invocation"],
                        "model": (
                            semantic.get("model")
                            or capabilities["invocation"].get("model")
                        ),
                    },
                    scope={
                        "eligible_inputs": [
                            item["source_ref"]
                            for item in terminal_coverage
                        ],
                        "explicit_exclusions": ["Wiki mutation"],
                        "targets": [],
                    },
                    host_context={
                        "usage": semantic.get("usage"),
                        "usage_measurement": {
                            "source": (
                                "host_reported"
                                if isinstance(semantic.get("usage"), dict)
                                else "not_reported"
                            ),
                            "assignment_estimate_is_total_provider_usage": False,
                        },
                        "context_budget": assignment.get("context_budget"),
                        "model_egress": _semantic_model_egress(
                            root, policy, assignment, semantic
                        ),
                    },
                )
                try:
                    disposition_receipt, disposition_checkpoint = (
                        apply_no_page_disposition(
                            root,
                            disposition_recorder,
                            [
                                item["source_ref"]
                                for item in terminal_coverage
                            ],
                            "; ".join(
                                f"{item['source_ref']}: {item['rationale']}"
                                for item in terminal_coverage
                            ),
                        )
                    )
                except Exception:
                    _record_unexpected_failure(root, disposition_recorder)
                    raise
                source_disposition = {
                    "count": len(terminal_coverage),
                    "receipt_id": disposition_receipt["receipt_id"],
                    "verdict": disposition_receipt["verdict"],
                    "checkpoint_phase": disposition_checkpoint.get("phase"),
                }
        if len(compact_results) == 1:
            output = {
                "preflight_id": preflight["preflight_id"],
                "work_contract_id": semantic_contract["contract_id"],
                **compact_results[0],
            }
        else:
            outcomes = {item["outcome"] for item in compact_results}
            output = {
                "preflight_id": preflight["preflight_id"],
                "work_contract_id": semantic_contract["contract_id"],
                "outcome": (
                    next(iter(outcomes))
                    if len(outcomes) == 1
                    else "completed_with_mixed_outcomes"
                ),
                "proposal_count": len(compact_results),
                "proposals": compact_results,
                "review_batch": _review_batch_summary(compact_results),
            }
        if assignment.get("builder_mode") == "semantic_batch_plan":
            output["source_coverage"] = _source_coverage_summary(
                semantic.get("source_coverage", [])
            )
            output["knowledge_coverage"] = _knowledge_coverage_summary(
                semantic.get("knowledge_candidates", [])
            )
            if source_disposition:
                output["source_disposition"] = source_disposition
        if agent_json:
            output = _agent_submit_output(root, output)
        if args.format == "json":
            _print_json_payload(output, compact=agent_json)
        else:
            print(f"outcome={output['outcome']}")
            for item in compact_results:
                print(f"proposal_id={item['proposal_id']}")
                if item["case"]:
                    print(f"case_id={item['case']['case_id']}")
                print("receipt_id=" + str(item["receipt"]["receipt_id"]))
        failing = next((code for code in return_codes if code not in {0, 3}), None)
        if failing is not None:
            return failing
        if agent_json:
            # A queued Review case is the successful terminal outcome of an
            # agent submission. The JSON outcome carries the lifecycle state.
            return 0
        return 3 if 3 in return_codes else 0
    if command == "adopt":
        profile_by_kind = {
            "v1-wiki": V1_MANAGED_WIKI,
            "molecular": ROOT_MOLECULAR,
        }
        if args.adopt_command == "list":
            output = adoption_registry(root)
        elif args.adopt_command == "discover-molecular":
            output = {
                "operation": "molecular_adoption_discovery",
                "scope": args.scope,
                "roots": discover_molecular_adoption_roots(
                    root, args.scope
                ),
                "note_bodies_opened": False,
            }
        elif args.adopt_command == "deregister":
            output = deregister_adoption(root, args.registration_id)
        else:
            source_profile = profile_by_kind[args.kind]
            output = (
                inspect_adoption(
                    root,
                    source_profile,
                    args.source_root,
                    enable_creation=args.enable_creation,
                )
                if args.adopt_command == "inspect"
                else register_adoption(
                    root,
                    source_profile,
                    args.source_root,
                    enable_creation=args.enable_creation,
                )
            )
        if args.format == "json":
            print(
                json.dumps(
                    output,
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )
            )
        elif args.adopt_command == "list":
            print(
                "registrations="
                + str(len(output.get("registrations", [])))
            )
            for record in output.get("registrations", []):
                print(
                    f"{record['registration_id']} "
                    f"{record['source_profile']} {record['source_root']}"
                )
        elif args.adopt_command == "discover-molecular":
            print("note_bodies_opened=false")
            for candidate in output["roots"]:
                print(f"root={candidate}")
        else:
            registration = output.get("registration") or (
                output.get("inspection") or {}
            ).get("registration")
            if registration:
                print(
                    "registration_id="
                    + str(registration["registration_id"])
                )
                print("source_root=" + str(registration["source_root"]))
            print(
                "idempotent_replay="
                + str(output.get("idempotent_replay", False)).lower()
            )
            print("markdown_mutations=0")
        return 0
    if command == "molecular":
        if args.molecular_command == "project":
            output = project_molecular_surfaces(root, policy)
        elif args.molecular_command == "lint":
            output = lint_molecular_notes(root, policy)
        else:
            output = molecular_status(root, policy)
        if args.format == "json":
            print(
                json.dumps(
                    output,
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )
            )
        else:
            print(f"enabled={str(output['enabled']).lower()}")
            if "root" in output:
                print(f"root={output['root']}")
            print(
                "scan_performed="
                f"{str(output['scan_performed']).lower()}"
            )
            if output.get("graph"):
                for key, value in output["graph"]["counts"].items():
                    print(f"{key}={value}")
            for rel in output.get("changed_files", []):
                print(f"created={rel}")
            for issue in output.get("issues", []):
                print(
                    f"{issue['path']}: {issue['code']} - "
                    f"{issue['message']}"
                )
            for rel in output.get("legacy_compatible", []):
                print(f"legacy_compatible={rel}")
        return 1 if output.get("issues") else 0
    if command == "review":
        if not capabilities["selection_ok"]:
            raise RuntimeError(
                "requested vault-access backend is unavailable or unsafe"
            )
        if args.review_command == 'repair':
            from .review_projection import prepare_review_repair, apply_review_repair
            if not args.confirm_plan:
                output = prepare_review_repair(root, args.case)
            else:
                plan = prepare_review_repair(root, args.case)
                if plan['plan_sha256'] != args.confirm_plan:
                    _print_json_payload({'outcome': 'blocked', 'error': 'Review repair preview changed; inspect the current plan again'})
                    return 4
                recorder = RunRecorder.start(root, goal=f'repair Review projection {args.case}',
                    mode='review-first', trigger='manual', backend=capabilities['active_backend'],
                    invoker=capabilities['invocation'])
                output = apply_review_repair(root, recorder, args.case, args.confirm_plan)
            _print_json_payload(output)
            return 0
        if args.review_command == "project":
            output = rebuild_review_projection(root)
            if args.format == "json":
                print(
                    json.dumps(
                        output,
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    )
                )
            else:
                print(f"active_cases={output['active_cases']}")
                print(f"changed_files={output['changed_files']}")
                print(f"removed_files={output['removed_files']}")
                print(
                    f"stale_human_inputs={len(output['stale_human_inputs'])}"
                )
            return 0 if not output["stale_human_inputs"] else 4

        collected = collect_review_actions(root)
        if collected["issues"]:
            projection = rebuild_review_projection(root)
            output = {
                "applied": [],
                "issues": collected["issues"],
                "projection": projection,
            }
            if args.format == "json":
                print(
                    json.dumps(
                        output,
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    )
                )
            else:
                for issue in output["issues"]:
                    print(f"stale={issue['path']}: {issue['error']}")
            return 4
        try:
            memory_context, memory_reason_codes = _memory_context(root, args)
        except MemoryContractError as exc:
            print(f"error={exc}")
            return 1
        applied = []
        failures = []
        for pending in collected["actions"]:
            case = pending["case"]
            action = pending["action"]
            recorder = RunRecorder.start(
                root,
                goal=f"import Obsidian {action} for Review case {case['case_id']}",
                mode="review-first",
                trigger="manual",
                backend=capabilities["active_backend"],
                invoker={
                    **capabilities["invocation"],
                    "integration": "obsidian-markdown-review",
                },
                memory_context=memory_context,
            )
            try:
                if (
                    case.get("case_type") == "learning_proposal"
                    and action == "approve"
                ):
                    plan = prepare_learning_activation(
                        root,
                        case["case_id"],
                        case["case_revision"],
                        case.get("etag"),
                        args.actor,
                        client_idempotency_key=(
                            f"obsidian:{case['case_id']}:"
                            f"{case['case_revision']}:activate"
                        ),
                    )
                    operation = {
                        "type": "learning_activation",
                        "change_id": plan["candidate"]["change_id"],
                        "candidate_version": plan["candidate"][
                            "candidate_version"
                        ],
                        "target": plan["candidate"]["target"],
                        "decision_id": plan["decision"]["decision_id"],
                        "proof_id": plan["proof"]["proof_id"],
                        "checks": plan["proof"]["checks"],
                    }
                    receipt, checkpoint = apply_learning_changes(
                        root,
                        recorder,
                        plan,
                        verdict="pass",
                        reason_codes=["LEARNING_CHANGE_ACTIVATED"],
                        summary=(
                            "Activated Obsidian-approved librarian learning "
                            f"candidate {plan['candidate']['change_id']}"
                        ),
                        case_id=case["case_id"],
                        terminal_state="applied",
                        operation=operation,
                        allowed_paths=[plan["candidate"]["target"]],
                    )
                    result = {
                        "case": plan["case"],
                        "decision": plan["decision"],
                        "receipt": receipt,
                        "checkpoint": checkpoint,
                    }
                else:
                    result = decide_case(
                        root,
                        recorder,
                        case["case_id"],
                        case["case_revision"],
                        case.get("etag"),
                        action,
                        args.actor,
                        feedback=pending["feedback"],
                        rationale=pending["rationale"],
                        scope=pending["scope"],
                        replacement_proposal=pending[
                            "replacement_proposal"
                        ],
                        client_idempotency_key=(
                            f"obsidian:{case['case_id']}:"
                            f"{case['case_revision']}:{action}"
                        ),
                        context_reason_codes=memory_reason_codes,
                        contradiction_resolution=pending[
                            "contradiction_resolution"
                        ],
                        memory_preference=pending[
                            "memory_preference"
                        ],
                        human_edit=pending["human_edit"],
                        preserve_draft=pending.get("preserve_draft", False),
                        expected_input_hashes=pending.get("input_hashes"),
                        upgrade_merge_content=pending.get(
                            "upgrade_merge_content"
                        ),
                    )
                applied.append(
                    {
                        "case_id": case["case_id"],
                        "action": action,
                        "status": result["case"]["status"],
                        "decision_id": (
                            result.get("decision") or {}
                        ).get("decision_id"),
                        "receipt_id": result["receipt"]["receipt_id"],
                        "confirmation": result.get("confirmation"),
                    }
                )
                preserved_inputs = consume_review_input(root, pending)
                if preserved_inputs:
                    applied[-1]["preserved_concurrent_inputs"] = preserved_inputs
            except GitStateUnsafe as exc:
                receipt = _log_terminal_or_finalize(
                    root,
                    recorder,
                    "held",
                    ["REVIEW_INPUT_STALE"],
                    f"Held invalid Obsidian Review input for {case['case_id']}",
                    case_id=case["case_id"],
                    terminal_state="held",
                )
                failures.append(
                    {
                        "case_id": case["case_id"],
                        "error": str(exc),
                        "receipt_id": receipt["receipt_id"],
                    }
                )
            except GitCheckpointError as exc:
                receipt = _record_unexpected_failure(
                    root,
                    recorder,
                    case_id=case["case_id"],
                    reason_codes=["GIT_CHECKPOINT_FAILED"],
                    operation={
                        "type": "git_checkpoint_failure",
                        "command": "review_sync",
                        "recovery_action": "content_compensated",
                    },
                )
                failures.append(
                    {
                        "case_id": case["case_id"],
                        "error": str(exc),
                        "receipt_id": receipt["receipt_id"] if receipt else None,
                    }
                )
            except StageValidationError as exc:
                receipt = _log_terminal_or_finalize(
                    root,
                    recorder,
                    "failed",
                    ["VALIDATION_FAILED"],
                    (
                        "Obsidian Review input failed staged validation "
                        f"for {case['case_id']}"
                    ),
                    case_id=case["case_id"],
                    operation={
                        "type": "review_sync_validation_failure",
                    },
                )
                failures.append(
                    {
                        "case_id": case["case_id"],
                        "error": str(exc),
                        "receipt_id": receipt["receipt_id"],
                    }
                )
            except (
                BaseRevisionChanged,
                ContractError,
                DecisionError,
                LearningError,
                StaleDecision,
                UnsafePathError,
            ) as exc:
                receipt = _log_terminal_or_finalize(
                    root,
                    recorder,
                    "held",
                    ["REVIEW_INPUT_STALE"],
                    f"Held invalid Obsidian Review input for {case['case_id']}",
                    case_id=case["case_id"],
                    terminal_state="held",
                )
                failures.append(
                    {
                        "case_id": case["case_id"],
                        "error": str(exc),
                        "receipt_id": receipt["receipt_id"],
                    }
                )
        projection = rebuild_review_projection(root)
        output = {
            "applied": applied,
            "issues": failures,
            "projection": projection,
        }
        if args.format == "json":
            print(
                json.dumps(
                    output,
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )
            )
        else:
            print(f"applied={len(applied)}")
            print(f"issues={len(failures)}")
            print(f"active_cases={projection['active_cases']}")
        return 0 if not failures else 3
    if command == "status":
        if not capabilities["selection_ok"]:
            raise RuntimeError("requested vault-access backend is unavailable or unsafe")
        payload = status_snapshot(root)
        if args.format == "json":
            print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        elif args.format == "markdown":
            print(status_markdown(root), end="")
        else:
            _print_status(payload)
        return 0
    if command == "learning":
        if not capabilities["selection_ok"]:
            raise RuntimeError(
                "requested vault-access backend is unavailable or unsafe"
            )
        if args.learning_command == "list":
            output = learning_snapshot(root)
            if args.format == "json":
                print(
                    json.dumps(
                        output,
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    )
                )
            else:
                print(
                    " ".join(
                        f"{key}={value}"
                        for key, value in sorted(
                            output["counts"].items()
                        )
                    )
                    or "guidance=0"
                )
                for entry in output["guidance"]:
                    print(
                        f"{entry['guidance_id']} "
                        f"status={entry['status']} "
                        f"scope={entry['scope']} "
                        f"replay={'yes' if entry['replay_ready'] else 'no'}"
                    )
            return 0
        recorder = RunRecorder.start(
            root,
            goal=(
                f"{args.learning_command} reusable librarian guidance"
            ),
            mode=policy["mode"],
            trigger="manual",
            backend=capabilities["active_backend"],
            invoker=capabilities["invocation"],
        )
        if args.learning_command in {"propose", "activate"}:
            try:
                if args.learning_command == "propose":
                    candidate = load_json(
                        resolve_relative(root, args.candidate)
                    )
                    plan = prepare_learning_proposal(
                        root,
                        candidate,
                        recorder.run_id,
                    )
                    case = plan["case"]
                    operation = {
                        "type": "learning_proposal",
                        "change_id": plan["candidate"]["change_id"],
                        "candidate_version": plan["candidate"][
                            "candidate_version"
                        ],
                        "target": plan["candidate"]["target"],
                        "evidence_decisions": plan["candidate"][
                            "evidence_decisions"
                        ],
                        "replay_fixtures": plan["candidate"][
                            "replay_fixtures"
                        ],
                    }
                    receipt, checkpoint = apply_learning_changes(
                        root,
                        recorder,
                        plan,
                        verdict="held",
                        reason_codes=["LEARNING_CHANGE_PROPOSED"],
                        summary=(
                            "Queued replay-backed librarian learning "
                            f"candidate {plan['candidate']['change_id']}"
                        ),
                        case_id=case["case_id"],
                        terminal_state="held",
                        operation=operation,
                    )
                    output = {
                        "case": case,
                        "candidate": plan["candidate"],
                        "receipt": receipt,
                        "checkpoint": checkpoint,
                    }
                else:
                    plan = prepare_learning_activation(
                        root,
                        args.case,
                        args.expected_revision,
                        args.etag,
                        args.actor,
                    )
                    operation = {
                        "type": "learning_activation",
                        "change_id": plan["candidate"]["change_id"],
                        "candidate_version": plan["candidate"][
                            "candidate_version"
                        ],
                        "target": plan["candidate"]["target"],
                        "decision_id": plan["decision"]["decision_id"],
                        "proof_id": plan["proof"]["proof_id"],
                        "checks": plan["proof"]["checks"],
                    }
                    receipt, checkpoint = apply_learning_changes(
                        root,
                        recorder,
                        plan,
                        verdict="pass",
                        reason_codes=["LEARNING_CHANGE_ACTIVATED"],
                        summary=(
                            "Activated explicitly approved librarian "
                            f"learning candidate {plan['candidate']['change_id']}"
                        ),
                        case_id=plan["case"]["case_id"],
                        terminal_state="applied",
                        operation=operation,
                        allowed_paths=[plan["candidate"]["target"]],
                    )
                    output = {
                        "case": plan["case"],
                        "candidate": plan["candidate"],
                        "decision": plan["decision"],
                        "proof": plan["proof"],
                        "receipt": receipt,
                        "checkpoint": checkpoint,
                    }
            except (
                LearningError,
                BaseRevisionChanged,
                ContractError,
                UnsafePathError,
            ) as exc:
                receipt = _log_terminal_or_finalize(
                    root,
                    recorder,
                    "failed",
                    ["LEARNING_FIXTURE_FAILED"],
                    "Rejected librarian learning candidate",
                    case_id=getattr(args, "case", None),
                    operation={
                        "type": "learning_validation_failure",
                        "command": args.learning_command,
                    },
                )
                output = {"error": str(exc), "receipt": receipt}
                exit_code = 1
            except GitStateUnsafe as exc:
                receipt = _log_terminal_or_finalize(
                    root,
                    recorder,
                    "held",
                    ["GIT_STATE_UNSAFE"],
                    "Held librarian learning candidate because Git state is unsafe",
                    case_id=getattr(args, "case", None),
                    terminal_state="held",
                    operation={
                        "type": "learning_git_hold",
                        "command": args.learning_command,
                    },
                )
                output = {"error": str(exc), "receipt": receipt}
                exit_code = 5
            except GitCheckpointError as exc:
                receipt = _record_unexpected_failure(
                    root,
                    recorder,
                    case_id=getattr(args, "case", None),
                    reason_codes=["GIT_CHECKPOINT_FAILED"],
                    operation={
                        "type": "git_checkpoint_failure",
                        "command": f"learning_{args.learning_command}",
                        "recovery_action": "content_compensated",
                    },
                )
                output = {"error": str(exc), "receipt": receipt}
                exit_code = 1
            else:
                exit_code = 0
            if args.format == "json":
                print(
                    json.dumps(
                        output,
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    )
                )
            else:
                if output.get("error"):
                    print(f"error={output['error']}")
                else:
                    print(f"case_id={output['case']['case_id']}")
                    print(f"case_status={output['case']['status']}")
                print(f"receipt_id={output['receipt']['receipt_id']}")
            return exit_code
        try:
            if args.learning_command == "manage":
                operation = plan_learning_lifecycle(
                    root,
                    args.decision,
                    args.action,
                    args.actor,
                    args.rationale,
                    args.replacement_decision,
                )
                reason_code = {
                    "expire": "LEARNING_EXPIRED",
                    "forget": "LEARNING_FORGOTTEN",
                    "supersede": "LEARNING_SUPERSEDED",
                }[args.action]
                summary = (
                    f"{args.action.title()} reusable librarian "
                    f"guidance {args.decision}"
                )
            else:
                operation = plan_provider_acknowledgement(
                    root,
                    args.receipt,
                    args.status,
                    args.provider,
                    args.provider_ref,
                )
                reason_code = (
                    "LEARNING_PROVIDER_ACTION_FAILED"
                    if args.status in {"failed", "unsupported"}
                    else "LEARNING_PROVIDER_ACTION_ACKNOWLEDGED"
                )
                summary = (
                    "Recorded provider-native librarian guidance "
                    f"action for {args.receipt}"
                )
        except LearningError as exc:
            receipt = _log_terminal_or_finalize(
                root,
                recorder,
                "failed",
                ["VALIDATION_FAILED"],
                "Rejected invalid librarian guidance lifecycle action",
                operation={
                    "type": "learning_validation_failure",
                },
            )
            output = {
                "error": str(exc),
                "receipt": receipt,
            }
            if args.format == "json":
                print(
                    json.dumps(
                        output,
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    )
                )
            else:
                print(f"error={exc}")
                print(f"receipt_id={receipt['receipt_id']}")
            return 1
        receipt, checkpoint = apply_logged_operation(
            root,
            recorder,
            "pass",
            [reason_code],
            summary,
            operation=operation,
        )
        output = {
            "operation": operation,
            "receipt": receipt,
            "checkpoint": checkpoint,
            "learning": learning_snapshot(root),
        }
        if args.format == "json":
            print(
                json.dumps(
                    output,
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )
            )
        else:
            print(
                f"action={operation.get('action', args.learning_command)}"
            )
            print(f"receipt_id={receipt['receipt_id']}")
        return 0
    if command == "recover":
        if not capabilities["selection_ok"]:
            raise RuntimeError(
                "requested vault-access backend is unavailable or unsafe"
            )
        if args.checkpoint_receipt:
            from .review_checkpoint import preview_queue_checkpoint, complete_queue_checkpoint
            try:
                if args.preview:
                    if args.plan_file or args.plan_id:raise ValueError("Preview and confirmation are separate actions")
                    payload = preview_queue_checkpoint(root, args.checkpoint_receipt)
                else:
                    if not args.plan_file or not args.plan_id:raise ValueError("Preview, review, then provide the exact plan file and plan ID")
                    plan = json.load(sys.stdin) if args.plan_file == "-" else load_json(resolve_relative(root,args.plan_file))
                    if plan.get("receipt_id") != args.checkpoint_receipt:raise ValueError("Receipt and reviewed plan disagree")
                    payload = complete_queue_checkpoint(root, plan, args.plan_id)
                exit_code = 1 if payload.get("ok") is False else 0
            except (GitCheckpointError, RecoveryConflict, TransactionError, ValueError, OSError) as exc:
                payload = {"ok": False, "reason_codes": ["RECOVERY_CONFLICT"], "error": str(exc)}
                exit_code = 1
            print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) if args.format == "json" else str(payload))
            return exit_code
        if args.preview or args.plan_file or args.plan_id:
            raise ValueError("Queue checkpoint plan arguments require --checkpoint-receipt")
        run_ids = (
            [checkpoint["run_id"] for checkpoint in incomplete_transactions(root)]
            if args.all
            else [args.run]
        )
        results = _recover_incomplete_runs(
            root,
            run_ids,
            policy,
            capabilities,
        )
        payload = {
            "ok": all(item["ok"] for item in results),
            "count": len(results),
            "results": results,
        }
        if args.format == "json":
            print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            if not results:
                print("No incomplete transactions found.")
            for item in results:
                status = "recovered" if item["ok"] else "failed"
                print(f"{item['run_id']}={status}")
                if item.get("error"):
                    print(f"  error={item['error']}")
        return 0 if payload["ok"] else 1
    if command == "episode":
        try:
            payload = render_episode(root, args.receipt)
        except MemoryContractError as exc:
            print(f"error={exc}")
            return 1
        if args.format == "markdown":
            print(render_episode_markdown(payload), end="")
        else:
            print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if command == "memory":
        if args.memory_command == "check":
            try:
                payload = (
                    record_memory_readiness(
                        root,
                        load_json(
                            resolve_relative(root, args.context)
                        ),
                    )
                    if args.context
                    else memory_readiness(root)
                )
            except (
                ContractError,
                MemoryReadinessError,
                OSError,
                UnsafePathError,
            ) as exc:
                print(f"error={exc}")
                return 1
            if args.format == "json":
                print(
                    json.dumps(
                        payload,
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    )
                )
            else:
                print(f"provider={payload['provider'] or 'none'}")
                print(f"status={payload['status']}")
                print(f"scope={payload['check_scope']}")
                print(f"message={payload['message']}")
            return 0
        if args.memory_command == "harvest":
            if args.limit < 0 or args.limit > 100:
                print("error=limit must be between 0 and 100")
                return 1
            payload = harvest_episodes(root, args.limit)
            if args.format == "json":
                print(
                    json.dumps(
                        {"episodes": payload, "count": len(payload)},
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    )
                )
            else:
                print(f"eligible_unhandled={len(payload)}")
                for episode in payload:
                    handling = episode["memory_eligibility"]["handling"]
                    print(
                        f"- {episode['episode_id']} "
                        f"receipt={episode['receipt_id']} handling={handling}"
                    )
            return 0
        try:
            episode = render_episode(root, args.receipt)
        except MemoryContractError as exc:
            print(f"error={exc}")
            return 1
        existing = memory_ack(root, args.episode)
        if (
            existing
            and existing.get("source_receipt_id") == args.receipt
            and existing.get("status") == args.status
            and existing.get("provider") == args.provider
            and existing.get("provider_ref") == args.provider_ref
            and existing.get("episode_content_sha256")
            == episode["content_sha256"]
        ):
            output = {
                "idempotent_replay": True,
                "acknowledgement": existing,
            }
            if args.format == "json":
                print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
            else:
                print("idempotent_replay=true")
                print(f"episode_id={args.episode}")
                print(f"provider_status={args.status}")
            return 0
        recorder = RunRecorder.start(
            root,
            goal=f"acknowledge native memory result for {args.episode}",
            mode=policy["mode"],
            trigger="manual",
            backend=capabilities["active_backend"],
            invoker=capabilities["invocation"],
        )
        try:
            acknowledgement, replay = acknowledge_episode(
                root,
                args.episode,
                args.receipt,
                args.status,
                args.provider,
                args.provider_ref,
                recorder.run["receipt_id"],
            )
        except MemoryContractError as exc:
            recorder.finalize("failed", ["VALIDATION_FAILED"])
            print(f"error={exc}")
            return 1
        reason = (
            "MEMORY_RETAIN_FAILED"
            if args.status == "failed"
            else "MEMORY_ACKNOWLEDGED"
        )
        receipt = recorder.finalize(
            "pass",
            [reason],
            operation={
                "type": "memory_acknowledge",
                "episode_id": args.episode,
                "source_receipt_id": args.receipt,
                "provider_status": args.status,
            },
        )
        index_receipt(root, receipt)
        output = {
            "idempotent_replay": replay,
            "acknowledgement": acknowledgement,
            "receipt": receipt,
        }
        if args.format == "json":
            print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print(f"episode_id={args.episode}")
            print(f"provider_status={args.status}")
            print(f"receipt_id={receipt['receipt_id']}")
        return 0
    if command == "knowledge":
        if args.knowledge_command == "status":
            output = projection_status(root)
        else:
            if not capabilities["selection_ok"]:
                raise RuntimeError("requested vault-access backend is unavailable or unsafe")
            try:
                output = import_knowledge_bundle(
                    root,
                    Path(args.input).expanduser().resolve(),
                    adapter=args.adapter,
                    dry_run=bool(args.dry_run),
                    trigger=args.trigger,
                    backend=capabilities["active_backend"],
                    invoker=capabilities["invocation"],
                )
            except KnowledgeProjectionError as exc:
                if args.format == "json":
                    print(json.dumps({"error": str(exc)}, ensure_ascii=False))
                else:
                    print(f"error={exc}")
                return 1
        if args.format == "json":
            print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
        elif args.knowledge_command == "status":
            print(f"enabled={str(output['enabled']).lower()}")
            print(f"snapshots={output['snapshot_count']}")
            print("export_only=true")
            print("live_provider_connection=false")
        else:
            counts = output["plan"]["counts"]
            print(f"imported={counts['imported']} tombstoned={counts['tombstoned']} unchanged={counts['unchanged']}")
            print(f"receipt_id={output['receipt']['receipt_id']}")
        return 0
    if command == "decide":
        agent_json = args.format == "agent-json"
        if agent_json:
            args.format = "json"
        if not capabilities["selection_ok"]:
            raise RuntimeError("requested vault-access backend is unavailable or unsafe")
        replacement = None
        if args.replacement_proposal:
            replacement = load_json(resolve_relative(root, args.replacement_proposal))
        feedback = args.feedback
        if args.feedback_file:
            try:
                feedback = resolve_relative(root, args.feedback_file).read_text(
                    encoding="utf-8"
                ).strip()
            except (OSError, UnicodeError, UnsafePathError) as exc:
                print(f"error=unable to read feedback file: {exc}")
                return 1
        merge_content = None
        if args.merge_candidate:
            try:
                merge_content = resolve_relative(
                    root,
                    args.merge_candidate,
                ).read_text(encoding="utf-8")
            except (OSError, UnicodeError) as exc:
                print(f"error=unable to read migration merge candidate: {exc}")
                return 1
        try:
            memory_context, memory_reason_codes = _memory_context(root, args)
        except MemoryContractError as exc:
            print(f"error={exc}")
            return 1
        recorder = RunRecorder.start(
            root,
            goal=f"{args.action} Review case {args.case}",
            mode=policy["mode"],
            trigger="rail" if os.environ.get("LLM_WIKI_RAIL_ACTION") else "manual",
            backend=capabilities["active_backend"],
            invoker=capabilities["invocation"],
            memory_context=memory_context,
        )
        try:
            output = decide_case(
                root,
                recorder,
                args.case,
                args.expected_revision,
                args.etag,
                args.action,
                args.actor,
                feedback=feedback,
                rationale=args.rationale,
                scope=args.scope,
                expires_at=args.expires_at,
                replacement_proposal=replacement,
                client_idempotency_key=args.idempotency_key,
                context_reason_codes=memory_reason_codes,
                contradiction_resolution=args.contradiction_resolution,
                memory_preference=args.memory_preference,
                upgrade_merge_content=merge_content,
                preserve_draft=args.preserve_draft,
            )
            if output.get("stale"):
                exit_code = 4
            else:
                exit_code = 0 if output["receipt"]["verdict"] == "pass" else 3
        except StaleDecision as exc:
            receipt = _log_terminal_or_finalize(
                root,
                recorder,
                "held",
                ["TARGET_REVISION_CHANGED"],
                f"Rejected stale Review action for {args.case}",
                case_id=args.case,
                terminal_state="held",
            )
            output = {"error": str(exc), "stale": True, "receipt": receipt}
            exit_code = 4
        except GitStateUnsafe as exc:
            receipt = recorder.finalize(
                "held",
                ["GIT_STATE_UNSAFE"],
                case_id=args.case,
                terminal_state="held",
            )
            output = {"error": str(exc), "stale": False, "receipt": receipt}
            exit_code = 5
        except GitCheckpointError as exc:
            receipt = _record_unexpected_failure(
                root,
                recorder,
                case_id=args.case,
                reason_codes=["GIT_CHECKPOINT_FAILED"],
                operation={
                    "type": "git_checkpoint_failure",
                    "command": "decide",
                    "recovery_action": "content_compensated",
                },
            )
            output = {
                "error": str(exc),
                "stale": False,
                "receipt": receipt,
                **_checkpoint_failure_context(root, recorder),
            }
            exit_code = 1
        except DecisionError as exc:
            receipt = _log_terminal_or_finalize(
                root,
                recorder,
                "failed",
                ["VALIDATION_FAILED"],
                f"Review action failed for {args.case}",
                case_id=args.case,
            )
            output = {"error": str(exc), "stale": False, "receipt": receipt}
            exit_code = 1
        except StageValidationError as exc:
            receipt = _log_terminal_or_finalize(
                root,
                recorder,
                "failed",
                ["VALIDATION_FAILED"],
                f"Review action failed staged validation for {args.case}",
                case_id=args.case,
            )
            output = {
                "error": str(exc),
                "stale": False,
                "receipt": receipt,
            }
            exit_code = 1
        if agent_json:
            output = _agent_decision_output(root, output)
        if args.format == "json":
            print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            if output.get("error"):
                print(f"error={output['error']}")
            else:
                print(f"decision_id={output['decision']['decision_id']}")
                print(f"case_status={output['case']['status']}")
                if output.get("confirmation"):
                    print(
                        "confirmation="
                        f"{output['confirmation']['headline']} — "
                        f"{output['confirmation']['detail']}"
                    )
            print(f"verdict={output['receipt']['verdict']}")
            print(f"receipt_id={output['receipt']['receipt_id']}")
        return exit_code
    if command == "undo":
        if not capabilities["selection_ok"]:
            raise RuntimeError("requested vault-access backend is unavailable or unsafe")
        recorder = RunRecorder.start(
            root,
            goal=f"undo automatic receipt {args.receipt}",
            mode=policy["mode"],
            trigger="manual",
            backend=capabilities["active_backend"],
            invoker=capabilities["invocation"],
        )
        try:
            receipt, checkpoint = undo_receipt(root, recorder, args.receipt)
            output = {"receipt": receipt, "checkpoint": checkpoint}
            exit_code = 0
        except BaseRevisionChanged as exc:
            receipt = _log_terminal_or_finalize(
                root,
                recorder,
                "held",
                ["TARGET_REVISION_CHANGED"],
                f"Undo held because content changed after {args.receipt}",
                terminal_state="held",
            )
            output = {"error": str(exc), "stale": True, "receipt": receipt}
            exit_code = 4
        except UndoError as exc:
            receipt = _log_terminal_or_finalize(
                root,
                recorder,
                "failed",
                ["VALIDATION_FAILED"],
                f"Undo failed for {args.receipt}",
            )
            output = {"error": str(exc), "stale": False, "receipt": receipt}
            exit_code = 1
        except GitCheckpointError as exc:
            receipt = _record_unexpected_failure(
                root,
                recorder,
                reason_codes=["GIT_CHECKPOINT_FAILED"],
                operation={
                    "type": "git_checkpoint_failure",
                    "command": "undo",
                    "of_receipt": args.receipt,
                    "recovery_action": "content_compensated",
                },
            )
            output = {
                "error": str(exc),
                "stale": False,
                "receipt": receipt,
            }
            exit_code = 1
        if args.format == "json":
            print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            if output.get("error"):
                print(f"error={output['error']}")
            print(f"verdict={output['receipt']['verdict']}")
            print(f"receipt_id={output['receipt']['receipt_id']}")
        return exit_code
    if command == "validate":
        proposal_path = resolve_relative(root, args.proposal)
        proposal_input = load_json(proposal_path)
        if not capabilities["selection_ok"]:
            raise RuntimeError("requested vault-access backend is unavailable or unsafe")
        try:
            memory_context, memory_reason_codes = _memory_context(root, args)
        except MemoryContractError as exc:
            print(f"error={exc}")
            return 1
        recorder = RunRecorder.start(
            root,
            goal=f"validate proposal {args.proposal}",
            mode=proposal_input.get("mode", policy["mode"]),
            trigger="manual",
            backend=capabilities["active_backend"],
            invoker=capabilities["invocation"],
            memory_context=memory_context,
            **_proposal_run_contract(root, proposal_input),
        )
        validation = validate_proposal(root, proposal_input)
        validation["reason_codes"] = sorted(
            set(validation["reason_codes"]) | set(memory_reason_codes)
        )
        proposal = validation["proposal"]
        atomic_write_json(recorder.run_dir / "proposal.json", proposal)
        case = None
        if not validation["valid"]:
            verdict = "failed"
            exit_code = 1
            summary = "Librarian proposal validation failed"
        elif validation["auto_eligible"]:
            verdict = "continue"
            exit_code = 0
            summary = "Librarian proposal passed deterministic validation"
        else:
            case = _hold_validation(root, recorder, validation)
            verdict = "held"
            exit_code = 3
            summary = (
                f"Librarian proposal is waiting in Review case {case['case_id']}"
                if case
                else "Review backlog limit paused a low-priority proposal"
            )
        try:
            if case:
                receipt, checkpoint = apply_held_proposal(
                    root,
                    recorder,
                    case,
                    proposal,
                    validation,
                    summary,
                )
            else:
                receipt, checkpoint = apply_logged_operation(
                    root,
                    recorder,
                    verdict,
                    validation["reason_codes"],
                    summary,
                    proposal_id=proposal.get("proposal_id"),
                )
        except GitCheckpointError as exc:
            receipt = _record_unexpected_failure(
                root,
                recorder,
                proposal_id=proposal.get("proposal_id"),
                case_id=(case or {}).get("case_id"),
                reason_codes=["GIT_CHECKPOINT_FAILED"],
                operation={
                    "type": "git_checkpoint_failure",
                    "recovery_action": "content_compensated",
                },
            )
            output = {
                "validation": {
                    key: value
                    for key, value in validation.items()
                    if key != "proposal"
                },
                "proposal": proposal,
                "case": None,
                "receipt": receipt,
                **_checkpoint_failure_context(root, recorder, case),
                "error": str(exc)[:2000],
            }
            if args.format == "json":
                print(
                    json.dumps(
                        output,
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    )
                )
            else:
                print(f"error={output['error']}")
                print(f"verdict={receipt['verdict']}")
                print(f"receipt_id={receipt['receipt_id']}")
            return 1
        except Exception:
            _record_unexpected_failure(
                root,
                recorder,
                proposal_id=proposal.get("proposal_id"),
            )
            raise
        output = {
            "validation": {key: value for key, value in validation.items() if key != "proposal"},
            "proposal": proposal,
            "case": case,
            "receipt": receipt,
        }
        if args.format == "json":
            print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            for reason in _reason_messages(root, validation["reason_codes"]):
                print(f"[{reason['severity']}] {reason['code']} - {reason['message']}")
            for issue in validation["issues"]:
                print(f"- {issue['message']}")
            if case:
                print(f"case_id={case['case_id']}")
            print(f"verdict={verdict}")
            print(f"receipt_id={receipt['receipt_id']}")
        return exit_code
    if command == "apply":
        proposal_path = resolve_relative(root, args.proposal)
        proposal_input = load_json(proposal_path)
        normalized = normalize_proposal(proposal_input)
        previous = applied_receipt_for_proposal(root, normalized["proposal_id"])
        if previous:
            output = {"idempotent_replay": True, "receipt": previous}
            if args.format == "json":
                print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
            else:
                print("idempotent_replay=true")
                print(f"receipt_id={previous['receipt_id']}")
            return 0
        if not capabilities["selection_ok"]:
            raise RuntimeError("requested vault-access backend is unavailable or unsafe")
        try:
            memory_context, memory_reason_codes = _memory_context(root, args)
        except MemoryContractError as exc:
            print(f"error={exc}")
            return 1
        recorder = RunRecorder.start(
            root,
            goal=f"apply proposal {args.proposal}",
            mode=normalized.get("mode", policy["mode"]),
            trigger="manual",
            backend=capabilities["active_backend"],
            invoker=capabilities["invocation"],
            memory_context=memory_context,
            **_proposal_run_contract(root, normalized),
        )
        validation = validate_proposal(root, normalized)
        validation["reason_codes"] = sorted(
            set(validation["reason_codes"]) | set(memory_reason_codes)
        )
        proposal = validation["proposal"]
        atomic_write_json(recorder.run_dir / "proposal.json", proposal)
        if not validation["valid"]:
            receipt, checkpoint = apply_logged_operation(
                root,
                recorder,
                "failed",
                validation["reason_codes"],
                "Librarian proposal application failed validation",
                proposal_id=proposal["proposal_id"],
            )
            output = {"validation": validation, "case": None, "receipt": receipt}
            exit_code = 1
        elif not validation["auto_eligible"]:
            case = _hold_validation(root, recorder, validation)
            try:
                if case:
                    receipt, checkpoint = apply_held_proposal(
                        root,
                        recorder,
                        case,
                        proposal,
                        validation,
                        f"Librarian proposal is waiting in Review case {case['case_id']}",
                    )
                else:
                    receipt, checkpoint = apply_logged_operation(
                        root,
                        recorder,
                        "held",
                        validation["reason_codes"],
                        "Review backlog limit paused a low-priority proposal",
                        proposal_id=proposal["proposal_id"],
                        terminal_state="held",
                    )
                output = {
                    "validation": validation,
                    "case": case,
                    "receipt": receipt,
                }
                exit_code = 3
            except GitCheckpointError as exc:
                receipt = _record_unexpected_failure(
                    root,
                    recorder,
                    proposal_id=proposal["proposal_id"],
                    case_id=(case or {}).get("case_id"),
                    reason_codes=["GIT_CHECKPOINT_FAILED"],
                    operation={
                        "type": "git_checkpoint_failure",
                        "recovery_action": "content_compensated",
                    },
                )
                output = {
                    "validation": {
                        key: value
                        for key, value in validation.items()
                        if key != "proposal"
                    },
                    "case": None,
                    "receipt": receipt,
                    **_checkpoint_failure_context(root, recorder, case),
                    "error": str(exc)[:2000],
                }
                exit_code = 1
        else:
            try:
                receipt, checkpoint = apply_validated_proposal(
                    root,
                    recorder,
                    proposal,
                    validation["reason_codes"],
                )
                output = {
                    "validation": {key: value for key, value in validation.items() if key != "proposal"},
                    "case": None,
                    "receipt": receipt,
                    "checkpoint": checkpoint,
                }
                exit_code = 0
            except GitStateUnsafe as exc:
                validation["reason_codes"] = sorted(
                    set(validation["reason_codes"]) | {"GIT_STATE_UNSAFE"}
                )
                validation["auto_eligible"] = False
                case = _hold_validation(root, recorder, validation)
                if case:
                    receipt, checkpoint = apply_held_proposal(
                        root,
                        recorder,
                        case,
                        proposal,
                        validation,
                        f"Git state held proposal in Review: {exc}",
                    )
                else:
                    receipt, checkpoint = apply_logged_operation(
                        root,
                        recorder,
                        "held",
                        validation["reason_codes"],
                        "Review backlog limit paused a Git-held proposal",
                        proposal_id=proposal["proposal_id"],
                        terminal_state="held",
                    )
                output = {
                    "validation": {
                        key: value
                        for key, value in validation.items()
                        if key != "proposal"
                    },
                    "case": case,
                    "receipt": receipt,
                    "checkpoint": checkpoint,
                }
                exit_code = 3
            except BaseRevisionChanged as exc:
                interrupted = checkpoint_path(root, recorder.run_id)
                if interrupted.exists():
                    recover_transaction(root, recorder.run_id)
                    failed = recorder.finalize(
                        "failed",
                        ["TARGET_REVISION_CHANGED"],
                        proposal_id=proposal["proposal_id"],
                        operation={
                            "type": "apply_attempt",
                            "recovery_action": "compensated_before_hold",
                        },
                    )
                    index_receipt(root, failed)
                    recorder = RunRecorder.start(
                        root,
                        goal=f"hold stale proposal {args.proposal}",
                        mode=normalized.get("mode", policy["mode"]),
                        trigger="manual",
                        backend=capabilities["active_backend"],
                        invoker=capabilities["invocation"],
                        memory_context=memory_context,
                        **_proposal_run_contract(root, normalized),
                    )
                    atomic_write_json(recorder.run_dir / "proposal.json", proposal)
                validation["reason_codes"] = sorted(
                    set(validation["reason_codes"])
                    | {"TARGET_REVISION_CHANGED"}
                )
                validation["auto_eligible"] = False
                case = _hold_validation(root, recorder, validation)
                if case:
                    receipt, checkpoint = apply_held_proposal(
                        root,
                        recorder,
                        case,
                        proposal,
                        validation,
                        f"Target revision changed before apply: {exc}",
                    )
                else:
                    receipt, checkpoint = apply_logged_operation(
                        root,
                        recorder,
                        "held",
                        validation["reason_codes"],
                        "Review backlog limit paused a stale proposal",
                        proposal_id=proposal["proposal_id"],
                        terminal_state="held",
                    )
                output = {
                    "validation": {
                        key: value
                        for key, value in validation.items()
                        if key != "proposal"
                    },
                    "case": case,
                    "receipt": receipt,
                    "checkpoint": checkpoint,
                }
                exit_code = 3
            except GitCheckpointError as exc:
                receipt = _record_unexpected_failure(
                    root,
                    recorder,
                    proposal_id=proposal["proposal_id"],
                    reason_codes=["GIT_CHECKPOINT_FAILED"],
                    operation={
                        "type": "git_checkpoint_failure",
                        "recovery_action": "content_compensated",
                    },
                )
                output = {
                    "validation": {
                        key: value
                        for key, value in validation.items()
                        if key != "proposal"
                    },
                    "case": None,
                    "receipt": receipt,
                    **_checkpoint_failure_context(root, recorder),
                    "error": str(exc)[:2000],
                }
                exit_code = 1
            except Exception:
                _record_unexpected_failure(
                    root,
                    recorder,
                    proposal_id=proposal["proposal_id"],
                )
                raise
        if args.format == "json":
            print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            for reason in _reason_messages(root, validation["reason_codes"]):
                print(f"[{reason['severity']}] {reason['code']} - {reason['message']}")
            if output.get("case"):
                print(f"case_id={output['case']['case_id']}")
            print(f"verdict={output['receipt']['verdict']}")
            print(f"receipt_id={output['receipt']['receipt_id']}")
        return exit_code
    if command == "scan":
        if not capabilities["selection_ok"]:
            raise RuntimeError("requested vault-access backend is unavailable or unsafe")
        recorder = RunRecorder.start(
            root,
            goal="scan Raw source state",
            mode=policy["mode"],
            trigger=args.trigger,
            backend=capabilities["active_backend"],
            invoker=capabilities["invocation"],
        )
        try:
            payload = scan_source_state(root, update=False)
            if payload["actionable_count"] and not args.no_update:
                receipt, checkpoint = apply_source_scan(root, recorder, payload)
            else:
                # No-op and explicit dry-run scans stay receipt-only. This
                # avoids log-only Git commits and keeps the next apply clean.
                verdict = "continue" if payload["actionable_count"] else "pass"
                receipt = recorder.finalize(
                    verdict,
                    payload["reason_codes"],
                    affected_paths=[],
                )
        except Exception:
            recorder.finalize("failed", ["VALIDATION_FAILED"])
            raise
        if args.format == "json":
            print(json.dumps({"scan": payload, "receipt": receipt}, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            _print_scan(root, payload, receipt)
        return 2 if payload["actionable_count"] else 0
    return 1
