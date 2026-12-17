from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path, PurePosixPath
import re
import unicodedata
from typing import Any, BinaryIO, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .locations import knowledge_path, LocationError
from .contracts import content_sha256, load_json
from .frontmatter import parse_frontmatter
from .molecular import DEFAULT_ROOT
from .storage import UnsafePathError, resolve_relative


CONFIG_VERSION = "1.0.0"
REGISTRY_PATH = "Schema/librarian-knowledge-registry.json"
CONFIG_SCHEMA_PATH = "Schema/librarian-knowledge-systems.schema.json"

KNOWLEDGE_SYSTEMS = {"wiki", "garden", "molecular"}
AUTHORITY_MODES = {"managed", "human", "read_only"}
PROTECTION_EFFECTS = {"no_read", "no_model", "no_write"}
TAG_MATCHES = {"any", "all"}
TAG_HIERARCHIES = {"exact", "descendants"}
TAG_SOURCES = {"frontmatter"}
INTENTS = {
    "inspect_metadata",
    "discover",
    "local_read",
    "index",
    "model",
    "advice",
    "propose",
    "apply",
    "create",
}
EXPLAINED_INTENTS = (
    "discover",
    "local_read",
    "index",
    "model",
    "advice",
    "propose",
    "apply",
)
MUTATION_INTENTS = {"propose", "apply", "create"}
WRITE_INTENTS = {"propose", "apply", "create"}
APPROVED_INTENTS = {"apply", "create"}
RESERVED_ROOTS = {".git", ".wanderloots-llm-wiki"}
HUMAN_SYSTEM_EXCLUDED_ROOTS = {"Raw", "Review"}
MAX_FRONTMATTER_BYTES = 64 * 1024
MAX_FRONTMATTER_LINES = 512
OVERLAP_RESOLUTION = "most_specific_root_then_fail_closed"
_VERIFIED_PATH = object()

AUTHORITY_INTENTS = {
    "read_only": {
        "inspect_metadata",
        "discover",
        "local_read",
        "index",
        "model",
        "advice",
    },
    "human": set(INTENTS),
    "managed": set(INTENTS),
}
AUTHORITY_ORDER = {"read_only": 0, "human": 1, "managed": 2}


class KnowledgePolicyError(ValueError):
    pass


class TagMetadataError(KnowledgePolicyError):
    pass


def _identifier(value: Any, field: str) -> str:
    if not isinstance(value, str) or re.fullmatch(
        r"[a-z0-9][a-z0-9._-]{0,127}", value
    ) is None:
        raise KnowledgePolicyError(
            f"{field} must use lowercase letters, numbers, dot, dash, or underscore"
        )
    return value


def normalize_relative_path(value: Any, *, allow_root: bool = False) -> str:
    if not isinstance(value, str) or not value.strip():
        raise KnowledgePolicyError("vault-relative path must be non-empty text")
    normalized = unicodedata.normalize(
        "NFC", value.strip().replace("\\", "/")
    )
    if re.match(r"^[A-Za-z]:", normalized) or normalized.startswith("/"):
        raise KnowledgePolicyError(f"absolute path is not allowed: {value}")
    path = PurePosixPath(normalized)
    if ".." in path.parts:
        raise KnowledgePolicyError(f"path traversal is not allowed: {value}")
    parts = tuple(part for part in path.parts if part not in {"", "."})
    if not parts:
        if allow_root:
            return "."
        raise KnowledgePolicyError("vault root is not a note target")
    if parts[0] in RESERVED_ROOTS:
        raise KnowledgePolicyError(
            f"reserved operational path is not selectable: {parts[0]}"
        )
    return "/".join(parts)


def normalize_tag(value: Any) -> str:
    if not isinstance(value, str):
        raise KnowledgePolicyError("tag must be text")
    normalized = unicodedata.normalize("NFC", value.strip())
    if normalized.startswith("#"):
        normalized = normalized[1:]
    normalized = normalized.strip("/").casefold()
    if (
        not normalized
        or any(char.isspace() for char in normalized)
        or "#" in normalized
        or "//" in normalized
    ):
        raise KnowledgePolicyError(f"invalid tag: {value!r}")
    return normalized


def normalize_tags(values: Iterable[Any]) -> Set[str]:
    if isinstance(values, str):
        return {normalize_tag(values)}
    return {normalize_tag(value) for value in values}


def frontmatter_tags(text: str) -> Set[str]:
    try:
        frontmatter, _ = parse_frontmatter(text)
        value = frontmatter.get("tags", [])
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                value = [
                    item.strip().strip("'\"")
                    for item in stripped[1:-1].split(",")
                    if item.strip()
                ]
            elif stripped:
                value = [stripped]
            else:
                value = []
        if not isinstance(value, list):
            raise TagMetadataError("tags must be text or a list of text")
        return normalize_tags(value)
    except KnowledgePolicyError as exc:
        if isinstance(exc, TagMetadataError):
            raise
        raise TagMetadataError(str(exc)) from exc


def _bounded_frontmatter_bytes(handle: BinaryIO) -> bytes:
    first = handle.readline(MAX_FRONTMATTER_BYTES + 1)
    if len(first) > MAX_FRONTMATTER_BYTES:
        raise TagMetadataError("the first note line exceeds the metadata limit")
    if first not in {b"---\n", b"---\r\n"}:
        return b""
    lines = [first]
    total = len(first)
    for _ in range(MAX_FRONTMATTER_LINES - 1):
        line = handle.readline(MAX_FRONTMATTER_BYTES - total + 1)
        if not line:
            raise TagMetadataError("frontmatter is not closed")
        total += len(line)
        if total > MAX_FRONTMATTER_BYTES:
            raise TagMetadataError("frontmatter exceeds the metadata limit")
        lines.append(line)
        if line.rstrip(b"\r\n") == b"---":
            return b"".join(lines)
    raise TagMetadataError("frontmatter exceeds the metadata line limit")


def read_frontmatter_tags(path: Path) -> Set[str]:
    try:
        with path.open("rb") as handle:
            payload = _bounded_frontmatter_bytes(handle)
        if not payload:
            return set()
        return frontmatter_tags(
            payload.decode("utf-8").replace("\r\n", "\n")
        )
    except UnicodeDecodeError as exc:
        raise TagMetadataError("frontmatter is not valid UTF-8") from exc


def _normalize_tag_selector(value: Any) -> Optional[Dict[str, Any]]:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise KnowledgePolicyError("tag_selector must be an object")
    unknown = sorted(
        set(value) - {"tags", "match", "hierarchy", "source"}
    )
    if unknown:
        raise KnowledgePolicyError(
            "unknown tag selector fields: " + ", ".join(unknown)
        )
    raw_tags = value.get("tags")
    if not isinstance(raw_tags, list) or not raw_tags:
        raise KnowledgePolicyError("tag_selector tags must be a non-empty list")
    tags = sorted(normalize_tags(raw_tags))
    match = value.get("match", "any")
    hierarchy = value.get("hierarchy", "exact")
    source = value.get("source", "frontmatter")
    if match not in TAG_MATCHES:
        raise KnowledgePolicyError(f"unsupported tag match: {match}")
    if hierarchy not in TAG_HIERARCHIES:
        raise KnowledgePolicyError(
            f"unsupported tag hierarchy: {hierarchy}"
        )
    if source not in TAG_SOURCES:
        raise KnowledgePolicyError(
            "v3.3 initially supports frontmatter tags only"
        )
    return {
        "tags": tags,
        "match": match,
        "hierarchy": hierarchy,
        "source": source,
    }


def _normalize_roots(value: Any, field: str) -> List[str]:
    if not isinstance(value, list) or not value:
        raise KnowledgePolicyError(f"{field} must be a non-empty list")
    return sorted(
        {
            normalize_relative_path(item, allow_root=True)
            for item in value
        }
    )


def _path_matches_root(path: str, root: str) -> bool:
    return root == "." or path == root or path.startswith(root + "/")


def _root_specificity(path: str, roots: Sequence[str]) -> int:
    matches = [
        0 if root == "." else len(PurePosixPath(root).parts)
        for root in roots
        if _path_matches_root(path, root)
    ]
    return max(matches, default=-1)


def _normalize_collection(value: Any) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise KnowledgePolicyError("every collection must be an object")
    allowed = {
        "collection_id",
        "knowledge_system",
        "discovery_roots",
        "tag_selector",
        "authority_mode",
        "creation_root",
        "authorship_root",
        "enabled",
        "source_profile",
        "profile_id",
        "profile_version",
        "profile_overrides",
    }
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise KnowledgePolicyError(
            "unknown collection fields: " + ", ".join(unknown)
        )
    collection_id = _identifier(value.get("collection_id"), "collection_id")
    system = value.get("knowledge_system")
    authority = value.get("authority_mode")
    if system not in KNOWLEDGE_SYSTEMS:
        raise KnowledgePolicyError(f"unsupported knowledge system: {system}")
    if authority not in AUTHORITY_MODES:
        raise KnowledgePolicyError(f"unsupported authority mode: {authority}")
    if system == "wiki" and authority != "managed":
        raise KnowledgePolicyError("the managed Wiki requires managed authority")
    if system in {"garden", "molecular"} and authority == "managed":
        raise KnowledgePolicyError(
            f"{system} is human-owned and cannot use managed authority"
        )
    roots = _normalize_roots(value.get("discovery_roots"), "discovery_roots")
    selector = _normalize_tag_selector(value.get("tag_selector"))
    creation_root = value.get("creation_root")
    if creation_root is not None:
        creation_root = normalize_relative_path(
            creation_root, allow_root=False
        )
        if not any(
            _path_matches_root(creation_root, root) for root in roots
        ):
            raise KnowledgePolicyError(
                "creation_root must be inside a discovery root"
            )
    authorship_root = value.get("authorship_root")
    if authorship_root is not None:
        authorship_root = normalize_relative_path(
            authorship_root, allow_root=False
        )
        if not any(
            _path_matches_root(authorship_root, root) for root in roots
        ):
            raise KnowledgePolicyError(
                "authorship_root must be inside a discovery root"
            )
        if creation_root is not None and not _path_matches_root(
            authorship_root, creation_root
        ):
            raise KnowledgePolicyError(
                "authorship_root must remain inside creation_root"
            )
    enabled = value.get("enabled", True)
    if not isinstance(enabled, bool):
        raise KnowledgePolicyError("collection enabled must be boolean")
    normalized = {
        "collection_id": collection_id,
        "knowledge_system": system,
        "discovery_roots": roots,
        "authority_mode": authority,
        "enabled": enabled,
    }
    if selector is not None:
        normalized["tag_selector"] = selector
    if creation_root is not None:
        normalized["creation_root"] = creation_root
    if authorship_root is not None:
        normalized["authorship_root"] = authorship_root
    if value.get("source_profile") is not None:
        normalized["source_profile"] = _identifier(
            value["source_profile"], "source_profile"
        )
    profile_id = value.get("profile_id")
    profile_version = value.get("profile_version")
    profile_overrides = value.get("profile_overrides")
    if profile_id is not None:
        normalized["profile_id"] = _identifier(profile_id, "profile_id")
        if not isinstance(profile_version, str) or re.fullmatch(
            r"[0-9]+\.[0-9]+\.[0-9]+", profile_version
        ) is None:
            raise KnowledgePolicyError(
                "profile_version must use semantic version x.y.z"
            )
        normalized["profile_version"] = profile_version
        if profile_overrides is not None:
            if not isinstance(profile_overrides, dict):
                raise KnowledgePolicyError("profile_overrides must be an object")
            normalized["profile_overrides"] = deepcopy(profile_overrides)
    elif profile_version is not None or profile_overrides is not None:
        raise KnowledgePolicyError(
            "profile_version and profile_overrides require profile_id"
        )
    return normalized


def _normalize_protection(value: Any) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise KnowledgePolicyError("every protection rule must be an object")
    allowed = {"rule_id", "effect", "roots", "tag_selector", "enabled"}
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise KnowledgePolicyError(
            "unknown protection fields: " + ", ".join(unknown)
        )
    rule_id = _identifier(value.get("rule_id"), "rule_id")
    effect = value.get("effect")
    if effect not in PROTECTION_EFFECTS:
        raise KnowledgePolicyError(f"unsupported protection effect: {effect}")
    roots = _normalize_roots(value.get("roots"), "protection roots")
    selector = _normalize_tag_selector(value.get("tag_selector"))
    if effect == "no_read" and selector is not None:
        raise KnowledgePolicyError(
            "no_read must use paths because tags require local inspection"
        )
    enabled = value.get("enabled", True)
    if not isinstance(enabled, bool):
        raise KnowledgePolicyError("protection enabled must be boolean")
    normalized = {
        "rule_id": rule_id,
        "effect": effect,
        "roots": roots,
        "enabled": enabled,
    }
    if selector is not None:
        normalized["tag_selector"] = selector
    return normalized


def compile_knowledge_policy(config: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(config, dict):
        raise KnowledgePolicyError("knowledge policy must be an object")
    unknown = sorted(
        set(config) - {"config_version", "collections", "protections", "human_authorship"}
    )
    if unknown:
        raise KnowledgePolicyError(
            "unknown knowledge policy fields: " + ", ".join(unknown)
        )
    if config.get("config_version") != CONFIG_VERSION:
        raise KnowledgePolicyError(
            f"config_version must be {CONFIG_VERSION}"
        )
    raw_collections = config.get("collections")
    if "protections" not in config:
        raise KnowledgePolicyError("protections must be present")
    raw_protections = config["protections"]
    if not isinstance(raw_collections, list) or not raw_collections:
        raise KnowledgePolicyError("collections must be a non-empty list")
    if not isinstance(raw_protections, list):
        raise KnowledgePolicyError("protections must be a list")
    collections = [_normalize_collection(item) for item in raw_collections]
    protections = [_normalize_protection(item) for item in raw_protections]
    collection_ids = [item["collection_id"] for item in collections]
    rule_ids = [item["rule_id"] for item in protections]
    if len(collection_ids) != len(set(collection_ids)):
        raise KnowledgePolicyError("collection_id values must be unique")
    if len(rule_ids) != len(set(rule_ids)):
        raise KnowledgePolicyError("rule_id values must be unique")
    payload = {
        "config_version": CONFIG_VERSION,
        "overlap_resolution": OVERLAP_RESOLUTION,
        "collections": sorted(
            collections, key=lambda item: item["collection_id"]
        ),
        "protections": sorted(
            protections, key=lambda item: item["rule_id"]
        ),
    }
    if "human_authorship" in config:
        authored = config["human_authorship"]
        if not isinstance(authored, dict) or set(authored) != {"paths", "require_no_write"}:
            raise KnowledgePolicyError("human_authorship needs paths and require_no_write")
        if not isinstance(authored["paths"], list) or not isinstance(authored["require_no_write"], bool):
            raise KnowledgePolicyError("invalid human_authorship paths or require_no_write")
        payload["human_authorship"] = {
            "paths": sorted({normalize_relative_path(path) for path in authored["paths"]}),
            "require_no_write": authored["require_no_write"],
        }
    payload["policy_hash"] = content_sha256(payload)
    return payload


def human_protection_coverage(policy: Dict[str, Any]) -> Dict[str, Any]:
    """Check explicitly declared authoring destinations, never display scope.

    Conditional tag rules cannot guarantee coverage for a whole folder/file.
    This diagnostic adds no protection or read/model/memory permission.
    """
    authored = policy.get("human_authorship", {})
    if not authored.get("require_no_write"):
        return {"valid": True, "checked": False, "required_paths": [], "missing_paths": [], "issue": None}
    human = [c for c in policy["collections"] if c["enabled"]
             and c["knowledge_system"] in {"garden", "molecular"}]
    paths = set(authored["paths"])
    for item in human:
        destination = item.get("authorship_root") or item.get("creation_root")
        if destination:
            paths.add(destination)
    rules = [r for r in policy["protections"] if r["enabled"]
             and r["effect"] == "no_write" and r.get("tag_selector") is None]
    missing = sorted(p for p in paths if not any(_protection_matches_root(r, p) for r in rules))
    issue = None
    if human and not paths:
        issue = "Declare actual human authoring folders/files in librarian_human_authoring_paths before connecting."
    elif missing:
        issue = "Human no-write coverage incomplete: " + ", ".join(missing) + ". Update librarian_no_write_paths explicitly."
    return {"valid": issue is None, "checked": True, "required_paths": sorted(paths),
            "missing_paths": missing, "issue": issue}


def legacy_knowledge_policy(
    policy: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    current = deepcopy(policy or {})
    collections: List[Dict[str, Any]] = [
        {
            "collection_id": "legacy-managed-wiki",
            "knowledge_system": "wiki",
            "discovery_roots": ["Wiki"],
            "authority_mode": "managed",
            "creation_root": "Wiki",
            "source_profile": "internal-v322-compatibility",
        }
    ]
    molecular = current.get("molecular_zettelkasten", {})
    if molecular.get("enabled"):
        root = molecular.get("root", DEFAULT_ROOT)
        collections.append(
            {
                "collection_id": "legacy-molecular",
                "knowledge_system": "molecular",
                "discovery_roots": [root],
                "authority_mode": "human",
                "creation_root": root,
                "source_profile": "internal-v322-compatibility",
            }
        )
    protections = [
        {
            "rule_id": f"legacy-restricted-{index + 1}",
            "effect": "no_read",
            "roots": [path],
        }
        for index, path in enumerate(
            current.get("privacy", {}).get("restricted_paths", [])
        )
    ]
    return compile_knowledge_policy(
        {
            "config_version": CONFIG_VERSION,
            "collections": collections,
            "protections": protections,
        }
    )


def _settings_list(values: Dict[str, Any], key: str) -> List[str]:
    value = values.get(key, [])
    if value is None or value == "":
        return []
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise KnowledgePolicyError(f"{key} must be a list of non-empty text")
    return [item.strip() for item in value]


def _settings_selector(
    values: Dict[str, Any],
    prefix: str,
) -> Optional[Dict[str, Any]]:
    tags = _settings_list(values, f"{prefix}_tags")
    if not tags:
        return None
    return {
        "tags": tags,
        "match": values.get(f"{prefix}_tag_match", "any"),
        "hierarchy": values.get(
            f"{prefix}_tag_hierarchy", "exact"
        ),
        "source": "frontmatter",
    }


def knowledge_policy_from_settings(
    policy: Dict[str, Any],
    values: Dict[str, Any],
    *,
    registered_collections: Iterable[Dict[str, Any]] = (),
) -> Dict[str, Any]:
    """Compile human-readable Settings into the bounded access policy.

    The Markdown settings remain authoritative.  The returned collection
    records and policy hash are a rebuildable projection and are never written
    back into the user's notes.
    """

    collections: List[Dict[str, Any]] = []
    wiki_enabled = values.get("wiki_system", "on") == "on"
    garden_enabled = values.get("garden_system", "off") == "on"
    molecular_enabled = bool(
        policy.get("molecular_zettelkasten", {}).get("enabled")
    )

    if wiki_enabled:
        collections.append(
            {
                "collection_id": "managed-wiki",
                "knowledge_system": "wiki",
                "discovery_roots": ["Wiki"],
                "authority_mode": "managed",
                "creation_root": "Wiki",
                "source_profile": "settings",
            }
        )

    if garden_enabled:
        roots = _settings_list(values, "garden_roots")
        selector = _settings_selector(values, "garden")
        if not roots and selector is None:
            raise KnowledgePolicyError(
                "Garden needs at least one selected folder or properties tag"
            )
        record: Dict[str, Any] = {
            "collection_id": "human-garden",
            "knowledge_system": "garden",
            "discovery_roots": roots or ["."],
            "authority_mode": "human",
            "source_profile": "settings",
        }
        if selector is not None:
            record["tag_selector"] = selector
        creation_root = values.get("garden_creation_root")
        if isinstance(creation_root, str) and creation_root.strip():
            record["creation_root"] = creation_root.strip()
        collections.append(record)

    if molecular_enabled:
        molecular = policy.get("molecular_zettelkasten", {})
        roots = _settings_list(values, "molecular_discovery_roots")
        selector = _settings_selector(values, "molecular")
        root = molecular.get("root", DEFAULT_ROOT)
        record = {
            "collection_id": "human-molecular",
            "knowledge_system": "molecular",
            "discovery_roots": roots or [root],
            "authority_mode": "human",
            "creation_root": root,
            "source_profile": "settings",
            "profile_id": "wanderloots-molecular-v2",
            "profile_version": "2.1.0",
        }
        if selector is not None:
            record["tag_selector"] = selector
        creation_root = values.get("molecular_creation_root")
        if isinstance(creation_root, str) and creation_root.strip():
            record["authorship_root"] = creation_root.strip()
        collections.append(record)

    collections.extend(deepcopy(list(registered_collections)))

    if not collections:
        raise KnowledgePolicyError(
            "at least one of Wiki, Garden, or Molecular must remain enabled"
        )

    protections: List[Dict[str, Any]] = []

    def add_path_rule(rule_id: str, effect: str, paths: Iterable[str]) -> None:
        normalized = sorted({str(item).strip() for item in paths if str(item).strip()})
        if normalized:
            protections.append(
                {
                    "rule_id": rule_id,
                    "effect": effect,
                    "roots": normalized,
                }
            )

    def add_tag_rule(rule_id: str, effect: str, tags: List[str]) -> None:
        if tags:
            protections.append(
                {
                    "rule_id": rule_id,
                    "effect": effect,
                    "roots": ["."],
                    "tag_selector": {
                        "tags": tags,
                        "match": "any",
                        "hierarchy": "descendants",
                        "source": "frontmatter",
                    },
                }
            )

    add_path_rule(
        "policy-no-read",
        "no_read",
        list(policy.get("privacy", {}).get("restricted_paths", []))
        + _settings_list(values, "librarian_no_read_paths"),
    )
    add_path_rule(
        "settings-local-only-paths",
        "no_model",
        _settings_list(values, "librarian_local_only_paths"),
    )
    add_tag_rule(
        "settings-local-only-tags",
        "no_model",
        _settings_list(values, "librarian_local_only_tags"),
    )
    add_path_rule(
        "settings-no-write-paths",
        "no_write",
        _settings_list(values, "librarian_no_write_paths"),
    )
    add_tag_rule(
        "settings-no-write-tags",
        "no_write",
        _settings_list(values, "librarian_no_write_tags"),
    )
    authoring_paths = _settings_list(values, "librarian_human_authoring_paths")
    if garden_enabled and values.get("garden_home"):
        authoring_paths.append(values["garden_home"])
    return compile_knowledge_policy(
        {
            "config_version": CONFIG_VERSION,
            "collections": collections,
            "protections": protections,
            "human_authorship": {"paths": authoring_paths, "require_no_write": True},
        }
    )


def load_knowledge_registry(root: Path) -> Dict[str, Any]:
    return load_json(root / REGISTRY_PATH)


def _verified_path_context(
    root: Path,
    path: str,
    *,
    allow_missing: bool,
    context: Optional[Dict[str, Any]],
) -> Tuple[str, Dict[str, Any]]:
    from .locations import resolve_locations, LocationError
    locations = resolve_locations(root)
    normalized = locations.note_relative(normalize_relative_path(path))
    runtime = dict(context or {})

    def proof_targets(value: Any) -> Any:
        if not isinstance(value, list):
            return value
        try:
            return [locations.note_relative(normalize_relative_path(item)) for item in value]
        except (KnowledgePolicyError, LocationError):
            # Keep malformed proofs intact for the existing fail-closed checks;
            # dropping a bad item could accidentally authorize the remaining set.
            return value

    # Target and exact approval/request proofs must use the same selected
    # Library coordinates. Translate only this runtime view, never sealed input.
    if "approved_targets" in runtime:
        runtime["approved_targets"] = proof_targets(runtime["approved_targets"])
    request = runtime.get("human_request")
    if isinstance(request, dict) and "requested_targets" in request:
        runtime["human_request"] = {
            **request,
            "requested_targets": proof_targets(request["requested_targets"]),
        }
    try:
        resolved = locations.note_path(normalized)
    except (UnsafePathError, LocationError) as exc:
        raise KnowledgePolicyError(str(exc)) from exc
    access_root = locations.library_root if locations.library_only else locations.vault_root
    cursor = access_root.resolve()
    for part in resolved.relative_to(access_root).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            runtime["safe_path"] = False
            runtime["_path_verification"] = _VERIFIED_PATH
            return normalized, runtime
    runtime["safe_path"] = True
    runtime["target_exists"] = resolved.exists()
    runtime["allow_missing_target"] = allow_missing
    runtime["_path_verification"] = _VERIFIED_PATH
    return normalized, runtime


def evaluate_vault_access(
    root: Path,
    policy: Dict[str, Any],
    path: str,
    intent: str,
    *,
    tags: Optional[Iterable[Any]] = None,
    context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    runtime_context = dict(context or {})
    try:
        normalized, runtime = _verified_path_context(
            root,
            path,
            allow_missing=(
                intent == "create"
                or runtime_context.get("operation") == "create"
            ),
            context=runtime_context,
        )
    except (KnowledgePolicyError, LocationError):
        return _decision(
            allow=False,
            intent=intent,
            path=str(path),
            policy=policy,
            reason_codes=["ACCESS_UNSAFE_PATH"],
        )
    return evaluate_access(
        policy,
        normalized,
        intent,
        tags=tags,
        context=runtime,
    )


def evaluate_note_access(
    root: Path,
    policy: Dict[str, Any],
    path: str,
    intent: str,
    *,
    context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    initial = evaluate_vault_access(
        root, policy, path, intent, context=context
    )
    if not initial.get("metadata_required"):
        return initial
    try:
        resolved = knowledge_path(root, normalize_relative_path(path))
        tags = read_frontmatter_tags(resolved)
    except (KnowledgePolicyError, OSError):
        return _decision(
            allow=False,
            intent=intent,
            path=initial["path"],
            policy=policy,
            reason_codes=["ACCESS_INVALID_TAG_METADATA"],
            collections=[
                item
                for item in policy["collections"]
                if item["collection_id"] in initial["collection_ids"]
            ],
        )
    return evaluate_vault_access(
        root,
        policy,
        path,
        intent,
        tags=tags,
        context=context,
    )


def explain_note_access(
    root: Path,
    policy: Dict[str, Any],
    path: str,
    *,
    external_model_processing: str = "allow",
) -> Dict[str, Any]:
    """Explain current authority for every user-facing access stage.

    Mutation checks deliberately receive no synthetic request or approval.
    Human-owned notes therefore report that a request is required, and apply
    reports that exact approval is required.  A preview never authorizes work.
    """

    decisions = {}
    for intent in EXPLAINED_INTENTS:
        context = (
            {"external_model_processing": external_model_processing}
            if intent == "model"
            else None
        )
        decisions[intent] = evaluate_note_access(
            root,
            policy,
            path,
            intent,
            context=context,
        )
    return {
        "path": str(path),
        "policy_hash": policy["policy_hash"],
        "decisions": decisions,
        "guarantee_scope": (
            "Agentic Librarian operations only; unrelated tools with direct "
            "filesystem access are outside this policy."
        ),
    }


def model_egress_evidence(
    root: Path,
    policy: Dict[str, Any],
    paths: Iterable[str],
    *,
    requested_paths: Optional[Iterable[str]] = None,
    host_sent_paths: Optional[Iterable[str]] = None,
    external_model_processing: str = "allow",
) -> Dict[str, Any]:
    """Return body-free evidence about a model-context boundary.

    Eligibility is a policy decision, ``requested`` is a host-declared intent,
    and ``host_attested_sent`` is populated only when the host supplies an
    explicit attestation. An eligible or requested note is therefore never
    silently reported as having been transmitted.
    """

    requested = {
        str(item) for item in (requested_paths or []) if isinstance(item, str)
    }
    attested = host_sent_paths is not None
    sent = {
        str(item) for item in (host_sent_paths or []) if isinstance(item, str)
    }
    candidates = sorted(
        {
            str(item)
            for item in [*paths, *requested, *sent]
            if isinstance(item, str) and item.strip()
        }
    )
    records = []
    for path in candidates:
        decision = evaluate_note_access(
            root,
            policy,
            path,
            "model",
            context={
                "external_model_processing": external_model_processing,
            },
        )
        locator_sha256 = content_sha256({"locator": path})
        content_hash = None
        local_read = evaluate_note_access(root, policy, path, "local_read")
        if local_read.get("allow"):
            try:
                target = knowledge_path(root, normalize_relative_path(path))
                if target.is_file():
                    content_hash = content_sha256(target.read_bytes())
            except (KnowledgePolicyError, OSError):
                pass
        sent_value = path in sent if attested else None
        records.append(
            {
                "subject_id": "subject_" + locator_sha256[:24],
                "locator_sha256": locator_sha256,
                "content_sha256": content_hash,
                "collection_ids": decision.get("collection_ids", []),
                "eligible": bool(decision.get("allow")),
                "requested": path in requested,
                "host_attested_sent": sent_value,
                "actual_state": (
                    "sent"
                    if sent_value is True
                    else "not_sent"
                    if sent_value is False
                    else "unknown"
                ),
                "reason_codes": decision.get("reason_codes", []),
            }
        )
    return {
        "evidence_version": "1.0.0",
        "policy_hash": policy.get("policy_hash"),
        "attestation_present": attested,
        "records": records,
        "counts": {
            "eligible": sum(item["eligible"] for item in records),
            "requested": sum(item["requested"] for item in records),
            "sent": sum(item["actual_state"] == "sent" for item in records),
            "unknown": sum(item["actual_state"] == "unknown" for item in records),
        },
    }


def _tag_matches(selector_tag: str, note_tag: str, hierarchy: str) -> bool:
    if note_tag == selector_tag:
        return True
    return hierarchy == "descendants" and note_tag.startswith(
        selector_tag + "/"
    )


def _selector_matches(selector: Dict[str, Any], tags: Set[str]) -> bool:
    results = [
        any(
            _tag_matches(selector_tag, note_tag, selector["hierarchy"])
            for note_tag in tags
        )
        for selector_tag in selector["tags"]
    ]
    return all(results) if selector["match"] == "all" else any(results)


def _human_request_allows(
    runtime: Dict[str, Any], path: str, intent: str
) -> bool:
    request = runtime.get("human_request")
    if not isinstance(request, dict):
        return False
    request_id = request.get("request_id")
    targets = request.get("requested_targets")
    intents = request.get("requested_intents")
    if (
        not isinstance(request_id, str)
        or not request_id.strip()
        or not isinstance(targets, list)
        or not isinstance(intents, list)
        or intent not in intents
    ):
        return False
    try:
        return path in {normalize_relative_path(item) for item in targets}
    except KnowledgePolicyError:
        return False


def _root_candidates(
    policy: Dict[str, Any],
    path: str,
    enabled_systems: Optional[Set[str]],
) -> Tuple[List[Dict[str, Any]], bool]:
    candidates = []
    disabled_match = False
    managed_prefixes = [r[:-4] for c in policy["collections"] if c["knowledge_system"] == "wiki" for r in c["discovery_roots"] if r.endswith("/Wiki")]
    classified_path = path
    for prefix in managed_prefixes:
        if path.startswith(prefix):
            classified_path = path[len(prefix):]
            break
    for collection in policy["collections"]:
        if _root_specificity(path, collection["discovery_roots"]) < 0:
            continue
        if (
            classified_path.split("/", 1)[0] in HUMAN_SYSTEM_EXCLUDED_ROOTS
            and collection["knowledge_system"] in {"garden", "molecular"}
        ):
            continue
        enabled = collection["enabled"] and (
            enabled_systems is None
            or collection["knowledge_system"] in enabled_systems
        )
        if not enabled:
            disabled_match = True
            continue
        candidates.append(collection)
    return candidates, disabled_match


def _protection_matches_root(rule: Dict[str, Any], path: str) -> bool:
    return _root_specificity(path, rule["roots"]) >= 0


def _decision(
    *,
    allow: bool,
    intent: str,
    path: str,
    policy: Dict[str, Any],
    reason_codes: List[str],
    collections: Optional[Sequence[Dict[str, Any]]] = None,
    effects: Optional[Sequence[str]] = None,
    metadata_required: bool = False,
) -> Dict[str, Any]:
    selected = list(collections or [])
    systems = sorted(
        {item["knowledge_system"] for item in selected}
    )
    modes = sorted(
        {item["authority_mode"] for item in selected},
        key=lambda item: AUTHORITY_ORDER[item],
    )
    return {
        "allow": allow,
        "requested_intent": intent,
        "path": path,
        "policy_hash": policy["policy_hash"],
        "collection_ids": [item["collection_id"] for item in selected],
        "collection_id": (
            selected[0]["collection_id"] if len(selected) == 1 else None
        ),
        "knowledge_systems": systems,
        "knowledge_system": systems[0] if len(systems) == 1 else None,
        "authority_mode": modes[0] if modes else None,
        "protection_effects": sorted(set(effects or [])),
        "metadata_required": metadata_required,
        "reason_codes": reason_codes,
        "target_basis": path,
    }


def evaluate_access(
    policy: Dict[str, Any],
    path: str,
    intent: str,
    *,
    tags: Optional[Iterable[Any]] = None,
    context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if intent not in INTENTS:
        raise KnowledgePolicyError(f"unsupported access intent: {intent}")
    try:
        normalized_path = normalize_relative_path(path)
    except (KnowledgePolicyError, LocationError):
        return _decision(
            allow=False,
            intent=intent,
            path=str(path),
            policy=policy,
            reason_codes=["ACCESS_UNSAFE_PATH"],
        )
    runtime = dict(context or {})
    if runtime.get("_path_verification") is not _VERIFIED_PATH:
        return _decision(
            allow=False,
            intent=intent,
            path=normalized_path,
            policy=policy,
            reason_codes=["ACCESS_PATH_UNVERIFIED"],
        )
    if runtime.get("safe_path", True) is not True:
        return _decision(
            allow=False,
            intent=intent,
            path=normalized_path,
            policy=policy,
            reason_codes=["ACCESS_UNSAFE_PATH"],
        )
    if (
        runtime.get("target_exists") is not True
        and runtime.get("allow_missing_target") is not True
    ):
        return _decision(
            allow=False,
            intent=intent,
            path=normalized_path,
            policy=policy,
            reason_codes=["ACCESS_TARGET_MISSING"],
        )
    enabled_systems_value = runtime.get("enabled_systems")
    enabled_systems = (
        set(enabled_systems_value)
        if enabled_systems_value is not None
        else None
    )
    no_read = [
        rule
        for rule in policy["protections"]
        if rule["enabled"]
        and rule["effect"] == "no_read"
        and _protection_matches_root(rule, normalized_path)
    ]
    if no_read:
        return _decision(
            allow=False,
            intent=intent,
            path=normalized_path,
            policy=policy,
            reason_codes=["ACCESS_NO_READ"],
            effects=["no_read"],
        )
    candidates, disabled_match = _root_candidates(
        policy, normalized_path, enabled_systems
    )
    if not candidates:
        return _decision(
            allow=False,
            intent=intent,
            path=normalized_path,
            policy=policy,
            reason_codes=[
                "ACCESS_SYSTEM_DISABLED"
                if disabled_match
                else "ACCESS_UNREGISTERED"
            ],
        )
    if intent == "inspect_metadata":
        return _decision(
            allow=True,
            intent=intent,
            path=normalized_path,
            policy=policy,
            reason_codes=["ACCESS_METADATA_INSPECTION_ALLOWED"],
            collections=candidates,
        )

    try:
        tag_set = normalize_tags(tags) if tags is not None else None
    except (KnowledgePolicyError, LocationError):
        return _decision(
            allow=False,
            intent=intent,
            path=normalized_path,
            policy=policy,
            reason_codes=["ACCESS_INVALID_TAG_METADATA"],
            collections=candidates,
        )
    tag_dependent_rule = any(
        rule["enabled"]
        and rule.get("tag_selector") is not None
        and _protection_matches_root(rule, normalized_path)
        for rule in policy["protections"]
    )
    tag_dependent_collection = any(
        item.get("tag_selector") is not None for item in candidates
    )
    if tag_set is None and (
        tag_dependent_rule or tag_dependent_collection
    ):
        return _decision(
            allow=False,
            intent=intent,
            path=normalized_path,
            policy=policy,
            reason_codes=["ACCESS_TAG_METADATA_REQUIRED"],
            collections=candidates,
            metadata_required=True,
        )

    matching = [
        item
        for item in candidates
        if item.get("tag_selector") is None
        or _selector_matches(item["tag_selector"], tag_set or set())
    ]
    if not matching:
        return _decision(
            allow=False,
            intent=intent,
            path=normalized_path,
            policy=policy,
            reason_codes=["ACCESS_TAG_NOT_MATCHED"],
        )
    scores = {
        item["collection_id"]: _root_specificity(
            normalized_path, item["discovery_roots"]
        )
        for item in matching
    }
    highest = max(scores.values())
    selected = [
        item
        for item in matching
        if scores[item["collection_id"]] == highest
    ]

    matching_protections = [
        rule
        for rule in policy["protections"]
        if rule["enabled"]
        and _protection_matches_root(rule, normalized_path)
        and (
            rule.get("tag_selector") is None
            or _selector_matches(rule["tag_selector"], tag_set or set())
        )
    ]
    effects = {rule["effect"] for rule in matching_protections}
    if intent == "model" and "no_model" in effects:
        return _decision(
            allow=False,
            intent=intent,
            path=normalized_path,
            policy=policy,
            reason_codes=["ACCESS_NO_MODEL"],
            collections=selected,
            effects=effects,
        )
    if intent in WRITE_INTENTS and "no_write" in effects:
        return _decision(
            allow=False,
            intent=intent,
            path=normalized_path,
            policy=policy,
            reason_codes=["ACCESS_NO_WRITE"],
            collections=selected,
            effects=effects,
        )
    authored = policy.get("human_authorship", {})
    if intent in WRITE_INTENTS and authored.get("require_no_write"):
        human_target = any(_path_matches_root(normalized_path, p) for p in authored["paths"])
        human_owner = any(c["knowledge_system"] in {"garden", "molecular"} for c in selected)
        if human_target or human_owner:
            return _decision(
                allow=False, intent=intent, path=normalized_path, policy=policy,
                reason_codes=["ACCESS_HUMAN_PROTECTION_INCOMPLETE"],
                collections=selected, effects=effects,
            )
    if intent == "model" and runtime.get(
        "external_model_processing", "allow"
    ) != "allow":
        return _decision(
            allow=False,
            intent=intent,
            path=normalized_path,
            policy=policy,
            reason_codes=["ACCESS_MODEL_EGRESS_FORBIDDEN"],
            collections=selected,
            effects=effects,
        )
    denied_modes = [
        item["authority_mode"]
        for item in selected
        if intent not in AUTHORITY_INTENTS[item["authority_mode"]]
    ]
    if denied_modes:
        return _decision(
            allow=False,
            intent=intent,
            path=normalized_path,
            policy=policy,
            reason_codes=["ACCESS_AUTHORITY_MODE_DENIED"],
            collections=selected,
            effects=effects,
        )
    if intent in MUTATION_INTENTS and len(selected) != 1:
        return _decision(
            allow=False,
            intent=intent,
            path=normalized_path,
            policy=policy,
            reason_codes=["ACCESS_AMBIGUOUS_MUTATION_OWNER"],
            collections=selected,
            effects=effects,
        )
    if intent in MUTATION_INTENTS and selected[0][
        "authority_mode"
    ] == "human" and not _human_request_allows(
        runtime, normalized_path, intent
    ):
        return _decision(
            allow=False,
            intent=intent,
            path=normalized_path,
            policy=policy,
            reason_codes=["ACCESS_HUMAN_REQUEST_REQUIRED"],
            collections=selected,
            effects=effects,
        )
    if intent == "create" or runtime.get("operation") == "create":
        creation_root = selected[0].get("creation_root")
        if creation_root is None or not _path_matches_root(
            normalized_path, creation_root
        ):
            return _decision(
                allow=False,
                intent=intent,
                path=normalized_path,
                policy=policy,
                reason_codes=["ACCESS_CREATION_ROOT_REQUIRED"],
                collections=selected,
                effects=effects,
            )
    if intent in APPROVED_INTENTS:
        try:
            approved_targets = {
                normalize_relative_path(item)
                for item in runtime.get("approved_targets", [])
            }
        except KnowledgePolicyError:
            return _decision(
                allow=False,
                intent=intent,
                path=normalized_path,
                policy=policy,
                reason_codes=["ACCESS_EXACT_APPROVAL_REQUIRED"],
                collections=selected,
                effects=effects,
            )
        if normalized_path not in approved_targets:
            return _decision(
                allow=False,
                intent=intent,
                path=normalized_path,
                policy=policy,
                reason_codes=["ACCESS_EXACT_APPROVAL_REQUIRED"],
                collections=selected,
                effects=effects,
            )
        if runtime.get("current_revision_matches") is not True:
            return _decision(
                allow=False,
                intent=intent,
                path=normalized_path,
                policy=policy,
                reason_codes=["TARGET_REVISION_CHANGED"],
                collections=selected,
                effects=effects,
            )
    return _decision(
        allow=True,
        intent=intent,
        path=normalized_path,
        policy=policy,
        reason_codes=["ACCESS_ALLOWED"],
        collections=selected,
        effects=effects,
    )


def dump_knowledge_policy(policy: Dict[str, Any]) -> str:
    return json.dumps(policy, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
