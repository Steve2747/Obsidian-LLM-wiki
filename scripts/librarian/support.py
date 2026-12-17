from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from typing import Any, Dict

from .contracts import content_sha256, load_json, validate_contract_bundle
from .review import list_cases
from .runs import load_receipts, utc_now
from .status import status_snapshot


class SupportBundleError(RuntimeError):
    pass


def _redact_vault_path(value: str, root: Path) -> str:
    value = value.replace(root.as_posix(), "<vault>")
    value = re.sub(
        r"(?<![A-Za-z0-9])(?:[A-Za-z]:[\\/]|/)(?:[^\s\"'<>]+)",
        "<absolute-path>",
        value,
    )
    return value


def _receipt_summary(receipt: Dict[str, Any]) -> Dict[str, Any]:
    eligibility = receipt.get("memory_eligibility") or {}
    operation = receipt.get("operation") or {}
    model_egress = receipt.get("model_egress") or {}
    return {
        "receipt_id": receipt.get("receipt_id"),
        "run_id": receipt.get("run_id"),
        "started_at": receipt.get("started_at"),
        "finished_at": receipt.get("finished_at"),
        "trigger": receipt.get("trigger"),
        "backend": receipt.get("backend"),
        "verdict": receipt.get("verdict"),
        "reason_codes": receipt.get("reason_codes", []),
        "affected_path_count": len(receipt.get("affected_paths", [])),
        "transaction_phase": (receipt.get("transaction") or {}).get("phase"),
        "git_status": (receipt.get("git") or {}).get("status"),
        "memory_state": eligibility.get("state"),
        "memory_handling": eligibility.get("handling"),
        "memory_provider_status": eligibility.get("provider_status"),
        "operation_type": operation.get("type"),
        "model_egress_attested": model_egress.get(
            "attestation_present"
        ),
        "model_egress_counts": model_egress.get("counts"),
    }


def _case_summary(case: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "case_id": case.get("case_id"),
        "case_type": case.get("case_type"),
        "status": case.get("status"),
        "case_revision": case.get("case_revision"),
        "priority": case.get("priority"),
        "reason_codes": case.get("reason_codes", []),
        "evidence_count": len(case.get("evidence", [])),
        "dependency_count": len(case.get("dependencies", [])),
        "proposal_revision_count": len(case.get("proposal_revisions", [])),
    }


def create_support_bundle(
    root: Path,
    destination: Path,
    doctor: Dict[str, Any],
) -> Dict[str, Any]:
    root = root.resolve()
    destination = destination.expanduser().resolve()
    try:
        destination.relative_to(root)
    except ValueError:
        pass
    else:
        raise SupportBundleError(
            "support bundle destination must be outside the vault"
        )
    if destination.exists():
        raise SupportBundleError("support bundle destination already exists")
    receipts = sorted(
        load_receipts(root).values(),
        key=lambda item: (item.get("finished_at", ""), item.get("receipt_id", "")),
        reverse=True,
    )
    cases = list_cases(root)
    sanitized_doctor = {
        "ok": doctor.get("ok"),
        "active_backend": doctor.get("active_backend"),
        "checks": doctor.get("checks", {}),
        "runtime": (doctor.get("capabilities") or {}).get("runtime"),
        "filesystem": (doctor.get("capabilities") or {}).get("filesystem"),
        "obsidian_cli": {
            key: bool(value)
            for key, value in (
                (doctor.get("capabilities") or {}).get("obsidian_cli") or {}
            ).items()
            if key
            in {
                "available",
                "binary",
                "safe_wrapper",
                "required",
                "raw_cli_allowed",
                "vault_path_configured",
                "vault_path_matches_root",
            }
        },
    }
    summary = {
        "generated_at": utc_now(),
        "product": "LLM Wiki Agentic Librarian",
        "kit_version": load_json(
            root / "Schema" / "librarian-policy.json"
        ).get("kit_version"),
        "privacy": {
            "raw_bodies_included": False,
            "wiki_bodies_included": False,
            "review_payloads_included": False,
            "absolute_paths_included": False,
            "provider_refs_included": False,
            "secrets_included": False,
        },
        "status": status_snapshot(root),
        "doctor": sanitized_doctor,
        "contract_issues": [
            _redact_vault_path(issue, root)
            for issue in validate_contract_bundle(root)
        ],
        "receipt_count": len(receipts),
        "case_count": len(cases),
    }
    reason_codes = load_json(
        root / "Schema" / "librarian-reason-codes.json"
    )
    files = {
        "summary.json": json.dumps(
            summary, ensure_ascii=False, indent=2, sort_keys=True
        )
        + "\n",
        "recent-receipts.jsonl": "".join(
            json.dumps(
                _receipt_summary(receipt),
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n"
            for receipt in receipts[:100]
        ),
        "review-cases.jsonl": "".join(
            json.dumps(
                _case_summary(case),
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n"
            for case in cases
        ),
        "reason-codes.json": json.dumps(
            reason_codes,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(
        destination,
        "w",
        compression=zipfile.ZIP_DEFLATED,
    ) as archive:
        for name in sorted(files):
            archive.writestr(name, files[name])
    return {
        "path": destination.as_posix(),
        "file_count": len(files),
        "sha256": content_sha256(destination.read_bytes()),
        "privacy": summary["privacy"],
    }
