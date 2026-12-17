from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set

from . import KIT_VERSION
from .contracts import content_sha256, load_json
from .frontmatter import parse_frontmatter
from .knowledge_systems import (
    KnowledgePolicyError,
    human_protection_coverage,
    knowledge_policy_from_settings,
    normalize_relative_path,
    normalize_tag,
)
from .molecular import resolve_molecular_root


SETTINGS_PATH = "LLM Wiki Settings.md"
SETTINGS_SCHEMA_PATH = "Schema/librarian-settings.schema.json"
PATH_LIST_SETTINGS = {
    "garden_roots",
    "molecular_discovery_roots",
    "librarian_no_read_paths",
    "librarian_local_only_paths",
    "librarian_no_write_paths",
    "librarian_human_authoring_paths",
}
TAG_LIST_SETTINGS = {
    "garden_tags",
    "molecular_tags",
    "librarian_local_only_tags",
    "librarian_no_write_tags",
}


class SettingsValidationError(ValueError):
    pass


class StaleSettingsError(SettingsValidationError):
    pass


OPTIONAL_EMPTY_SETTINGS = {
    "garden_creation_root",
    "garden_home",
    "molecular_creation_root",
}


def _schema(root: Path) -> Dict[str, Any]:
    return load_json(root / SETTINGS_SCHEMA_PATH)


def _runtime_schema() -> Dict[str, Any]:
    """Return the schema shipped beside the running librarian code.

    In a normal kit this is the same file as ``_schema(root)``. Keeping the
    comparison explicit lets the Rail explain a partially upgraded vault
    instead of rendering empty controls or sending settings it cannot accept.
    """

    runtime_root = Path(__file__).resolve().parents[2]
    return load_json(runtime_root / SETTINGS_SCHEMA_PATH)


def settings_compatibility(root: Path) -> Dict[str, Any]:
    vault_schema = _schema(root)
    runtime_schema = _runtime_schema()
    vault_keys = set(vault_schema.get("properties", {}))
    runtime_keys = set(runtime_schema.get("properties", {}))
    missing = sorted(runtime_keys - vault_keys)
    extra = sorted(vault_keys - runtime_keys)
    compatible = not missing and not extra
    return {
        "compatible": compatible,
        "kit_version": KIT_VERSION,
        "missing_settings": missing,
        "extra_settings": extra,
        "message": (
            "Rail and vault settings are compatible."
            if compatible
            else (
                "This vault has older or mismatched kit-owned settings files. "
                "Supported controls remain usable; update the kit-owned Schema "
                "and Rail files to unlock every presentation option."
            )
        ),
    }


def _settings_report(
    schema: Dict[str, Any],
    frontmatter: Dict[str, Any],
    *,
    exists: bool,
) -> Dict[str, Any]:
    allowed = schema["properties"]
    values: Dict[str, Any] = {}
    ignored: Dict[str, Any] = {}
    issues = []
    for key in schema.get("required", []):
        if key not in frontmatter:
            issues.append(f"required setting missing: {key}")
    for key, value in frontmatter.items():
        definition = allowed.get(key)
        if definition is None:
            ignored[key] = value
            issues.append(f"unknown setting ignored: {key}")
            continue
        reference = definition.get("$ref")
        if reference and reference.startswith("#/$defs/"):
            definition = schema.get("$defs", {}).get(
                reference.rsplit("/", 1)[-1], {}
            )
        expected = definition.get("const")
        choices = definition.get("enum")
        value_type = definition.get("type")
        if expected is not None and value != expected:
            ignored[key] = value
            issues.append(
                f"invalid {key} ignored: expected {expected!r}"
            )
            continue
        if choices is not None and value not in choices:
            ignored[key] = value
            issues.append(
                f"invalid {key} ignored: choose one of {', '.join(choices)}"
            )
            continue
        if value_type == "string" and not isinstance(value, str):
            ignored[key] = value
            issues.append(f"invalid {key} ignored: expected text")
            continue
        if value_type == "array":
            item_definition = definition.get("items", {})
            if not isinstance(value, list):
                ignored[key] = value
                issues.append(f"invalid {key} ignored: expected a list")
                continue
            if any(
                item_definition.get("type") == "string"
                and (not isinstance(item, str) or not item.strip())
                for item in value
            ):
                ignored[key] = value
                issues.append(
                    f"invalid {key} ignored: list items must be text"
                )
                continue
            if definition.get("uniqueItems") and len(value) != len(
                set(value)
            ):
                ignored[key] = value
                issues.append(f"invalid {key} ignored: remove duplicates")
                continue
            if len(value) > definition.get("maxItems", len(value)):
                ignored[key] = value
                issues.append(f"invalid {key} ignored: too many items")
                continue
            try:
                if key in PATH_LIST_SETTINGS:
                    for item in value:
                        normalize_relative_path(item, allow_root=key != "librarian_human_authoring_paths")
                if key in TAG_LIST_SETTINGS:
                    for item in value:
                        normalize_tag(item)
            except KnowledgePolicyError as exc:
                ignored[key] = value
                issues.append(f"invalid {key} ignored: {exc}")
                continue
        minimum_length = definition.get("minLength")
        maximum_length = definition.get("maxLength")
        if (
            isinstance(value, str)
            and minimum_length is not None
            and len(value.strip()) < minimum_length
        ):
            ignored[key] = value
            issues.append(
                f"invalid {key} ignored: enter at least {minimum_length} character(s)"
            )
            continue
        if (
            isinstance(value, str)
            and maximum_length is not None
            and len(value) > maximum_length
        ):
            ignored[key] = value
            issues.append(
                f"invalid {key} ignored: use at most {maximum_length} characters"
            )
            continue
        pattern = definition.get("pattern")
        if pattern and isinstance(value, str) and re.fullmatch(pattern, value) is None:
            ignored[key] = value
            issues.append(f"invalid {key} ignored: expected {pattern}")
            continue
        if key in {
            "molecular_zettelkasten_root",
            "molecular_creation_root",
            "garden_creation_root",
            "garden_home",
        }:
            if key == "molecular_zettelkasten_root" and value == "inherit":
                values[key] = value
                continue
            try:
                normalized = normalize_relative_path(value)
                if normalized.split("/", 1)[0] in {"Raw", "Review"}:
                    raise KnowledgePolicyError(
                        "Raw and Review are governed system folders"
                    )
            except KnowledgePolicyError as exc:
                ignored[key] = value
                issues.append(f"invalid {key} ignored: {exc}")
                continue
        values[key] = value
    return {
        "path": SETTINGS_PATH,
        "exists": exists,
        "valid": not issues,
        "values": values,
        "ignored": ignored,
        "issues": issues,
        "inherits_baseline": all(
            value
            == {
                "settings_version": "1.0.0",
                "review_surface": "obsidian",
                "automation_preference": "manual",
                "memory_knowledge_projections": "inherit",
                "wiki_system": "on",
                "garden_system": "off",
                "molecular_zettelkasten": "off",
                "molecular_zettelkasten_root": "inherit",
                "molecular_agent_proposals": "review",
                "rail_app_name": "Agentic Librarian",
                "rail_default_view": "studio",
                "rail_theme": "system",
                "rail_font": "system",
                "rail_width": "focused",
                "rail_text_size": "standard",
                "rail_density": "comfortable",
                "rail_contrast": "standard",
                "rail_motion": "system",
                "rail_transparency": "standard",
                "rail_diff_view": "side-by-side",
                "rail_provenance_style": "tint-and-label",
                "rail_action_palette": "balanced",
                "rail_ai_color": "#9b8be8",
                "rail_human_color": "#52b7ad",
                "rail_mixed_color": "#c9a75a",
                "rail_approve_color": "#d8ad4b",
                "rail_revise_color": "#6f9fd1",
                "rail_defer_color": "#8b929c",
                "rail_reject_color": "#cf7676",
                "obsidian_open_mode": "split",
            }.get(key, "inherit")
            for key, value in values.items()
        ),
    }


def settings_report(root: Path) -> Dict[str, Any]:
    path = root / SETTINGS_PATH
    schema = _schema(root)
    if not path.is_file():
        return {
            "path": SETTINGS_PATH,
            "exists": False,
            "valid": True,
            "values": {},
            "ignored": {},
            "issues": [],
            "inherits_baseline": True,
        }
    frontmatter, _ = parse_frontmatter(path.read_text(encoding="utf-8"))
    return _settings_report(schema, frontmatter, exists=True)


def load_effective_policy(
    root: Path,
    base_policy: Optional[Dict[str, Any]] = None,
    *,
    settings_values: Optional[Dict[str, Any]] = None,
    settings_report_override: Optional[Dict[str, Any]] = None,
    locations_override=None,
) -> Dict[str, Any]:
    policy = deepcopy(
        base_policy
        if base_policy is not None
        else load_json(root / "Schema" / "librarian-policy.json")
    )
    report = settings_report_override or settings_report(root)
    values = (
        dict(settings_values)
        if settings_values is not None
        else report["values"]
    )
    promotion_mode = values.get("promotion_mode", "inherit")
    if promotion_mode != "inherit":
        policy["mode"] = promotion_mode
    git_checkpoints = values.get("git_checkpoints", "inherit")
    if git_checkpoints != "inherit":
        policy.setdefault("git", {})["enabled"] = (
            git_checkpoints == "enabled"
        )
    memory_mode = values.get("memory_mode", "inherit")
    if memory_mode != "inherit":
        policy.setdefault("memory", {})["enabled"] = memory_mode != "off"
        policy["memory"]["preferred_mode"] = memory_mode
    knowledge_projections = values.get("memory_knowledge_projections", "inherit")
    if knowledge_projections != "inherit":
        policy.setdefault("memory_knowledge_projections", {})["enabled"] = (
            knowledge_projections == "on"
        )
    external = values.get("external_model_processing", "inherit")
    if external != "inherit":
        policy.setdefault("privacy", {})[
            "external_model_processing"
        ] = external
    text_egress = values.get("memory_text_egress", "inherit")
    if text_egress != "inherit":
        policy.setdefault("privacy", {})["memory_text_egress"] = text_egress
    molecular = policy.setdefault(
        "molecular_zettelkasten",
        {
            "enabled": False,
            "root": "Wiki/Molecular-Zettelkasten",
            "agent_proposals": "review",
        },
    )
    molecular["enabled"] = (
        values.get("molecular_zettelkasten", "off") == "on"
    )
    configured_root = values.get(
        "molecular_zettelkasten_root",
        "inherit",
    )
    root_info = resolve_molecular_root(root, configured_root)
    molecular["root"] = root_info["root"]
    molecular["root_ambiguous"] = root_info["ambiguous"]
    molecular["discovered_roots"] = root_info["discovered"]
    molecular["agent_proposals"] = values.get(
        "molecular_agent_proposals",
        "review",
    )
    policy["user_settings"] = {
        "agent_access_mode": values.get("agent_access_mode", "standard"),
        "review_surface": values.get("review_surface", "obsidian"),
        "automation_preference": values.get(
            "automation_preference", "manual"
        ),
        "memory_mode": memory_mode,
        "memory_knowledge_projections": knowledge_projections,
        "wiki_system": values.get("wiki_system", "on"),
        "garden_system": values.get("garden_system", "off"),
        "garden_setup_choice": values.get("garden_setup_choice","unset"),
        "molecular_setup_choice": values.get("molecular_setup_choice","unset"),
        "garden_home": values.get("garden_home"),
        "molecular_zettelkasten": (
            "on" if molecular["enabled"] else "off"
        ),
        "settings_valid": report["valid"],
        "settings_issues": report["issues"],
        "rail_app_name": values.get("rail_app_name", "Agentic Librarian"),
        "rail_default_view": values.get("rail_default_view", "studio"),
        "rail_theme": values.get("rail_theme", "system"),
        "rail_font": values.get("rail_font", "system"),
        "rail_width": values.get("rail_width", "focused"),
        "rail_text_size": values.get("rail_text_size", "standard"),
        "rail_density": values.get("rail_density", "comfortable"),
        "rail_contrast": values.get("rail_contrast", "standard"),
        "rail_motion": values.get("rail_motion", "system"),
        "rail_transparency": values.get("rail_transparency", "standard"),
        "rail_diff_view": values.get("rail_diff_view", "side-by-side"),
        "rail_provenance_style": values.get(
            "rail_provenance_style", "tint-and-label"
        ),
        "rail_action_palette": values.get(
            "rail_action_palette", "balanced"
        ),
        "rail_ai_color": values.get("rail_ai_color", "#9b8be8"),
        "rail_human_color": values.get("rail_human_color", "#52b7ad"),
        "rail_mixed_color": values.get("rail_mixed_color", "#c9a75a"),
        "rail_approve_color": values.get("rail_approve_color", "#d8ad4b"),
        "rail_revise_color": values.get("rail_revise_color", "#6f9fd1"),
        "rail_defer_color": values.get("rail_defer_color", "#8b929c"),
        "rail_reject_color": values.get("rail_reject_color", "#cf7676"),
        "obsidian_open_mode": values.get("obsidian_open_mode", "split"),
    }
    registration_issue = None
    try:
        from .adoption import AdoptionError, adoption_registry

        registrations = adoption_registry(root)["registrations"]
        registered_collections = [
            item["collection"] for item in registrations
        ]
    except (OSError, KeyError, ValueError, AdoptionError) as exc:
        registered_collections = []
        registration_issue = "adoption registry ignored: " + str(exc)
    try:
        knowledge_systems = knowledge_policy_from_settings(
            policy,
            values,
            registered_collections=registered_collections,
        )
        configuration = {
            "valid": registration_issue is None,
            "issue": registration_issue,
            "registered_collection_count": len(registered_collections),
        }
        coverage = human_protection_coverage(knowledge_systems)
        configuration["human_protection_coverage"] = coverage
        if not coverage["valid"]:
            configuration["valid"] = False
            configuration["issue"] = coverage["issue"]
    except KnowledgePolicyError as exc:
        # Keep the managed Wiki usable while refusing invalid optional
        # connections. Retain explicit protection/inventory settings in this
        # fallback; dropping them could expose nested human notes to Wiki writes.
        fallback_policy = deepcopy(policy)
        fallback_policy["molecular_zettelkasten"]["enabled"] = False
        knowledge_systems = knowledge_policy_from_settings(
            fallback_policy, {**values, "wiki_system": "on", "garden_system": "off"},
        )
        configuration = {
            "valid": False,
            "issue": str(exc),
            "registered_collection_count": len(registered_collections),
            "human_protection_coverage": human_protection_coverage(knowledge_systems),
        }
    from .locations import resolve_locations
    from .knowledge_systems import compile_knowledge_policy
    locations = locations_override or resolve_locations(root)
    if locations.library_relative != ".":
        projected = deepcopy(knowledge_systems)
        projected.pop("policy_hash", None)
        projected.pop("overlap_resolution", None)
        for collection in projected["collections"]:
            if collection["knowledge_system"] == "wiki":
                collection["discovery_roots"] = [locations.note_relative(p) for p in collection["discovery_roots"]]
                for key in ("creation_root", "authorship_root"):
                    if key in collection:
                        collection[key] = locations.note_relative(collection[key])
        for rule in projected["protections"]:
            rule["roots"] = [locations.note_relative(p) if p != "." else p for p in rule["roots"]]
        projected["human_authorship"]["paths"] = [locations.note_relative(p) for p in projected["human_authorship"]["paths"]]
        knowledge_systems = compile_knowledge_policy(projected)
        configuration["human_protection_coverage"] = human_protection_coverage(knowledge_systems)
    from .isolation import isolation_status
    policy["agent_access"] = isolation_status(root) if locations_override is None else {"requested_mode": values.get("agent_access_mode","standard"), "status":"setup_required" if values.get("agent_access_mode")=="library_only" else "standard", "runtime_protection_verified":False}
    if values.get("agent_access_mode") == "library_only" or locations.library_only:
        policy["memory"]["enabled"] = False
        policy["privacy"]["memory_text_egress"] = "forbid"
        configuration["library_only"] = True
    policy["knowledge_systems"] = knowledge_systems
    policy["knowledge_systems_configuration"] = configuration
    return policy


def settings_document(root: Path) -> Dict[str, Any]:
    path = root / SETTINGS_PATH
    schema = _schema(root)
    runtime_schema = _runtime_schema()
    compatibility = settings_compatibility(root)
    report = settings_report(root)
    effective = load_effective_policy(root)
    current_sha256 = (
        content_sha256(path.read_bytes()) if path.is_file() else None
    )
    return {
        "path": SETTINGS_PATH,
        "sha256": current_sha256,
        "valid": report["valid"],
        "issues": report["issues"],
        "values": report["values"],
        "options": {
            key: definition.get("enum")
            for key, definition in runtime_schema["properties"].items()
            if definition.get("enum")
        },
        "component_setup": _component_setup_status(root,report["values"],effective),
        "supported_settings": sorted(schema["properties"]),
        "compatibility": compatibility,
        "agent_access": effective["agent_access"],
        "effective": {
            "promotion_mode": effective["mode"],
            "review_surface": effective["user_settings"][
                "review_surface"
            ],
            "automation_preference": effective["user_settings"][
                "automation_preference"
            ],
            "git_checkpoints": (
                "enabled"
                if effective.get("git", {}).get("enabled")
                else "disabled"
            ),
            "memory_mode": effective["user_settings"]["memory_mode"],
            "memory_knowledge_projections": effective["user_settings"]["memory_knowledge_projections"],
            "external_model_processing": effective.get(
                "privacy",
                {},
            ).get("external_model_processing"),
            "memory_text_egress": effective.get("privacy", {}).get(
                "memory_text_egress"
            ),
            "wiki_system": effective["user_settings"]["wiki_system"],
            "garden_system": effective["user_settings"]["garden_system"],
            "garden_home": effective["user_settings"].get("garden_home"),
            "molecular_zettelkasten": (
                "on"
                if effective["molecular_zettelkasten"]["enabled"]
                else "off"
            ),
            "molecular_zettelkasten_root": effective[
                "molecular_zettelkasten"
            ]["root"],
            "molecular_agent_proposals": effective[
                "molecular_zettelkasten"
            ]["agent_proposals"],
            "rail_app_name": effective["user_settings"]["rail_app_name"],
            "rail_default_view": effective["user_settings"]["rail_default_view"],
            "rail_theme": effective["user_settings"]["rail_theme"],
            "rail_font": effective["user_settings"]["rail_font"],
            "rail_width": effective["user_settings"]["rail_width"],
            "rail_text_size": effective["user_settings"]["rail_text_size"],
            "rail_density": effective["user_settings"]["rail_density"],
            "rail_contrast": effective["user_settings"]["rail_contrast"],
            "rail_motion": effective["user_settings"]["rail_motion"],
            "rail_transparency": effective["user_settings"]["rail_transparency"],
            "rail_diff_view": effective["user_settings"]["rail_diff_view"],
            "rail_provenance_style": effective["user_settings"]["rail_provenance_style"],
            "rail_action_palette": effective["user_settings"]["rail_action_palette"],
            "rail_ai_color": effective["user_settings"]["rail_ai_color"],
            "rail_human_color": effective["user_settings"]["rail_human_color"],
            "rail_mixed_color": effective["user_settings"]["rail_mixed_color"],
            "rail_approve_color": effective["user_settings"]["rail_approve_color"],
            "rail_revise_color": effective["user_settings"]["rail_revise_color"],
            "rail_defer_color": effective["user_settings"]["rail_defer_color"],
            "rail_reject_color": effective["user_settings"]["rail_reject_color"],
            "obsidian_open_mode": effective["user_settings"]["obsidian_open_mode"],
            "knowledge_policy_hash": effective["knowledge_systems"][
                "policy_hash"
            ],
            "knowledge_systems_valid": effective[
                "knowledge_systems_configuration"
            ]["valid"],
        },
        "knowledge_systems": {
            "policy_hash": effective["knowledge_systems"]["policy_hash"],
            "configuration": effective["knowledge_systems_configuration"],
            "collections": effective["knowledge_systems"]["collections"],
            "protections": effective["knowledge_systems"]["protections"],
        },
    }


def _settings_comment_suffix(line: str) -> str:
    for match in re.finditer(r"\s+#", line):
        prefix = line[: match.start()]
        if prefix.count('"') % 2 == 0 and prefix.count("'") % 2 == 0:
            return line[match.start():]
    return ""


def _updated_settings_content(
    current: str,
    schema: Dict[str, Any],
    updates: Dict[str, Any],
    removals: Optional[Set[str]] = None,
) -> str:
    """Apply explicit setting changes without rewriting member content.

    Settings is a user-owned Markdown document.  The parser deliberately
    ignores unknown frontmatter, but an update to a supported setting must not
    thereby discard that member-owned metadata or reformat the document body.
    Replace only the matching top-level scalar or list block and append an
    explicitly supplied missing setting in schema order.
    """

    opening = re.match(r"^---(?P<newline>\r?\n)", current)
    if opening is None:
        raise SettingsValidationError("settings frontmatter is missing")
    newline = opening.group("newline")
    marker = newline + "---" + newline
    closing = current.find(marker, opening.end())
    if closing < 0:
        raise SettingsValidationError("settings frontmatter is not closed")

    frontmatter = current[opening.end():closing]
    suffix = current[closing:]
    lines = frontmatter.splitlines(keepends=True)
    occurrences = {key: 0 for key in schema["properties"]}
    for line in lines:
        for key in schema["properties"]:
            if re.match(rf"^{re.escape(key)}\s*:", line):
                occurrences[key] += 1
    duplicates = sorted(
        key for key, count in occurrences.items() if count > 1
    )
    if duplicates:
        raise SettingsValidationError(
            "duplicate supported settings rejected: "
            + ", ".join(duplicates)
        )
    removals = set(removals or set())
    if not updates and not removals:
        return current

    def line_ending(line: str) -> str:
        if line.endswith("\r\n"):
            return "\r\n"
        if line.endswith("\n"):
            return "\n"
        return ""

    def render_block(
        key: str,
        value: Any,
        comment: str = "",
        final_ending: str = "",
    ) -> str:
        if not isinstance(value, list):
            return (
                f"{key}: "
                + json.dumps(value, ensure_ascii=False)
                + comment
                + final_ending
            )
        if not value:
            return f"{key}: []{comment}{final_ending}"
        result = [f"{key}:{comment}{newline}"]
        for index, item in enumerate(value):
            ending = final_ending if index == len(value) - 1 else newline
            result.append(
                "  - " + json.dumps(item, ensure_ascii=False) + ending
            )
        return "".join(result)

    replaced_keys = set()
    rendered = []
    index = 0
    while index < len(lines):
        line = lines[index]
        matched_key = next(
            (
                key
                for key in schema["properties"]
                if (key in updates or key in removals)
                and re.match(rf"^{re.escape(key)}\s*:", line)
            ),
            None,
        )
        if matched_key is None:
            rendered.append(line)
            index += 1
            continue
        ending = line_ending(line)
        without_ending = line[: -len(ending)] if ending else line
        comment = _settings_comment_suffix(without_ending)
        final_ending = ending
        next_index = index + 1
        if matched_key in removals:
            while next_index < len(lines) and lines[next_index].startswith(
                (" ", "\t")
            ):
                next_index += 1
            index = next_index
            continue
        if isinstance(updates[matched_key], list):
            preserved_comments = []
            while next_index < len(lines) and lines[next_index].startswith(
                (" ", "\t")
            ):
                child = lines[next_index]
                final_ending = line_ending(child)
                if child.lstrip().startswith("#"):
                    preserved_comments.append(child)
                next_index += 1
            rendered.append(
                render_block(
                    matched_key,
                    updates[matched_key],
                    comment,
                    final_ending,
                )
            )
            rendered.extend(preserved_comments)
        else:
            rendered.append(
                render_block(
                    matched_key,
                    updates[matched_key],
                    comment,
                    final_ending,
                )
            )
        replaced_keys.add(matched_key)
        index = next_index

    pending = set(updates) - replaced_keys
    if pending:
        addition = newline.join(
            render_block(key, updates[key])
            for key in schema["properties"]
            if key in pending
        )
        rendered_frontmatter = "".join(rendered)
        separator = (
            ""
            if not rendered_frontmatter
            or rendered_frontmatter.endswith(("\n", "\r"))
            else newline
        )
        frontmatter = rendered_frontmatter + separator + addition
    else:
        frontmatter = "".join(rendered)
    return "---" + newline + frontmatter + suffix


def prepare_settings_update(
    root: Path,
    updates: Dict[str, Any],
    expected_sha256: Optional[str],
    unset_keys: Optional[List[str]] = None,
) -> Dict[str, Any]:
    if not isinstance(updates, dict):
        raise SettingsValidationError("settings values must be an object")
    updates = dict(updates)
    path = root / SETTINGS_PATH
    if not path.is_file():
        raise SettingsValidationError(
            f"{SETTINGS_PATH} is missing"
        )
    try:
        current = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SettingsValidationError(
            "settings must be valid UTF-8"
        ) from exc
    current_sha256 = content_sha256(current.encode("utf-8"))
    if expected_sha256 != current_sha256:
        raise StaleSettingsError(
            "Settings changed after this drawer was opened; refresh first"
        )
    schema = _schema(root)
    allowed = set(schema["properties"])
    required = set(schema.get("required", []))
    unknown = sorted(set(updates) - allowed)
    if unknown:
        raise SettingsValidationError(
            "unknown settings rejected: " + ", ".join(unknown)
        )
    if unset_keys is None:
        unset_keys = []
    if (
        not isinstance(unset_keys, list)
        or any(not isinstance(key, str) for key in unset_keys)
        or len(set(unset_keys)) != len(unset_keys)
    ):
        raise SettingsValidationError(
            "unset settings must be a unique string list"
        )
    unset = set(unset_keys)
    for key in OPTIONAL_EMPTY_SETTINGS:
        if updates.get(key) == "":
            updates.pop(key)
            unset.add(key)
    unknown_unset = sorted(unset - allowed)
    if unknown_unset:
        raise SettingsValidationError(
            "unknown settings rejected: " + ", ".join(unknown_unset)
        )
    required_unset = sorted(unset & required)
    if required_unset:
        raise SettingsValidationError(
            "required settings cannot be unset: "
            + ", ".join(required_unset)
        )
    overlap = sorted(set(updates) & unset)
    if overlap:
        raise SettingsValidationError(
            "settings cannot be updated and unset together: "
            + ", ".join(overlap)
        )
    current_frontmatter, _ = parse_frontmatter(current)
    proposed = dict(current_frontmatter)
    for key in unset:
        proposed.pop(key, None)
    proposed.update(updates)
    report = _settings_report(schema, proposed, exists=True)
    missing_required = sorted(key for key in required if key not in proposed)
    if missing_required:
        raise SettingsValidationError(
            "required settings missing: " + ", ".join(missing_required)
        )
    invalid_supported = sorted(
        key for key in report["ignored"] if key in allowed
    )
    if invalid_supported:
        raise SettingsValidationError(
            "invalid settings rejected: " + ", ".join(invalid_supported)
        )
    changed_updates = {
        key: value
        for key, value in updates.items()
        if current_frontmatter.get(key) != value
    }
    changed_removals = unset & set(current_frontmatter)
    content = _updated_settings_content(
        current,
        schema,
        changed_updates,
        changed_removals,
    )
    effective = load_effective_policy(
        root,
        settings_values=report["values"],
        settings_report_override=report,
    )
    if not effective["knowledge_systems_configuration"]["valid"]:
        raise SettingsValidationError(
            "invalid knowledge-system settings rejected: "
            + str(effective["knowledge_systems_configuration"]["issue"])
        )
    return {
        "content": content,
        "sha256": content_sha256(content.encode("utf-8")),
        "base_sha256": current_sha256,
        "changed": content != current,
        "report": report,
        "effective_policy": effective,
    }

def _component_setup_status(root,values,effective):
    from .locations import resolve_locations
    locations=resolve_locations(root);root=locations.library_root;result={}
    for name in ('garden','molecular'):
        path=root/'.wanderloots-llm-wiki/durable/component-setup'/f'{name}.json'
        from .organization import _policy_denial
        relative=path.relative_to(locations.vault_root).as_posix()
        installed=load_json(path) if path.is_file() and not _policy_denial(effective,relative) else {}
        result[name]={'choice':values.get(name+'_setup_choice','unset'),'location':locations.components.get(name),'installed_version':installed.get('installed_version'),'ownership':installed.get('ownership'),'template_folder':installed.get('template_folder'),'enabled':effective['user_settings'].get('garden_system' if name=='garden' else 'molecular_zettelkasten')=='on','create_available':name=='garden' and garden_starter_available(root,effective)}
    return result


def garden_starter_available(root, policy):
    """Offer Create only for a declared local payload; never infer installation."""
    from .locations import resolve_locations, contained, LocationError
    from .organization import _policy_denial
    locations=resolve_locations(root)
    manifest_rel='Schema/kit-manifests/v2.json'
    payload_rel='.wanderloots-products/components/digital-garden-v1/kit-manifest.json'
    for relative in (manifest_rel,payload_rel):
        coordinate=relative if locations.library_relative=='.' else locations.library_relative+'/'+relative
        if _policy_denial(policy,coordinate):return False
    try:
        manifest=load_json(contained(locations.library_root,manifest_rel))
        if 'components' in manifest and not any(item.get('product_id')=='digital-garden-v1' for item in manifest['components']):return False
        return contained(locations.library_root,payload_rel).is_file()
    except (OSError,ValueError,TypeError,AttributeError,LocationError):return False
