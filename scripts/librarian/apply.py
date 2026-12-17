from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .contracts import canonical_json, load_json
from .git_backend import (
    assert_paths_clean,
    create_checkpoint_commit,
    repository_parent,
)
from .logs import index_receipt, project_human_log
from .locations import resolve_locations
from .paths import (
    DURABLE_EVIDENCE_INDEX,
    DURABLE_REVIEW_CASES_INDEX,
    DURABLE_SOURCE_INDEX,
    review_case_rel,
    review_cases_root,
)
from .proposals import proposal_access_report
from .research_evidence import evidence_index_text, load_evidence_index
from .revisions import (
    RevisionLedgerError,
    append_revision_observation,
    observe_file_revision,
)
from .runs import RunRecorder, load_receipts, utc_now
from .settings import load_effective_policy
from .sources import scan_source_state, source_index_records
from .storage import atomic_write_text, resolve_relative
from .transactions import (
    InjectedCrash,
    TransactionError,
    apply_transaction,
    file_sha256,
    finalize_transaction,
    record_git_commit,
    recover_transaction,
)
from .verification import (
    NOTE_VERIFICATION_HASH_METHOD,
    note_verification_sha256,
    verification_events,
)


class StageValidationError(TransactionError):
    pass


def _record_proposal_revisions(
    root: Path,
    proposal: Dict[str, Any],
    access: Dict[str, Any],
    receipt_id: str,
    human_edit: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Mirror applied canonical targets into the hidden provenance ledger.

    This runs after file application and before the receipt is finalized. A
    partial ledger failure never rolls back already receipt-bound knowledge;
    the exact result is carried in the receipt so a later repair can replay it.
    """

    locations = resolve_locations(root)
    collection_by_target = {
        decision.get("path"): decision.get("collection_id")
        for decision in access.get("decisions", [])
        if decision.get("allow") and decision.get("collection_id")
    }
    agents = [
        {
            "agent_id": "agentic-librarian",
            "role": "writer",
            "kind": "ai",
            "assertion_basis": "librarian_receipt",
        }
    ]
    if human_edit:
        agents.append(
            {
                "agent_id": "reviewing-human",
                "role": "editor",
                "kind": "human",
                "assertion_basis": "user_confirmation",
            }
        )
    records = []
    failures = []
    for change in proposal.get("changes", []):
        if not isinstance(change, dict):
            continue
        operation = change.get("operation")
        source = change.get("path")
        targets = []
        if isinstance(source, str):
            targets.append(
                (source, operation == "delete" or operation == "move")
            )
        destination = change.get("to")
        if operation == "move" and isinstance(destination, str):
            targets.append((destination, False))
        for locator, deleted in targets:
            # Access uses selected vault coordinates; ledger/file/receipt
            # locators remain relative to the operational Library root.
            collection_id = collection_by_target.get(
                locations.note_relative(locator)
            )
            if not collection_id:
                failures.append(
                    {
                        "path": locator,
                        "error": "missing evaluated collection identity",
                    }
                )
                continue
            try:
                verification = None
                if (
                    not deleted
                    and proposal.get("approved_from_proposal_id")
                    and isinstance(change.get("content"), str)
                    and locator.endswith(".md")
                ):
                    human_events = [
                        event
                        for event in verification_events(change["content"])
                        if str(event.get("by", "")).startswith("human:")
                    ]
                    if human_events:
                        event = human_events[-1]
                        if all(
                            isinstance(event.get(key), str) and event[key]
                            for key in ("by", "at", "decision")
                        ):
                            verification = {
                                "by": event["by"],
                                "at": event["at"],
                                "decision": event["decision"],
                                "content_sha256": note_verification_sha256(
                                    change["content"]
                                ),
                                "hash_method": NOTE_VERIFICATION_HASH_METHOD,
                            }
                if deleted:
                    record = append_revision_observation(
                        root,
                        collection_id=collection_id,
                        locator=locator,
                        content=None,
                        agents=agents,
                        assertion_basis="librarian_receipt",
                        receipt_id=receipt_id,
                        acknowledged=True,
                        learning_state="receipt_backed",
                        activity_tool_id="agentic-librarian/apply",
                        verification=verification,
                    )
                else:
                    record = observe_file_revision(
                        root,
                        collection_id=collection_id,
                        locator=locator,
                        agents=agents,
                        assertion_basis="librarian_receipt",
                        receipt_id=receipt_id,
                        acknowledged=True,
                        learning_state="receipt_backed",
                        activity_tool_id="agentic-librarian/apply",
                        verification=verification,
                    )
                records.append(
                    {
                        "path": locator,
                        "collection_id": collection_id,
                        "object_id": record["object_id"],
                        "revision_id": record["revision"]["revision_id"],
                        "record_sha256": record["record_sha256"],
                    }
                )
            except (OSError, RevisionLedgerError) as exc:
                failures.append({"path": locator, "error": str(exc)[:500]})
    return {
        "status": "recorded" if records and not failures else (
            "failed" if failures and not records else "partial"
        ),
        "records": records,
        "failures": failures,
    }


def applied_receipt_for_proposal(root: Path, proposal_id: str) -> Optional[Dict[str, Any]]:
    for receipt in load_receipts(root).values():
        if receipt.get("proposal_id") == proposal_id and receipt.get("verdict") == "pass":
            return receipt
    return None


def _copy_tree(source: Path, target: Path) -> None:
    if source.exists():
        shutil.copytree(source, target)
    else:
        target.mkdir(parents=True)


def _copy_raw_markdown_tree(source: Path, target: Path) -> None:
    """Stage every Raw Markdown source without duplicating binary assets.

    Raw is immutable during apply. Hard links keep large transcript libraries
    cheap to stage; filesystems that do not support them fall back to copies.
    """
    target.mkdir(parents=True, exist_ok=True)
    if not source.exists():
        return
    for path in sorted(source.rglob("*.md")):
        destination = target / path.relative_to(source)
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(path, destination)
        except OSError:
            shutil.copy2(path, destination)


def _copy_markdown_link_target_stubs(root: Path, target: Path) -> None:
    """Mirror non-compiled note paths without copying their private prose.

    Normal vault lint treats any existing Markdown note as a resolvable
    wikilink target. The isolated approval stage must preserve that same path
    vocabulary for Garden, Molecular, and other human notes, while keeping
    their bodies out of the transaction staging directory.
    """
    copied_roots = {"Raw", "Wiki", "Schema"}
    for path in sorted(root.rglob("*.md")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if rel.parts and rel.parts[0] in copied_roots:
            continue
        destination = target / rel
        if destination.exists():
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.touch()


def _run_stage_command(tool: Path, stage: Path, args: Iterable[str]) -> None:
    args = list(args)
    command = [sys.executable, str(tool), "--root", str(stage)] + args
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        output = "\n".join(part for part in [result.stdout.strip(), result.stderr.strip()] if part)
        command_name = args[0] if args else "stage validation"
        raise StageValidationError(f"{command_name} failed: {output}")


def _stage_root(root: Path, target: Path) -> None:
    _copy_raw_markdown_tree(root / "Raw", target / "Raw")
    _copy_tree(root / "Wiki", target / "Wiki")
    _copy_tree(root / "Schema", target / "Schema")
    _copy_markdown_link_target_stubs(root, target)


def _write_proposal_to_stage(stage: Path, proposal: Dict[str, Any]) -> None:
    for change in proposal["changes"]:
        target = resolve_relative(stage, change["path"])
        if change["operation"] in {"create", "replace"}:
            target.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(target, change["content"])
        elif change["operation"] == "delete":
            target.unlink()
        elif change["operation"] == "move":
            destination = resolve_relative(stage, change["to"])
            destination.parent.mkdir(parents=True, exist_ok=True)
            target.replace(destination)
        else:
            raise StageValidationError(f"unsupported staged operation: {change['operation']}")


def _pending_review_link_targets(
    root: Path,
    current_proposal_id: str,
) -> List[str]:
    """Return forward-link targets backed by other active Review proposals.

    Cross-source batches remain flat and independently decidable. A page may
    therefore be approved before a related sibling exists. The lint exception
    is deliberately narrow: only exact Wiki Markdown targets from a different
    awaiting/deferred proposal are allowed. Rejecting or resolving that sibling
    removes the exception on the next validation pass.
    """
    targets = set()
    for case_path in sorted(review_cases_root(root).glob("case_*/case.json")):
        case = load_json(case_path)
        if case.get("status") not in {"awaiting_review", "deferred"}:
            continue
        proposal_id = (case.get("payload") or {}).get("proposal_id")
        if not proposal_id or proposal_id == current_proposal_id:
            continue
        proposal_path = (
            case_path.parent
            / "proposals"
            / proposal_id
            / "proposal.json"
        )
        if not proposal_path.exists():
            continue
        pending = load_json(proposal_path)
        for change in pending.get("changes", []):
            path = str(change.get("path") or "")
            if (
                change.get("operation") in {"create", "replace"}
                and path.startswith("Wiki/")
                and path.endswith(".md")
            ):
                targets.add(path[:-3])
                targets.add(Path(path).stem)
    return sorted(targets)


def _candidate_rel_paths(root: Path, stage: Path) -> List[str]:
    rels = set()
    for base in (root, stage):
        wiki = base / "Wiki"
        if wiki.exists():
            rels.update(path.relative_to(base).as_posix() for path in wiki.rglob("*") if path.is_file())
        manifest = base / "Schema" / "source-manifest.jsonl"
        if manifest.exists():
            rels.add("Schema/source-manifest.jsonl")
    return sorted(rels)


def stage_validated_changes(
    root: Path,
    proposal: Dict[str, Any],
    receipt_id: str,
    finished_at: str,
    reason_codes: List[str],
    summary: Optional[str] = None,
) -> List[Dict[str, Any]]:
    tool = Path(__file__).resolve().parent.parent / "wiki_tool.py"
    with tempfile.TemporaryDirectory(prefix="llm-wiki-stage-") as temporary:
        stage = Path(temporary)
        _stage_root(root, stage)
        _write_proposal_to_stage(stage, proposal)
        log_path = stage / "Wiki" / "log.md"
        existing_log = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
        projection = project_human_log(
            stage,
            existing_log,
            finished_at,
            summary or f"Applied librarian proposal {proposal['proposal_id']}",
            "pass",
            reason_codes,
            receipt_id,
        )
        if projection["archive_path"]:
            archive = resolve_relative(stage, str(projection["archive_path"]))
            atomic_write_text(archive, str(projection["archive_content"]))
        atomic_write_text(
            log_path,
            str(projection["content"]),
        )
        _run_stage_command(tool, stage, ["build"])
        lint_args = ["lint"]
        for target in _pending_review_link_targets(
            root,
            proposal["proposal_id"],
        ):
            lint_args.extend(["--allow-unresolved-link", target])
        _run_stage_command(tool, stage, lint_args)
        _run_stage_command(tool, stage, ["source-scan", "--update", "--accept-covered"])
        _run_stage_command(tool, stage, ["source-lint"])

        changes = []
        for rel in _candidate_rel_paths(root, stage):
            stage_path = resolve_relative(stage, rel)
            target = resolve_relative(root, rel)
            if not stage_path.exists():
                changes.append(
                    {
                        "operation": "delete",
                        "path": rel,
                        "base_sha256": file_sha256(target),
                    }
                )
                continue
            staged_bytes = stage_path.read_bytes()
            if target.exists() and target.read_bytes() == staged_bytes:
                continue
            changes.append(
                {
                    "operation": "replace" if target.exists() else "create",
                    "path": rel,
                    "content": staged_bytes.decode("utf-8"),
                    "base_sha256": file_sha256(target),
                }
            )
        return changes


def apply_changes_with_checkpoint(
    root: Path,
    recorder: RunRecorder,
    changes: List[Dict[str, Any]],
    verdict: str,
    *,
    policy: Optional[Dict[str, Any]] = None,
    allowed_paths: Optional[Iterable[str]] = None,
    allowed_dirty_paths: Optional[Iterable[str]] = None,
    managed_git_regions: Optional[Dict[str, Tuple[str, str]]] = None,
    fail_after_phase: Optional[str] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    policy = policy or load_effective_policy(root)
    expected_parent = repository_parent(root) if policy["git"]["enabled"] else None
    if expected_parent:
        dirty_guard_paths = set(allowed_dirty_paths or [])
        assert_paths_clean(
            root,
            [
                change["path"]
                for change in changes
                if change["path"] not in dirty_guard_paths
            ],
            managed_regions=managed_git_regions,
        )
        recorder.set_expected_git_parent(expected_parent)
    checkpoint = apply_transaction(
        root,
        recorder.run_id,
        changes,
        defer_finalize=True,
        expected_git_parent=expected_parent,
        allowed_paths=allowed_paths,
        fail_after_phase=fail_after_phase,
    )
    git_result = {
        "status": "unavailable" if expected_parent is None else "requested",
        "expected_parent": expected_parent,
        "resulting_commit": None,
        "paths": [],
    }
    if expected_parent:
        try:
            git_result = create_checkpoint_commit(
                root,
                expected_parent,
                checkpoint["allowlisted_paths"],
                recorder.run_id,
                recorder.run["receipt_id"],
                recorder.run["mode"],
                verdict,
            )
        except Exception:
            recover_transaction(root, recorder.run_id)
            raise
        if git_result["status"] == "committed":
            checkpoint = record_git_commit(
                root,
                recorder.run_id,
                git_result["resulting_commit"],
            )
            if fail_after_phase == "committed":
                raise InjectedCrash("injected crash after committed")
    return checkpoint, git_result


def _text_change(root: Path, rel: str, content: str) -> Dict[str, Any]:
    target = resolve_relative(root, rel)
    return {
        "operation": "replace" if target.exists() else "create",
        "path": rel,
        "content": content,
        "base_sha256": file_sha256(target),
    }


def _source_index_change(
    root: Path,
    accepted_paths: Iterable[str],
) -> Optional[Dict[str, Any]]:
    accepted = {
        path
        for path in accepted_paths
        if isinstance(path, str) and path.startswith("Raw/")
    }
    if not accepted:
        return None
    payload = scan_source_state(root, update=False)
    records = {
        record["path"]: record
        for record in source_index_records(root)
    }
    current = {
        record["path"]: record
        for record in payload["records"]
    }
    for path in accepted:
        if path in current:
            records[path] = current[path]
        else:
            records.pop(path, None)
    content = "".join(
        canonical_json(record) + "\n"
        for _, record in sorted(records.items())
    )
    target = resolve_relative(root, DURABLE_SOURCE_INDEX)
    current = (
        target.read_text(encoding="utf-8")
        if target.is_file()
        else None
    )
    return None if current == content else _text_change(
        root,
        DURABLE_SOURCE_INDEX,
        content,
    )


def _evidence_index_change(
    root: Path,
    proposal: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    lineage = proposal.get("evidence_lineage")
    if not isinstance(lineage, dict):
        return None
    incoming = lineage.get("evidence")
    if not isinstance(incoming, list) or not incoming:
        return None
    records = {
        record.get("evidence_id"): record
        for record in load_evidence_index(root)
        if isinstance(record, dict) and isinstance(record.get("evidence_id"), str)
    }
    for item in incoming:
        if not isinstance(item, dict) or not isinstance(item.get("evidence_id"), str):
            continue
        records[item["evidence_id"]] = {
            **item,
            "package_manifest_sha256": lineage.get("manifest_sha256"),
        }
    content = evidence_index_text(records.values())
    target = resolve_relative(root, DURABLE_EVIDENCE_INDEX)
    current = target.read_text(encoding="utf-8") if target.is_file() else None
    return (
        None
        if current == content
        else _text_change(root, DURABLE_EVIDENCE_INDEX, content)
    )


def human_log_changes(
    root: Path,
    finished_at: str,
    summary: str,
    verdict: str,
    reason_codes: List[str],
    receipt_id: str,
) -> List[Dict[str, Any]]:
    log_path = root / "Wiki" / "log.md"
    existing = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
    projection = project_human_log(
        root,
        existing,
        finished_at,
        summary,
        verdict,
        reason_codes,
        receipt_id,
    )
    changes = []
    if projection["archive_path"]:
        changes.append(
            _text_change(
                root,
                str(projection["archive_path"]),
                str(projection["archive_content"]),
            )
        )
    changes.append(
        _text_change(root, "Wiki/log.md", str(projection["content"]))
    )
    return changes


def _review_case_index(root: Path, pending: Dict[str, Any]) -> str:
    records = []
    for path in sorted(review_cases_root(root).glob("case_*/case.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        records.append(pending if record.get("case_id") == pending["case_id"] else record)
    if not any(record.get("case_id") == pending["case_id"] for record in records):
        records.append(pending)
    records.sort(key=lambda item: item["case_id"])
    return "".join(canonical_json(record) + "\n" for record in records)


def apply_held_proposal(
    root: Path,
    recorder: RunRecorder,
    case: Dict[str, Any],
    proposal: Dict[str, Any],
    validation: Dict[str, Any],
    summary: str,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    case_id = case["case_id"]
    proposal_id = proposal["proposal_id"]
    base = review_case_rel(case_id, "proposals", proposal_id)
    changes = [
        _text_change(
            root,
            review_case_rel(case_id, "case.json"),
            json.dumps(case, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        ),
        _text_change(
            root,
            f"{base}/proposal.json",
            json.dumps(proposal, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        ),
        _text_change(
            root,
            f"{base}/validation.json",
            json.dumps(
                {key: value for key, value in validation.items() if key != "proposal"},
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n",
        ),
        _text_change(
            root,
            DURABLE_REVIEW_CASES_INDEX,
            _review_case_index(root, case),
        ),
    ]
    source_index_change = _source_index_change(
        root,
        [
            *proposal.get("source_refs", []),
            *(
                [proposal["origin_report_ref"]]
                if isinstance(proposal.get("origin_report_ref"), str)
                else []
            ),
        ],
    )
    if source_index_change:
        changes.append(source_index_change)
    evidence_index_change = _evidence_index_change(root, proposal)
    if evidence_index_change:
        changes.append(evidence_index_change)
    finished_at = utc_now()
    changes.extend(
        human_log_changes(
            root,
            finished_at,
            summary,
            "held",
            validation["reason_codes"],
            recorder.run["receipt_id"],
        )
    )
    checkpoint, git_result = apply_changes_with_checkpoint(root, recorder, changes, "held")
    receipt_transaction = dict(checkpoint)
    receipt_transaction["phase"] = "finalized"
    receipt = recorder.finalize(
        "held",
        validation["reason_codes"],
        affected_paths=[change["path"] for change in changes],
        transaction=receipt_transaction,
        proposal_id=proposal_id,
        case_id=case_id,
        finished_at=finished_at,
        terminal_state="held",
        git=git_result,
        operation=(
            {
                "type": "research_evidence_review",
                "evidence_lineage": proposal["evidence_lineage"],
            }
            if isinstance(proposal.get("evidence_lineage"), dict)
            else None
        ),
    )
    index_receipt(root, receipt)
    finalized = finalize_transaction(root, recorder.run_id)
    return receipt, finalized


def apply_logged_operation(
    root: Path,
    recorder: RunRecorder,
    verdict: str,
    reason_codes: List[str],
    summary: str,
    *,
    proposal_id: Optional[str] = None,
    case_id: Optional[str] = None,
    terminal_state: Optional[str] = None,
    memory_eligibility: Optional[Dict[str, Any]] = None,
    operation: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    finished_at = utc_now()
    changes = human_log_changes(
        root,
        finished_at,
        summary,
        verdict,
        reason_codes,
        recorder.run["receipt_id"],
    )
    checkpoint, git_result = apply_changes_with_checkpoint(root, recorder, changes, verdict)
    receipt_transaction = dict(checkpoint)
    receipt_transaction["phase"] = "finalized"
    receipt = recorder.finalize(
        verdict,
        reason_codes,
        affected_paths=["Wiki/log.md"],
        transaction=receipt_transaction,
        memory_eligibility=memory_eligibility,
        proposal_id=proposal_id,
        case_id=case_id,
        finished_at=finished_at,
        terminal_state=terminal_state,
        git=git_result,
        operation=operation,
    )
    index_receipt(root, receipt)
    finalized = finalize_transaction(root, recorder.run_id)
    return receipt, finalized


def apply_source_scan(
    root: Path,
    recorder: RunRecorder,
    payload: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    verdict = "continue"
    summary = "Raw source scan found actionable work"
    finished_at = utc_now()
    source_index = "".join(canonical_json(record) + "\n" for record in payload["records"])
    changes = [_text_change(root, DURABLE_SOURCE_INDEX, source_index)]
    changes.extend(
        human_log_changes(
            root,
            finished_at,
            summary,
            verdict,
            payload["reason_codes"],
            recorder.run["receipt_id"],
        )
    )
    checkpoint, git_result = apply_changes_with_checkpoint(root, recorder, changes, verdict)
    receipt_transaction = dict(checkpoint)
    receipt_transaction["phase"] = "finalized"
    receipt = recorder.finalize(
        verdict,
        payload["reason_codes"],
        affected_paths=[change["path"] for change in changes],
        transaction=receipt_transaction,
        finished_at=finished_at,
        git=git_result,
    )
    index_receipt(root, receipt)
    finalized = finalize_transaction(root, recorder.run_id)
    return receipt, finalized


def _staged_source_manifest_change(root: Path) -> Optional[Dict[str, Any]]:
    """Refresh derived Raw metadata without accepting factual coverage."""

    rel = "Schema/source-manifest.jsonl"
    target = resolve_relative(root, rel)
    base_sha256 = file_sha256(target)
    tool = Path(__file__).resolve().parent.parent / "wiki_tool.py"
    with tempfile.TemporaryDirectory(prefix="llm-wiki-source-stage-") as temporary:
        stage = Path(temporary)
        _copy_raw_markdown_tree(root / "Raw", stage / "Raw")
        _copy_tree(root / "Wiki", stage / "Wiki")
        _copy_tree(root / "Schema", stage / "Schema")
        _run_stage_command(tool, stage, ["source-scan", "--update"])
        _run_stage_command(tool, stage, ["source-lint"])
        content = resolve_relative(stage, rel).read_text(encoding="utf-8")
    if target.is_file() and target.read_text(encoding="utf-8") == content:
        return None
    return {
        "operation": "replace" if base_sha256 is not None else "create",
        "path": rel,
        "content": content,
        "base_sha256": base_sha256,
    }


def apply_no_page_disposition(
    root: Path,
    recorder: RunRecorder,
    source_refs: Iterable[str],
    rationale: str,
    epistemic: Optional[Dict[str, Any]] = None,
    source_hashes: Optional[Dict[str, str]] = None,
    progress: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Record a bounded semantic decision without inventing a Wiki page."""

    finished_at = utc_now()
    reason_codes = ["NO_PAGE_JUSTIFIED", "VALIDATION_PASSED"]
    if (epistemic or {}).get("outcome") == "abstain":
        reason_codes.extend(["SEMANTIC_ABSTAINED", "EVIDENCE_INSUFFICIENT"])
    changes: List[Dict[str, Any]] = []
    source_index_change = _source_index_change(root, source_refs)
    if source_index_change:
        changes.append(source_index_change)
    manifest_change = _staged_source_manifest_change(root)
    if manifest_change:
        changes.append(manifest_change)
    changes.extend(
        human_log_changes(
            root,
            finished_at,
            "Reviewed a Raw source; no standalone Wiki page was justified",
            "pass",
            reason_codes,
            recorder.run["receipt_id"],
        )
    )
    checkpoint, git_result = apply_changes_with_checkpoint(
        root,
        recorder,
        changes,
        "pass",
    )
    receipt_transaction = dict(checkpoint)
    receipt_transaction["phase"] = "finalized"
    receipt = recorder.finalize(
        "pass",
        reason_codes,
        affected_paths=[change["path"] for change in changes],
        transaction=receipt_transaction,
        finished_at=finished_at,
        git=git_result,
        operation={
            "type": "semantic_no_page",
            "source_refs": sorted(set(source_refs)),
            "rationale": rationale.strip(),
            **({"source_hashes": source_hashes} if source_hashes is not None else {}),
            **({"progress": progress} if progress is not None else {}),
            **({"epistemic": epistemic} if epistemic else {}),
        },
    )
    index_receipt(root, receipt)
    finalized = finalize_transaction(root, recorder.run_id)
    return receipt, finalized


def apply_validated_proposal(
    root: Path,
    recorder: RunRecorder,
    proposal: Dict[str, Any],
    reason_codes: List[str],
    extra_changes: Optional[List[Dict[str, Any]]] = None,
    case_id: Optional[str] = None,
    memory_eligibility: Optional[Dict[str, Any]] = None,
    human_edit: Optional[Dict[str, Any]] = None,
    summary: Optional[str] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    policy = load_effective_policy(root)
    access = proposal_access_report(
        root,
        proposal,
        policy,
        intent="apply",
    )
    if not access["allow"]:
        raise StageValidationError(
            "access policy changed or denied exact apply: "
            + ", ".join(access["reason_codes"])
        )
    finished_at = utc_now()
    changes = stage_validated_changes(
        root,
        proposal,
        recorder.run["receipt_id"],
        finished_at,
        reason_codes,
        summary,
    )
    source_index_change = _source_index_change(
        root,
        [
            *proposal.get("source_refs", []),
            *(
                [proposal["origin_report_ref"]]
                if isinstance(proposal.get("origin_report_ref"), str)
                else []
            ),
        ],
    )
    if source_index_change:
        changes.append(source_index_change)
    evidence_index_change = _evidence_index_change(root, proposal)
    if evidence_index_change:
        changes.append(evidence_index_change)
    if extra_changes:
        duplicate_paths = {change["path"] for change in changes} & {
            change["path"] for change in extra_changes
        }
        if duplicate_paths:
            raise StageValidationError(
                f"duplicate extra transaction paths: {', '.join(sorted(duplicate_paths))}"
            )
        changes.extend(extra_changes)
    if not changes:
        raise StageValidationError("proposal produced no durable changes")
    checkpoint, git_result = apply_changes_with_checkpoint(
        root,
        recorder,
        changes,
        "pass",
        policy=policy,
    )
    revision_ledger = _record_proposal_revisions(
        root,
        proposal,
        access,
        recorder.run["receipt_id"],
        human_edit,
    )
    receipt_transaction = dict(checkpoint)
    receipt_transaction["phase"] = "finalized"
    receipt = recorder.finalize(
        "pass",
        reason_codes,
        affected_paths=[change["path"] for change in changes],
        transaction=receipt_transaction,
        memory_eligibility=memory_eligibility,
        proposal_id=proposal["proposal_id"],
        case_id=case_id,
        finished_at=finished_at,
        git=git_result,
        human_edit=human_edit,
        operation={
            **(
                {
                "type": "research_evidence_apply",
                "evidence_lineage": proposal["evidence_lineage"],
                }
                if isinstance(proposal.get("evidence_lineage"), dict)
                else {"type": "proposal_apply"}
            ),
            "access_policy": {
                "policy_hash": access["policy_hash"],
                "reason_codes": access["reason_codes"],
                "target_basis": access["target_basis"],
                "decisions": access["decisions"],
            },
            "revision_ledger": revision_ledger,
        },
    )
    index_receipt(root, receipt)
    finalized = finalize_transaction(root, recorder.run_id)
    return receipt, finalized
