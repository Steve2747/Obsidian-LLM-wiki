from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .contracts import load_json


PACK_SCHEMA_VERSION = "1.0.0"
KNOWLEDGE_KERNEL_VERSION = (1, 0, 0)
SEMVER = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
IDENTIFIER = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
ALLOWED_CAPABILITIES = {
    "read_selected_collections",
    "use_allowed_model_context",
    "propose_reviewed_changes",
    "contribute_declarative_material",
}
REQUIRED_TOP_LEVEL = {
    "schema_version",
    "pack_id",
    "pack_version",
    "kernel_compatibility",
    "execution_policy",
    "authority_policy",
    "requested_capabilities",
    "contributions",
}
REQUIRED_CONTRIBUTION_FIELDS = {
    "contribution_id",
    "kind",
    "source",
    "target",
    "sha256",
    "merge_policy",
}


class ExpansionPackError(ValueError):
    pass


def _semver(value: Any) -> Tuple[int, int, int] | None:
    if not isinstance(value, str):
        return None
    match = SEMVER.fullmatch(value)
    if not match:
        return None
    return tuple(int(part) for part in match.groups())


def _safe_relative(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    normalized = value.replace("\\", "/").strip("/")
    path = Path(normalized)
    if (
        value.startswith(("/", "\\"))
        or path.is_absolute()
        or ".." in path.parts
        or "." in path.parts
        or not path.parts
    ):
        return None
    return "/".join(path.parts)


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _uses_symlink(base: Path, relative: str) -> bool:
    current = base
    for part in Path(relative).parts:
        current = current / part
        if current.is_symlink():
            return True
    return False


def _contribution_kinds(vault_root: Path) -> Dict[str, Dict[str, Any]]:
    registry = load_json(
        vault_root / "Schema" / "librarian-knowledge-registry.json"
    )
    kinds = registry.get("contribution_kinds")
    if not isinstance(kinds, dict) or not kinds:
        raise ExpansionPackError(
            "the knowledge registry has no bounded contribution kinds"
        )
    return kinds


def inspect_expansion_pack(
    vault_root: Path, manifest_path: Path
) -> Dict[str, Any]:
    """Validate and dry-run one declarative expansion manifest.

    This function never copies a contribution, changes policy, creates a
    Review case, or grants a capability.  It only proves that a future
    canonical Review adapter could receive bounded, checksummed inputs.
    """

    vault_root = vault_root.resolve()
    manifest_candidate = manifest_path.expanduser()
    if manifest_candidate.is_symlink():
        raise ExpansionPackError("manifest must be one regular JSON file")
    manifest_path = manifest_candidate.resolve()
    if not manifest_path.is_file():
        raise ExpansionPackError("manifest must be one regular JSON file")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ExpansionPackError(f"cannot read expansion manifest: {exc}") from exc
    if not isinstance(manifest, dict):
        raise ExpansionPackError("expansion manifest must be a JSON object")

    issues: List[str] = []
    unexpected = sorted(set(manifest) - REQUIRED_TOP_LEVEL)
    missing = sorted(REQUIRED_TOP_LEVEL - set(manifest))
    if missing:
        issues.append("missing fields: " + ", ".join(missing))
    if unexpected:
        issues.append("unsupported fields: " + ", ".join(unexpected))
    if manifest.get("schema_version") != PACK_SCHEMA_VERSION:
        issues.append(f"schema_version must be {PACK_SCHEMA_VERSION}")

    pack_id = manifest.get("pack_id")
    if not isinstance(pack_id, str) or not IDENTIFIER.fullmatch(pack_id):
        issues.append("pack_id must be a lowercase kebab-case identifier")
        pack_id = "invalid-pack"
    if _semver(manifest.get("pack_version")) is None:
        issues.append("pack_version must be a semantic version")
    if manifest.get("execution_policy") != "declarative_only":
        issues.append("execution_policy must be declarative_only")
    if manifest.get("authority_policy") != "canonical_review":
        issues.append("authority_policy must be canonical_review")

    compatibility = manifest.get("kernel_compatibility")
    if not isinstance(compatibility, dict) or set(compatibility) != {
        "min",
        "max_exclusive",
    }:
        issues.append(
            "kernel_compatibility must contain only min and max_exclusive"
        )
    else:
        minimum = _semver(compatibility.get("min"))
        maximum = _semver(compatibility.get("max_exclusive"))
        if minimum is None or maximum is None or minimum >= maximum:
            issues.append("kernel compatibility bounds must be valid semvers")
        elif not minimum <= KNOWLEDGE_KERNEL_VERSION < maximum:
            issues.append(
                "pack is incompatible with knowledge kernel 1.0.0"
            )

    capabilities = manifest.get("requested_capabilities")
    if not isinstance(capabilities, list) or any(
        not isinstance(item, str) for item in capabilities
    ):
        issues.append("requested_capabilities must be an array of strings")
        capabilities = []
    else:
        unsupported = sorted(set(capabilities) - ALLOWED_CAPABILITIES)
        if unsupported:
            issues.append(
                "unsupported capabilities: " + ", ".join(unsupported)
            )
        if len(capabilities) != len(set(capabilities)):
            issues.append("requested_capabilities must be unique")

    try:
        kinds = _contribution_kinds(vault_root)
    except (ExpansionPackError, OSError, ValueError) as exc:
        raise ExpansionPackError(str(exc)) from exc
    contributions = manifest.get("contributions")
    if not isinstance(contributions, list) or not contributions:
        issues.append("contributions must be a non-empty array")
        contributions = []
    elif len(contributions) > 100:
        issues.append("a pack may declare at most 100 contributions")

    pack_root = manifest_path.parent
    seen_ids = set()
    seen_targets = set()
    plan = []
    for index, item in enumerate(contributions):
        label = f"contributions[{index}]"
        if not isinstance(item, dict):
            issues.append(f"{label} must be an object")
            continue
        missing_fields = sorted(REQUIRED_CONTRIBUTION_FIELDS - set(item))
        extra_fields = sorted(set(item) - REQUIRED_CONTRIBUTION_FIELDS)
        if missing_fields:
            issues.append(
                f"{label} missing fields: " + ", ".join(missing_fields)
            )
        if extra_fields:
            issues.append(
                f"{label} unsupported fields: " + ", ".join(extra_fields)
            )
        contribution_id = item.get("contribution_id")
        if (
            not isinstance(contribution_id, str)
            or not IDENTIFIER.fullmatch(contribution_id)
        ):
            issues.append(f"{label} has an invalid contribution_id")
        elif contribution_id in seen_ids:
            issues.append(f"duplicate contribution_id {contribution_id}")
        else:
            seen_ids.add(contribution_id)

        kind = item.get("kind")
        kind_contract = kinds.get(kind) if isinstance(kind, str) else None
        if not isinstance(kind_contract, dict):
            issues.append(f"{label} has an unsupported contribution kind")
            kind_contract = {}
        source_rel = _safe_relative(item.get("source"))
        target_rel = _safe_relative(item.get("target"))
        if source_rel is None:
            issues.append(f"{label} source must be a safe relative path")
        if target_rel is None:
            issues.append(f"{label} target must be a safe vault-relative path")

        allowed_suffixes = kind_contract.get("allowed_suffixes", [])
        target_root = kind_contract.get("target_root")
        expected_prefix = (
            f"{target_root}/{pack_id}/"
            if isinstance(target_root, str)
            else None
        )
        if target_rel is not None:
            if target_rel in seen_targets:
                issues.append(f"duplicate target {target_rel}")
            seen_targets.add(target_rel)
            if expected_prefix is None or not target_rel.startswith(
                expected_prefix
            ):
                issues.append(
                    f"{label} target must be namespaced under "
                    f"{expected_prefix or 'its declared contribution root'}"
                )
            if Path(target_rel).suffix not in allowed_suffixes:
                issues.append(f"{label} target has a disallowed file type")

        source_path = None
        actual_digest = None
        if source_rel is not None:
            if _uses_symlink(pack_root, source_rel):
                issues.append(f"{label} source must not use symlinks")
            source_path = (pack_root / source_rel).resolve()
            try:
                source_path.relative_to(pack_root)
            except ValueError:
                issues.append(f"{label} source escapes the pack root")
                source_path = None
            if source_path is not None:
                if not source_path.is_file():
                    issues.append(f"{label} source must be one regular file")
                    source_path = None
                elif source_path.suffix not in allowed_suffixes:
                    issues.append(f"{label} source has a disallowed file type")
                else:
                    actual_digest = _digest(source_path)
        expected_digest = item.get("sha256")
        if not isinstance(expected_digest, str) or not SHA256.fullmatch(
            expected_digest
        ):
            issues.append(f"{label} has an invalid sha256")
        elif actual_digest is not None and actual_digest != expected_digest:
            issues.append(f"{label} checksum does not match its source")
        if item.get("merge_policy") != "preserve_existing":
            issues.append(f"{label} merge_policy must be preserve_existing")

        target_path = vault_root / target_rel if target_rel else None
        collision = bool(target_path and target_path.exists())
        if target_rel and _uses_symlink(vault_root, target_rel):
            issues.append(f"{label} target is an unsafe symlink")
        plan.append(
            {
                "contribution_id": contribution_id,
                "kind": kind,
                "source": source_rel,
                "target": target_rel,
                "sha256": expected_digest,
                "status": (
                    "collision_requires_review"
                    if collision
                    else "new_file_requires_review"
                ),
                "would_overwrite": False,
            }
        )

    return {
        "schema_version": PACK_SCHEMA_VERSION,
        "pack_id": manifest.get("pack_id"),
        "pack_version": manifest.get("pack_version"),
        "knowledge_kernel_version": "1.0.0",
        "valid": not issues,
        "issues": issues,
        "dry_run_only": True,
        "executable_loader_available": False,
        "writes_performed": 0,
        "collision_count": sum(
            item["status"] == "collision_requires_review" for item in plan
        ),
        "plan": plan,
        "future_application_contract": {
            "decision_lifecycle": "canonical_review",
            "receipt_required": True,
            "rollback_required": True,
            "direct_write_allowed": False,
            "existing_files_preserved": True,
        },
    }
