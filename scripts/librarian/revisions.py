"""Append-only, portable provenance for observed knowledge revisions.

This module deliberately does not infer authorship from prose, Git metadata, or
timestamps.  It records only explicit attestations and receipts whose own hash
and resulting file hash can be verified.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple
from uuid import uuid4

from .contracts import content_sha256
from .paths import revision_ledger_path
from .runs import utc_now
from .storage import UnsafePathError, append_jsonl, file_lock, resolve_relative


LEDGER_VERSION = "1.0.0"
_HASH_RE = re.compile(r"^[a-f0-9]{64}$")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{2,127}$")
_ASSERTION_BASES = {
    "librarian_receipt",
    "host_attestation",
    "user_confirmation",
    "unknown",
}
_AGENT_KINDS = {"human", "ai", "external", "unknown"}


class RevisionLedgerError(ValueError):
    """The ledger is malformed or its lineage cannot be proven."""


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


def _require_id(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        raise RevisionLedgerError(f"{label} must be a stable, non-empty identifier")
    return value


def _require_hash(value: Any, label: str, *, nullable: bool = False) -> Optional[str]:
    if value is None and nullable:
        return None
    if not isinstance(value, str) or not _HASH_RE.fullmatch(value):
        raise RevisionLedgerError(f"{label} must be a sha256 hex digest")
    return value


def _relative_locator(root: Path, value: str) -> str:
    if not isinstance(value, str) or not value or "\\" in value:
        raise RevisionLedgerError("locator must be a non-empty vault-relative POSIX path")
    try:
        resolved = resolve_relative(root, value)
    except UnsafePathError as exc:
        raise RevisionLedgerError(str(exc)) from exc
    # resolve_relative also rejects symlink escapes. The ledger must not carry
    # absolute machine paths, even when the caller supplied a safe relative one.
    try:
        return resolved.relative_to(root.resolve()).as_posix()
    except ValueError as exc:  # defensive, resolve_relative already checks this
        raise RevisionLedgerError(f"path escapes root: {value}") from exc


def _locator(path: str) -> Dict[str, str]:
    return {"scheme": "vault-relative", "path": path}


def _normalize_agents(
    agents: Optional[Iterable[Dict[str, Any]]],
    *,
    default_assertion_basis: str = "unknown",
) -> List[Dict[str, str]]:
    if agents is None:
        return [{
            "agent_id": "unknown",
            "role": "unknown",
            "kind": "unknown",
            "assertion_basis": default_assertion_basis,
        }]
    normalized: List[Dict[str, str]] = []
    for item in agents:
        if not isinstance(item, dict):
            raise RevisionLedgerError("agents must contain objects")
        agent_id = item.get("agent_id")
        role = item.get("role")
        kind = item.get("kind")
        assertion_basis = item.get("assertion_basis", default_assertion_basis)
        if (
            not isinstance(agent_id, str)
            or not agent_id.strip()
            or not isinstance(role, str)
            or not role.strip()
            or kind not in _AGENT_KINDS
            or assertion_basis not in _ASSERTION_BASES
        ):
            raise RevisionLedgerError("each agent needs agent_id, role, and kind")
        normalized.append(
            {
                "agent_id": agent_id.strip()[:256],
                "role": role.strip()[:128],
                "kind": kind,
                "assertion_basis": assertion_basis,
            }
        )
    if not normalized:
        raise RevisionLedgerError("agents cannot be empty")
    return sorted(normalized, key=lambda item: (item["kind"], item["agent_id"], item["role"]))


def _record_digest(record: Dict[str, Any]) -> str:
    return content_sha256({key: value for key, value in record.items() if key != "record_sha256"})


def _read_records(root: Path) -> List[Dict[str, Any]]:
    path = revision_ledger_path(root)
    if not path.is_file():
        return []
    records: List[Dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise RevisionLedgerError(f"cannot read revision ledger: {exc}") from exc
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            raise RevisionLedgerError(f"revision ledger line {line_number} is blank")
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise RevisionLedgerError(f"revision ledger line {line_number} is invalid JSON") from exc
        if not isinstance(record, dict):
            raise RevisionLedgerError(f"revision ledger line {line_number} is not an object")
        _validate_record(root, record)
        records.append(record)
    _validate_lineage(records)
    return records


def load_revision_observations(
    root: Path,
    *,
    collection_id: Optional[str] = None,
    object_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Load a verified ledger, refusing malformed or ambiguous lineage."""
    if collection_id is not None:
        _require_id(collection_id, "collection_id")
    if object_id is not None:
        _require_id(object_id, "object_id")
    records = _read_records(root)
    return [
        copy.deepcopy(record)
        for record in records
        if (collection_id is None or record["collection_id"] == collection_id)
        and (object_id is None or record["object_id"] == object_id)
    ]


def _validate_record(root: Path, record: Dict[str, Any]) -> None:
    if record.get("ledger_version") != LEDGER_VERSION or record.get("record_type") != "revision_observation":
        raise RevisionLedgerError("unrecognized revision ledger record")
    _require_id(record.get("observation_id"), "observation_id")
    _require_id(record.get("collection_id"), "collection_id")
    _require_id(record.get("object_id"), "object_id")
    activity = record.get("activity")
    if not isinstance(activity, dict):
        raise RevisionLedgerError("activity must be an object")
    _require_id(activity.get("activity_id"), "activity_id")
    if activity.get("kind") != "observation" or not isinstance(activity.get("observed_at"), str):
        raise RevisionLedgerError("activity must state observation time and kind")
    related_activity_ids = activity.get("related_activity_ids", [])
    if not isinstance(related_activity_ids, list):
        raise RevisionLedgerError("related activity IDs must be a list")
    for related_activity_id in related_activity_ids:
        _require_id(related_activity_id, "related_activity_id")
    client_idempotency_key = activity.get("client_idempotency_key")
    attribution_for = activity.get("attribution_for_observation_id")
    confirmed_actor = activity.get("confirmed_actor")
    if any(
        value is not None
        for value in (client_idempotency_key, attribution_for, confirmed_actor)
    ):
        _require_id(client_idempotency_key, "client_idempotency_key")
        _require_id(attribution_for, "attribution_for_observation_id")
        if confirmed_actor not in {"human", "ai", "mixed", "unknown"}:
            raise RevisionLedgerError("confirmed_actor is invalid")
    revision = record.get("revision")
    if not isinstance(revision, dict):
        raise RevisionLedgerError("revision must be an object")
    _require_id(revision.get("revision_id"), "revision_id")
    parent = revision.get("parent_revision_id")
    if parent is not None:
        _require_id(parent, "parent_revision_id")
    _require_hash(revision.get("content_sha256"), "revision.content_sha256", nullable=True)
    _require_hash(revision.get("before_content_sha256"), "revision.before_content_sha256", nullable=True)
    if not isinstance(revision.get("deleted"), bool):
        raise RevisionLedgerError("revision.deleted must be boolean")
    if revision["deleted"] != (revision["content_sha256"] is None):
        raise RevisionLedgerError("deleted revisions must have no content hash")
    locator = revision.get("locator")
    authority = revision.get("authority")
    if not isinstance(locator, dict) or locator.get("scheme") != "vault-relative":
        raise RevisionLedgerError("revision locator must be vault-relative")
    if _relative_locator(root, locator.get("path")) != locator.get("path"):
        raise RevisionLedgerError("revision locator must be normalized")
    if not isinstance(authority, dict) or not isinstance(authority.get("kind"), str):
        raise RevisionLedgerError("revision authority must state a kind")
    authority_locator = authority.get("locator")
    if authority_locator != locator:
        raise RevisionLedgerError("authority locator must match the revision locator")
    if record.get("assertion_basis") not in _ASSERTION_BASES:
        raise RevisionLedgerError("unknown assertion basis")
    _normalize_agents(
        record.get("agents"), default_assertion_basis=record["assertion_basis"]
    )
    if not isinstance(record.get("acknowledged"), bool):
        raise RevisionLedgerError("acknowledged must be boolean")
    if not isinstance(record.get("learning_state"), str):
        raise RevisionLedgerError("learning_state must be explicit")
    if record.get("assertion_basis") == "librarian_receipt":
        _require_id(record.get("receipt_id"), "receipt_id")
    elif record.get("receipt_id") is not None:
        _require_id(record.get("receipt_id"), "receipt_id")
    verification = record.get("verification")
    if verification is not None:
        if not isinstance(verification, dict):
            raise RevisionLedgerError("verification must be an object")
        _require_hash(
            verification.get("content_sha256"),
            "verification.content_sha256",
        )
        if not isinstance(verification.get("hash_method"), str) or not verification["hash_method"]:
            raise RevisionLedgerError("verification.hash_method must be explicit")
        for key in ("by", "at", "decision"):
            if not isinstance(verification.get(key), str) or not verification[key]:
                raise RevisionLedgerError(f"verification.{key} must be explicit")
    _require_hash(record.get("record_sha256"), "record_sha256")
    if record["record_sha256"] != _record_digest(record):
        raise RevisionLedgerError("revision record hash does not match its contents")


def _revision_signature(record: Dict[str, Any]) -> Dict[str, Any]:
    revision = record["revision"]
    return {
        "revision_id": revision["revision_id"],
        "parent_revision_id": revision["parent_revision_id"],
        "content_sha256": revision["content_sha256"],
        "before_content_sha256": revision["before_content_sha256"],
        "deleted": revision["deleted"],
    }


def _validate_lineage(records: Iterable[Dict[str, Any]]) -> None:
    current: Dict[Tuple[str, str], Dict[str, Any]] = {}
    revisions: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    seen_observations = set()
    for record in records:
        observation_id = record["observation_id"]
        if observation_id in seen_observations:
            raise RevisionLedgerError("duplicate observation_id in revision ledger")
        seen_observations.add(observation_id)
        key = (record["collection_id"], record["object_id"])
        revision_id = record["revision"]["revision_id"]
        revision_key = (*key, revision_id)
        prior = current.get(key)
        existing = revisions.get(revision_key)
        if existing is not None:
            if _revision_signature(existing) != _revision_signature(record):
                raise RevisionLedgerError("a revision id has conflicting immutable contents")
            if (
                prior is None
                or prior["revision"]["revision_id"] != revision_id
            ):
                raise RevisionLedgerError("revision history cannot return to an earlier revision")
        else:
            expected_parent = prior["revision"]["revision_id"] if prior else None
            if record["revision"]["parent_revision_id"] != expected_parent:
                raise RevisionLedgerError("revision parent does not match the prior checkpoint")
            expected_before_hash = prior["revision"]["content_sha256"] if prior else None
            if record["revision"]["before_content_sha256"] != expected_before_hash:
                raise RevisionLedgerError("revision before hash does not match the prior checkpoint")
            revisions[revision_key] = record
        current[key] = record


def _current_for(records: Iterable[Dict[str, Any]], collection_id: str, object_id: str) -> Optional[Dict[str, Any]]:
    result = None
    for record in records:
        if record["collection_id"] == collection_id and record["object_id"] == object_id:
            result = record
    return result


def _last_acknowledged_for(
    records: Iterable[Dict[str, Any]], collection_id: str, object_id: str
) -> Optional[Dict[str, Any]]:
    result = None
    for record in records:
        if (
            record["collection_id"] == collection_id
            and record["object_id"] == object_id
            and record["acknowledged"]
        ):
            result = record
    return result


def _find_object_for_locator(
    records: Iterable[Dict[str, Any]], collection_id: str, locator: str
) -> Optional[str]:
    matches = {
        record["object_id"]
        for record in records
        if record["collection_id"] == collection_id
        and record["revision"]["locator"]["path"] == locator
    }
    if len(matches) > 1:
        raise RevisionLedgerError("locator maps to multiple objects; explicit object_id is required")
    return next(iter(matches), None)


def _revision_id(object_id: str, parent_revision_id: Optional[str], content_hash: Optional[str], deleted: bool) -> str:
    digest = content_sha256(
        {
            "object_id": object_id,
            "parent_revision_id": parent_revision_id,
            "content_sha256": content_hash,
            "deleted": deleted,
        }
    )
    return f"rev_{digest[:24]}"


def append_revision_observation(
    root: Path,
    *,
    collection_id: str,
    locator: str,
    content: Optional[bytes] = None,
    object_id: Optional[str] = None,
    previous_locator: Optional[str] = None,
    agents: Optional[Iterable[Dict[str, Any]]] = None,
    assertion_basis: str = "unknown",
    receipt_id: Optional[str] = None,
    authority_kind: str = "vault-file",
    acknowledged: bool = True,
    learning_state: str = "observed_not_promoted",
    observed_at: Optional[str] = None,
    activity_tool_id: Optional[str] = None,
    related_activity_ids: Optional[Iterable[str]] = None,
    client_idempotency_key: Optional[str] = None,
    attribution_for_observation_id: Optional[str] = None,
    confirmed_actor: Optional[str] = None,
    verification: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Append one observed file revision.

    A rename needs ``previous_locator`` or an explicit ``object_id``.  Content
    hashes are evidence, not identity: the module never matches a rename by
    content alone.
    """
    _require_id(collection_id, "collection_id")
    normalized_locator = _relative_locator(root, locator)
    if previous_locator is not None:
        previous_locator = _relative_locator(root, previous_locator)
        if previous_locator == normalized_locator:
            raise RevisionLedgerError("previous_locator must differ from locator")
    if object_id is not None:
        _require_id(object_id, "object_id")
    if assertion_basis not in _ASSERTION_BASES:
        raise RevisionLedgerError("unknown assertion basis")
    if assertion_basis == "librarian_receipt":
        _require_id(receipt_id, "receipt_id")
    elif receipt_id is not None:
        _require_id(receipt_id, "receipt_id")
    if not isinstance(authority_kind, str) or not authority_kind.strip():
        raise RevisionLedgerError("authority_kind must be explicit")
    if not isinstance(acknowledged, bool) or not isinstance(learning_state, str) or not learning_state:
        raise RevisionLedgerError("acknowledged and learning_state must be explicit")
    if content is not None and not isinstance(content, bytes):
        raise RevisionLedgerError("content must be bytes or None for a tombstone")
    if verification is not None and not isinstance(verification, dict):
        raise RevisionLedgerError("verification must be an object")
    normalized_agents = _normalize_agents(
        agents, default_assertion_basis=assertion_basis
    )
    normalized_related_activity_ids = sorted(
        {_require_id(item, "related_activity_id") for item in (related_activity_ids or [])}
    )
    attribution_fields = (
        client_idempotency_key,
        attribution_for_observation_id,
        confirmed_actor,
    )
    if any(value is not None for value in attribution_fields):
        _require_id(client_idempotency_key, "client_idempotency_key")
        _require_id(
            attribution_for_observation_id,
            "attribution_for_observation_id",
        )
        if confirmed_actor not in {"human", "ai", "mixed", "unknown"}:
            raise RevisionLedgerError("confirmed_actor is invalid")
    if normalized_related_activity_ids:
        from .knowledge_activity import load_knowledge_activities

        known_activity_ids = {
            activity["activity_id"]
            for chain in load_knowledge_activities(root)
            for activity in chain["activities"]
        }
        if not set(normalized_related_activity_ids).issubset(known_activity_ids):
            raise RevisionLedgerError("related activity ID is not in the activity ledger")
    content_hash = content_sha256(content) if content is not None else None

    with file_lock(root, "revision-ledger"):
        records = _read_records(root)
        if object_id is None and previous_locator is not None:
            object_id = _find_object_for_locator(records, collection_id, previous_locator)
            if object_id is None:
                raise RevisionLedgerError("previous_locator has no unambiguous known object")
        if object_id is None:
            object_id = _find_object_for_locator(records, collection_id, normalized_locator)
        if object_id is None:
            object_id = _new_id("obj")
        current = _current_for(records, collection_id, object_id)
        if current is not None and previous_locator is None and current["revision"]["locator"]["path"] != normalized_locator:
            raise RevisionLedgerError("changing locator requires previous_locator")
        parent_revision_id = current["revision"]["revision_id"] if current else None
        previous_hash = current["revision"]["content_sha256"] if current else None
        deleted = content is None
        if current is not None and current["revision"]["content_sha256"] == content_hash and current["revision"]["deleted"] == deleted:
            revision_id = current["revision"]["revision_id"]
            revision_parent = current["revision"]["parent_revision_id"]
            before_hash = current["revision"]["before_content_sha256"]
        else:
            revision_id = _revision_id(object_id, parent_revision_id, content_hash, deleted)
            revision_parent = parent_revision_id
            before_hash = previous_hash
        activity = {
            "activity_id": _new_id("act"),
            "kind": "observation",
            "observed_at": observed_at or utc_now(),
            "tool_id": activity_tool_id,
            "related_activity_ids": normalized_related_activity_ids,
        }
        if client_idempotency_key is not None:
            activity.update(
                {
                    "client_idempotency_key": client_idempotency_key,
                    "attribution_for_observation_id": (
                        attribution_for_observation_id
                    ),
                    "confirmed_actor": confirmed_actor,
                }
            )
        record: Dict[str, Any] = {
            "ledger_version": LEDGER_VERSION,
            "record_type": "revision_observation",
            "observation_id": _new_id("obs"),
            "collection_id": collection_id,
            "object_id": object_id,
            "activity": activity,
            "revision": {
                "revision_id": revision_id,
                "parent_revision_id": revision_parent,
                "before_content_sha256": before_hash,
                "content_sha256": content_hash,
                "deleted": deleted,
                "locator": _locator(normalized_locator),
                "authority": {"kind": authority_kind.strip()[:128], "locator": _locator(normalized_locator)},
            },
            "agents": normalized_agents,
            "assertion_basis": assertion_basis,
            "receipt_id": receipt_id,
            "acknowledged": acknowledged,
            "learning_state": learning_state,
        }
        if verification is not None:
            record["verification"] = copy.deepcopy(verification)
        record["record_sha256"] = _record_digest(record)
        _validate_record(root, record)
        append_jsonl(revision_ledger_path(root), record)
    return copy.deepcopy(record)


def observe_file_revision(
    root: Path,
    *,
    collection_id: str,
    locator: str,
    **kwargs: Any,
) -> Dict[str, Any]:
    """Read a verified regular file and append its exact byte-level revision."""
    _relative_locator(root, locator)
    try:
        safe_path = resolve_relative(root, locator)
    except UnsafePathError as exc:
        raise RevisionLedgerError(str(exc)) from exc
    if not safe_path.is_file():
        raise RevisionLedgerError(f"{locator}: expected a regular file")
    return append_revision_observation(
        root,
        collection_id=collection_id,
        locator=locator,
        content=safe_path.read_bytes(),
        **kwargs,
    )


def _valid_receipt_for_hash(
    receipt: Any,
    locator: str,
    content_hash: Optional[str],
    *,
    deleted: bool,
) -> Optional[Dict[str, Any]]:
    if not isinstance(receipt, dict) or (content_hash is None and not deleted):
        return None
    receipt_hash = receipt.get("content_sha256")
    if not isinstance(receipt_hash, str) or receipt_hash != content_sha256(
        {key: value for key, value in receipt.items() if key != "content_sha256"}
    ):
        return None
    if receipt.get("verdict") != "pass" or not isinstance(receipt.get("receipt_id"), str):
        return None
    affected = receipt.get("affected_paths")
    result_hashes = (receipt.get("transaction") or {}).get("result_hashes")
    if not isinstance(affected, list) or not isinstance(result_hashes, dict):
        return None
    if locator not in affected or result_hashes.get(locator) != content_hash:
        return None
    return receipt


def _validate_delta_record(record: Any) -> Dict[str, Any]:
    if not isinstance(record, dict):
        raise RevisionLedgerError("observation is malformed")
    _require_id(record.get("collection_id"), "collection_id")
    _require_id(record.get("object_id"), "object_id")
    revision = record.get("revision")
    if not isinstance(revision, dict):
        raise RevisionLedgerError("observation revision is malformed")
    _require_id(revision.get("revision_id"), "revision_id")
    parent = revision.get("parent_revision_id")
    if parent is not None:
        _require_id(parent, "parent_revision_id")
    content_hash = _require_hash(
        revision.get("content_sha256"), "revision.content_sha256", nullable=True
    )
    _require_hash(
        revision.get("before_content_sha256"),
        "revision.before_content_sha256",
        nullable=True,
    )
    if not isinstance(revision.get("deleted"), bool) or revision["deleted"] != (content_hash is None):
        raise RevisionLedgerError("observation deletion state is malformed")
    locator = revision.get("locator")
    if (
        not isinstance(locator, dict)
        or locator.get("scheme") != "vault-relative"
        or not isinstance(locator.get("path"), str)
        or not locator["path"]
    ):
        raise RevisionLedgerError("observation locator is malformed")
    if record.get("assertion_basis") not in _ASSERTION_BASES:
        raise RevisionLedgerError("observation assertion basis is malformed")
    _normalize_agents(
        record.get("agents"), default_assertion_basis=record["assertion_basis"]
    )
    record_hash = _require_hash(record.get("record_sha256"), "record_sha256")
    if record_hash != _record_digest(record):
        raise RevisionLedgerError("observation record hash does not match its contents")
    return record


def classify_revision_delta(
    baseline: Optional[Dict[str, Any]],
    current: Dict[str, Any],
    receipts: Iterable[Dict[str, Any]] = (),
) -> Dict[str, Any]:
    """Classify a delta using only explicit attestation and exact hash evidence."""
    # Validate without needing the on-disk ledger. Locators are already shaped
    # records here; malformed lineage remains unknown rather than inferred.
    try:
        current = _validate_delta_record(current)
        if baseline is not None:
            baseline = _validate_delta_record(baseline)
            if (baseline.get("collection_id"), baseline.get("object_id")) != (current.get("collection_id"), current.get("object_id")):
                raise RevisionLedgerError("baseline and current identify different objects")
            base_id = baseline["revision"].get("revision_id")
            current_id = current["revision"].get("revision_id")
            parent = current["revision"].get("parent_revision_id")
            if current_id != base_id and parent != base_id:
                raise RevisionLedgerError("current revision is not bound to its checkpoint")
        else:
            base_id = None
        revision = current["revision"]
        content_hash = revision.get("content_sha256")
    except RevisionLedgerError as exc:
        return {"classification": "unknown", "reason": "ambiguous_lineage", "detail": str(exc)}

    if baseline is not None and current["revision"]["revision_id"] == baseline["revision"]["revision_id"]:
        return {
            "classification": "unchanged",
            "reason": "same_revision",
            "baseline_revision_id": base_id,
            "current_revision_id": current["revision"]["revision_id"],
        }
    locator = current["revision"].get("locator", {}).get("path")
    receipt_values = receipts.values() if isinstance(receipts, Mapping) else receipts
    verified_receipts = [
        receipt
        for receipt in receipt_values
        if _valid_receipt_for_hash(
            receipt,
            locator,
            content_hash,
            deleted=current["revision"]["deleted"],
        )
        is not None
    ]
    receipt_ids = {receipt["receipt_id"] for receipt in verified_receipts}
    agent_records = [agent for agent in current.get("agents", []) if isinstance(agent, dict)]
    has_human = any(
        agent.get("kind") == "human"
        and agent.get("assertion_basis", current.get("assertion_basis"))
        in {"host_attestation", "user_confirmation"}
        for agent in agent_records
    )
    # A receipt binds the exact bytes, while the observation supplies the
    # explicit agent role. Either alone is insufficient for AI attribution.
    has_ai_receipt = any(
        agent.get("kind") == "ai"
        and agent.get("assertion_basis", current.get("assertion_basis")) == "librarian_receipt"
        for agent in agent_records
    ) and current.get("receipt_id") in receipt_ids
    has_ai_attestation = any(
        agent.get("kind") == "ai"
        and agent.get(
            "assertion_basis", current.get("assertion_basis")
        )
        in {"host_attestation", "user_confirmation"}
        for agent in agent_records
    )
    has_ai = has_ai_receipt or has_ai_attestation
    has_external = any(
        agent.get("kind") == "external"
        and agent.get(
            "assertion_basis", current.get("assertion_basis")
        )
        in {"host_attestation", "user_confirmation"}
        for agent in agent_records
    )
    if sum((has_human, has_ai, has_external)) > 1:
        classification = "mixed"
        reason = "multiple_explicit_agent_kinds"
    elif has_human:
        classification = "human"
        reason = "explicit_human_attestation"
    elif has_ai:
        classification = "ai"
        reason = (
            "verified_librarian_receipt"
            if has_ai_receipt
            else "explicit_ai_attestation"
        )
    elif has_external:
        classification = "external"
        reason = "explicit_external_attestation"
    else:
        classification = "unknown"
        reason = "no_trusted_lineage_for_exact_hash"
    return {
        "classification": classification,
        "reason": reason,
        "baseline_revision_id": base_id,
        "baseline_content_sha256": (baseline or {}).get("revision", {}).get("content_sha256"),
        "current_revision_id": current["revision"]["revision_id"],
        "current_content_sha256": content_hash,
        "verified_receipt_ids": sorted(receipt_ids),
    }


def observe_between_librarian_runs(
    root: Path,
    *,
    collection_id: str,
    locator: str,
    receipts: Iterable[Dict[str, Any]] = (),
    **kwargs: Any,
) -> Dict[str, Any]:
    """Checkpoint a current observation and compare it to the acknowledged one."""
    kwargs = dict(kwargs)
    object_id = kwargs.pop("object_id", None)
    if object_id is not None:
        _require_id(object_id, "object_id")
    else:
        normalized_locator = _relative_locator(root, locator)
        records = load_revision_observations(root, collection_id=collection_id)
        if kwargs.get("previous_locator") is not None:
            object_id = _find_object_for_locator(records, collection_id, _relative_locator(root, kwargs["previous_locator"]))
        else:
            object_id = _find_object_for_locator(records, collection_id, normalized_locator)
    baseline = (
        _last_acknowledged_for(
            load_revision_observations(root, collection_id=collection_id),
            collection_id,
            object_id,
        )
        if object_id
        else None
    )
    current = observe_file_revision(
        root,
        collection_id=collection_id,
        locator=locator,
        object_id=object_id,
        **kwargs,
    )
    return {"baseline": baseline, "observation": current, "delta": classify_revision_delta(baseline, current, receipts)}


def pending_revision_attributions(root: Path) -> List[Dict[str, Any]]:
    """Return only each object's latest unresolved, non-baseline revision.

    This projection contains locators and revision identifiers, never note
    bodies. Receipt-backed and explicitly attested observations are classified
    through the existing delta rules rather than guessed from timestamps,
    writing style, or Git authorship.
    """
    from .runs import load_receipts

    records = load_revision_observations(root)
    receipts = load_receipts(root)
    histories: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for record in records:
        histories.setdefault(
            (record["collection_id"], record["object_id"]), []
        ).append(record)
    pending: List[Dict[str, Any]] = []
    for history in histories.values():
        latest = history[-1]
        parent_id = latest["revision"].get("parent_revision_id")
        if parent_id is None:
            continue
        baseline = next(
            (
                candidate
                for candidate in reversed(history[:-1])
                if candidate["revision"]["revision_id"] == parent_id
            ),
            None,
        )
        if baseline is None:
            # Verified ledger lineage normally makes this unreachable. Keep the
            # UI fail-closed if an imported record lacks its local predecessor.
            continue
        if latest.get("assertion_basis") == "user_confirmation":
            # "Not sure" is itself an explicit closure. It preserves unknown
            # authorship without repeatedly asking the person to guess.
            continue
        delta = classify_revision_delta(baseline, latest, receipts)
        if delta.get("classification") != "unknown":
            continue
        pending.append(
            {
                "observation_id": latest["observation_id"],
                "collection_id": latest["collection_id"],
                "object_id": latest["object_id"],
                "revision_id": latest["revision"]["revision_id"],
                "path": latest["revision"]["locator"]["path"],
                "deleted": latest["revision"]["deleted"],
                "observed_at": latest["activity"]["observed_at"],
                "reason": delta.get("reason"),
            }
        )
    return sorted(
        pending,
        key=lambda item: (item.get("observed_at") or "", item["path"]),
        reverse=True,
    )


def confirm_revision_attribution(
    root: Path,
    *,
    observation_id: str,
    actor: str,
    client_idempotency_key: str,
) -> Dict[str, Any]:
    """Append an explicit user confirmation for one exact pending revision."""
    _require_id(observation_id, "observation_id")
    _require_id(client_idempotency_key, "client_idempotency_key")
    if actor not in {"human", "ai", "mixed", "unknown"}:
        raise RevisionLedgerError("actor must be human, ai, mixed, or unknown")
    records = load_revision_observations(root)
    for record in records:
        activity = record.get("activity") or {}
        if activity.get("client_idempotency_key") == client_idempotency_key:
            if (
                activity.get("attribution_for_observation_id") != observation_id
                or activity.get("confirmed_actor") != actor
            ):
                raise RevisionLedgerError(
                    "idempotency key was already used for another attribution"
                )
            return copy.deepcopy(record)
    # A response can be lost after the append. Treat a retry for the same exact
    # observation and actor as the already-completed operation even if the
    # browser generated a fresh key.
    for record in reversed(records):
        activity = record.get("activity") or {}
        if (
            activity.get("attribution_for_observation_id") == observation_id
            and activity.get("confirmed_actor") == actor
        ):
            return copy.deepcopy(record)
    pending = {
        item["observation_id"]: item
        for item in pending_revision_attributions(root)
    }
    target = pending.get(observation_id)
    if target is None:
        raise RevisionLedgerError(
            "revision attribution is stale or already confirmed"
        )
    records = load_revision_observations(
        root,
        collection_id=target["collection_id"],
        object_id=target["object_id"],
    )
    current = records[-1]
    if current["observation_id"] != observation_id:
        raise RevisionLedgerError("revision attribution is stale")
    locator = target["path"]
    path = resolve_relative(root, locator)
    if target["deleted"]:
        if path.exists():
            raise RevisionLedgerError(
                "revision changed after the attribution prompt"
            )
        content = None
    else:
        if not path.is_file():
            raise RevisionLedgerError(
                "revision changed after the attribution prompt"
            )
        content = path.read_bytes()
        if content_sha256(content) != current["revision"]["content_sha256"]:
            raise RevisionLedgerError(
                "revision changed after the attribution prompt"
            )
    agents_by_actor = {
        "human": [
            {"agent_id": "user", "role": "editor", "kind": "human"}
        ],
        "ai": [
            {
                "agent_id": "user-confirmed-ai-tool",
                "role": "editor",
                "kind": "ai",
            }
        ],
        "mixed": [
            {"agent_id": "user", "role": "editor", "kind": "human"},
            {
                "agent_id": "user-confirmed-ai-tool",
                "role": "editor",
                "kind": "ai",
            },
        ],
        "unknown": [
            {
                "agent_id": "user-confirmed-unknown",
                "role": "editor",
                "kind": "unknown",
            }
        ],
    }
    return append_revision_observation(
        root,
        collection_id=target["collection_id"],
        locator=locator,
        content=content,
        object_id=target["object_id"],
        agents=agents_by_actor[actor],
        assertion_basis="user_confirmation",
        acknowledged=True,
        learning_state=current["learning_state"],
        activity_tool_id="agentic-librarian/rail",
        client_idempotency_key=client_idempotency_key,
        attribution_for_observation_id=observation_id,
        confirmed_actor=actor,
    )


def _redacted_locator(locator: Dict[str, Any]) -> Dict[str, Any]:
    digest = content_sha256(locator)
    return {"scheme": "local-redacted", "locator_sha256": digest, "redacted": True}


def project_provenance_for_egress(record: Dict[str, Any]) -> Dict[str, Any]:
    """Return a portable provenance projection with local locators redacted."""
    projection = copy.deepcopy(record)
    revision = projection.get("revision")
    if not isinstance(revision, dict) or not isinstance(revision.get("locator"), dict):
        raise RevisionLedgerError("cannot project malformed revision provenance")
    original_locator = revision["locator"]
    authority = revision.get("authority")
    if not isinstance(authority, dict) or authority.get("locator") != original_locator:
        raise RevisionLedgerError("cannot project inconsistent authority locator")
    redacted = _redacted_locator(original_locator)
    revision["locator"] = redacted
    authority["locator"] = dict(redacted)
    source_hash = projection.pop("record_sha256", None)
    _require_hash(source_hash, "record_sha256")
    projection["source_record_sha256"] = source_hash
    projection["provenance_redaction"] = "local_locators_redacted"
    projection["projection_sha256"] = content_sha256(projection)
    return projection


def export_prov_jsonld(
    record: Dict[str, Any],
    *,
    redact_local_locators: bool = True,
) -> Dict[str, Any]:
    """Export one deterministic PROV-shaped JSON-LD envelope.

    Safe egress redacts the machine-local locator by default and declares that
    loss. An explicit lossless export retains the vault-relative authority
    locator and can be imported into a selected destination vault.
    """

    validated = _validate_delta_record(copy.deepcopy(record))
    projected = (
        project_provenance_for_egress(validated)
        if redact_local_locators
        else copy.deepcopy(validated)
    )
    revision = projected["revision"]
    activity = projected.get("activity") or {}
    revision_urn = (
        "urn:agentic-librarian:revision:" + revision["revision_id"]
    )
    activity_urn = "urn:agentic-librarian:activity:" + str(
        activity.get("activity_id")
    )
    envelope = {
        "@context": {
            "prov": "http://www.w3.org/ns/prov#",
            "librarian": "https://llm-wiki.local/ns/provenance#",
        },
        "@type": "librarian:RevisionProvenanceEnvelope",
        "librarian:envelopeVersion": LEDGER_VERSION,
        "librarian:projectionLoss": (
            ["local_authority_locator"] if redact_local_locators else []
        ),
        "librarian:record": projected,
        "prov:entity": {
            "@id": revision_urn,
            "@type": "prov:Entity",
            "librarian:collectionId": projected["collection_id"],
            "librarian:objectId": projected["object_id"],
            "librarian:contentSha256": revision["content_sha256"],
            "prov:wasGeneratedBy": {"@id": activity_urn},
            **(
                {
                    "prov:wasRevisionOf": {
                        "@id": "urn:agentic-librarian:revision:"
                        + revision["parent_revision_id"]
                    }
                }
                if revision.get("parent_revision_id")
                else {}
            ),
        },
        "prov:activity": {
            "@id": activity_urn,
            "@type": "prov:Activity",
            "prov:endedAtTime": activity.get("observed_at"),
            **(
                {
                    "prov:wasInformedBy": [
                        {
                            "@id": "urn:agentic-librarian:activity:" + item
                        }
                        for item in activity.get("related_activity_ids", [])
                    ]
                }
                if activity.get("related_activity_ids")
                else {}
            ),
        },
    }
    envelope["librarian:envelopeSha256"] = content_sha256(envelope)
    return envelope


def import_prov_jsonld(
    root: Path,
    envelope: Dict[str, Any],
) -> Dict[str, Any]:
    """Recover a lossless exported observation without appending it."""

    if not isinstance(envelope, dict):
        raise RevisionLedgerError("PROV JSON-LD envelope must be an object")
    expected = envelope.get("librarian:envelopeSha256")
    if expected != content_sha256(
        {
            key: value
            for key, value in envelope.items()
            if key != "librarian:envelopeSha256"
        }
    ):
        raise RevisionLedgerError("PROV JSON-LD envelope hash does not match")
    if envelope.get("librarian:envelopeVersion") != LEDGER_VERSION:
        raise RevisionLedgerError("PROV JSON-LD envelope version is unsupported")
    loss = envelope.get("librarian:projectionLoss")
    if loss:
        raise RevisionLedgerError(
            "lossy provenance projection declares: " + ", ".join(loss)
        )
    record = copy.deepcopy(envelope.get("librarian:record"))
    if not isinstance(record, dict):
        raise RevisionLedgerError("PROV JSON-LD envelope has no revision record")
    _validate_record(root, record)
    return record
