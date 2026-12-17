"""Durable, consequence-only activity provenance for human knowledge practice.

The revision ledger proves file bytes and authorship attestations.  This
companion ledger records the small number of interactions whose consequences
matter before a file revision exists, such as choosing Librarian guidance and
starting a human-authored note in Obsidian.  It never treats a displayed card
as an activity and never infers who wrote prose.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional
from uuid import uuid4

from .contracts import content_sha256
from .paths import knowledge_activity_ledger_path
from .runs import utc_now
from .storage import append_jsonl, file_lock, resolve_relative, UnsafePathError


ACTIVITY_LEDGER_VERSION = "1.0.0"
_HASH_RE = re.compile(r"^[a-f0-9]{64}$")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{2,127}$")
_SHAPES = {"garden", "atom", "molecule", "alloy"}
_ACTOR_KINDS = {"human", "ai", "system", "external", "unknown"}
_ASSERTION_BASES = {
    "librarian_derivation",
    "librarian_receipt",
    "host_attestation",
    "user_confirmation",
    "unknown",
}


class KnowledgeActivityError(ValueError):
    """A knowledge-practice activity is malformed or cannot be verified."""


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


def _identifier(value: Any, label: str) -> str:
    if not isinstance(value, str) or _ID_RE.fullmatch(value) is None:
        raise KnowledgeActivityError(f"{label} must be a stable identifier")
    return value


def _agents(value: Any) -> List[Dict[str, str]]:
    if not isinstance(value, list) or not value:
        raise KnowledgeActivityError("activity agents must be a non-empty list")
    normalized = []
    for item in value:
        if not isinstance(item, Mapping):
            raise KnowledgeActivityError("activity agents must be objects")
        agent_id = item.get("agent_id")
        role = item.get("role")
        kind = item.get("kind")
        assertion_basis = item.get("assertion_basis")
        if (
            not isinstance(agent_id, str)
            or not agent_id.strip()
            or not isinstance(role, str)
            or not role.strip()
            or kind not in _ACTOR_KINDS
            or assertion_basis not in _ASSERTION_BASES
        ):
            raise KnowledgeActivityError(
                "each activity agent needs an ID, role, kind, and assertion basis"
            )
        normalized.append(
            {
                "agent_id": agent_id.strip()[:256],
                "role": role.strip()[:128],
                "kind": str(kind),
                "assertion_basis": str(assertion_basis),
            }
        )
    return sorted(
        normalized,
        key=lambda item: (item["kind"], item["agent_id"], item["role"]),
    )


def _subject(
    root: Path,
    value: Any,
    *,
    verify_current: bool,
) -> Dict[str, Any]:
    if not isinstance(value, Mapping):
        raise KnowledgeActivityError("subjects must be objects")
    allowed = {
        "collection_id",
        "object_id",
        "revision_id",
        "path",
        "content_sha256",
    }
    if set(value) - allowed:
        raise KnowledgeActivityError("subject has unsupported fields")
    collection_id = _identifier(value.get("collection_id"), "collection_id")
    path = value.get("path")
    digest = value.get("content_sha256")
    if not isinstance(path, str) or not path or "\\" in path:
        raise KnowledgeActivityError("subject path must be vault-relative")
    try:
        target = resolve_relative(root, path)
    except UnsafePathError as exc:
        raise KnowledgeActivityError(str(exc)) from exc
    if not isinstance(digest, str) or _HASH_RE.fullmatch(digest) is None:
        raise KnowledgeActivityError("subject content_sha256 is invalid")
    if verify_current:
        if not target.is_file() or target.is_symlink():
            raise KnowledgeActivityError(f"subject is not a current regular file: {path}")
        current_hash = content_sha256(target.read_bytes())
        if current_hash != digest:
            raise KnowledgeActivityError(f"subject revision changed: {path}")
    normalized: Dict[str, Any] = {
        "collection_id": collection_id,
        "path": target.relative_to(root.resolve()).as_posix(),
        "content_sha256": digest,
        "object_id": None,
        "revision_id": None,
    }
    for key in ("object_id", "revision_id"):
        candidate = value.get(key)
        if candidate is not None:
            normalized[key] = _identifier(candidate, key)
    return normalized


def _digest(record: Mapping[str, Any]) -> str:
    return content_sha256(
        {key: value for key, value in record.items() if key != "record_sha256"}
    )


def _validate_record(
    root: Path,
    value: Any,
    *,
    verify_current_subjects: bool,
) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise KnowledgeActivityError("knowledge activity record must be an object")
    required = {
        "activity_ledger_version",
        "record_type",
        "chain_id",
        "recorded_at",
        "client_idempotency_sha256",
        "subjects",
        "destination",
        "activities",
        "record_sha256",
    }
    if set(value) != required:
        raise KnowledgeActivityError("knowledge activity record has unsupported fields")
    if (
        value.get("activity_ledger_version") != ACTIVITY_LEDGER_VERSION
        or value.get("record_type") != "creation_handoff"
    ):
        raise KnowledgeActivityError("unrecognized knowledge activity record")
    _identifier(value.get("chain_id"), "chain_id")
    if not isinstance(value.get("recorded_at"), str):
        raise KnowledgeActivityError("recorded_at must be explicit")
    idempotency = value.get("client_idempotency_sha256")
    if not isinstance(idempotency, str) or _HASH_RE.fullmatch(idempotency) is None:
        raise KnowledgeActivityError("client idempotency digest is invalid")
    subjects = value.get("subjects")
    if not isinstance(subjects, list) or not subjects:
        raise KnowledgeActivityError("creation handoff needs at least one subject")
    normalized_subjects = [
        _subject(root, item, verify_current=verify_current_subjects)
        for item in subjects
    ]
    destination = value.get("destination")
    if not isinstance(destination, dict) or set(destination) != {
        "collection_id",
        "shape",
        "creation_root",
        "path",
        "title",
    }:
        raise KnowledgeActivityError("creation destination is malformed")
    _identifier(destination.get("collection_id"), "destination.collection_id")
    if destination.get("shape") not in _SHAPES:
        raise KnowledgeActivityError("unsupported destination shape")
    title = destination.get("title")
    if (
        not isinstance(title, str)
        or not title.strip()
        or len(title.strip()) > 200
        or "/" in title
        or "\\" in title
    ):
        raise KnowledgeActivityError("destination title is unsafe")
    creation_root = destination.get("creation_root")
    if not isinstance(creation_root, str) or not creation_root:
        raise KnowledgeActivityError("destination creation_root is required")
    try:
        normalized_root = resolve_relative(root, creation_root).relative_to(
            root.resolve()
        ).as_posix()
    except (UnsafePathError, ValueError) as exc:
        raise KnowledgeActivityError("destination creation_root is unsafe") from exc
    destination_path = destination.get("path")
    if not isinstance(destination_path, str) or not destination_path:
        raise KnowledgeActivityError("destination path is required")
    try:
        normalized_path = resolve_relative(root, destination_path).relative_to(
            root.resolve()
        ).as_posix()
    except (UnsafePathError, ValueError) as exc:
        raise KnowledgeActivityError("destination path is unsafe") from exc
    try:
        Path(normalized_path).relative_to(Path(normalized_root))
    except ValueError as exc:
        raise KnowledgeActivityError(
            "destination path must remain within creation_root"
        ) from exc
    activities = value.get("activities")
    if not isinstance(activities, list) or len(activities) != 2:
        raise KnowledgeActivityError("creation handoff must contain two linked activities")
    normalized_activities = []
    prior_id = None
    for index, activity in enumerate(activities):
        if not isinstance(activity, dict) or set(activity) != {
            "activity_id",
            "kind",
            "agents",
            "related_activity_ids",
            "evidence",
        }:
            raise KnowledgeActivityError("creation activity is malformed")
        activity_id = _identifier(activity.get("activity_id"), "activity_id")
        expected_kind = "guidance_used" if index == 0 else "authorship_handoff"
        if activity.get("kind") != expected_kind:
            raise KnowledgeActivityError("creation activities are out of order")
        related = activity.get("related_activity_ids")
        if not isinstance(related, list) or any(
            not isinstance(item, str) or _ID_RE.fullmatch(item) is None
            for item in related
        ):
            raise KnowledgeActivityError("related activity IDs are invalid")
        if index == 0 and related:
            raise KnowledgeActivityError("guidance activity cannot depend on the handoff")
        if index == 1 and related != [prior_id]:
            raise KnowledgeActivityError("authorship handoff must link its guidance")
        evidence = activity.get("evidence")
        if not isinstance(evidence, dict):
            raise KnowledgeActivityError("activity evidence must be an object")
        normalized_activities.append(
            {
                "activity_id": activity_id,
                "kind": expected_kind,
                "agents": _agents(activity.get("agents")),
                "related_activity_ids": list(related),
                "evidence": copy.deepcopy(evidence),
            }
        )
        prior_id = activity_id
    if value.get("record_sha256") != _digest(value):
        raise KnowledgeActivityError("knowledge activity record hash does not match")
    normalized = copy.deepcopy(value)
    normalized["subjects"] = normalized_subjects
    normalized["destination"]["creation_root"] = normalized_root
    normalized["destination"]["path"] = normalized_path
    normalized["destination"]["title"] = title.strip()
    normalized["activities"] = normalized_activities
    return normalized


def load_knowledge_activities(root: Path) -> List[Dict[str, Any]]:
    """Load the verified consequence-only activity ledger."""

    path = knowledge_activity_ledger_path(root)
    if not path.is_file():
        return []
    records = []
    seen_chains = set()
    seen_activities = set()
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise KnowledgeActivityError(f"cannot read knowledge activity ledger: {exc}") from exc
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            raise KnowledgeActivityError(
                f"knowledge activity ledger line {line_number} is blank"
            )
        try:
            record = _validate_record(
                root,
                json.loads(line),
                verify_current_subjects=False,
            )
        except json.JSONDecodeError as exc:
            raise KnowledgeActivityError(
                f"knowledge activity ledger line {line_number} is invalid JSON"
            ) from exc
        if record["chain_id"] in seen_chains:
            raise KnowledgeActivityError("duplicate knowledge activity chain")
        activity_ids = [item["activity_id"] for item in record["activities"]]
        if seen_activities.intersection(activity_ids):
            raise KnowledgeActivityError("duplicate knowledge activity ID")
        seen_chains.add(record["chain_id"])
        seen_activities.update(activity_ids)
        records.append(record)
    return records


def record_creation_handoff(
    root: Path,
    *,
    subjects: Iterable[Mapping[str, Any]],
    destination_collection_id: str,
    destination_shape: str,
    creation_root: str,
    destination_path: str,
    title: str,
    client_idempotency_key: str,
    opportunity: Optional[Mapping[str, Any]] = None,
    recorded_at: Optional[str] = None,
) -> Dict[str, Any]:
    """Record guidance use and the user's decision to begin writing.

    This records a human handoff, not authorship of a resulting file.  A later
    exact revision observation may link to the returned handoff activity.
    """

    if not isinstance(client_idempotency_key, str) or len(client_idempotency_key) < 12:
        raise KnowledgeActivityError("client_idempotency_key must be at least 12 characters")
    idempotency_digest = content_sha256(client_idempotency_key)
    normalized_subjects = [
        _subject(root, item, verify_current=True) for item in subjects
    ]
    if not normalized_subjects:
        raise KnowledgeActivityError("creation handoff needs at least one subject")
    guidance_id = _new_id("act")
    handoff_id = _new_id("act")
    evidence = {
        "opportunity_id": (opportunity or {}).get("opportunity_id"),
        "kind": (opportunity or {}).get("kind"),
        "evidence_basis": (opportunity or {}).get("evidence_basis"),
        "reason_codes": sorted(
            set((opportunity or {}).get("reason_codes") or [])
        ),
        "model_calls": int((opportunity or {}).get("model_calls") or 0),
    }
    guidance_kind = "ai" if evidence["model_calls"] else "system"
    record: Dict[str, Any] = {
        "activity_ledger_version": ACTIVITY_LEDGER_VERSION,
        "record_type": "creation_handoff",
        "chain_id": _new_id("chain"),
        "recorded_at": recorded_at or utc_now(),
        "client_idempotency_sha256": idempotency_digest,
        "subjects": normalized_subjects,
        "destination": {
            "collection_id": destination_collection_id,
            "shape": destination_shape,
            "creation_root": creation_root,
            "path": destination_path,
            "title": title,
        },
        "activities": [
            {
                "activity_id": guidance_id,
                "kind": "guidance_used",
                "agents": [
                    {
                        "agent_id": "agentic-librarian",
                        "role": "attention-guide",
                        "kind": guidance_kind,
                        "assertion_basis": "librarian_derivation",
                    }
                ],
                "related_activity_ids": [],
                "evidence": evidence,
            },
            {
                "activity_id": handoff_id,
                "kind": "authorship_handoff",
                "agents": [
                    {
                        "agent_id": "user",
                        "role": "prospective-author",
                        "kind": "human",
                        "assertion_basis": "user_confirmation",
                    }
                ],
                "related_activity_ids": [guidance_id],
                "evidence": {
                    "claim": "writing_started_not_authorship_attested",
                    "interface": "rail_to_obsidian",
                },
            },
        ],
    }
    record["record_sha256"] = _digest(record)
    # Validate before acquiring the append lock, then recheck idempotency while
    # locked so concurrent browser retries cannot duplicate a consequence.
    validated = _validate_record(root, record, verify_current_subjects=True)
    with file_lock(root, "knowledge-activities"):
        existing = load_knowledge_activities(root)
        replay = next(
            (
                item
                for item in existing
                if item["client_idempotency_sha256"] == idempotency_digest
            ),
            None,
        )
        if replay:
            return {**copy.deepcopy(replay), "idempotent_replay": True}
        append_jsonl(knowledge_activity_ledger_path(root), validated)
    return {**copy.deepcopy(validated), "idempotent_replay": False}


def project_activity_for_egress(record: Mapping[str, Any]) -> Dict[str, Any]:
    """Return portable activity evidence without local paths or titles."""

    projection = copy.deepcopy(dict(record))
    projection["source_record_sha256"] = projection.pop("record_sha256", None)
    for subject in projection.get("subjects", []):
        subject["path"] = {"redacted": True}
    destination = projection.get("destination") or {}
    destination["creation_root"] = {"redacted": True}
    destination["path"] = {"redacted": True}
    destination["title"] = {"redacted": True}
    projection["provenance_redaction"] = "local_locators_and_title_redacted"
    return projection


def related_handoff_activity_ids(root: Path, destination_path: str) -> List[str]:
    """Return one unambiguous prior handoff chain for a created note path.

    A duplicate destination intent is deliberately ambiguous and yields no
    attribution.  This helper links consequential activity without inferring
    who authored the resulting bytes.
    """

    try:
        normalized = resolve_relative(root, destination_path).relative_to(
            root.resolve()
        ).as_posix()
    except (UnsafePathError, ValueError) as exc:
        raise KnowledgeActivityError("destination path is unsafe") from exc
    return related_handoff_activities_by_path(root).get(normalized, [])


def related_handoff_activities_by_path(root: Path) -> Dict[str, List[str]]:
    """Project unambiguous creation-handoff activity IDs by destination path."""

    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for record in load_knowledge_activities(root):
        grouped.setdefault(record["destination"]["path"], []).append(record)
    return {
        path: [
            activity["activity_id"] for activity in records[0]["activities"]
        ]
        for path, records in grouped.items()
        if len(records) == 1
    }
