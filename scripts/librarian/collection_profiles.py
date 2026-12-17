"""Declarative Collection Profile contracts.

Profiles describe how a collection may be *understood*.  They deliberately do
not contain authority, executable behavior, or a write grant: the compiled
knowledge policy remains the only access decision source.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Set

from .contracts import load_json


REGISTRY_PATH = "Schema/librarian-knowledge-registry.json"
PROFILE_STATUSES = {"verified", "provisional", "planned", "custom"}
PROFILE_AVAILABILITY = {"public", "internal"}
KNOWLEDGE_SYSTEMS = {"wiki", "garden", "molecular"}
SEMANTIC_KEYS = {
    "note_type",
    "source",
    "topic",
    "ingredient",
    "derivation",
    "garden_membership",
    "cultivation",
}
NOTE_TYPE_MAPPING_SOURCES = {"property", "tag", "folder"}
CREATION_SHAPES = {"garden", "atom", "molecule", "alloy"}
UPGRADE_TARGETS = {"additive_metadata", "asset_overlay"}
ASSET_KINDS = {"template", "base", "canvas"}
SOURCE_PROFILE_DEFAULTS = {
    "internal-v322-compatibility": "internal-settings",
    "settings": "internal-settings",
    "public-v1-managed-wiki": "llm-wiki-v1-managed",
    "public-root-molecular": "molecular-legacy-v1",
}


class CollectionProfileError(ValueError):
    pass


def _identifier(value: Any, field: str) -> str:
    if not isinstance(value, str) or re.fullmatch(
        r"[a-z0-9][a-z0-9._-]{0,127}", value
    ) is None:
        raise CollectionProfileError(
            f"{field} must use lowercase letters, numbers, dot, dash, or underscore"
        )
    return value


def _version(value: Any, field: str) -> str:
    if not isinstance(value, str) or re.fullmatch(
        r"[0-9]+\.[0-9]+\.[0-9]+", value
    ) is None:
        raise CollectionProfileError(f"{field} must use semantic version x.y.z")
    return value


def _text_list(value: Any, field: str) -> List[str]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise CollectionProfileError(f"{field} must be a list of non-empty text")
    return sorted(set(item.strip() for item in value))


def _semantic_aliases(value: Any, *, allow_empty: bool = False) -> Dict[str, List[str]]:
    if not isinstance(value, dict):
        raise CollectionProfileError("semantic_aliases must be an object")
    unknown = sorted(set(value) - SEMANTIC_KEYS)
    if unknown:
        raise CollectionProfileError(
            "unknown semantic aliases: " + ", ".join(unknown)
        )
    if not value and not allow_empty:
        raise CollectionProfileError("semantic_aliases must not be empty")
    normalized = {
        key: _text_list(items, f"semantic_aliases.{key}")
        for key, items in value.items()
    }
    if any(not items for items in normalized.values()):
        raise CollectionProfileError("semantic aliases must not be empty")
    return {key: normalized[key] for key in sorted(normalized)}


def _discovery_evidence(value: Any) -> Dict[str, List[str]]:
    if not isinstance(value, dict):
        raise CollectionProfileError("discovery_evidence must be an object")
    unknown = sorted(set(value) - {"folders", "tags", "properties", "body_links"})
    if unknown:
        raise CollectionProfileError(
            "unknown discovery evidence: " + ", ".join(unknown)
        )
    normalized = {
        key: _text_list(items, f"discovery_evidence.{key}")
        for key, items in value.items()
    }
    return {key: normalized[key] for key in sorted(normalized)}


def _capabilities(value: Any) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise CollectionProfileError("capabilities must be an object")
    allowed = {"read", "creation_shapes"}
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise CollectionProfileError(
            "profile capabilities cannot declare authority: " + ", ".join(unknown)
        )
    if value.get("read") is not True:
        raise CollectionProfileError("profile capabilities.read must be true")
    shapes = _text_list(value.get("creation_shapes", []), "capabilities.creation_shapes")
    invalid = sorted(set(shapes) - CREATION_SHAPES)
    if invalid:
        raise CollectionProfileError(
            "unsupported creation shapes: " + ", ".join(invalid)
        )
    return {"read": True, "creation_shapes": shapes}


def _upgrade_targets(value: Any) -> List[str]:
    targets = _text_list(value, "upgrade_targets")
    invalid = sorted(set(targets) - UPGRADE_TARGETS)
    if invalid:
        raise CollectionProfileError(
            "unsupported upgrade targets: " + ", ".join(invalid)
        )
    return targets


def _relative_profile_path(value: Any, field: str, *, allow_root: bool) -> str:
    if not isinstance(value, str) or not value.strip() or "\\" in value:
        raise CollectionProfileError(f"{field} must be a relative POSIX path")
    text = value.strip().strip("/")
    if value.startswith("/") or text in {"", "."}:
        if allow_root and value.strip() == ".":
            return "."
        raise CollectionProfileError(f"{field} must be a relative POSIX path")
    parts = text.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise CollectionProfileError(f"{field} must not traverse directories")
    return "/".join(parts)


def _creation_destinations(value: Any) -> Dict[str, str]:
    if not isinstance(value, dict):
        raise CollectionProfileError("creation_destinations must be an object")
    invalid = sorted(set(value) - CREATION_SHAPES)
    if invalid:
        raise CollectionProfileError(
            "unsupported creation destinations: " + ", ".join(invalid)
        )
    return {
        shape: _relative_profile_path(
            path,
            f"creation_destinations.{shape}",
            allow_root=True,
        )
        for shape, path in sorted(value.items())
    }


def _assets(value: Any) -> List[Dict[str, str]]:
    if not isinstance(value, list):
        raise CollectionProfileError("assets must be a list")
    normalized = []
    for item in value:
        if not isinstance(item, dict) or set(item) != {"kind", "path"}:
            raise CollectionProfileError("profile assets have unsupported fields")
        kind = item.get("kind")
        if kind not in ASSET_KINDS:
            raise CollectionProfileError(f"unsupported profile asset kind: {kind}")
        normalized.append(
            {
                "kind": str(kind),
                "path": _relative_profile_path(
                    item.get("path"), "asset.path", allow_root=False
                ),
            }
        )
    paths = [item["path"] for item in normalized]
    if len(paths) != len(set(paths)):
        raise CollectionProfileError("profile asset paths must be unique")
    return sorted(normalized, key=lambda item: (item["kind"], item["path"]))


def _note_type_mapping(value: Any, *, allow_empty: bool = False) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise CollectionProfileError("note_type_mapping must be an object")
    if set(value) != {"precedence", "types"}:
        raise CollectionProfileError("note_type_mapping has unsupported fields")
    precedence = value.get("precedence")
    if not isinstance(precedence, list) or set(precedence) != NOTE_TYPE_MAPPING_SOURCES or len(precedence) != len(NOTE_TYPE_MAPPING_SOURCES):
        raise CollectionProfileError(
            "note_type_mapping precedence must contain property, tag, and folder once"
        )
    raw_types = value.get("types")
    if not isinstance(raw_types, list):
        raise CollectionProfileError("note_type_mapping types must be a list")
    if not raw_types and not allow_empty:
        raise CollectionProfileError("note_type_mapping types must not be empty")
    normalized = []
    seen_types = set()
    seen_aliases: Dict[str, Dict[str, str]] = {
        "folders": {},
        "exact_tags": {},
        "property_values": {},
    }
    for entry in raw_types:
        if not isinstance(entry, dict) or set(entry) != {
            "canonical_type",
            "folders",
            "exact_tags",
            "property_values",
        }:
            raise CollectionProfileError("note type mapping has unsupported fields")
        canonical_type = _identifier(entry.get("canonical_type"), "canonical_type")
        if canonical_type in seen_types:
            raise CollectionProfileError("canonical note types must be unique")
        seen_types.add(canonical_type)
        aliases = {
            "folders": _text_list(entry.get("folders"), "note type folders"),
            "exact_tags": _text_list(entry.get("exact_tags"), "note type exact tags"),
            "property_values": _text_list(entry.get("property_values"), "note type property values"),
        }
        if not any(aliases.values()):
            raise CollectionProfileError("note type mapping needs at least one alias")
        for basis, values in aliases.items():
            for alias in values:
                key = alias.casefold()
                prior = seen_aliases[basis].get(key)
                if prior is not None and prior != canonical_type:
                    raise CollectionProfileError(
                        f"note type {basis} alias {alias!r} maps to both "
                        f"{prior} and {canonical_type}"
                    )
                seen_aliases[basis][key] = canonical_type
        normalized.append({"canonical_type": canonical_type, **aliases})
    return {"precedence": list(precedence), "types": sorted(normalized, key=lambda item: item["canonical_type"])}


def normalize_collection_profile(value: Any) -> Dict[str, Any]:
    """Validate one data-only profile from the shipped knowledge registry."""

    if not isinstance(value, dict):
        raise CollectionProfileError("collection profile must be an object")
    required = {
        "profile_id",
        "profile_version",
        "public_label",
        "status",
        "knowledge_system",
        "availability",
        "discovery_evidence",
        "semantic_aliases",
        "note_type_mapping",
        "capabilities",
        "creation_destinations",
        "assets",
        "upgrade_targets",
    }
    if set(value) != required:
        raise CollectionProfileError("collection profile has unsupported fields")
    profile_id = _identifier(value.get("profile_id"), "profile_id")
    profile_version = _version(value.get("profile_version"), "profile_version")
    public_label = value.get("public_label")
    if not isinstance(public_label, str) or not public_label.strip():
        raise CollectionProfileError("public_label must be non-empty text")
    status = value.get("status")
    if status not in PROFILE_STATUSES:
        raise CollectionProfileError(f"unsupported profile status: {status}")
    knowledge_system = value.get("knowledge_system")
    if knowledge_system not in KNOWLEDGE_SYSTEMS | {"shared"}:
        raise CollectionProfileError(
            f"unsupported profile knowledge system: {knowledge_system}"
        )
    availability = value.get("availability")
    if availability not in PROFILE_AVAILABILITY:
        raise CollectionProfileError(
            f"unsupported profile availability: {availability}"
        )
    capabilities = _capabilities(value["capabilities"])
    destinations = _creation_destinations(value["creation_destinations"])
    if set(capabilities["creation_shapes"]) != set(destinations):
        raise CollectionProfileError(
            "creation_shapes and creation_destinations must declare the same shapes"
        )
    return {
        "profile_id": profile_id,
        "profile_version": profile_version,
        "public_label": public_label.strip(),
        "status": status,
        "knowledge_system": knowledge_system,
        "availability": availability,
        "discovery_evidence": _discovery_evidence(value["discovery_evidence"]),
        "semantic_aliases": _semantic_aliases(
            value["semantic_aliases"], allow_empty=status == "custom"
        ),
        "note_type_mapping": _note_type_mapping(
            value["note_type_mapping"], allow_empty=status == "custom"
        ),
        "capabilities": capabilities,
        "creation_destinations": destinations,
        "assets": _assets(value["assets"]),
        "upgrade_targets": _upgrade_targets(value["upgrade_targets"]),
    }


def load_collection_profiles(root: Path) -> Dict[str, Dict[str, Any]]:
    """Load profiles from the existing human-readable registry, fail closed."""

    registry = load_json(root / REGISTRY_PATH)
    profiles = registry.get("collection_profiles")
    if not isinstance(profiles, list) or not profiles:
        raise CollectionProfileError("knowledge registry has no collection profiles")
    normalized = [normalize_collection_profile(item) for item in profiles]
    identities = [(item["profile_id"], item["profile_version"]) for item in normalized]
    if len(identities) != len(set(identities)):
        raise CollectionProfileError("collection profile identities must be unique")
    return {
        item["profile_id"]: item
        for item in sorted(normalized, key=lambda item: item["profile_id"])
    }


def _frontmatter_property_keys(
    root: Path,
    *,
    max_files: int = 100,
    max_bytes: int = 64 * 1024,
) -> Set[str]:
    """Inspect bounded local frontmatter keys without retaining note prose."""

    found: Set[str] = set()
    checked = 0
    for path in sorted(root.rglob("*.md")):
        if checked >= max_files:
            break
        if path.is_symlink() or not path.is_file():
            continue
        checked += 1
        try:
            with path.open("rb") as handle:
                prefix = handle.read(max_bytes).decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        lines = prefix.splitlines()
        if not lines or lines[0].strip() != "---":
            continue
        for line in lines[1:]:
            if line.strip() in {"---", "..."}:
                break
            match = re.match(r"^([A-Za-z0-9][A-Za-z0-9 _-]*):(?:\s|$)", line)
            if match:
                found.add(match.group(1).strip().casefold())
    return found


def recognize_collection_profiles(
    registry_root: Path,
    collection_root: Path,
    *,
    knowledge_system: str,
) -> Dict[str, Any]:
    """Rank public declarative profiles and surface ties as ambiguity.

    Recognition grants no authority and changes no files. Folder names and a
    bounded set of local frontmatter *keys* are the only evidence currently
    consumed; body-link evidence remains declarative until a future profile
    needs it and can define an equally bounded inspection rule.
    """

    if knowledge_system not in KNOWLEDGE_SYSTEMS:
        raise CollectionProfileError("unknown knowledge system for recognition")
    if collection_root.is_symlink() or not collection_root.is_dir():
        raise CollectionProfileError(
            "collection recognition requires an existing non-symlink directory"
        )
    profiles = load_collection_profiles(registry_root)
    folder_names = {
        path.name.casefold()
        for path in collection_root.iterdir()
        if path.is_dir() and not path.is_symlink()
    }
    property_keys = _frontmatter_property_keys(collection_root)
    candidates = []
    for profile in profiles.values():
        if (
            profile["availability"] != "public"
            or profile["knowledge_system"] not in {knowledge_system, "shared"}
            or profile["status"] == "custom"
        ):
            continue
        evidence = profile["discovery_evidence"]
        matched_folders = sorted(
            item
            for item in evidence.get("folders", [])
            if item.casefold() in folder_names
        )
        matched_properties = sorted(
            item
            for item in evidence.get("properties", [])
            if item.casefold() in property_keys
        )
        score = len(matched_folders) + (2 * len(matched_properties))
        if score == 0:
            continue
        candidates.append(
            {
                "profile_id": profile["profile_id"],
                "profile_version": profile["profile_version"],
                "public_label": profile["public_label"],
                "score": score,
                "matched_evidence": {
                    "folders": matched_folders,
                    "properties": matched_properties,
                },
            }
        )
    candidates.sort(key=lambda item: (-item["score"], item["profile_id"]))
    highest = candidates[0]["score"] if candidates else None
    leaders = [item for item in candidates if item["score"] == highest]
    status = (
        "recognized"
        if len(leaders) == 1
        else "ambiguous"
        if len(leaders) > 1
        else "unrecognized"
    )
    return {
        "status": status,
        "selected": leaders[0] if status == "recognized" else None,
        "candidates": candidates,
        "evidence": {
            "folder_names": sorted(folder_names),
            "frontmatter_property_keys": sorted(property_keys),
            "note_bodies_retained": False,
        },
    }


def normalize_profile_overrides(
    value: Any,
    profile: Mapping[str, Any],
) -> Dict[str, Any]:
    """Normalize user-confirmed semantic aliases without changing authority."""

    if value is None:
        aliases: Dict[str, List[str]] = {}
        note_type_mapping: Optional[Dict[str, Any]] = None
    elif not isinstance(value, dict) or not set(value) <= {
        "semantic_aliases",
        "note_type_mapping",
    } or not value:
        raise CollectionProfileError(
            "confirmed profile overrides may contain only semantic_aliases and note_type_mapping"
        )
    else:
        aliases = (
            _semantic_aliases(value["semantic_aliases"])
            if "semantic_aliases" in value
            else {}
        )
        note_type_mapping = (
            _note_type_mapping(value["note_type_mapping"])
            if "note_type_mapping" in value
            else None
        )
    if profile.get("status") == "custom" and not (aliases or note_type_mapping):
        raise CollectionProfileError(
            "a custom profile requires confirmed semantic aliases or type mapping"
        )
    normalized: Dict[str, Any] = {}
    if aliases:
        normalized["semantic_aliases"] = aliases
    if note_type_mapping is not None:
        normalized["note_type_mapping"] = note_type_mapping
    return normalized


def resolve_collection_profile(
    root: Path,
    *,
    profile_id: Optional[str] = None,
    profile_version: Optional[str] = None,
    source_profile: Optional[str] = None,
    confirmed_overrides: Any = None,
    knowledge_system: Optional[str] = None,
    allow_planned: bool = False,
) -> Dict[str, Any]:
    """Return a normalized profile view for recognition and later read models.

    A profile can describe creation *shapes*, but this function never returns
    a creation root or authority.  Those continue to come only from the
    collection policy and its deny-first evaluator.
    """

    inferred = SOURCE_PROFILE_DEFAULTS.get(str(source_profile))
    selected_id = profile_id or inferred
    if selected_id is None:
        raise CollectionProfileError("collection profile must be explicit")
    selected_id = _identifier(selected_id, "profile_id")
    profiles = load_collection_profiles(root)
    profile = profiles.get(selected_id)
    if profile is None:
        raise CollectionProfileError(f"unknown collection profile: {selected_id}")
    if profile_version is not None and _version(profile_version, "profile_version") != profile["profile_version"]:
        raise CollectionProfileError("collection profile version is not available")
    if profile["status"] == "planned" and not allow_planned:
        raise CollectionProfileError("planned collection profiles cannot be registered")
    if profile["availability"] == "internal" and not allow_planned:
        raise CollectionProfileError("internal collection profiles cannot be registered")
    if knowledge_system and profile["knowledge_system"] not in {
        "shared",
        knowledge_system,
    }:
        raise CollectionProfileError(
            "collection profile does not match the selected knowledge system"
        )
    overrides = normalize_profile_overrides(confirmed_overrides, profile)
    semantics = deepcopy(profile["semantic_aliases"])
    for key, aliases in overrides.get("semantic_aliases", {}).items():
        semantics[key] = aliases
    note_type_mapping = deepcopy(profile["note_type_mapping"])
    if "note_type_mapping" in overrides:
        note_type_mapping = overrides["note_type_mapping"]
    return {
        "profile_id": profile["profile_id"],
        "profile_version": profile["profile_version"],
        "public_label": profile["public_label"],
        "status": profile["status"],
        "knowledge_system": profile["knowledge_system"],
        "availability": profile["availability"],
        "discovery_evidence": deepcopy(profile["discovery_evidence"]),
        "semantic_aliases": semantics,
        "note_type_mapping": note_type_mapping,
        "capabilities": deepcopy(profile["capabilities"]),
        "creation_destinations": deepcopy(profile["creation_destinations"]),
        "assets": deepcopy(profile["assets"]),
        "upgrade_targets": list(profile["upgrade_targets"]),
        "confirmed_overrides": overrides,
    }


def profile_reference_for_collection(root: Path, collection: Mapping[str, Any]) -> Dict[str, Any]:
    """Normalize a collection's explicit or legacy profile reference."""

    return resolve_collection_profile(
        root,
        profile_id=collection.get("profile_id"),
        profile_version=collection.get("profile_version"),
        source_profile=collection.get("source_profile"),
        confirmed_overrides=collection.get("profile_overrides"),
        knowledge_system=collection.get("knowledge_system"),
    )


def resolve_note_type(
    profile: Mapping[str, Any],
    *,
    path: str,
    tags: Iterable[Any] = (),
    frontmatter: Optional[Mapping[str, Any]] = None,
) -> Optional[Dict[str, str]]:
    """Resolve one profile-declared note type with explicit deterministic basis."""

    mapping = _note_type_mapping(profile.get("note_type_mapping"), allow_empty=True)
    property_names = profile.get("semantic_aliases", {}).get("note_type", [])
    values = set()
    for name in property_names:
        value = (frontmatter or {}).get(name)
        if isinstance(value, str) and value.strip():
            values.add(value.strip().casefold())
    normalized_tags = {
        str(tag).strip().lstrip("#").casefold()
        for tag in tags
        if isinstance(tag, str) and tag.strip()
    }
    folders = {
        part.casefold()
        for part in Path(path).parent.parts
        if part not in {".", ""}
    }
    for basis in mapping["precedence"]:
        for entry in mapping["types"]:
            aliases = {
                "property": {item.casefold() for item in entry["property_values"]},
                "tag": {item.casefold() for item in entry["exact_tags"]},
                "folder": {item.casefold() for item in entry["folders"]},
            }[basis]
            candidates = {"property": values, "tag": normalized_tags, "folder": folders}[basis]
            match = sorted(aliases & candidates)
            if match:
                return {
                    "canonical_type": entry["canonical_type"],
                    "basis": basis,
                    "alias": match[0],
                }
    return None
