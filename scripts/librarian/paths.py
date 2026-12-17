from __future__ import annotations

from pathlib import Path

from . import OPERATIONAL_DIR
from .locations import resolve_locations, knowledge_path  # shared host/Library boundary


DURABLE_DIR = f"{OPERATIONAL_DIR}/durable"
RUNTIME_DIR = f"{OPERATIONAL_DIR}/runtime"

DURABLE_REVIEW_DIR = f"{DURABLE_DIR}/review"
DURABLE_REVIEW_CASES_DIR = f"{DURABLE_REVIEW_DIR}/cases"
DURABLE_REVIEW_CASES_INDEX = f"{DURABLE_REVIEW_CASES_DIR}/index.jsonl"
DURABLE_REVIEW_DECISIONS_INDEX = f"{DURABLE_REVIEW_DIR}/decisions.jsonl"
DURABLE_RECEIPTS_DIR = f"{DURABLE_DIR}/receipts"
DURABLE_RECEIPTS_INDEX = f"{DURABLE_RECEIPTS_DIR}/index.jsonl"
DURABLE_SOURCE_INDEX_DIR = f"{DURABLE_DIR}/source-index"
DURABLE_SOURCE_INDEX = f"{DURABLE_SOURCE_INDEX_DIR}/index.jsonl"
DURABLE_EVIDENCE_INDEX_DIR = f"{DURABLE_DIR}/evidence-index"
DURABLE_EVIDENCE_INDEX = f"{DURABLE_EVIDENCE_INDEX_DIR}/index.jsonl"
DURABLE_UPGRADE_MANIFESTS_DIR = f"{DURABLE_DIR}/upgrade-manifests"
DURABLE_PRODUCT_UPDATE_DIR = f"{DURABLE_DIR}/product-update"
RUNTIME_PRODUCT_UPDATE_DIR = f"{RUNTIME_DIR}/product-update"
DURABLE_MEMORY_ACKS_DIR = f"{DURABLE_DIR}/memory-acks"
DURABLE_ADOPTIONS_DIR = f"{DURABLE_DIR}/adoptions"
DURABLE_ADOPTIONS_REGISTRY = f"{DURABLE_ADOPTIONS_DIR}/registry.json"
DURABLE_REVISIONS_DIR = f"{DURABLE_DIR}/revisions"
DURABLE_REVISION_LEDGER = f"{DURABLE_REVISIONS_DIR}/observations.jsonl"
DURABLE_KNOWLEDGE_ACTIVITY_LEDGER = (
    f"{DURABLE_REVISIONS_DIR}/knowledge-activities.jsonl"
)

RUNTIME_RUNS_DIR = f"{RUNTIME_DIR}/runs"
RUNTIME_CHECKPOINTS_DIR = f"{RUNTIME_DIR}/checkpoints"
RUNTIME_LOCKS_DIR = f"{RUNTIME_DIR}/locks"
RUNTIME_STAGING_DIR = f"{RUNTIME_DIR}/staging"
RUNTIME_CACHES_DIR = f"{RUNTIME_DIR}/caches"
RUNTIME_KNOWLEDGE_INDEX_DIR = f"{RUNTIME_CACHES_DIR}/knowledge-index"
RUNTIME_JOURNEY_STATE = f"{RUNTIME_DIR}/journeys.json"
RUNTIME_RAIL_AUTH = f"{RUNTIME_DIR}/rail-auth.json"
RUNTIME_MEMORY_READINESS = (
    f"{RUNTIME_CACHES_DIR}/memory-readiness.json"
)
RUNTIME_PENDING_BACKUPS_DIR = f"{RUNTIME_DIR}/pending-backups"


def relative_path(*parts: str) -> str:
    return "/".join(str(part).strip("/") for part in parts if str(part))


def operational_root(root: Path) -> Path:
    return root / OPERATIONAL_DIR


def durable_root(root: Path) -> Path:
    return root / DURABLE_DIR


def runtime_root(root: Path) -> Path:
    return root / RUNTIME_DIR


def review_cases_root(root: Path) -> Path:
    return root / DURABLE_REVIEW_CASES_DIR


def review_case_root(root: Path, case_id: str) -> Path:
    return review_cases_root(root) / case_id


def review_case_rel(case_id: str, *parts: str) -> str:
    return relative_path(DURABLE_REVIEW_CASES_DIR, case_id, *parts)


def review_case_path(root: Path, case_id: str, *parts: str) -> Path:
    return root / review_case_rel(case_id, *parts)


def review_cases_index_path(root: Path) -> Path:
    return root / DURABLE_REVIEW_CASES_INDEX


def review_decisions_index_path(root: Path) -> Path:
    return root / DURABLE_REVIEW_DECISIONS_INDEX


def receipts_root(root: Path) -> Path:
    return root / DURABLE_RECEIPTS_DIR


def receipt_path(root: Path, receipt_id: str) -> Path:
    return receipts_root(root) / f"{receipt_id}.json"


def receipt_index_path(root: Path) -> Path:
    return root / DURABLE_RECEIPTS_INDEX


def source_index_path(root: Path) -> Path:
    return root / DURABLE_SOURCE_INDEX


def evidence_index_path(root: Path) -> Path:
    return root / DURABLE_EVIDENCE_INDEX


def memory_acks_root(root: Path) -> Path:
    return root / DURABLE_MEMORY_ACKS_DIR


def revision_ledger_path(root: Path) -> Path:
    return root / DURABLE_REVISION_LEDGER


def knowledge_activity_ledger_path(root: Path) -> Path:
    return root / DURABLE_KNOWLEDGE_ACTIVITY_LEDGER


def knowledge_index_root(root: Path) -> Path:
    return root / RUNTIME_KNOWLEDGE_INDEX_DIR


def journey_state_path(root: Path) -> Path:
    return root / RUNTIME_JOURNEY_STATE


def rail_auth_path(root: Path) -> Path:
    return root / RUNTIME_RAIL_AUTH


def knowledge_index_segment_path(root: Path, collection_id: str) -> Path:
    """Return the derived, per-collection index segment path.

    Collection identifiers are policy-validated.  Colons are valid policy IDs
    but not valid Windows filename characters, so the derived filename uses a
    one-way-safe ``~`` spelling (which policy IDs themselves cannot contain).
    """
    if not isinstance(collection_id, str) or not collection_id or any(
        not (char.isalnum() or char in "_.:-") for char in collection_id
    ):
        raise ValueError("collection_id must be a single path-safe identifier")
    return knowledge_index_root(root) / "segments" / f"{collection_id.replace(':', '~')}.json"


def upgrade_manifest_root(root: Path, upgrade_id: str) -> Path:
    return root / DURABLE_UPGRADE_MANIFESTS_DIR / upgrade_id


def adoption_registry_path(root: Path) -> Path:
    return root / DURABLE_ADOPTIONS_REGISTRY


def runs_root(root: Path) -> Path:
    return root / RUNTIME_RUNS_DIR


def run_root(root: Path, run_id: str) -> Path:
    return runs_root(root) / run_id


def checkpoints_root(root: Path) -> Path:
    return root / RUNTIME_CHECKPOINTS_DIR


def checkpoint_path(root: Path, run_id: str) -> Path:
    return checkpoints_root(root) / f"{run_id}.json"


def locks_root(root: Path) -> Path:
    return root / RUNTIME_LOCKS_DIR


def staging_root(root: Path, run_id: str) -> Path:
    return root / RUNTIME_STAGING_DIR / run_id


def caches_root(root: Path) -> Path:
    return root / RUNTIME_CACHES_DIR


def memory_readiness_path(root: Path) -> Path:
    return root / RUNTIME_MEMORY_READINESS


def pending_backup_root(root: Path, transaction_id: str) -> Path:
    return root / RUNTIME_PENDING_BACKUPS_DIR / transaction_id
