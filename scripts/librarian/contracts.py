from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any, Dict, Iterable, List

from . import KIT_VERSION, POLICY_VERSION, PROTOCOL_VERSION, SCHEMA_VERSION


CONTRACT_PATHS = [
    "Schema/agent-expansions/adapter-result-1.0.0.schema.json",
    "Schema/agent-expansions/component-release-1.0.0.schema.json",
    "Schema/agent-expansions/installed-index-1.0.0.schema.json",
    "Schema/librarian-policy.json",
    "Schema/librarian-source.schema.json",
    "Schema/librarian-proposal.schema.json",
    "Schema/librarian-receipt.schema.json",
    "Schema/librarian-contradiction.schema.json",
    "Schema/librarian-decision.schema.json",
    "Schema/librarian-replay.schema.json",
    "Schema/librarian-learning-change.schema.json",
    "Schema/librarian-learning.schema.json",
    "Schema/librarian-episode.schema.json",
    "Schema/librarian-memory-context.schema.json",
    "Schema/librarian-memory-ack.schema.json",
    "Schema/librarian-memory-readiness.schema.json",
    "Schema/librarian-run.schema.json",
    "Schema/librarian-event.schema.json",
    "Schema/librarian-action.schema.json",
    "Schema/librarian-review-case.schema.json",
    "Schema/librarian-review-projection.schema.json",
    "Schema/librarian-molecular.schema.json",
    "Schema/librarian-human-edit.schema.json",
    "Schema/librarian-settings.schema.json",
    "Schema/librarian-preflight.schema.json",
    "Schema/librarian-semantic-proposal.schema.json",
    "Schema/librarian-research-package.schema.json",
    "Schema/librarian-evidence.schema.json",
    "Schema/librarian-git-transaction.schema.json",
    "Schema/librarian-upgrade-manifest.schema.json",
    "Schema/librarian-knowledge-systems.schema.json",
    "Schema/librarian-expansion-pack.schema.json",
    "Schema/librarian-knowledge-registry.json",
    "Schema/kit-manifest.schema.json",
    "Schema/kit-manifests/v1.json",
    "Schema/kit-manifests/v2.json",
    "Schema/librarian-reason-codes.json",
    "Schema/okf-mapping.json",
]

CLASSIFICATIONS = {
    "kit_owned",
    "user_owned",
    "generated",
    "generated_durable",
    "transient",
    "cache",
    "backup",
}
MERGE_POLICIES = {"replace_if_pristine", "preserve", "regenerate", "ignore"}
REASON_SEVERITIES = {"info", "success", "warning", "review", "error"}
SELF_HASH_EXEMPT_PATH = "Schema/kit-manifests/v2.json"


class ContractError(ValueError):
    pass


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def content_sha256(value: Any) -> str:
    if isinstance(value, bytes):
        payload = value
    elif isinstance(value, str):
        payload = value.encode("utf-8")
    else:
        payload = canonical_json(value).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def protocol_fields() -> Dict[str, str]:
    return {
        "kit_version": KIT_VERSION,
        "schema_version": SCHEMA_VERSION,
        "protocol_version": PROTOCOL_VERSION,
        "policy_version": POLICY_VERSION,
    }


def load_json(path: Path) -> Dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ContractError(f"{path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ContractError(f"{path}: expected a JSON object")
    return payload


def _validate_schema(path: Path, payload: Dict[str, Any]) -> List[str]:
    issues: List[str] = []
    if payload.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
        issues.append(f"{path}: unsupported or missing $schema")
    if not payload.get("$id"):
        issues.append(f"{path}: missing $id")
    if payload.get("type") != "object":
        issues.append(f"{path}: top-level type must be object")
    required = payload.get("required", [])
    if not isinstance(required, list):
        issues.append(f"{path}: required must be an array")
    if not isinstance(payload.get("properties"), dict):
        issues.append(f"{path}: properties must be an object")
    return issues


def _validate_policy(path: Path, payload: Dict[str, Any]) -> List[str]:
    issues: List[str] = []
    expected = protocol_fields()
    for field, value in expected.items():
        if payload.get(field) != value:
            issues.append(f"{path}: {field} must be {value}")
    if payload.get("mode") not in {"automatic", "review-first"}:
        issues.append(f"{path}: invalid mode")
    if payload.get("backend") not in {"auto", "filesystem", "obsidian-cli"}:
        issues.append(f"{path}: invalid backend")
    limits = payload.get("limits")
    if not isinstance(limits, dict):
        issues.append(f"{path}: limits must be an object")
    else:
        for field, value in limits.items():
            if not isinstance(value, (int, bool)) or isinstance(value, bool) and field != "allow_central_single_source_page":
                issues.append(f"{path}: limit {field} must be numeric or an approved boolean")
            elif isinstance(value, int) and not isinstance(value, bool) and value < 0:
                issues.append(f"{path}: limit {field} cannot be negative")
    privacy = payload.get("privacy")
    if not isinstance(privacy, dict):
        issues.append(f"{path}: privacy must be an object")
    else:
        if privacy.get("external_model_processing") not in {"allow", "forbid"}:
            issues.append(f"{path}: invalid external_model_processing policy")
        for field in (
            "restricted_paths",
            "restricted_source_ids",
            "allowed_model_providers",
        ):
            if not isinstance(privacy.get(field), list):
                issues.append(f"{path}: privacy {field} must be an array")
    molecular = payload.get("molecular_zettelkasten")
    if not isinstance(molecular, dict):
        issues.append(f"{path}: molecular_zettelkasten must be an object")
    else:
        if not isinstance(molecular.get("enabled"), bool):
            issues.append(
                f"{path}: molecular_zettelkasten enabled must be boolean"
            )
        root = molecular.get("root")
        if (
            not isinstance(root, str)
            or not root.startswith("Wiki/")
            or ".." in Path(root).parts
        ):
            issues.append(
                f"{path}: molecular_zettelkasten root must be inside Wiki/"
            )
        if molecular.get("agent_proposals") not in {"off", "review"}:
            issues.append(
                f"{path}: invalid molecular_zettelkasten agent_proposals"
            )
    return issues


def _validate_reason_codes(path: Path, payload: Dict[str, Any]) -> List[str]:
    issues: List[str] = []
    codes = payload.get("codes")
    if not isinstance(codes, dict) or not codes:
        return [f"{path}: codes must be a non-empty object"]
    for code, detail in codes.items():
        if code != code.upper() or not code.replace("_", "").isalnum():
            issues.append(f"{path}: invalid reason code {code}")
        if not isinstance(detail, dict):
            issues.append(f"{path}: reason code {code} must be an object")
            continue
        if detail.get("severity") not in REASON_SEVERITIES:
            issues.append(f"{path}: reason code {code} has invalid severity")
        if not isinstance(detail.get("message"), str) or not detail["message"].strip():
            issues.append(f"{path}: reason code {code} needs a friendly message")
    return issues


def _validate_knowledge_registry(
    path: Path, payload: Dict[str, Any]
) -> List[str]:
    issues: List[str] = []
    if payload.get("registry_version") != "1.0.0":
        issues.append(f"{path}: registry_version must be 1.0.0")
    if (
        payload.get("overlap_resolution")
        != "most_specific_root_then_fail_closed"
    ):
        issues.append(
            f"{path}: overlap_resolution must be most_specific_root_then_fail_closed"
        )
    systems = payload.get("knowledge_systems")
    if not isinstance(systems, dict) or set(systems) != {
        "wiki",
        "garden",
        "molecular",
    }:
        issues.append(
            f"{path}: knowledge systems must be wiki, garden, and molecular"
        )
    modes = payload.get("authority_modes")
    if not isinstance(modes, dict) or set(modes) != {
        "managed",
        "human",
        "read_only",
    }:
        issues.append(
            f"{path}: authority modes must be managed, human, and read_only"
        )
    if isinstance(systems, dict):
        expected_modes = {
            "wiki": {"managed"},
            "garden": {"human", "read_only"},
            "molecular": {"human", "read_only"},
        }
        for system, expected in expected_modes.items():
            detail = systems.get(system)
            actual = (
                set(detail.get("authority_modes", []))
                if isinstance(detail, dict)
                else set()
            )
            if actual != expected:
                issues.append(
                    f"{path}: {system} authority modes must be "
                    + ", ".join(sorted(expected))
                )
    effects = payload.get("protection_effects")
    if not isinstance(effects, dict) or set(effects) != {
        "no_read",
        "no_model",
        "no_write",
    }:
        issues.append(
            f"{path}: protection effects must be no_read, no_model, and no_write"
        )
    sources = payload.get("selector_sources")
    if not isinstance(sources, dict) or set(sources) != {
        "folder",
        "frontmatter",
    }:
        issues.append(
            f"{path}: selector sources must be folder and frontmatter"
        )
    contribution_kinds = payload.get("contribution_kinds")
    expected_contribution_kinds = {
        "registry_terms",
        "collection_presets",
        "templates",
        "schemas",
        "documentation",
    }
    if (
        not isinstance(contribution_kinds, dict)
        or set(contribution_kinds) != expected_contribution_kinds
    ):
        issues.append(
            f"{path}: contribution kinds must be "
            + ", ".join(sorted(expected_contribution_kinds))
        )
    for group_name in (
        "knowledge_systems",
        "authority_modes",
        "protection_effects",
        "selector_sources",
        "contribution_kinds",
    ):
        group = payload.get(group_name, {})
        if not isinstance(group, dict):
            continue
        for identifier, detail in group.items():
            if not isinstance(detail, dict):
                issues.append(
                    f"{path}: {group_name} {identifier} must be an object"
                )
                continue
            for field in ("label", "description"):
                if not isinstance(detail.get(field), str) or not detail[
                    field
                ].strip():
                    issues.append(
                        f"{path}: {group_name} {identifier} needs {field}"
                    )
            if group_name == "contribution_kinds":
                target_root = detail.get("target_root")
                suffixes = detail.get("allowed_suffixes")
                if (
                    not isinstance(target_root, str)
                    or target_root.startswith("/")
                    or ".." in Path(target_root).parts
                ):
                    issues.append(
                        f"{path}: contribution kind {identifier} needs a safe target_root"
                    )
                if (
                    not isinstance(suffixes, list)
                    or not suffixes
                    or any(
                        not isinstance(suffix, str)
                        or not suffix.startswith(".")
                        for suffix in suffixes
                    )
                ):
                    issues.append(
                        f"{path}: contribution kind {identifier} needs allowed_suffixes"
                    )
    return issues


def retired_kit_assets(payload: Dict[str, Any]) -> Dict[str, str]:
    """Recognize obsolete code separately from active assets and human notes."""
    entries = payload.get("retired_assets", [])
    if not isinstance(entries, list):
        raise ContractError("retired_assets must be an array")
    result = {}
    active = {e.get("path") for e in payload.get("entries", []) if isinstance(e, dict)}
    roots = {"local-llm", "macos-command-launchers", "molecular-zettelkasten", "obsidian-safe", "pdf-ingest"}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ContractError("retired asset must be an object")
        rel, digest = entry.get("path"), entry.get("sha256")
        parts = Path(rel).parts if isinstance(rel, str) else ()
        permitted = rel in {"scripts/audit_public.py", "scripts/package_release.py"} or len(parts) >= 3 and parts[0] == "bonus" and parts[1] in roots
        if (not permitted or ".." in parts or Path(rel).is_absolute() or "\\" in rel
                or any(p.casefold() in {"raw", "review", "wiki", "templates", "_templates"} for p in parts)
                or rel in active or rel in result or entry.get("from_version") != "1.0.0"
                or not isinstance(digest, str) or len(digest) != 64
                or any(c not in "0123456789abcdef" for c in digest)):
            raise ContractError(f"invalid retired code asset: {rel!r}")
        result[rel] = digest
    return result


def _validate_manifest(path: Path, payload: Dict[str, Any]) -> List[str]:
    issues: List[str] = []
    entries = payload.get("entries")
    if not isinstance(entries, list):
        return [f"{path}: entries must be an array"]
    try:
        retired_kit_assets(payload)
    except ContractError as exc:
        issues.append(f"{path}: {exc}")
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict):
            issues.append(f"{path}: every entry must be an object")
            continue
        rel = entry.get("path")
        if not isinstance(rel, str) or not rel or rel.startswith("/") or ".." in Path(rel).parts:
            issues.append(f"{path}: invalid manifest path {rel!r}")
            continue
        if rel in seen:
            issues.append(f"{path}: duplicate manifest path {rel}")
        seen.add(rel)
        if entry.get("classification") not in CLASSIFICATIONS:
            issues.append(f"{path}: invalid classification for {rel}")
        if entry.get("merge_policy") not in MERGE_POLICIES:
            issues.append(f"{path}: invalid merge policy for {rel}")
        digest = entry.get("sha256")
        if digest is not None and (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(char not in "0123456789abcdef" for char in digest)
        ):
            issues.append(f"{path}: invalid sha256 for {rel}")
        if (
            payload.get("finalized") is True
            and entry.get("classification") == "kit_owned"
            and digest is None
            and rel != SELF_HASH_EXEMPT_PATH
        ):
            issues.append(f"{path}: finalized kit-owned entry {rel} needs a sha256")
    return issues


def validate_contract_bundle(root: Path) -> List[str]:
    issues: List[str] = []
    for rel in CONTRACT_PATHS:
        path = root / rel
        if not path.is_file():
            issues.append(f"{rel}: missing")
            continue
        try:
            payload = load_json(path)
        except ContractError as exc:
            issues.append(str(exc))
            continue
        if rel.endswith(".schema.json"):
            issues.extend(_validate_schema(path, payload))
        elif rel == "Schema/librarian-policy.json":
            issues.extend(_validate_policy(path, payload))
        elif rel == "Schema/librarian-reason-codes.json":
            issues.extend(_validate_reason_codes(path, payload))
        elif rel == "Schema/librarian-knowledge-registry.json":
            issues.extend(_validate_knowledge_registry(path, payload))
        elif rel.startswith("Schema/kit-manifests/"):
            issues.extend(_validate_manifest(path, payload))
    return issues


def _git_file(root: Path, revision: str, rel: str) -> bytes:
    result = subprocess.run(
        ["git", "show", f"{revision}:{rel}"],
        cwd=root,
        capture_output=True,
        check=False,
    )
    if result.returncode:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise ContractError(f"{revision}:{rel}: {message or 'not found'}")
    return result.stdout


def validate_manifest_hashes(root: Path, manifest: Dict[str, Any]) -> List[str]:
    issues: List[str] = []
    revision = manifest.get("source_commit")
    if not isinstance(revision, str) or not revision:
        return ["manifest source_commit is missing"]
    for entry in manifest.get("entries", []):
        if not isinstance(entry, dict) or entry.get("classification") != "kit_owned":
            continue
        expected = entry.get("sha256")
        if expected is None:
            if (
                manifest.get("finalized") is True
                and entry.get("path") != SELF_HASH_EXEMPT_PATH
            ):
                issues.append(f"{entry.get('path')}: finalized hash is missing")
            continue
        rel = entry["path"]
        try:
            if revision == "WORKTREE":
                payload = (root / rel).read_bytes()
            else:
                payload = _git_file(root, revision, rel)
        except (OSError, ContractError) as exc:
            issues.append(str(exc))
            continue
        actual = content_sha256(payload)
        if actual != expected:
            issues.append(f"{rel}: expected {expected}, got {actual}")
    return issues


def require_fields(payload: Dict[str, Any], fields: Iterable[str], label: str) -> None:
    missing = [field for field in fields if field not in payload]
    if missing:
        raise ContractError(f"{label}: missing required fields: {', '.join(missing)}")
