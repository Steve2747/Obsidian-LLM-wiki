from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple

from .apply import apply_changes_with_checkpoint
from .logs import index_receipt, render_human_log_entry
from .runs import RunRecorder, load_receipts, utc_now
from .storage import resolve_relative
from .transactions import BaseRevisionChanged, file_sha256, finalize_transaction


class UndoError(RuntimeError):
    pass


def _original_receipt(root: Path, receipt_id: str) -> Dict[str, Any]:
    receipt = load_receipts(root).get(receipt_id)
    if not receipt:
        raise UndoError(f"receipt not found: {receipt_id}")
    if receipt.get("verdict") != "pass":
        raise UndoError("only a successfully applied receipt can be undone")
    if receipt.get("case_id") is not None:
        raise UndoError(
            "interactive Review decisions require a revised proposal, not automatic undo"
        )
    transaction = receipt.get("transaction") or {}
    if not transaction.get("changes"):
        raise UndoError("receipt does not contain a reversible transaction")
    return receipt


def _inverse_changes(
    root: Path,
    original: Dict[str, Any],
    recorder: RunRecorder,
    finished_at: str,
) -> List[Dict[str, Any]]:
    inverse = []
    for record in original["transaction"]["changes"]:
        rel = record["path"]
        target = resolve_relative(root, rel)
        current = file_sha256(target)
        if current != record.get("result_sha256"):
            raise BaseRevisionChanged(
                f"{rel}: current content no longer matches receipt {original['receipt_id']}"
            )
        if record.get("existed"):
            backup_ref = record.get("backup_ref")
            if not backup_ref:
                raise UndoError(f"{rel}: original backup is unavailable")
            backup = resolve_relative(root, backup_ref)
            if not backup.is_file():
                raise UndoError(f"{rel}: original backup expired")
            content = backup.read_text(encoding="utf-8")
            if rel == "Wiki/log.md":
                content = render_human_log_entry(
                    content,
                    finished_at,
                    f"Undid automatic librarian receipt {original['receipt_id']}",
                    "pass",
                    ["UNDO_APPLIED"],
                    recorder.run["receipt_id"],
                )
            inverse.append(
                {
                    "operation": "replace",
                    "path": rel,
                    "content": content,
                    "base_sha256": current,
                }
            )
        else:
            if rel == "Wiki/log.md":
                inverse.append(
                    {
                        "operation": "replace",
                        "path": rel,
                        "content": render_human_log_entry(
                            "",
                            finished_at,
                            f"Undid automatic librarian receipt {original['receipt_id']}",
                            "pass",
                            ["UNDO_APPLIED"],
                            recorder.run["receipt_id"],
                        ),
                        "base_sha256": current,
                    }
                )
            else:
                inverse.append(
                    {
                        "operation": "delete",
                        "path": rel,
                        "base_sha256": current,
                    }
                )
    return inverse


def undo_receipt(
    root: Path,
    recorder: RunRecorder,
    receipt_id: str,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    original = _original_receipt(root, receipt_id)
    finished_at = utc_now()
    changes = _inverse_changes(root, original, recorder, finished_at)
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
        ["UNDO_APPLIED"],
        affected_paths=[change["path"] for change in changes],
        transaction=receipt_transaction,
        finished_at=finished_at,
        git=git_result,
        operation={"type": "undo", "of_receipt": receipt_id},
    )
    index_receipt(root, receipt)
    finalized = finalize_transaction(root, recorder.run_id)
    return receipt, finalized
