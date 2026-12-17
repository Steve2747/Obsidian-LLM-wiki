"""Explicit, non-destructive adoption of released knowledge layouts.

This module adopts an established v1 managed Wiki or a human-authored
Molecular folder. Molecular interpretation is selected by bounded declarative
profile evidence and explicit ambiguity; adoption never converts content or
grants mutation power implicitly.
"""

from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, List, Optional

from .collection_profiles import (
    CollectionProfileError,
    load_collection_profiles,
    recognize_collection_profiles,
    resolve_collection_profile,
)
from .contracts import content_sha256
from .knowledge_systems import (
    KnowledgePolicyError,
    compile_knowledge_policy,
    normalize_relative_path,
)
from .molecular import NOTE_FOLDERS
from .paths import DURABLE_ADOPTIONS_REGISTRY, adoption_registry_path
from .storage import UnsafePathError, read_json, resolve_relative
from .transactions import file_sha256, finalize_transaction


REGISTRY_VERSION = "1.0.0"
V1_MANAGED_WIKI = "v1_managed_wiki"
ROOT_MOLECULAR = "root_molecular"
SUPPORTED_SOURCE_PROFILES = {V1_MANAGED_WIKI, ROOT_MOLECULAR}


class AdoptionError(ValueError):
    pass


class AdoptionConflictError(AdoptionError):
    pass


def _unsupported_source_message(source_profile: Any) -> str:
    if isinstance(source_profile, str) and "v2" in source_profile.casefold():
        return (
            "select the generic Molecular adoption kind; declarative profile "
            "recognition distinguishes Molecular Zettelkasten v1 from public v2"
        )
    return (
        "unsupported adoption source; supported sources are a released v1 "
        "managed Wiki and an existing Molecular folder"
    )


def _require_supported_profile(source_profile: Any) -> str:
    if source_profile not in SUPPORTED_SOURCE_PROFILES:
        raise AdoptionError(_unsupported_source_message(source_profile))
    return str(source_profile)


def _normalized_root(value: Any) -> str:
    try:
        return normalize_relative_path(value, allow_root=True)
    except KnowledgePolicyError as exc:
        raise AdoptionError(str(exc)) from exc


def _safe_directory(vault_root: Path, relative_root: str) -> Path:
    """Resolve an existing directory without following any selected symlink."""

    root = vault_root.resolve()
    if vault_root.is_symlink() or not root.is_dir():
        raise AdoptionError("vault root must be an existing non-symlink directory")
    cursor = root
    for part in PurePosixPath(relative_root).parts:
        if part == ".":
            continue
        cursor = cursor / part
        if cursor.is_symlink():
            raise AdoptionError(
                f"selected root contains a symlink and cannot be adopted: {relative_root}"
            )
    try:
        resolved = resolve_relative(root, relative_root)
    except UnsafePathError as exc:
        raise AdoptionError(str(exc)) from exc
    if not resolved.is_dir():
        raise AdoptionError(f"selected root is not an existing directory: {relative_root}")
    return resolved


def _relative_child(root: str, child: str) -> str:
    return child if root == "." else f"{root}/{child}"


def _is_molecular_root(path: Path) -> bool:
    return path.is_dir() and any(
        (path / folder).is_dir() and not (path / folder).is_symlink()
        for folder in NOTE_FOLDERS.values()
    )


def discover_molecular_adoption_roots(
    vault_root: Path,
    scope: str = ".",
) -> List[str]:
    """Discover Molecular folder conventions without opening note content.

    Discovery is intentionally local-only and ignores every symlink, including
    links that point back inside the vault.  Callers must still select a single
    returned root before registration.
    """

    normalized_scope = _normalized_root(scope)
    base = _safe_directory(vault_root, normalized_scope)
    root = vault_root.resolve()
    candidates: List[str] = []
    for current, directories, _ in os.walk(base, followlinks=False):
        current_path = Path(current)
        directories[:] = sorted(
            directory
            for directory in directories
            if not (current_path / directory).is_symlink()
            and directory not in {".git", ".wanderloots-llm-wiki"}
        )
        if _is_molecular_root(current_path):
            candidates.append(current_path.relative_to(root).as_posix() or ".")
    return sorted(set(candidates))


def _canonical_collection(
    vault_root: Path,
    source_profile: str,
    source_root: str,
    source_directory: Path,
    *,
    profile_id: Optional[str] = None,
    profile_version: Optional[str] = None,
    confirmed_overrides: Any = None,
    enable_creation: bool = False,
) -> Dict[str, Any]:
    identity = content_sha256(
        {
            "source_profile": source_profile,
            "source_root": source_root,
        }
    )[:20]
    if source_profile == V1_MANAGED_WIKI:
        required = ("Raw", "Wiki", "Schema")
        if (
            source_directory / "Schema" / "kit-manifests" / "v2.json"
        ).is_file():
            raise AdoptionError(
                "unreleased v2 sources are not adoption inputs; existing "
                "installed Librarian state uses compatibility reading"
            )
        missing = [
            name
            for name in required
            if not (source_directory / name).is_dir()
            or (source_directory / name).is_symlink()
        ]
        if missing:
            raise AdoptionError(
                "released v1 managed Wiki root is missing required directories: "
                + ", ".join(missing)
            )
        collection = {
            "collection_id": f"adopt-v1-wiki-{identity}",
            "knowledge_system": "wiki",
            "discovery_roots": [_relative_child(source_root, "Wiki")],
            "authority_mode": "managed",
            "creation_root": _relative_child(source_root, "Wiki"),
            "source_profile": "public-v1-managed-wiki",
        }
        layout = {
            "kind": "released_v1_managed_wiki",
            "root": source_root,
            "required_directories": [
                _relative_child(source_root, name) for name in required
            ],
        }
    else:
        if not _is_molecular_root(source_directory):
            raise AdoptionError(
                "existing Molecular root needs at least one of Atoms, Molecules, or Alloys"
            )
        recognition = recognize_collection_profiles(
            vault_root,
            source_directory,
            knowledge_system="molecular",
        )
        if profile_id is None:
            if recognition["status"] == "ambiguous":
                labels = ", ".join(
                    item["public_label"]
                    for item in recognition["candidates"]
                    if item["score"]
                    == recognition["candidates"][0]["score"]
                )
                raise AdoptionError(
                    "Molecular profile recognition is ambiguous; confirm one "
                    f"mapping explicitly: {labels}"
                )
            if recognition["status"] == "unrecognized":
                raise AdoptionError(
                    "Molecular profile was not recognized; confirm a custom mapping"
                )
            profile_id = recognition["selected"]["profile_id"]
            profile_version = recognition["selected"]["profile_version"]
        collection = {
            "collection_id": f"adopt-root-molecular-{identity}",
            "knowledge_system": "molecular",
            "discovery_roots": [source_root],
            "authority_mode": "human",
            "source_profile": "public-root-molecular",
        }
        if enable_creation and source_root == ".":
            raise AdoptionError(
                "vault-root Molecular collections stay read-only in the Rail; "
                "select a contained root before enabling creation"
            )
        if enable_creation:
            collection["creation_root"] = source_root
            collection["authorship_root"] = source_root
        layout = {
            "kind": "existing_root_molecular",
            "root": source_root,
            "recognition": {
                "status": recognition["status"],
                "profile_id": (
                    recognition.get("selected") or {}
                ).get("profile_id"),
                "profile_version": (
                    recognition.get("selected") or {}
                ).get("profile_version"),
                "matched_evidence": (
                    recognition.get("selected") or {}
                ).get("matched_evidence", {}),
            },
            "type_directories": sorted(
                name
                for name in NOTE_FOLDERS.values()
                if (source_directory / name).is_dir()
                and not (source_directory / name).is_symlink()
            ),
        }

    try:
        profile = resolve_collection_profile(
            vault_root,
            profile_id=profile_id,
            profile_version=profile_version,
            source_profile=collection["source_profile"],
            confirmed_overrides=confirmed_overrides,
            knowledge_system=collection["knowledge_system"],
        )
    except CollectionProfileError as exc:
        raise AdoptionError(str(exc)) from exc
    if (
        source_profile == V1_MANAGED_WIKI
        and profile["profile_id"] != "llm-wiki-v1-managed"
    ):
        raise AdoptionError(
            "released v1 managed Wiki adoption requires its matching profile"
        )
    collection["profile_id"] = profile["profile_id"]
    collection["profile_version"] = profile["profile_version"]
    if profile["confirmed_overrides"]:
        collection["profile_overrides"] = profile["confirmed_overrides"]

    try:
        compiled = compile_knowledge_policy(
            {
                "config_version": "1.0.0",
                "collections": [collection],
                "protections": [],
            }
        )
    except KnowledgePolicyError as exc:
        raise AdoptionError(str(exc)) from exc
    return {"collection": compiled["collections"][0], "layout": layout}


def _collection_id(source_profile: str, source_root: str) -> str:
    identity = content_sha256(
        {
            "source_profile": source_profile,
            "source_root": source_root,
        }
    )[:20]
    return (
        f"adopt-v1-wiki-{identity}"
        if source_profile == V1_MANAGED_WIKI
        else f"adopt-root-molecular-{identity}"
    )


def _registration_record(
    vault_root: Path,
    source_profile: str,
    source_root: str,
    source_directory: Path,
    *,
    profile_id: Optional[str] = None,
    profile_version: Optional[str] = None,
    confirmed_overrides: Any = None,
    enable_creation: bool = False,
) -> Dict[str, Any]:
    canonical = _canonical_collection(
        vault_root,
        source_profile,
        source_root,
        source_directory,
        profile_id=profile_id,
        profile_version=profile_version,
        confirmed_overrides=confirmed_overrides,
        enable_creation=enable_creation,
    )
    collection = canonical["collection"]
    registration_id = "adoption_" + content_sha256(
        {
            "source_profile": source_profile,
            "source_root": source_root,
            "collection_id": collection["collection_id"],
        }
    )[:24]
    return {
        "registration_id": registration_id,
        "source_profile": source_profile,
        "source_root": source_root,
        "collection": collection,
        "registration_basis": canonical["layout"],
    }


def _registration_equivalent(
    existing: Dict[str, Any], candidate: Dict[str, Any]
) -> bool:
    """Keep a v3.3 registry record idempotent when its default profile is inferred.

    Registrations are durable user state.  A legacy record must not be rewritten
    merely to materialize information that can be derived from its existing
    source profile.  Non-default profiles and explicit mappings still require
    an exact record match.
    """

    if existing == candidate:
        return True
    source_profile = candidate.get("source_profile")
    expected_profile = {
        V1_MANAGED_WIKI: "llm-wiki-v1-managed",
        ROOT_MOLECULAR: "molecular-legacy-v1",
    }.get(source_profile)
    candidate_collection = candidate.get("collection")
    existing_collection = existing.get("collection")
    if (
        not isinstance(candidate_collection, dict)
        or not isinstance(existing_collection, dict)
        or candidate_collection.get("profile_id") != expected_profile
        or candidate_collection.get("profile_overrides")
    ):
        return False
    legacy_collection = {
        key: value
        for key, value in candidate_collection.items()
        if key not in {"profile_id", "profile_version", "profile_overrides"}
    }
    legacy_candidate = dict(candidate)
    legacy_candidate["collection"] = legacy_collection
    return existing == legacy_candidate


def _registry_payload(registrations: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    records = sorted(
        registrations, key=lambda item: item["registration_id"]
    )
    payload = {
        "registry_version": REGISTRY_VERSION,
        "registrations": records,
    }
    payload["content_sha256"] = content_sha256(payload)
    return payload


def _validate_registered_record(vault_root: Path, record: Any) -> Dict[str, Any]:
    if not isinstance(record, dict):
        raise AdoptionConflictError("adoption registry contains a malformed record")
    required = {
        "registration_id",
        "source_profile",
        "source_root",
        "collection",
        "registration_basis",
    }
    if set(record) != required:
        raise AdoptionConflictError("adoption registry record has unsupported fields")
    source_profile = _require_supported_profile(record["source_profile"])
    source_root = _normalized_root(record["source_root"])
    collection = record["collection"]
    if not isinstance(collection, dict):
        raise AdoptionConflictError("adoption registry collection is invalid")
    try:
        normalized = compile_knowledge_policy(
            {
                "config_version": "1.0.0",
                "collections": [collection],
                "protections": [],
            }
        )["collections"][0]
    except KnowledgePolicyError as exc:
        raise AdoptionConflictError(str(exc)) from exc
    expected_collection_id = _collection_id(source_profile, source_root)
    if normalized["collection_id"] != expected_collection_id:
        raise AdoptionConflictError(
            "adoption registry collection identity does not match its scope"
        )
    if source_profile == V1_MANAGED_WIKI:
        expected = {
            "knowledge_system": "wiki",
            "authority_mode": "managed",
            "discovery_roots": [_relative_child(source_root, "Wiki")],
            "creation_root": _relative_child(source_root, "Wiki"),
            "source_profile": "public-v1-managed-wiki",
        }
    else:
        expected = {
            "knowledge_system": "molecular",
            "authority_mode": "human",
            "discovery_roots": [source_root],
            "source_profile": "public-root-molecular",
        }
    if any(normalized.get(key) != value for key, value in expected.items()):
        raise AdoptionConflictError(
            "adoption registry collection does not match its source profile"
        )
    if (
        source_profile == ROOT_MOLECULAR
        and normalized.get("creation_root") not in {None, source_root}
    ):
        raise AdoptionConflictError(
            "adopted Molecular creation authority must match its confirmed root"
        )
    if (
        source_profile == ROOT_MOLECULAR
        and normalized.get("authorship_root") not in {None, source_root}
    ):
        raise AdoptionConflictError(
            "adopted Molecular authorship handoff must match its confirmed root"
        )
    has_profile = "profile_id" in normalized
    if has_profile:
        try:
            profile = resolve_collection_profile(
                vault_root,
                profile_id=normalized.get("profile_id"),
                profile_version=normalized.get("profile_version"),
                source_profile=normalized.get("source_profile"),
                confirmed_overrides=normalized.get("profile_overrides"),
                knowledge_system=normalized.get("knowledge_system"),
            )
        except CollectionProfileError as exc:
            raise AdoptionConflictError(str(exc)) from exc
        if (
            source_profile == V1_MANAGED_WIKI
            and profile["profile_id"] != "llm-wiki-v1-managed"
        ):
            raise AdoptionConflictError(
                "v1 managed Wiki registration has an incompatible profile"
            )
        expected_profile = {
            "profile_id": profile["profile_id"],
            "profile_version": profile["profile_version"],
        }
        if profile["confirmed_overrides"]:
            expected_profile["profile_overrides"] = profile[
                "confirmed_overrides"
            ]
        actual_profile = {
            key: normalized[key]
            for key in ("profile_id", "profile_version", "profile_overrides")
            if key in normalized
        }
        if actual_profile != expected_profile:
            raise AdoptionConflictError(
                "adoption registry profile does not match its confirmed mapping"
            )
    expected_id = "adoption_" + content_sha256(
        {
            "source_profile": source_profile,
            "source_root": source_root,
            "collection_id": normalized["collection_id"],
        }
    )[:24]
    if record["registration_id"] != expected_id:
        raise AdoptionConflictError("adoption registry record identity does not match its scope")
    validated = dict(record)
    validated["source_profile"] = source_profile
    validated["source_root"] = source_root
    validated["collection"] = normalized
    return validated


def _load_registry(vault_root: Path) -> Dict[str, Any]:
    path = adoption_registry_path(vault_root)
    if not path.exists():
        return _registry_payload([])
    payload = read_json(path)
    if set(payload) != {"registry_version", "registrations", "content_sha256"}:
        raise AdoptionConflictError("adoption registry has unsupported fields")
    if payload.get("registry_version") != REGISTRY_VERSION:
        raise AdoptionConflictError("adoption registry version is unsupported")
    if content_sha256(
        {
            "registry_version": payload["registry_version"],
            "registrations": payload["registrations"],
        }
    ) != payload.get("content_sha256"):
        raise AdoptionConflictError("adoption registry hash does not match its content")
    if not isinstance(payload["registrations"], list):
        raise AdoptionConflictError("adoption registry registrations must be a list")
    registrations = [
        _validate_registered_record(vault_root, item)
        for item in payload["registrations"]
    ]
    ids = [item["registration_id"] for item in registrations]
    if len(ids) != len(set(ids)):
        raise AdoptionConflictError("adoption registry registration IDs must be unique")
    return _registry_payload(registrations)


def _existing_receipt(vault_root: Path, registration_id: str, operation_type: str) -> Optional[Dict[str, Any]]:
    from .runs import load_receipts

    for receipt in load_receipts(vault_root).values():
        operation = receipt.get("operation") or {}
        if (
            operation.get("type") == operation_type
            and operation.get("registration_id") == registration_id
        ):
            return receipt
    return None


def inspect_adoption(
    vault_root: Path,
    source_profile: str,
    source_root: str = ".",
    *,
    profile_id: Optional[str] = None,
    profile_version: Optional[str] = None,
    confirmed_overrides: Any = None,
    enable_creation: bool = False,
) -> Dict[str, Any]:
    """Return a deterministic, read-only adoption plan for one selected root."""

    profile = _require_supported_profile(source_profile)
    normalized_root = _normalized_root(source_root)
    source_directory = _safe_directory(vault_root, normalized_root)
    record = _registration_record(
        vault_root,
        profile,
        normalized_root,
        source_directory,
        profile_id=profile_id,
        profile_version=profile_version,
        confirmed_overrides=confirmed_overrides,
        enable_creation=enable_creation,
    )
    registry = _load_registry(vault_root)
    same = [
        item
        for item in registry["registrations"]
        if item["registration_id"] == record["registration_id"]
    ]
    if (
        same
        and not enable_creation
        and source_profile == ROOT_MOLECULAR
        and same[0]["collection"].get("creation_root") == normalized_root
        and "creation_root" not in record["collection"]
    ):
        record = same[0]
    creation_opt_in = False
    if same and not _registration_equivalent(same[0], record):
        existing_collection = same[0]["collection"]
        candidate_collection = record["collection"]
        without_creation = dict(candidate_collection)
        without_creation.pop("creation_root", None)
        without_creation.pop("authorship_root", None)
        creation_opt_in = (
            enable_creation
            and "creation_root" not in existing_collection
            and candidate_collection.get("creation_root") == normalized_root
            and candidate_collection.get("authorship_root") == normalized_root
            and existing_collection == without_creation
            and {
                key: value for key, value in same[0].items()
                if key != "collection"
            }
            == {
                key: value for key, value in record.items()
                if key != "collection"
            }
        )
    if same and not _registration_equivalent(same[0], record) and not creation_opt_in:
        raise AdoptionConflictError(
            "an existing registration has the same identity but different content"
        )
    return {
        "operation": "adoption_inspection",
        "dry_run": True,
        "supported_source_profiles": sorted(SUPPORTED_SOURCE_PROFILES),
        "registration": record,
        "already_registered": bool(same) and not creation_opt_in,
        "updates_existing": creation_opt_in,
        "writes": [],
        "markdown_mutations": [],
    }


def _registry_change(vault_root: Path, payload: Dict[str, Any]) -> Dict[str, Any]:
    target = adoption_registry_path(vault_root)
    return {
        "operation": "replace" if target.exists() else "create",
        "path": DURABLE_ADOPTIONS_REGISTRY,
        "content": json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n",
        "base_sha256": file_sha256(target),
    }


def _run_adoption_change(
    vault_root: Path,
    *,
    record: Dict[str, Any],
    operation_type: str,
    registry: Dict[str, Any],
) -> Dict[str, Any]:
    from .apply import apply_changes_with_checkpoint
    from .runs import RunRecorder
    from .settings import load_effective_policy

    policy = load_effective_policy(vault_root)
    recorder = RunRecorder.start(
        vault_root,
        goal=(
            "register existing knowledge collection"
            if operation_type == "adoption_register"
            else "confirm creation authority for existing knowledge collection"
            if operation_type == "adoption_update"
            else "deregister knowledge collection"
        ),
        mode=policy["mode"],
        trigger="manual",
        backend="filesystem",
        invoker={
            "integration": "collection-adoption",
            "agent": "deterministic-adoption",
            "model": "none",
        },
        scope={
            "eligible_inputs": [record["source_root"]],
            "explicit_exclusions": [
                "Markdown content, note metadata, tags, and paths are never rewritten",
                "paths outside the selected vault",
            ],
            "targets": [DURABLE_ADOPTIONS_REGISTRY],
        },
        revisions={
            "policy": policy["policy_version"],
            "schema": policy["schema_version"],
            "source_index_sha256": None,
            "targets": {DURABLE_ADOPTIONS_REGISTRY: file_sha256(adoption_registry_path(vault_root))},
        },
        limits=dict(policy["limits"]),
        review_conditions=["conflicting registration identity"],
        failure_conditions=["unsafe path", "registry hash mismatch", "transaction conflict"],
        host_context={"registration_id": record["registration_id"]},
    )
    change = _registry_change(vault_root, registry)
    checkpoint, git_result = apply_changes_with_checkpoint(
        vault_root,
        recorder,
        [change],
        "pass",
        policy=policy,
        allowed_paths=[DURABLE_ADOPTIONS_REGISTRY],
    )
    receipt_transaction = dict(checkpoint)
    receipt_transaction["phase"] = "finalized"
    receipt = recorder.finalize(
        "pass",
        [
            "ADOPTION_REGISTERED"
            if operation_type == "adoption_register"
            else "ADOPTION_CREATION_AUTHORITY_CONFIRMED"
            if operation_type == "adoption_update"
            else "ADOPTION_DEREGISTERED"
        ],
        affected_paths=[DURABLE_ADOPTIONS_REGISTRY],
        transaction=receipt_transaction,
        operation={
            "type": operation_type,
            "registration_id": record["registration_id"],
            "source_profile": record["source_profile"],
            "source_root": record["source_root"],
            "collection_id": record["collection"]["collection_id"],
        },
        git=git_result,
    )
    finalized = finalize_transaction(vault_root, recorder.run_id)
    return {
        "receipt": receipt,
        "transaction": finalized,
        "registration": record,
    }


def register_adoption(
    vault_root: Path,
    source_profile: str,
    source_root: str = ".",
    *,
    profile_id: Optional[str] = None,
    profile_version: Optional[str] = None,
    confirmed_overrides: Any = None,
    enable_creation: bool = False,
) -> Dict[str, Any]:
    """Register a selected existing collection without touching Markdown."""

    inspection = inspect_adoption(
        vault_root,
        source_profile,
        source_root,
        profile_id=profile_id,
        profile_version=profile_version,
        confirmed_overrides=confirmed_overrides,
        enable_creation=enable_creation,
    )
    record = inspection["registration"]
    if inspection["already_registered"]:
        return {
            "idempotent_replay": True,
            "inspection": inspection,
            "registration": record,
            "receipt": _existing_receipt(
                vault_root, record["registration_id"], "adoption_register"
            ),
        }
    registry = _load_registry(vault_root)
    if inspection["updates_existing"]:
        updated = _registry_payload(
            record if item["registration_id"] == record["registration_id"] else item
            for item in registry["registrations"]
        )
        operation_type = "adoption_update"
    else:
        updated = _registry_payload([*registry["registrations"], record])
        operation_type = "adoption_register"
    outcome = _run_adoption_change(
        vault_root,
        record=record,
        operation_type=operation_type,
        registry=updated,
    )
    outcome["idempotent_replay"] = False
    outcome["inspection"] = inspection
    return outcome


def deregister_adoption(
    vault_root: Path,
    registration_id: str,
) -> Dict[str, Any]:
    """Remove one hidden registration record; notes and folders are untouched."""

    if not isinstance(registration_id, str) or not registration_id.startswith("adoption_"):
        raise AdoptionError("registration_id must identify an adoption record")
    registry = _load_registry(vault_root)
    matches = [
        item
        for item in registry["registrations"]
        if item["registration_id"] == registration_id
    ]
    if not matches:
        return {
            "idempotent_replay": True,
            "registration_id": registration_id,
            "receipt": _existing_receipt(
                vault_root, registration_id, "adoption_deregister"
            ),
        }
    record = matches[0]
    updated = _registry_payload(
        item
        for item in registry["registrations"]
        if item["registration_id"] != registration_id
    )
    outcome = _run_adoption_change(
        vault_root,
        record=record,
        operation_type="adoption_deregister",
        registry=updated,
    )
    outcome["idempotent_replay"] = False
    return outcome


def adoption_registry(vault_root: Path) -> Dict[str, Any]:
    """Read normalized hidden adoption records for later settings/CLI integration."""

    return _load_registry(vault_root)


def plan_adoption_profile_update(
    vault_root: Path,
    *,
    source_root: str,
    from_profile_id: str,
    to_profile_id: str,
    to_profile_version: str,
) -> Optional[Dict[str, Any]]:
    """Freeze one semantic-profile update without changing collection authority."""

    normalized_root = _normalized_root(source_root)
    registry = _load_registry(vault_root)
    matches = [
        item
        for item in registry["registrations"]
        if item["source_profile"] == ROOT_MOLECULAR
        and item["source_root"] == normalized_root
    ]
    if not matches:
        return None
    if len(matches) != 1:
        raise AdoptionConflictError(
            "Molecular root maps to multiple adoption registrations"
        )
    current = matches[0]
    current_profile = current["collection"].get(
        "profile_id", "molecular-legacy-v1"
    )
    if current_profile == to_profile_id:
        return {"status": "current", "registration": current}
    if current_profile != from_profile_id:
        raise AdoptionConflictError(
            "Molecular registration profile does not match the upgrade source"
        )
    updated = json.loads(json.dumps(current))
    updated["collection"]["profile_id"] = to_profile_id
    updated["collection"]["profile_version"] = to_profile_version
    updated["collection"].pop("profile_overrides", None)
    updated = _validate_registered_record(vault_root, updated)
    payload = _registry_payload(
        updated if item["registration_id"] == updated["registration_id"] else item
        for item in registry["registrations"]
    )
    content = json.dumps(
        payload, ensure_ascii=False, indent=2, sort_keys=True
    ) + "\n"
    path = adoption_registry_path(vault_root)
    return {
        "status": "update",
        "registration": updated,
        "path": DURABLE_ADOPTIONS_REGISTRY,
        "prior_sha256": file_sha256(path),
        "result_sha256": content_sha256(content.encode("utf-8")),
        "content": content,
    }


def adoption_setup_snapshot(vault_root: Path) -> Dict[str, Any]:
    """Return body-free onboarding state for existing Molecular roots."""

    try:
        available_profiles = load_collection_profiles(vault_root)
    except CollectionProfileError as exc:
        raise AdoptionError(str(exc)) from exc
    profiles = [
        {
            "profile_id": profile["profile_id"],
            "profile_version": profile["profile_version"],
            "public_label": profile["public_label"],
            "status": profile["status"],
            "creation_shapes": profile["capabilities"]["creation_shapes"],
            "upgrade_targets": profile["upgrade_targets"],
        }
        for profile in available_profiles.values()
        if profile["availability"] == "public"
        and profile["knowledge_system"] == "molecular"
    ]
    registry = adoption_registry(vault_root)
    discovered_roots = discover_molecular_adoption_roots(vault_root)
    recognition = {}
    for item in discovered_roots:
        try:
            candidate_root = _safe_directory(vault_root, item)
            recognition[item] = recognize_collection_profiles(
                vault_root,
                candidate_root,
                knowledge_system="molecular",
            )
        except (AdoptionError, CollectionProfileError) as exc:
            recognition[item] = {
                "status": "unrecognized",
                "selected": None,
                "candidates": [],
                "error": str(exc),
            }
    return {
        "operation": "molecular_adoption_setup",
        "discovered_roots": discovered_roots,
        "recognition": recognition,
        "registrations": registry["registrations"],
        "profiles": sorted(profiles, key=lambda item: item["profile_id"]),
        "note_bodies_opened": False,
        "frontmatter_keys_inspected_locally": True,
    }
