from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from . import (
    KIT_VERSION,
    POLICY_VERSION,
    PROTOCOL_VERSION,
    SCHEMA_VERSION,
    SEMANTIC_CONTRACT_VERSION,
)
from .contracts import content_sha256, load_json, protocol_fields, require_fields
from .frontmatter import frontmatter_structure_issues, parse_frontmatter
from .knowledge_systems import (
    TagMetadataError,
    evaluate_vault_access,
    frontmatter_tags,
    model_egress_evidence,
    read_frontmatter_tags,
)
from .molecular import (
    template_ref as molecular_template_ref,
    validate_molecular_proposal,
)
from .paths import review_cases_root
from .storage import UnsafePathError, resolve_relative
from .sources import normalized_body
from .settings import load_effective_policy
from .templates import (
    ALLOWED_WIKI_TAGS,
    SEMANTIC_NOTE_TYPES,
    expected_type_for_target,
    headings as template_headings,
    structure_issues,
    template_contract_for_page,
    template_ref_for_note_type,
    template_ref_for_target,
)
from .transactions import file_sha256


REQUIRED_NOTE_FIELDS = {
    "type",
    "tags",
    "topics",
    "status",
    "created",
    "updated",
    "sources",
    "source_count",
    "origin",
    "generated",
    "verified",
}
ALLOWED_ORIGINS = {"external", "human", "ai", "mixed"}
AUTOMATIC_HOLD_CODES = {
    "CONFLICT_DETECTED",
    "EVIDENCE_STATUS_CHANGED",
    "SOURCE_DRIFT",
    "PROMPT_INJECTION_DETECTED",
    "RESTRICTED_SOURCE",
    "DESTRUCTIVE_CHANGE",
    "TARGET_REVISION_CHANGED",
    "POLICY_SCOPE_EXCEEDED",
    "INVALID_METADATA",
    "SOURCE_NOT_FOUND",
    "REVIEW_REQUIRED",
    "POSSIBLE_PAGE_OVERLAP",
    "UNCERTAINTY_REVIEW_REQUIRED",
}

EPISTEMIC_OUTCOMES = {
    "supported",
    "supported_with_scope",
    "needs_review",
    "abstain",
}
RESOLUTION_ACTIONS = {
    "use_allowed_context",
    "request_source",
    "request_human_decision",
    "cannot_resolve",
}
UNCERTAINTY_CATEGORIES = {
    "evidence_gap",
    "ambiguity",
    "temporal",
    "scope",
    "terminology",
    "source_quality",
    "other",
}

SEMANTIC_CONTRADICTION_CHOICES = [
    "keep_both",
    "prefer_claim_a",
    "prefer_claim_b",
    "not_a_contradiction",
    "decide_later",
]
BATCH_SOURCE_STATUSES = {
    "supports_page",
    "duplicate",
    "deferred",
    "out_of_scope",
}
KNOWLEDGE_CANDIDATE_TYPES = {
    "concept",
    "entity",
    "topic",
    "relationship",
    "synthesis",
}
KNOWLEDGE_CANDIDATE_SIGNIFICANCE = {
    "central_to_source",
    "recurring_across_sources",
}
KNOWLEDGE_CANDIDATE_DISPOSITIONS = {
    "proposed_page",
    "covered_by_page",
    "deferred",
}


class SemanticBatchValidationError(ValueError):
    """Carry every independently repairable batch-structure error at once."""

    def __init__(self, validation_errors: List[Dict[str, str]]) -> None:
        self.validation_errors = validation_errors
        super().__init__(
            "; ".join(error["message"] for error in validation_errors)
        )


def validate_semantic_structure(
    semantic: Dict[str, Any],
    assignment: Dict[str, Any],
) -> None:
    """Report independent top-level transport mistakes in one repair pass."""

    errors: List[Dict[str, str]] = []

    def issue(path: str, message: str) -> None:
        errors.append({"path": path, "message": message})

    outcome = semantic.get("epistemic_outcome")
    if outcome not in EPISTEMIC_OUTCOMES:
        issue(
            "$.epistemic_outcome",
            "epistemic_outcome must be supported, supported_with_scope, "
            "needs_review, or abstain",
        )
    scope_limits = semantic.get("scope_limits")
    valid_scope = (
        isinstance(scope_limits, list)
        and all(isinstance(item, str) and item.strip() for item in scope_limits)
        and len(scope_limits) == len(set(scope_limits))
    )
    if not valid_scope:
        issue("$.scope_limits", "scope_limits must be unique non-empty strings")
    elif outcome == "supported_with_scope" and not scope_limits:
        issue(
            "$.scope_limits",
            "supported_with_scope requires at least one scope limit",
        )
    elif outcome != "supported_with_scope" and scope_limits:
        issue(
            "$.scope_limits",
            "scope_limits must be empty unless outcome is supported_with_scope",
        )

    if assignment.get("builder_mode") in {
        "semantic_page_plan",
        "semantic_batch_plan",
    } and semantic.get("disposition") not in {"propose_pages", "no_page"}:
        issue(
            "$.disposition",
            "disposition must be propose_pages or no_page",
        )

    decisions = semantic.get("context_decisions")
    if not isinstance(decisions, list):
        issue("$.context_decisions", "context_decisions must be an array")
    else:
        for index, decision in enumerate(decisions):
            path = f"$.context_decisions[{index}]"
            if not isinstance(decision, dict):
                issue(path, "context decision must be an object")
                continue
            if decision.get("decision") not in {"used", "relate", "declined"}:
                issue(
                    path + ".decision",
                    "decision must be used, relate, or declined",
                )
            if not isinstance(decision.get("rationale"), str) or not str(
                decision.get("rationale")
            ).strip():
                issue(path + ".rationale", "context decision needs a rationale")

    uncertainties = semantic.get("uncertainties")
    if not isinstance(uncertainties, list):
        issue("$.uncertainties", "uncertainties must be an array")
    else:
        for index, uncertainty in enumerate(uncertainties):
            if not isinstance(uncertainty, dict):
                issue(
                    f"$.uncertainties[{index}]",
                    "uncertainty must use the typed uncertainty object",
                )

    if assignment.get("builder_mode") == "semantic_batch_plan":
        candidates = semantic.get("knowledge_candidates")
        if isinstance(candidates, list):
            for index, candidate in enumerate(candidates):
                if not isinstance(candidate, dict):
                    continue
                disposition = candidate.get("disposition")
                page_title = candidate.get("page_title")
                if disposition == "deferred" and page_title is not None:
                    issue(
                        f"$.knowledge_candidates[{index}].page_title",
                        "omit page_title for a deferred candidate",
                    )
                if disposition in {"proposed_page", "covered_by_page"} and (
                    not isinstance(page_title, str) or not page_title.strip()
                ):
                    issue(
                        f"$.knowledge_candidates[{index}].page_title",
                        "page_title is required for proposed or covered candidates",
                    )

            candidates_by_label = {
                str(candidate.get("label") or "").strip().casefold(): (
                    index,
                    candidate,
                )
                for index, candidate in enumerate(candidates)
                if isinstance(candidate, dict)
            }
            for required in assignment.get("required_entity_candidates", []):
                if not isinstance(required, dict):
                    continue
                required_label = str(required.get("label") or "").strip()
                match = candidates_by_label.get(required_label.casefold())
                if match is None:
                    issue(
                        "$.knowledge_candidates",
                        f"add an entity candidate accounting for {required_label!r}",
                    )
                    continue
                index, candidate = match
                path = f"$.knowledge_candidates[{index}]"
                if candidate.get("candidate_type") != "entity":
                    issue(
                        path + ".candidate_type",
                        f"{required_label!r} must use candidate_type entity",
                    )
                if candidate.get("significance") != "recurring_across_sources":
                    issue(
                        path + ".significance",
                        f"{required_label!r} must use recurring_across_sources",
                    )
                missing_sources = sorted(
                    set(required.get("source_refs") or [])
                    - set(candidate.get("evidence_source_refs") or [])
                )
                if missing_sources:
                    issue(
                        path + ".evidence_source_refs",
                        f"{required_label!r} must include source refs {missing_sources}",
                    )
                missing_roles = sorted(
                    set(required.get("roles") or [])
                    - set(candidate.get("attribution_roles") or [])
                )
                if missing_roles:
                    issue(
                        path + ".attribution_roles",
                        f"{required_label!r} must include attribution roles {missing_roles}",
                    )
                required_kind = str(
                    required.get("entity_kind_hint") or ""
                ).strip()
                if required_kind and candidate.get("entity_kind") != required_kind:
                    issue(
                        path + ".entity_kind",
                        f"{required_label!r} must use entity_kind {required_kind!r}",
                    )

    if errors:
        raise SemanticBatchValidationError(errors)
KNOWLEDGE_SHAPE_NOTE_TYPES = {
    "mechanism": {"concept"},
    "principle": {"concept"},
    "mental_model": {"concept"},
    "workflow": {"guide"},
    "method": {"guide"},
    "playbook": {"guide"},
    "pattern": {"concept", "guide"},
    "anti_pattern": {"concept", "guide"},
    "decision_framework": {"comparison", "guide"},
    "taxonomy": {"concept", "topic"},
}
ENTITY_KINDS = {
    "agent",
    "person",
    "organization",
    "project",
    "product",
    "tool",
    "model",
    "standard",
    "dataset",
    "place",
    "event",
    "work",
    "other",
    "unknown",
}
ATTRIBUTION_ROLES = {
    "author",
    "creator",
    "publisher",
    "channel",
    "maintainer",
    "organization",
}
SEMANTIC_IDENTITY_STOPWORDS = {
    "and",
    "agent",
    "agentic",
    "concept",
    "knowledge",
    "system",
    "the",
    "wiki",
    "with",
}

SEMANTIC_LINK_ALIAS_STOPWORDS = {
    "agent",
    "concept",
    "entity",
    "guide",
    "knowledge",
    "method",
    "model",
    "process",
    "project",
    "system",
    "tool",
    "topic",
}

SEMANTIC_LINK_PROTECTED = re.compile(
    r"(```[\s\S]*?```|`[^`\n]*`|\[\[[^\]]+\]\]|"
    r"\[[^\]]+\]\([^\)]+\)|https?://[^\s<>()]+)"
)


def clean_wikilink(value: str) -> str:
    value = value.strip()
    if value.startswith("[[") and value.endswith("]]"):
        value = value[2:-2]
    value = value.split("|", 1)[0].split("#", 1)[0].strip()
    if value.endswith(".md"):
        value = value[:-3]
    return value


def _wikilinks(content: str) -> set[str]:
    return {
        clean_wikilink(match.group(1))
        for match in re.finditer(r"\[\[([^\]]+)\]\]", content)
    }


def _visible_without_links(content: str) -> str:
    def visible(match: re.Match[str]) -> str:
        value = match.group(1)
        if "|" in value:
            return value.split("|", 1)[1]
        return Path(clean_wikilink(value)).name

    return re.sub(r"\[\[([^\]]+)\]\]", visible, content)


def _relationship_note_identity(root: Path, path: str) -> tuple[str, List[str]]:
    """Read only the human identity needed for bounded inline-link resolution."""

    target = resolve_relative(root, path)
    title = target.stem.replace("-", " ").strip()
    aliases: List[str] = []
    if target.is_file():
        frontmatter, body = parse_frontmatter(target.read_text(encoding="utf-8"))
        heading = re.search(r"(?m)^#\s+(.+?)\s*$", body)
        if heading:
            title = heading.group(1).strip()
        values = frontmatter.get("aliases", [])
        if isinstance(values, list):
            aliases.extend(
                str(value).strip()
                for value in values
                if isinstance(value, str) and value.strip()
            )
    return title, aliases


def _semantic_relationship_candidates(
    root: Path,
    page: Dict[str, Any],
    assignment: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Resolve only relationships already authorized by the semantic plan."""

    candidates: List[Dict[str, Any]] = []
    for path in page.get("related_paths", []):
        if not isinstance(path, str):
            continue
        title, aliases = _relationship_note_identity(root, path)
        candidates.append({
            "path": path,
            "title": title,
            "aliases": aliases,
            "required_inline": True,
        })
    batch_targets = assignment.get("batch_target_by_title", {})
    batch_pages = assignment.get("batch_page_by_title", {})
    for title in page.get("related_page_titles", []):
        if not isinstance(title, str) or title not in batch_targets:
            continue
        sibling = batch_pages.get(title, {})
        aliases = sibling.get("aliases", []) if isinstance(sibling, dict) else []
        if not isinstance(aliases, list):
            aliases = []
        existing_title = None
        existing_aliases: List[str] = []
        if sibling.get("action") == "update":
            existing_title, existing_aliases = _relationship_note_identity(
                root,
                batch_targets[title],
            )
        candidates.append({
            "path": batch_targets[title],
            "title": existing_title or title,
            "aliases": [
                str(alias).strip()
                for alias in [*aliases, *existing_aliases]
                if isinstance(alias, str) and alias.strip()
            ],
            "required_inline": True,
        })
    for path in page.get("topics", []):
        if not isinstance(path, str):
            continue
        title, aliases = _relationship_note_identity(root, path)
        candidates.append({
            "path": path,
            "title": title,
            "aliases": aliases,
            # Topic membership authorizes an explicit canonical topic link,
            # but does not turn a broad topical phrase into an automatic link.
            "allow_natural_alias": False,
            "required_inline": False,
        })
    unique: Dict[str, Dict[str, Any]] = {}
    for candidate in candidates:
        unique.setdefault(clean_wikilink(candidate["path"]), candidate)
    return list(unique.values())


def _relationship_alias_map(
    candidates: List[Dict[str, Any]],
) -> Dict[str, Dict[str, str]]:
    """Return aliases that resolve to exactly one bounded relationship."""

    by_alias: Dict[str, List[Dict[str, str]]] = {}
    for candidate in candidates:
        if candidate.get("allow_natural_alias") is False:
            continue
        path = clean_wikilink(candidate["path"])
        values = [candidate.get("title"), *candidate.get("aliases", [])]
        for value in values:
            alias = str(value or "").strip()
            if (
                len(alias) < 4
                or alias.casefold() in SEMANTIC_LINK_ALIAS_STOPWORDS
            ):
                continue
            record = {"path": path, "alias": alias}
            if record not in by_alias.setdefault(alias.casefold(), []):
                by_alias[alias.casefold()].append(record)
    return {
        alias: records[0]
        for alias, records in by_alias.items()
        if len({record["path"] for record in records}) == 1
    }


def _canonical_relationship_link(
    raw: str,
    candidates: List[Dict[str, Any]],
    alias_map: Dict[str, Dict[str, str]],
) -> tuple[str, Optional[str]]:
    """Canonicalize one existing bounded relationship link without guessing."""

    inner = raw[2:-2]
    target, separator, visible = inner.partition("|")
    cleaned = clean_wikilink(target)
    path_matches = {
        clean_wikilink(candidate["path"])
        for candidate in candidates
        if cleaned == clean_wikilink(candidate["path"])
    }
    if len(path_matches) == 1:
        path = next(iter(path_matches))
    else:
        resolved = alias_map.get(cleaned.casefold())
        if resolved:
            path = resolved["path"]
        else:
            # Short names such as Git are intentionally excluded from natural
            # prose auto-linking, but an explicit declared wikilink may still
            # resolve by one exact sibling title or source-supported alias.
            exact_identity_paths = {
                clean_wikilink(candidate["path"])
                for candidate in candidates
                if cleaned.casefold()
                in {
                    str(value or "").strip().casefold()
                    for value in [
                        candidate.get("title"),
                        *candidate.get("aliases", []),
                    ]
                    if str(value or "").strip()
                }
            }
            if len(exact_identity_paths) != 1:
                return raw, None
            path = next(iter(exact_identity_paths))
    label = visible.strip() if separator and visible.strip() else None
    if not label:
        matched = next(
            (
                candidate
                for candidate in candidates
                if clean_wikilink(candidate["path"]) == path
            ),
            None,
        )
        label = str((matched or {}).get("title") or Path(path).name)
    return f"[[{path}|{label}]]", path


def _normalize_relationship_markdown(
    markdown: str,
    candidates: List[Dict[str, Any]],
    alias_map: Dict[str, Dict[str, str]],
    linked_paths: set[str],
    validation_errors: List[Dict[str, str]],
    error_path: str,
) -> str:
    """Link a first clear mention of each declared relationship, at most once."""

    aliases = sorted(alias_map, key=lambda value: (-len(value), value))
    alias_pattern = (
        re.compile(
            r"(?<![\w])(" + "|".join(re.escape(alias) for alias in aliases) + r")(?![\w])",
            re.IGNORECASE,
        )
        if aliases
        else None
    )

    def prose(segment: str) -> str:
        if not alias_pattern:
            return segment

        def replace(match: re.Match[str]) -> str:
            record = alias_map[match.group(0).casefold()]
            path = record["path"]
            if path in linked_paths:
                return match.group(0)
            linked_paths.add(path)
            return f"[[{path}|{match.group(0)}]]"

        return alias_pattern.sub(replace, segment)

    output: List[str] = []
    cursor = 0
    for match in SEMANTIC_LINK_PROTECTED.finditer(markdown):
        output.append(prose(markdown[cursor:match.start()]))
        raw = match.group(0)
        if raw.startswith("[["):
            normalized, resolved_path = _canonical_relationship_link(
                raw,
                candidates,
                alias_map,
            )
            unresolved = clean_wikilink(raw)
            if not resolved_path and not unresolved.startswith(("Raw/", "Review/")):
                validation_errors.append(
                    {
                        "path": error_path,
                        "message": (
                            "semantic inline wikilink "
                            f"{raw!r} is outside the page's declared relationships"
                        ),
                    }
                )
            if resolved_path and resolved_path in linked_paths:
                output.append(_visible_without_links(normalized))
            else:
                output.append(normalized)
            if resolved_path and resolved_path not in linked_paths:
                linked_paths.add(resolved_path)
        else:
            output.append(raw)
        cursor = match.end()
    output.append(prose(markdown[cursor:]))
    return "".join(output)


def _normalize_page_inline_relationships(
    root: Path,
    page: Dict[str, Any],
    assignment: Dict[str, Any],
) -> Dict[str, Any]:
    """Enforce restrained in-prose navigation before the proposal is hashed."""

    normalized = dict(page)
    for field in ("sections", "section_updates"):
        sections = page.get(field)
        if not isinstance(sections, list):
            continue
        # Related and Sources are authority-bearing structure. They are always
        # rendered from bounded declarations and evidence, never accepted as
        # free-form model prose.
        normalized[field] = [
            section
            for section in sections
            if not isinstance(section, dict)
            or str(section.get("heading") or "").strip().casefold()
            not in {"related", "sources"}
        ]
    candidates = _semantic_relationship_candidates(root, normalized, assignment)
    if not any(
        isinstance(normalized.get(field), list)
        for field in ("sections", "section_updates")
    ):
        return normalized
    alias_map = _relationship_alias_map(candidates)
    linked_paths: set[str] = set()
    validation_errors: List[Dict[str, str]] = []
    if normalized.get("action") == "create" and isinstance(normalized.get("summary"), str):
        normalized["summary"] = _normalize_relationship_markdown(
            normalized["summary"],
            candidates,
            alias_map,
            linked_paths,
            validation_errors,
            "$.summary",
        )
    for field in ("sections", "section_updates"):
        sections = normalized.get(field)
        if not isinstance(sections, list):
            continue
        normalized_sections = []
        for section_index, section in enumerate(sections):
            if not isinstance(section, dict):
                normalized_sections.append(section)
                continue
            normalized_section = dict(section)
            heading = str(section.get("heading") or "").strip().casefold()
            markdown = section.get("markdown")
            if (
                heading not in {"related", "sources"}
                and isinstance(markdown, str)
            ):
                normalized_section["markdown"] = _normalize_relationship_markdown(
                    markdown,
                    candidates,
                    alias_map,
                    linked_paths,
                    validation_errors,
                    f"$.{field}[{section_index}].markdown",
                )
            normalized_sections.append(normalized_section)
        normalized[field] = normalized_sections
    required_paths = {
        clean_wikilink(candidate["path"])
        for candidate in candidates
        if candidate.get("required_inline")
    }
    if required_paths and not (linked_paths & required_paths):
        validation_errors.append(
            {
                "path": "$.sections",
                "message": (
                    "semantic sections for "
                    f"{str(page.get('title') or 'untitled page')!r} need at least one "
                    "clear inline wikilink in substantive prose when relationships "
                    "are declared"
                ),
            }
        )
    if validation_errors:
        raise SemanticBatchValidationError(validation_errors)
    return normalized


def _without_related_section(content: str) -> str:
    return re.sub(
        r"(?ms)^##\s+Related\s*$.*?(?=^##\s+|\Z)",
        "",
        content,
    )


def _garden_structure_issues(
    current: str,
    proposed: str,
    *,
    candidate_paths: Iterable[str],
    mode: str = "connect",
) -> List[str]:
    """Enforce the deterministic part of one bounded Garden intention."""

    _, current_body = parse_frontmatter(current)
    _, proposed_body = parse_frontmatter(proposed)
    current_links = _wikilinks(current_body)
    proposed_links = _wikilinks(proposed_body)
    new_links = proposed_links - current_links
    allowed = {clean_wikilink(path) for path in candidate_paths}
    issues = []
    if mode == "connect" and not new_links:
        issues.append("gardening must add at least one new bounded Wiki link")
    if mode == "consolidate" and not (new_links & allowed):
        issues.append("consolidation must link the bounded compared note")
    outside = sorted(link for link in new_links if link not in allowed)
    if outside:
        issues.append("gardening added links outside the bounded candidates: " + ", ".join(outside))
    current_visible = " ".join(
        _without_related_section(_visible_without_links(current_body)).split()
    )
    proposed_visible = " ".join(
        _without_related_section(_visible_without_links(proposed_body)).split()
    )
    if mode in {"connect", "archive"} and current_visible != proposed_visible:
        issues.append("gardening may add link markup but may not rewrite note prose")
    if mode == "archive":
        proposed_data, _ = parse_frontmatter(proposed)
        if proposed_data.get("status") != "archived":
            issues.append("Garden archive must set status to archived")
        if new_links:
            issues.append("Garden archive may not add links")
    if mode == "grow" and len(proposed_visible) < len(current_visible):
        issues.append("Garden grow may not shorten the bounded note")
    return issues


def _identity_tokens(value: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]{2,}", value.casefold())
        if token not in SEMANTIC_IDENTITY_STOPWORDS
    }


def _possible_page_overlap(
    root: Path,
    page: Dict[str, Any],
    candidate_paths: Iterable[str],
) -> List[str]:
    """Return bounded, explainable identity warnings for semantic creates."""

    if page.get("action") != "create":
        return []
    proposed_title = str(page.get("title") or "").strip()
    proposed_tokens = _identity_tokens(proposed_title)
    if not proposed_tokens:
        return []
    overlaps = []
    for rel in candidate_paths:
        candidate = resolve_relative(root, rel)
        if not candidate.is_file() or not rel.startswith("Wiki/"):
            continue
        data, body = parse_frontmatter(candidate.read_text(encoding="utf-8"))
        heading = re.search(r"^#\s+(.+?)\s*$", body, re.MULTILINE)
        titles = [
            str(data.get("title") or "").strip(),
            heading.group(1).strip() if heading else "",
            *[
                str(alias).strip()
                for alias in data.get("aliases", [])
                if isinstance(alias, str)
            ],
        ]
        for title in filter(None, titles):
            tokens = _identity_tokens(title)
            if not tokens:
                continue
            overlap = proposed_tokens & tokens
            score = len(overlap) / max(1, min(len(proposed_tokens), len(tokens)))
            if (
                proposed_title.casefold() == title.casefold()
                or score >= 0.5
            ):
                overlaps.append(rel)
                break
    return sorted(set(overlaps))


def _issue(code: str, message: str, path: Optional[str] = None) -> Dict[str, Any]:
    payload = {"code": code, "message": message}
    if path:
        payload["path"] = path
    return payload


def _validate_note(root: Path, rel: str, content: str) -> List[Dict[str, Any]]:
    issues = [
        _issue("INVALID_METADATA", message, rel)
        for message in frontmatter_structure_issues(content)
    ]
    data, body = parse_frontmatter(content)
    missing = sorted(REQUIRED_NOTE_FIELDS - set(data))
    if missing:
        issues.append(_issue("INVALID_METADATA", f"missing fields: {', '.join(missing)}", rel))
        return issues
    if data.get("origin") not in ALLOWED_ORIGINS:
        issues.append(_issue("INVALID_METADATA", "origin must be external, human, ai, or mixed", rel))
    tags = data.get("tags")
    if not isinstance(tags, list) or not tags:
        issues.append(_issue("INVALID_METADATA", "tags must contain at least one allowed tag", rel))
    else:
        for tag in tags:
            if tag not in ALLOWED_WIKI_TAGS:
                issues.append(_issue("INVALID_METADATA", f"invalid tag: {tag}", rel))
    sources = data.get("sources")
    if not isinstance(sources, list) or not sources:
        issues.append(_issue("INVALID_METADATA", "sources must contain at least one Raw reference", rel))
        sources = []
    if data.get("source_count") != len(sources):
        issues.append(_issue("INVALID_METADATA", "source_count must equal the number of sources", rel))
    if not body.lstrip().startswith("# "):
        issues.append(_issue("INVALID_METADATA", "compiled note body must begin with a level-one title", rel))
    for source in sources:
        cleaned = clean_wikilink(str(source))
        if not cleaned.startswith("Raw/"):
            issues.append(_issue("INVALID_METADATA", f"source is not a Raw reference: {source}", rel))
            continue
        source_path = resolve_relative(root, cleaned + ".md")
        if not source_path.exists():
            issues.append(_issue("SOURCE_NOT_FOUND", f"source does not exist: {cleaned}", rel))
    return issues


def _known_reason_codes(root: Path) -> set:
    return set(load_json(root / "Schema" / "librarian-reason-codes.json")["codes"])


def _validate_contradiction(root: Path, payload: Any) -> List[Dict[str, Any]]:
    issues = []
    if not isinstance(payload, dict):
        return [_issue("VALIDATION_FAILED", "CONFLICT_DETECTED requires a contradiction payload")]
    if payload.get("conflict_type") not in {
        "direct",
        "temporal_change",
        "scope_mismatch",
        "source_disagreement",
        "possible_false_positive",
    }:
        issues.append(_issue("VALIDATION_FAILED", "invalid contradiction conflict_type"))
    claims = payload.get("claims")
    if not isinstance(claims, list) or len(claims) < 2:
        issues.append(_issue("VALIDATION_FAILED", "contradiction requires at least two claims"))
        claims = []
    for claim in claims:
        if not isinstance(claim, dict):
            issues.append(_issue("VALIDATION_FAILED", "contradiction claim must be an object"))
            continue
        missing = [
            key
            for key in ["text", "source", "anchor", "source_sha256"]
            if not isinstance(claim.get(key), str) or not claim.get(key)
        ]
        if missing:
            issues.append(
                _issue(
                    "VALIDATION_FAILED",
                    f"contradiction claim is missing: {', '.join(missing)}",
                )
            )
            continue
        try:
            source = resolve_relative(root, claim["source"])
        except UnsafePathError as exc:
            issues.append(_issue("VALIDATION_FAILED", str(exc)))
            continue
        if not claim["source"].startswith("Raw/") or not source.is_file():
            issues.append(_issue("SOURCE_NOT_FOUND", f"contradiction source not found: {claim['source']}"))
            continue
        digest = content_sha256(normalized_body(source.read_text(encoding="utf-8")))
        if claim["source_sha256"] != digest:
            issues.append(
                _issue(
                    "VALIDATION_FAILED",
                    f"contradiction source hash changed: {claim['source']}",
                )
            )
    if not isinstance(payload.get("affected_notes"), list):
        issues.append(_issue("VALIDATION_FAILED", "contradiction affected_notes must be an array"))
    choices = payload.get("resolution_choices")
    if not isinstance(choices, list) or not choices:
        issues.append(_issue("VALIDATION_FAILED", "contradiction requires resolution choices"))
    return issues


def _validate_evidence_anchors(
    root: Path,
    anchors: Any,
    source_refs: set[str],
) -> List[Dict[str, Any]]:
    issues: List[Dict[str, Any]] = []
    if not isinstance(anchors, list) or not anchors:
        return [_issue("VALIDATION_FAILED", "proposal needs source evidence anchors")]
    for item in anchors:
        if not isinstance(item, dict):
            issues.append(_issue("VALIDATION_FAILED", "evidence anchor must be an object"))
            continue
        source_ref = item.get("source_ref")
        anchor = item.get("anchor")
        expected_hash = item.get("source_sha256")
        if (
            not isinstance(source_ref, str)
            or source_ref not in source_refs
            or not source_ref.startswith("Raw/")
            or not isinstance(anchor, str)
            or len(" ".join(anchor.split())) < 12
            or not isinstance(expected_hash, str)
        ):
            issues.append(
                _issue("VALIDATION_FAILED", "evidence anchor is incomplete or unbounded")
            )
            continue
        try:
            source = resolve_relative(root, source_ref)
        except UnsafePathError as exc:
            issues.append(_issue("VALIDATION_FAILED", str(exc), source_ref))
            continue
        if not source.is_file():
            issues.append(_issue("SOURCE_NOT_FOUND", f"evidence source is missing: {source_ref}"))
            continue
        source_text = source.read_text(encoding="utf-8")
        current_hash = content_sha256(normalized_body(source_text))
        if current_hash != expected_hash:
            issues.append(_issue("SOURCE_DRIFT", f"evidence source changed: {source_ref}"))
            continue
        if " ".join(anchor.split()).casefold() not in " ".join(source_text.split()).casefold():
            issues.append(
                _issue(
                    "VALIDATION_FAILED",
                    f"evidence excerpt no longer matches: {source_ref}",
                )
            )
    return issues


def _semantic_contradiction(
    root: Path,
    payload: Any,
    assignment: Dict[str, Any],
    proposed_paths: Iterable[str],
) -> Optional[Dict[str, Any]]:
    """Bind agent-supplied conflict meaning to deterministic source hashes."""

    if payload is None:
        return None
    if not isinstance(payload, dict):
        raise ValueError("semantic contradiction must be an object")
    if payload.get("conflict_type") not in {
        "direct",
        "temporal_change",
        "scope_mismatch",
        "source_disagreement",
        "possible_false_positive",
    }:
        raise ValueError("semantic contradiction has an invalid conflict_type")
    claims = payload.get("claims")
    if not isinstance(claims, list) or len(claims) < 2:
        raise ValueError("semantic contradiction requires at least two claims")
    allowed_sources = set(
        assignment.get("evidence_source_refs", assignment["source_refs"])
    )
    canonical_claims = []
    for claim in claims:
        if not isinstance(claim, dict):
            raise ValueError("semantic contradiction claim must be an object")
        text = claim.get("text")
        source_ref = claim.get("source")
        anchor = claim.get("anchor")
        if not all(
            isinstance(value, str) and value.strip()
            for value in (text, source_ref, anchor)
        ):
            raise ValueError(
                "semantic contradiction claims need text, source, and anchor"
            )
        if source_ref not in allowed_sources:
            raise ValueError(
                "semantic contradiction claim is outside bounded evidence"
            )
        source = resolve_relative(root, source_ref)
        if not source.is_file():
            raise ValueError(
                f"semantic contradiction source is missing: {source_ref}"
            )
        source_text = source.read_text(encoding="utf-8")
        expected = " ".join(anchor.split()).casefold()
        actual = " ".join(source_text.split()).casefold()
        if len(expected) < 12 or expected not in actual:
            raise ValueError(
                "semantic contradiction anchor was not found verbatim in "
                f"{source_ref}"
            )
        canonical_claims.append(
            {
                "text": text.strip(),
                "source": source_ref,
                "anchor": anchor.strip(),
                "source_sha256": content_sha256(
                    normalized_body(source_text)
                ),
            }
        )
    allowed_notes = set(assignment.get("candidate_existing_paths", [])) | set(
        proposed_paths
    )
    affected_notes = payload.get("affected_notes")
    if not isinstance(affected_notes, list) or not set(affected_notes) <= allowed_notes:
        raise ValueError(
            "semantic contradiction affected_notes are outside bounded candidates"
        )
    explanations = payload.get("likely_explanations", [])
    if not isinstance(explanations, list) or not all(
        isinstance(item, str) and item.strip() for item in explanations
    ):
        raise ValueError(
            "semantic contradiction likely_explanations must be strings"
        )
    return {
        "conflict_type": payload["conflict_type"],
        "claims": canonical_claims,
        "affected_notes": list(affected_notes),
        "likely_explanations": [item.strip() for item in explanations],
        "recommended_resolution": "keep_both",
        "resolution_choices": list(SEMANTIC_CONTRADICTION_CHOICES),
        "resulting_proposal_id": None,
    }


def normalize_proposal(payload: Dict[str, Any]) -> Dict[str, Any]:
    proposal = dict(payload)
    proposal.setdefault(
        "review_domain",
        (
            "molecular_zettelkasten"
            if proposal.get("molecular")
            else "wiki"
        ),
    )
    proposal["changes"] = [
        dict(change)
        for change in proposal.get("changes", [])
    ]
    for change in proposal["changes"]:
        if change.get("operation") == "create" and isinstance(
            change.get("path"), str
        ):
            template_ref = (
                molecular_template_ref(
                    (proposal.get("molecular") or {}).get("note_type")
                )
                if proposal.get("review_domain")
                == "molecular_zettelkasten"
                else template_ref_for_target(change["path"])
            )
            if template_ref:
                change.setdefault("template_ref", template_ref)
    for key, value in protocol_fields().items():
        proposal.setdefault(key, value)
    require_fields(
        proposal,
        [
            "run_id",
            "created_at",
            "mode",
            "base_targets",
            "changes",
            "reason_codes",
        ],
        "proposal",
    )
    hash_payload = {
        key: value for key, value in proposal.items() if key not in {"proposal_id", "content_sha256"}
    }
    digest = content_sha256(hash_payload)
    proposal.setdefault("proposal_id", f"proposal_{digest[:24]}")
    proposal["content_sha256"] = content_sha256(
        {key: value for key, value in proposal.items() if key != "content_sha256"}
    )
    return proposal


def _yaml_scalar(value: str) -> str:
    import json

    return json.dumps(value, ensure_ascii=False)


def _yaml_list(values: Iterable[str], indent: str = "") -> List[str]:
    values = [str(value) for value in values]
    if not values:
        return [f"{indent}[]"]
    return [f"{indent}- {_yaml_scalar(value)}" for value in values]


def _wikilink(rel: str) -> str:
    cleaned = rel[:-3] if rel.endswith(".md") else rel
    return f"[[{cleaned}]]"


def _structured_concept(
    note: Dict[str, Any],
    assignment: Dict[str, Any],
    *,
    created_at: str,
    invoker: Dict[str, Any],
) -> str:
    required = ("title", "summary", "details_markdown")
    missing = [
        field
        for field in required
        if not isinstance(note.get(field), str) or not note[field].strip()
    ]
    if missing:
        raise ValueError(
            "structured concept is missing: " + ", ".join(missing)
        )
    title = note["title"].strip()
    if "\n" in title:
        raise ValueError("structured concept title must be one line")
    summary = note["summary"].strip()
    details = note["details_markdown"].strip()
    related = [
        str(item)
        for item in note.get("related_paths", [])
        if isinstance(item, str) and item.strip()
    ]
    allowed_related = set(assignment.get("relevant_context_paths", []))
    if not set(related) <= allowed_related:
        raise ValueError(
            "structured concept related_paths must come from the assignment "
            "allowed optional values"
        )
    if not related:
        related = ["Wiki/index"]
    topic_paths = [
        str(item)
        for item in note.get("topics", [])
        if isinstance(item, str) and item.strip()
    ]
    allowed_topics = {
        path
        for path in assignment.get("relevant_context_paths", [])
        if path.startswith("Wiki/Topics/")
    }
    if not set(topic_paths) <= allowed_topics:
        raise ValueError(
            "structured concept topics must come from the assignment "
            "allowed optional values"
        )
    topics = [_wikilink(item) for item in topic_paths]
    aliases = [
        str(item)
        for item in note.get("aliases", [])
        if isinstance(item, str) and item.strip()
    ]
    tags = [
        str(item)
        for item in note.get("tags", ["concept"])
        if isinstance(item, str) and item.strip()
    ] or ["concept"]
    if tags != ["concept"]:
        raise ValueError("structured concept tags must be exactly: concept")
    status = str(note.get("status", "seed")).strip()
    if status not in {"seed", "active"}:
        raise ValueError("structured concept status must be seed or active")
    sources = [_wikilink(item) for item in assignment["source_refs"]]
    agent = str(invoker.get("agent") or "unknown")
    model = str(invoker.get("model") or "unknown")
    generated_by = (
        agent
        if model in {"", "none", "unknown"}
        else f"{agent}/{model}"
    )
    date = created_at[:10]
    lines = [
        "---",
        "type: Concept",
        "tags:",
        *_yaml_list(tags, "  "),
        "topics:",
        *_yaml_list(topics, "  "),
        f"status: {status}",
        f"created: {_yaml_scalar(date)}",
        f"updated: {_yaml_scalar(date)}",
        "sources:",
        *_yaml_list(sources, "  "),
        f"source_count: {len(sources)}",
        "aliases:",
        *_yaml_list(aliases, "  "),
        "origin: ai",
        f"author: {_yaml_scalar('ai:' + agent)}",
        "generated:",
        f"  by: {_yaml_scalar(generated_by)}",
        f"  at: {_yaml_scalar(created_at)}",
        "verified: []",
        "---",
        "",
        f"# {title}",
        "",
        summary,
        "",
        "## Details",
        "",
        details,
        "",
        "## Related",
        "",
        *(
            [f"- {_wikilink(item)}" for item in related]
            if related
            else ["-"]
        ),
        "",
        "## Sources",
        "",
        *[f"- {source}" for source in sources],
        "",
    ]
    return "\n".join(lines)


PAGE_FOLDER = {
    note_type: contract["folder"]
    for note_type, contract in SEMANTIC_NOTE_TYPES.items()
}
PAGE_TYPE = {
    note_type: contract["frontmatter_type"]
    for note_type, contract in SEMANTIC_NOTE_TYPES.items()
}
PAGE_TAG = {
    note_type: contract["tag"]
    for note_type, contract in SEMANTIC_NOTE_TYPES.items()
}


def _slug(value: str) -> str:
    import unicodedata

    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_value.lower()).strip("-")
    return slug or f"note-{content_sha256(value)[:12]}"


def _semantic_note_types_by_path(proposal: Dict[str, Any]) -> Dict[str, str]:
    """Bind each semantic change to the note type chosen by the model.

    Comparison and guide pages intentionally share the compact Concepts
    folder.  Their page-plan type, rather than that folder, therefore selects
    the user-owned template and expected frontmatter type.
    """

    page_plan = proposal.get("page_plan")
    changes = proposal.get("changes")
    if not isinstance(page_plan, list) or not isinstance(changes, list):
        return {}
    if len(page_plan) != len(changes):
        return {}
    result: Dict[str, str] = {}
    for page, change in zip(page_plan, changes):
        if not isinstance(page, dict) or not isinstance(change, dict):
            continue
        note_type = str(page.get("note_type") or "").casefold()
        path = change.get("path")
        if note_type in PAGE_FOLDER and isinstance(path, str):
            result[path] = note_type
    return result


def _replace_sections(
    existing: str,
    updates: List[Dict[str, Any]],
    *,
    default_mode: str = "replace",
) -> str:
    lines = existing.splitlines()
    try:
        end = lines[1:].index("---") + 1 if lines and lines[0] == "---" else -1
    except ValueError:
        end = -1
    body = "\n".join(lines[end + 1 :]).lstrip("\n")
    replacements = {}
    for item in updates:
        mode = str(item.get("mode") or default_mode).strip().casefold()
        if mode not in {"append", "replace"}:
            raise ValueError("section update mode must be append or replace")
        replacements[str(item["heading"]).strip().casefold()] = (
            str(item["heading"]).strip(),
            str(item["markdown"]).strip(),
            mode,
        )
    matches = list(re.finditer(r"^##\s+(.+?)\s*$", body, re.MULTILINE))
    chunks = []
    cursor = 0
    seen = set()
    for index, match in enumerate(matches):
        heading = match.group(1).strip()
        normalized_heading = heading.casefold()
        section_end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        chunks.append(body[cursor : match.end()])
        if normalized_heading in replacements:
            _, markdown, mode = replacements[normalized_heading]
            prior = body[match.end() : section_end].strip()
            replacement = markdown
            if mode == "append" and prior and markdown not in prior:
                replacement = prior + "\n\n" + markdown
            elif mode == "append" and prior:
                replacement = prior
            chunks.append("\n\n" + replacement + "\n")
            seen.add(normalized_heading)
        else:
            chunks.append(body[match.end() : section_end])
        cursor = section_end
    chunks.append(body[cursor:])
    for normalized_heading, (heading, markdown, _) in replacements.items():
        if normalized_heading not in seen:
            chunks.append(f"\n\n## {heading}\n\n{markdown}\n")
    prefix = "\n".join(lines[: end + 1])
    rendered = (prefix + "\n\n" if prefix else "") + "".join(chunks).strip() + "\n"
    # Keep every H2 separated from preceding prose by exactly one blank line.
    # Section replacement works with stripped bodies, so without this pass the
    # next heading can otherwise collapse directly beneath appended prose.
    rendered = re.sub(r"\n+(?=##\s+)", "\n\n", rendered)
    # Repeated update passes must not accumulate empty paragraphs directly
    # below headings.
    return re.sub(r"(?m)^(##\s+.+?)\n{3,}", r"\1\n\n", rendered)


def _replace_frontmatter_list(text: str, key: str, values: List[str]) -> str:
    lines = text.splitlines()
    if not lines or lines[0] != "---":
        return text
    try:
        end = lines[1:].index("---") + 1
    except ValueError:
        return text
    start = next(
        (index for index in range(1, end) if lines[index].startswith(f"{key}:")),
        None,
    )
    if start is None:
        return text
    stop = start + 1
    while stop < end and (
        not lines[stop].strip() or lines[stop].startswith((" ", "\t"))
    ):
        stop += 1
    replacement = [f"{key}:"] + [f"  - {_yaml_scalar(value)}" for value in values]
    if not values:
        replacement = [f"{key}: []"]
    return "\n".join(lines[:start] + replacement + lines[stop:]) + (
        "\n" if text.endswith("\n") else ""
    )


def _related_paths(content: str) -> List[str]:
    _, body = parse_frontmatter(content)
    match = re.search(
        r"(?ms)^##\s+Related\s*$\n(.*?)(?=^##\s+|\Z)",
        body,
    )
    if not match:
        return []
    paths = []
    for raw in re.findall(r"\[\[([^\]]+)\]\]", match.group(1)):
        cleaned = clean_wikilink(raw)
        if cleaned.startswith("Wiki/"):
            paths.append(cleaned)
    return list(dict.fromkeys(paths))


def _substantive_section_headings(content: str) -> set[str]:
    _, body = parse_frontmatter(content)
    operational = {"related", "sources"}
    return {
        match.group(1).strip().casefold()
        for match in re.finditer(r"^##\s+(.+?)\s*$", body, re.MULTILINE)
        if match.group(1).strip().casefold() not in operational
    }


def _upsert_frontmatter_block(
    text: str,
    key: str,
    replacement: List[str],
) -> str:
    """Replace or add one top-level frontmatter field without reformatting.

    This deliberately supports only the small YAML subset used by the kit.
    Nested lines belonging to an existing mapping are removed with their
    parent so a legacy scalar cannot survive beside a new mapping.
    """

    lines = text.splitlines()
    if not lines or lines[0] != "---":
        return text
    try:
        end = lines[1:].index("---") + 1
    except ValueError:
        return text
    start = next(
        (
            index
            for index in range(1, end)
            if lines[index].startswith(f"{key}:")
        ),
        None,
    )
    if start is None:
        updated_lines = lines[:end] + replacement + lines[end:]
    else:
        stop = start + 1
        while stop < end and (
            not lines[stop].strip()
            or lines[stop].startswith((" ", "\t"))
        ):
            stop += 1
        updated_lines = lines[:start] + replacement + lines[stop:]
    return "\n".join(updated_lines) + ("\n" if text.endswith("\n") else "")


def _normalize_legacy_update_metadata(
    existing: str,
    target: str,
    *,
    updated_at: str,
    invoker: Dict[str, Any],
    note_type: Optional[str] = None,
) -> str:
    """Add only deterministic v2 metadata missing from a legacy Wiki page.

    The normalized fields live inside the proposed replacement, so the
    approved Wiki remains untouched until the human accepts that exact
    revision. Semantic fields and existing authorship are preserved.
    """

    data, _ = parse_frontmatter(existing)
    updated = existing
    expected_type = (
        PAGE_TYPE.get(str(note_type or "").casefold())
        or expected_type_for_target(target)
    )
    if expected_type and "type" not in data:
        updated = _upsert_frontmatter_block(
            updated,
            "type",
            [f"type: {expected_type}"],
        )
    origin = str(data.get("origin") or "").strip().lower()
    if origin not in ALLOWED_ORIGINS:
        updated = _upsert_frontmatter_block(updated, "origin", ["origin: mixed"])
    if "generated" not in data:
        agent = str(invoker.get("agent") or "unknown")
        model = str(invoker.get("model") or "unknown")
        generated_by = (
            agent
            if model in {"", "none", "unknown"}
            else f"{agent}/{model}"
        )
        updated = _upsert_frontmatter_block(
            updated,
            "generated",
            [
                "generated:",
                f"  by: {_yaml_scalar(generated_by)}",
                f"  at: {_yaml_scalar(updated_at)}",
            ],
        )
    if "verified" not in data:
        updated = _upsert_frontmatter_block(updated, "verified", ["verified: []"])
    return updated


def _canonical_legacy_source_refs(
    root: Path,
    source_refs: Iterable[Any],
) -> List[str]:
    """Resolve a legacy source link only when one Raw filename matches.

    Older kits allowed bare links (and a former Raw/Sources convention). The
    v2 validator requires a real Raw path. Exact current paths are preserved;
    unresolvable or ambiguous legacy links remain unchanged so validation can
    hold them for a human instead of guessing.
    """

    raw_by_stem: Dict[str, List[str]] = {}
    raw_root = root / "Raw"
    if raw_root.exists():
        for path in sorted(raw_root.rglob("*.md")):
            rel = path.relative_to(root).as_posix()
            raw_by_stem.setdefault(path.stem, []).append(rel[:-3])
    normalized = []
    for source_ref in source_refs:
        cleaned = clean_wikilink(str(source_ref))
        exact = root / f"{cleaned}.md"
        if cleaned.startswith("Raw/") and exact.is_file():
            canonical = cleaned
        else:
            matches = raw_by_stem.get(Path(cleaned).name, [])
            canonical = matches[0] if len(matches) == 1 else cleaned
        normalized.append(_wikilink(canonical))
    return list(dict.fromkeys(normalized))


def _append_update_sources(
    root: Path,
    existing: str,
    source_refs: List[str],
    updated_at: str,
) -> str:
    data, _ = parse_frontmatter(existing)
    sources = _canonical_legacy_source_refs(root, data.get("sources", []))
    for source_ref in source_refs:
        link = _wikilink(source_ref)
        if link not in sources:
            sources.append(link)
    updated = _replace_frontmatter_list(existing, "sources", sources)
    updated = re.sub(
        r"^source_count:\s*.*$",
        f"source_count: {len(sources)}",
        updated,
        count=1,
        flags=re.MULTILINE,
    )
    updated = re.sub(
        r"^updated:\s*.*$",
        f"updated: {_yaml_scalar(updated_at[:10])}",
        updated,
        count=1,
        flags=re.MULTILINE,
    )
    if str(data.get("origin")) in {"human", "external"}:
        updated = re.sub(
            r"^origin:\s*.*$",
            "origin: mixed",
            updated,
            count=1,
            flags=re.MULTILINE,
        )
    source_updates = "\n".join(f"- {source}" for source in sources)
    return _replace_sections(
        updated,
        [{"heading": "Sources", "markdown": source_updates}],
    )


def _render_page(
    page: Dict[str, Any],
    assignment: Dict[str, Any],
    *,
    created_at: str,
    invoker: Dict[str, Any],
) -> tuple[str, str, str]:
    research_package = assignment.get("research_package")
    if research_package:
        if str(page.get("uncertainty") or "").strip():
            raise ValueError(
                "research package uncertainty must be encoded as an explicit "
                "claim or qualifier in the evidence manifest"
            )
        claim_map = {
            claim["claim_id"]: claim
            for claim in research_package.get("claims", [])
            if isinstance(claim, dict)
        }
        field = (
            "research_section_updates"
            if page.get("action") == "update"
            else "research_sections"
        )
        research_sections = page.get(field)
        if not isinstance(research_sections, list) or not research_sections:
            raise ValueError(f"research-derived page requires {field}")
        rendered_sections = []
        used_claims = []
        for section in research_sections:
            if not isinstance(section, dict):
                raise ValueError("research sections must be objects")
            heading = section.get("heading")
            refs = section.get("claim_refs")
            if (
                not isinstance(heading, str)
                or not heading.strip()
                or not isinstance(refs, list)
                or not refs
                or not set(refs) <= set(claim_map)
            ):
                raise ValueError(
                    "research sections need a heading and verified claim_refs"
                )
            paragraphs = []
            for claim_id in refs:
                claim = claim_map[claim_id]
                if claim.get("verification_status") != "verified":
                    raise ValueError(
                        f"research claim is not verified: {claim_id}"
                    )
                label = {
                    "inference": "**Inference:** ",
                    "editorial": "**Editorial:** ",
                }.get(claim.get("claim_type"), "")
                paragraphs.append(label + str(claim["statement"]).strip())
                used_claims.append(claim_id)
            rendered_sections.append(
                {"heading": heading.strip(), "markdown": "\n\n".join(paragraphs)}
            )
        page = dict(page)
        page["research_claim_refs"] = sorted(set(used_claims))
        if page.get("action") == "update":
            page["section_updates"] = rendered_sections
        else:
            page["sections"] = rendered_sections
            page.pop("summary", None)
        evidence_by_id = {
            record["evidence_id"]: record
            for record in research_package.get("records", [])
            if isinstance(record, dict)
        }
        anchors = []
        for claim_id in page["research_claim_refs"]:
            for evidence_id in claim_map[claim_id].get("evidence_refs", []):
                record = evidence_by_id.get(evidence_id)
                if not record or record.get("verification_status") not in {
                    "verified_exact",
                    "verified_normalized_whitespace",
                }:
                    continue
                anchor = {
                    "source_ref": record["source_ref"],
                    "anchor": record["exact_excerpt"],
                    "evidence_id": evidence_id,
                    "claim_id": claim_id,
                    "verification_status": record["verification_status"],
                }
                if anchor not in anchors:
                    anchors.append(anchor)
        page["evidence_anchors"] = anchors
        page = _normalize_page_inline_relationships(
            Path(assignment["root"]),
            page,
            assignment,
        )
    action = page.get("action")
    note_type = str(page.get("note_type", "")).lower()
    knowledge_shape = page.get("knowledge_shape")
    title = str(page.get("title", "")).strip()
    if not title or "\n" in title:
        raise ValueError("every semantic page needs a one-line title")
    if note_type not in PAGE_FOLDER:
        raise ValueError(f"unsupported semantic page type: {note_type}")
    if knowledge_shape is not None and note_type not in KNOWLEDGE_SHAPE_NOTE_TYPES.get(
        str(knowledge_shape), set()
    ):
        raise ValueError("knowledge_shape is incompatible with semantic page type")
    rationale = page.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip():
        raise ValueError("every semantic page needs a rationale")
    requested_status = page.get("status")
    status_value = requested_status or "seed"
    if status_value not in {"seed", "active", "archived"}:
        raise ValueError("semantic page status must be seed, active, or archived")
    if status_value == "archived" and assignment.get("source_state") != "gardening":
        raise ValueError("only a bounded Garden archive may set archived status")
    evidence_anchors = page.get("evidence_anchors")
    if not isinstance(evidence_anchors, list) or not evidence_anchors:
        raise ValueError("every semantic page needs source evidence anchors")
    if any(
        not isinstance(anchor, dict)
        or not isinstance(anchor.get("source_ref"), str)
        or not isinstance(anchor.get("anchor"), str)
        for anchor in evidence_anchors
    ):
        raise ValueError("semantic evidence anchors need source_ref and anchor")
    allowed_related = set(assignment.get("relevant_context_paths", []))
    requested_related = page.get("related_paths", [])
    if not isinstance(requested_related, list) or not set(requested_related) <= allowed_related:
        raise ValueError("semantic related_paths are outside the bounded candidates")
    requested_sibling_titles = page.get("related_page_titles", [])
    sibling_targets = assignment.get("batch_target_by_title", {})
    if not isinstance(requested_sibling_titles, list) or any(
        not isinstance(item, str) or item not in sibling_targets
        for item in requested_sibling_titles
    ):
        raise ValueError(
            "semantic related_page_titles must name pages in the same batch"
        )
    if title in requested_sibling_titles:
        raise ValueError("a semantic page cannot relate to itself")
    sibling_related = [sibling_targets[item] for item in requested_sibling_titles]
    allowed_topics = {
        path
        for path in allowed_related
        if path.startswith("Wiki/Topics/")
    }
    requested_topics = page.get("topics", [])
    if not isinstance(requested_topics, list) or not set(requested_topics) <= allowed_topics:
        raise ValueError("semantic topics are outside the bounded candidates")
    candidates = set(assignment.get("candidate_existing_paths", []))
    if action == "update":
        if "update" not in assignment.get("allowed_actions", []):
            raise ValueError("semantic update is outside the bounded actions")
        target = page.get("existing_path")
        if target not in candidates:
            raise ValueError("semantic update path is outside the bounded candidates")
        existing = resolve_relative(Path(assignment["root"]), target)
        revision_base = assignment.get("revision_base")
        base_change = None
        if not existing.is_file() and isinstance(revision_base, dict):
            base_proposal = load_json(
                resolve_relative(
                    Path(assignment["root"]),
                    revision_base["proposal_ref"],
                )
            )
            base_change = next(
                (
                    change
                    for change in base_proposal.get("changes", [])
                    if isinstance(change, dict)
                    and change.get("path") == target
                    and change.get("operation")
                    == revision_base.get("change_operation")
                ),
                None,
            )
        if not existing.is_file() and not base_change:
            raise ValueError(f"semantic update target is missing: {target}")
        updates = page.get("section_updates")
        archive_only = (
            requested_status == "archived"
            and assignment.get("source_state") == "gardening"
            and (assignment.get("gardening") or {}).get("mode") == "archive"
        )
        if not isinstance(updates, list) or (not updates and not archive_only):
            raise ValueError("semantic update requires section_updates")
        if any(
            not isinstance(item, dict)
            or not isinstance(item.get("heading"), str)
            or not item["heading"].strip()
            or not isinstance(item.get("markdown"), str)
            or not item["markdown"].strip()
            for item in updates
        ):
            raise ValueError("semantic section_updates need heading and markdown")
        for item in updates:
            mode = str(item.get("mode") or "append").strip().casefold()
            if mode not in {"append", "replace"}:
                raise ValueError("section update mode must be append or replace")
            replacement_reason = str(item.get("replacement_reason") or "").strip()
            if mode == "replace" and not replacement_reason:
                raise ValueError(
                    "replacing an existing section requires replacement_reason; "
                    "omit mode to append while preserving existing prose"
                )
            if replacement_reason and mode != "replace":
                raise ValueError(
                    "replacement_reason is valid only for section mode replace"
                )
        base_content = (
            existing.read_text(encoding="utf-8")
            if existing.is_file()
            else str(base_change.get("content") or "")
        )
        existing_substantive = _substantive_section_headings(base_content)
        changed_headings = {
            str(item["heading"]).strip().casefold() for item in updates
        }
        touches_every_substantive_section = (
            len(existing_substantive) >= 2
            and existing_substantive <= changed_headings
        )
        update_scope = str(page.get("update_scope") or "targeted")
        if update_scope not in {"targeted", "full_rewrite"}:
            raise ValueError("semantic update_scope must be targeted or full_rewrite")
        full_rewrite_reason = str(page.get("full_rewrite_reason") or "").strip()
        if touches_every_substantive_section and update_scope != "full_rewrite":
            raise ValueError(
                "update replaces every substantive section; declare full_rewrite "
                "with a reason or return only targeted section_updates"
            )
        if update_scope == "full_rewrite" and not full_rewrite_reason:
            raise ValueError("full_rewrite requires full_rewrite_reason")
        if full_rewrite_reason and update_scope != "full_rewrite":
            raise ValueError("full_rewrite_reason is valid only for full_rewrite")
        page["update_scope"] = update_scope
        page["update_scope_diagnostics"] = {
            "existing_substantive_sections": sorted(existing_substantive),
            "changed_sections": sorted(changed_headings),
            "touches_every_substantive_section": touches_every_substantive_section,
        }
        page["section_update_diagnostics"] = [
            {
                "heading": str(item["heading"]).strip(),
                "mode": str(item.get("mode") or "append").strip().casefold(),
                "replacement_reason": (
                    str(item.get("replacement_reason") or "").strip() or None
                ),
            }
            for item in updates
        ]
        content = _replace_sections(base_content, updates, default_mode="append")
        if existing.is_file():
            content = _append_update_sources(
                Path(assignment["root"]),
                content,
                assignment["source_refs"],
                created_at,
            )
            content = _normalize_legacy_update_metadata(
                content,
                target,
                updated_at=created_at,
                invoker=invoker,
                note_type=note_type,
            )
        if requested_topics:
            current_data, _ = parse_frontmatter(content)
            existing_topics = [
                str(item)
                for item in current_data.get("topics", [])
                if isinstance(item, str)
            ]
            merged_topics = list(
                dict.fromkeys(
                    [
                        *existing_topics,
                        *[_wikilink(item) for item in requested_topics],
                    ]
                )
            )
            if re.search(r"(?m)^topics:\s*", content):
                content = _replace_frontmatter_list(
                    content,
                    "topics",
                    merged_topics,
                )
            else:
                content = _upsert_frontmatter_block(
                    content,
                    "topics",
                    ["topics:", *[f"  - {_yaml_scalar(item)}" for item in merged_topics]],
                )
        if knowledge_shape is not None:
            content = _upsert_frontmatter_block(
                content,
                "knowledge_shape",
                [f"knowledge_shape: {_yaml_scalar(str(knowledge_shape))}"],
            )
        if requested_status is not None:
            content = _upsert_frontmatter_block(
                content,
                "status",
                [f"status: {requested_status}"],
            )
        # Legacy notes may lack this required deterministic section even when
        # the bounded update declares no relationships. Keep existing prose.
        if requested_related or sibling_related or "Related" not in template_headings(content):
            existing_related = _related_paths(content)
            canonical_related = [
                clean_wikilink(str(item))
                for item in [
                    *existing_related,
                    *requested_related,
                    *sibling_related,
                ]
            ]
            content = _replace_sections(
                content,
                [
                    {
                        "heading": "Related",
                        "markdown": "\n".join(
                            f"- {_wikilink(item)}"
                            for item in dict.fromkeys(canonical_related)
                            if item
                        ),
                    }
                ],
            )
        uncertainty = str(page.get("uncertainty") or "").strip()
        explicit_update_headings = {
            str(item.get("heading") or "").strip().casefold()
            for item in updates
            if isinstance(item, dict)
        }
        if uncertainty and not explicit_update_headings & {
            "limitations",
            "uncertainty",
        }:
            content = _replace_sections(
                content,
                [{"heading": "Limitations", "markdown": uncertainty}],
            )
        return (
            str(revision_base.get("change_operation"))
            if isinstance(revision_base, dict)
            else "replace"
        ), target, content
    if action != "create":
        raise ValueError("semantic page action must be create or update")
    if "create" not in assignment.get("allowed_actions", []):
        raise ValueError("semantic create is outside the bounded actions")
    if page.get("page_role", "knowledge") == "source_summary":
        raise ValueError("source-summary pages require an explicit future policy")
    sections = page.get("sections")
    if not isinstance(sections, list) or not sections:
        raise ValueError("semantic create requires ordered sections")
    if any(
        not isinstance(item, dict)
        or not isinstance(item.get("heading"), str)
        or not item["heading"].strip()
        or not isinstance(item.get("markdown"), str)
        or not item["markdown"].strip()
        for item in sections
    ):
        raise ValueError("semantic sections need heading and markdown")
    headings = [str(item["heading"]).strip().casefold() for item in sections]
    if len(headings) != len(set(headings)):
        raise ValueError("semantic sections contain duplicate headings")
    template = template_contract_for_page(
        Path(assignment["root"]), note_type=note_type
    )
    if not template or template.get("issues"):
        raise ValueError(
            "semantic create requires a valid user template for " + note_type
        )
    preferred = [
        heading
        for heading in template.get("headings", [])
        if heading not in {"Related", "Sources"}
    ]
    by_heading = {
        str(section["heading"]).strip(): section for section in sections
    }
    sections = [
        by_heading.pop(heading)
        for heading in preferred
        if heading in by_heading
    ] + list(by_heading.values())
    target = f"Wiki/{PAGE_FOLDER[note_type]}/{_slug(title)}.md"
    if resolve_relative(Path(assignment["root"]), target).exists():
        raise ValueError(
            "semantic create target already exists; update a bounded candidate instead"
        )
    sources = [_wikilink(item) for item in assignment["source_refs"]]
    related = list(
        dict.fromkeys(
            [
                *[str(item) for item in requested_related],
                *sibling_related,
            ]
        )
    ) or ["Wiki/index"]
    topic_paths = [str(item) for item in requested_topics]
    agent = str(invoker.get("agent") or "unknown")
    model = str(invoker.get("model") or "unknown")
    generated_by = agent if model in {"", "none", "unknown"} else f"{agent}/{model}"
    date = created_at[:10]
    defaults = template.get("frontmatter_defaults", {})
    default_aliases = defaults.get("aliases", [])
    aliases_value = page.get("aliases", default_aliases)
    aliases = [str(item) for item in aliases_value if isinstance(item, str)]
    default_tags = defaults.get("tags", [PAGE_TAG[note_type]])
    tags = [str(item) for item in default_tags if isinstance(item, str)] or [
        PAGE_TAG[note_type]
    ]
    status = page.get("status", defaults.get("status", "seed"))
    cssclasses = defaults.get("cssclasses", [])
    if not isinstance(cssclasses, list):
        cssclasses = []
    lines = [
        "---",
        f"type: {PAGE_TYPE[note_type]}",
        *(
            [f"knowledge_shape: {_yaml_scalar(str(knowledge_shape))}"]
            if knowledge_shape is not None
            else []
        ),
        "tags:",
        *_yaml_list(tags, "  "),
        "topics:",
        *_yaml_list([_wikilink(item) for item in topic_paths], "  "),
        f"status: {status}",
        f"created: {_yaml_scalar(date)}",
        f"updated: {_yaml_scalar(date)}",
        "sources:",
        *_yaml_list(sources, "  "),
        f"source_count: {len(sources)}",
        "aliases:",
        *_yaml_list(aliases, "  "),
        *(
            ["cssclasses:", *_yaml_list([str(item) for item in cssclasses], "  ")]
            if cssclasses
            else []
        ),
        "origin: ai",
        f"author: {_yaml_scalar('ai:' + agent)}",
        "generated:",
        f"  by: {_yaml_scalar(generated_by)}",
        f"  at: {_yaml_scalar(created_at)}",
        "verified: []",
        "---",
        "",
        f"# {title}",
        "",
    ]
    summary = str(page.get("summary") or "").strip()
    if summary:
        lines.extend([summary, ""])
    for section in sections:
        lines.extend([
            f"## {str(section['heading']).strip()}",
            "",
            str(section["markdown"]).strip(),
            "",
        ])
    uncertainty = str(page.get("uncertainty") or "").strip()
    if uncertainty and not any(
        heading in {"limitations", "uncertainty"}
        for heading in headings
    ):
        lines.extend(["## Limitations", "", uncertainty, ""])
    if not any(str(item["heading"]).strip() == "Related" for item in sections):
        lines.extend(["## Related", "", *[f"- {_wikilink(item)}" for item in related], ""])
    if not any(str(item["heading"]).strip() == "Sources" for item in sections):
        lines.extend(["## Sources", "", *[f"- {source}" for source in sources], ""])
    return "create", target, "\n".join(lines)


def validate_semantic_epistemic(
    semantic: Dict[str, Any],
    assignment: Dict[str, Any],
) -> Dict[str, Any]:
    """Validate calibrated evidence routing without making confidence policy.

    These fields are machine-facing proposal evidence. They do not enter note
    frontmatter, and numeric confidence is retained only for later audit.
    """

    outcome = semantic.get("epistemic_outcome")
    if outcome not in EPISTEMIC_OUTCOMES:
        raise ValueError("semantic proposal requires a valid epistemic_outcome")
    confidence = semantic.get("confidence")
    if confidence is not None and (
        isinstance(confidence, bool)
        or not isinstance(confidence, (int, float))
        or confidence < 0
        or confidence > 1
    ):
        raise ValueError("confidence must be null or a number between 0 and 1")

    scope_limits = semantic.get("scope_limits")
    if (
        not isinstance(scope_limits, list)
        or any(not isinstance(item, str) or not item.strip() for item in scope_limits)
        or len(scope_limits) != len(set(scope_limits))
    ):
        raise ValueError("scope_limits must be unique non-empty strings")
    if outcome == "supported_with_scope" and not scope_limits:
        raise ValueError("supported_with_scope requires explicit scope_limits")
    if outcome != "supported_with_scope" and scope_limits:
        raise ValueError("scope_limits are valid only for supported_with_scope")

    decisions = semantic.get("context_decisions")
    expected_context = list(assignment.get("relevant_context_paths", []))
    consulted = {
        str(path)
        for path in semantic.get("consulted_context_paths", [])
        if isinstance(path, str)
    }
    if not isinstance(decisions, list):
        raise ValueError("context_decisions must be an array")
    decisions_by_path: Dict[str, Dict[str, Any]] = {}
    for decision in decisions:
        if not isinstance(decision, dict):
            raise ValueError("context_decisions must contain objects")
        path = decision.get("path")
        disposition = decision.get("decision")
        rationale = decision.get("rationale")
        if (
            not isinstance(path, str)
            or path not in expected_context
            or path in decisions_by_path
        ):
            raise ValueError("context_decisions paths must be unique bounded context paths")
        if disposition not in {"used", "relate", "declined"}:
            raise ValueError("context_decisions has an invalid decision")
        if not isinstance(rationale, str) or not rationale.strip():
            raise ValueError("every context decision requires a rationale")
        if disposition in {"used", "relate"} and path not in consulted:
            raise ValueError(
                "used or related context must be opened and listed as consulted"
            )
        decisions_by_path[path] = decision
    pages = semantic.get("pages", [])
    if not isinstance(pages, list):
        pages = []
    related_paths = set()
    for page in pages:
        if not isinstance(page, dict):
            continue
        page_related = page.get("related_paths", [])
        if not isinstance(page_related, list):
            raise ValueError("page related_paths must be an array")
        page_topics = page.get("topics", [])
        if not isinstance(page_topics, list):
            raise ValueError("page topics must be an array")
        related_paths.update(
            path
            for path in [*page_related, *page_topics]
            if isinstance(path, str)
        )
    outside_context = related_paths - set(expected_context)
    unopened = (related_paths - consulted) - outside_context
    declined = {
        path
        for path in related_paths
        if decisions_by_path.get(path, {}).get("decision") == "declined"
    }
    if outside_context or unopened or declined:
        categories = []
        if outside_context:
            categories.append(
                "outside bounded context: " + ", ".join(sorted(outside_context))
            )
        if unopened:
            categories.append("not opened: " + ", ".join(sorted(unopened)))
        if declined:
            categories.append("declined: " + ", ".join(sorted(declined)))
        raise ValueError(
            "related_paths must be bounded, opened, and used or related; "
            + "; ".join(categories)
        )
    normalized_decisions = [dict(item) for item in decisions]
    for path in sorted(related_paths):
        if path not in decisions_by_path:
            normalized_decisions.append(
                {
                    "path": path,
                    "decision": "relate",
                    "rationale": "Declared as a related path on a proposed page.",
                }
            )

    uncertainties = semantic.get("uncertainties")
    if not isinstance(uncertainties, list):
        raise ValueError("uncertainties must be an array")
    allowed_sources = set(
        assignment.get("evidence_source_refs", assignment.get("source_refs", []))
    )
    allowed_paths = set(expected_context)
    if isinstance(assignment.get("target"), str):
        allowed_paths.add(assignment["target"])
    material_unresolved = False
    normalized_uncertainties = []
    for uncertainty in uncertainties:
        if not isinstance(uncertainty, dict):
            raise ValueError("uncertainties must contain objects")
        category = uncertainty.get("category")
        statement = uncertainty.get("statement")
        material = uncertainty.get("material")
        source_refs = uncertainty.get("source_refs")
        affected_paths = uncertainty.get("affected_paths")
        resolution = uncertainty.get("resolution")
        if category not in UNCERTAINTY_CATEGORIES:
            raise ValueError("uncertainty has an invalid category")
        if not isinstance(statement, str) or not statement.strip():
            raise ValueError("uncertainty requires a statement")
        if not isinstance(material, bool):
            raise ValueError("uncertainty material must be boolean")
        if not isinstance(source_refs, list) or not all(
            isinstance(item, str) for item in source_refs
        ):
            raise ValueError("uncertainty source_refs must be unique bounded sources")
        if len(source_refs) != len(set(source_refs)) or not set(source_refs) <= allowed_sources:
            raise ValueError("uncertainty source_refs must be unique bounded sources")
        if not isinstance(affected_paths, list) or not all(
            isinstance(item, str) for item in affected_paths
        ):
            raise ValueError("uncertainty affected_paths must be unique bounded paths")
        if len(affected_paths) != len(set(affected_paths)) or not set(affected_paths) <= allowed_paths:
            raise ValueError("uncertainty affected_paths must be unique bounded paths")
        if not isinstance(resolution, dict):
            raise ValueError("uncertainty requires a typed resolution")
        action = resolution.get("action")
        resolved = resolution.get("resolved")
        rationale = resolution.get("rationale")
        context_paths = resolution.get("context_paths")
        if action not in RESOLUTION_ACTIONS or not isinstance(resolved, bool):
            raise ValueError("uncertainty resolution action or resolved flag is invalid")
        if not isinstance(rationale, str) or not rationale.strip():
            raise ValueError("uncertainty resolution requires a rationale")
        if not isinstance(context_paths, list) or not all(
            isinstance(item, str) for item in context_paths
        ):
            raise ValueError("uncertainty resolution used context outside the bounded contract")
        if len(context_paths) != len(set(context_paths)) or not set(context_paths) <= consulted:
            raise ValueError("uncertainty resolution used context outside the bounded contract")
        if action == "use_allowed_context":
            if not resolved or not context_paths:
                raise ValueError(
                    "use_allowed_context requires resolved=true and bounded context"
                )
        elif resolved:
            raise ValueError(f"{action} cannot claim the uncertainty is resolved")
        material_unresolved = material_unresolved or (material and not resolved)
        normalized_uncertainties.append(dict(uncertainty))

    contradiction = semantic.get("contradiction")
    if contradiction is not None and outcome != "needs_review":
        raise ValueError("a contradiction requires epistemic_outcome needs_review")
    if isinstance(contradiction, dict):
        contradiction_sources = {
            claim.get("source")
            for claim in contradiction.get("claims", [])
            if isinstance(claim, dict) and isinstance(claim.get("source"), str)
        }
        contradiction_paths = {
            path
            for path in contradiction.get("affected_notes", [])
            if isinstance(path, str)
        }
        expandable_evidence = set(
            assignment.get("expandable_evidence_refs", [])
        )
        if not (contradiction_sources & expandable_evidence) <= consulted:
            raise ValueError(
                "older contradiction evidence must be opened before comparison"
            )
        if not contradiction_paths <= consulted:
            raise ValueError(
                "affected Wiki pages must be opened before contradiction review"
            )
    if outcome in {"supported", "supported_with_scope"} and material_unresolved:
        raise ValueError("supported outcomes cannot contain unresolved material uncertainty")
    if outcome == "needs_review" and not (material_unresolved or contradiction):
        raise ValueError("needs_review requires material uncertainty or contradiction")
    if outcome == "abstain":
        if semantic.get("disposition") != "no_page":
            raise ValueError("abstain requires a no_page disposition")
        if not material_unresolved:
            raise ValueError("abstain requires unresolved material uncertainty")

    return {
        "outcome": outcome,
        "confidence": confidence,
        "scope_limits": list(scope_limits),
        "uncertainties": normalized_uncertainties,
        "context_decisions": normalized_decisions,
    }


def _bounded_semantic_assignment(
    root: Path,
    semantic: Dict[str, Any],
    work_contract: Dict[str, Any],
) -> Dict[str, Any]:
    semantic_contract = work_contract.get("semantic") or {}
    if (
        semantic_contract.get("semantic_contract_version")
        != SEMANTIC_CONTRACT_VERSION
        or semantic.get("semantic_contract_version")
        != SEMANTIC_CONTRACT_VERSION
    ):
        raise ValueError("semantic proposal uses an unsupported contract version")
    if semantic.get("contract_id") != semantic_contract.get("contract_id"):
        raise ValueError(
            "semantic proposal does not match the active contract "
            f"(received {semantic.get('contract_id')!r}; "
            f"expected {semantic_contract.get('contract_id')!r})"
        )
    assignment_id = semantic.get("assignment_id")
    assignment = next(
        (
            item
            for item in semantic_contract.get("assignments", [])
            if item.get("assignment_id") == assignment_id
        ),
        None,
    )
    if not assignment:
        raise ValueError("semantic proposal assignment is not active")
    source_hashes = assignment.get("source_hashes") or {}
    bounded_hashes = (
        source_hashes.items()
        if source_hashes
        else [
            (source_ref, assignment.get("source_sha256"))
            for source_ref in assignment["source_refs"]
        ]
    )
    for source_ref, expected_sha256 in bounded_hashes:
        source = resolve_relative(root, source_ref)
        if (
            not source.is_file()
            or content_sha256(source.read_bytes())
            != expected_sha256
        ):
            raise ValueError(f"source changed after preflight: {source_ref}")
    target = assignment.get("target")
    if target and file_sha256(resolve_relative(root, target)) != assignment.get(
        "target_base_sha256"
    ):
        raise ValueError(f"target changed after preflight: {target}")
    revision_base = assignment.get("revision_base")
    if isinstance(revision_base, dict):
        proposal_ref = revision_base.get("proposal_ref")
        base_proposal = (
            load_json(resolve_relative(root, proposal_ref))
            if isinstance(proposal_ref, str)
            else {}
        )
        if (
            base_proposal.get("proposal_id")
            != revision_base.get("proposal_id")
            or base_proposal.get("content_sha256")
            != revision_base.get("proposal_sha256")
        ):
            raise ValueError("review proposal changed after preflight")
        base_change = next(
            (
                change
                for change in base_proposal.get("changes", [])
                if isinstance(change, dict)
                and change.get("path") == target
                and change.get("operation")
                == revision_base.get("change_operation")
            ),
            None,
        )
        if (
            not base_change
            or content_sha256(base_change.get("content", ""))
            != revision_base.get("change_content_sha256")
        ):
            raise ValueError("review proposal content changed after preflight")
    rationale = semantic.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip():
        raise ValueError("semantic proposal requires a rationale")
    consulted = [
        str(item)
        for item in semantic.get("consulted_context_paths", [])
        if isinstance(item, str) and item.strip()
    ]
    if len(consulted) != len(set(consulted)):
        raise ValueError("consulted_context_paths must be unique")
    required_reads = set(assignment.get("read_paths", []))
    allowed_reads = (
        set(assignment.get("allowed_context_paths", []))
        | required_reads
        | set(assignment.get("relevant_context_paths", []))
        | set(assignment.get("expandable_evidence_refs", []))
    )
    if not required_reads <= set(consulted):
        raise ValueError("semantic proposal omitted a required bounded read")
    if not set(consulted) <= allowed_reads:
        raise ValueError(
            "semantic proposal consulted context outside its bounded contract"
        )
    pages = semantic.get("pages", [])
    if isinstance(pages, list):
        historical_sources = set(
            assignment.get("expandable_evidence_refs", [])
        )
        for page in pages:
            if not isinstance(page, dict):
                continue
            update_path = page.get("existing_path")
            if (
                page.get("action") == "update"
                and isinstance(update_path, str)
                and update_path
                in set(assignment.get("candidate_existing_paths", []))
                and update_path not in consulted
            ):
                raise ValueError("an existing Wiki page must be opened before update")
            for anchor in page.get("evidence_anchors", []):
                if not isinstance(anchor, dict):
                    continue
                source_ref = anchor.get("source_ref")
                if source_ref in historical_sources and source_ref not in consulted:
                    raise ValueError(
                        "historical evidence must be opened before it is cited"
                    )
    validate_semantic_epistemic(semantic, assignment)
    return assignment


def validate_no_page_disposition(
    root: Path,
    semantic: Dict[str, Any],
    work_contract: Dict[str, Any],
) -> Dict[str, Any]:
    assignment = _bounded_semantic_assignment(root, semantic, work_contract)
    if assignment.get("builder_mode") not in {
        "semantic_page_plan",
        "semantic_batch_plan",
    }:
        raise ValueError(
            "no_page is available only for a semantic page plan"
        )
    if "no_page" not in assignment.get("allowed_actions", []):
        raise ValueError("no_page is outside the bounded actions")
    if semantic.get("disposition") != "no_page":
        raise ValueError("semantic disposition must be no_page")
    if semantic.get("pages") != []:
        raise ValueError("no_page disposition requires an empty pages array")
    if assignment.get("builder_mode") == "semantic_batch_plan":
        validate_semantic_batch_plan(root, semantic, work_contract)
    return assignment


def validate_semantic_batch_plan(
    root: Path,
    semantic: Dict[str, Any],
    work_contract: Dict[str, Any],
) -> Dict[str, Any]:
    """Validate complete source accounting for one frozen Raw batch."""

    assignment = _bounded_semantic_assignment(root, semantic, work_contract)
    if assignment.get("builder_mode") != "semantic_batch_plan":
        return assignment
    pages = semantic.get("pages")
    if not isinstance(pages, list):
        raise ValueError("semantic batch plan requires a pages array")
    maximum = int(assignment.get("max_pages", 12))
    if len(pages) > maximum:
        raise ValueError(
            f"semantic batch plan exceeds its {maximum}-page limit"
        )
    disposition = semantic.get("disposition")
    if disposition == "propose_pages" and not pages:
        raise ValueError("semantic batch plan must propose at least one page")
    if disposition == "no_page" and pages:
        raise ValueError("no_page disposition requires an empty pages array")
    if disposition not in {"propose_pages", "no_page"}:
        raise ValueError("semantic batch plan requires a valid disposition")

    expected_sources = set(assignment["source_refs"])
    page_titles = [
        str(page.get("title") or "").strip()
        for page in pages
        if isinstance(page, dict)
    ]
    if len(page_titles) != len(pages) or any(not title for title in page_titles):
        raise ValueError("knowledge coverage requires a title for every page")
    if len({title.casefold() for title in page_titles}) != len(page_titles):
        raise ValueError("knowledge coverage page titles must be unique")
    pages_by_title = {
        str(page["title"]).strip(): page
        for page in pages
        if isinstance(page, dict)
    }
    candidates = semantic.get("knowledge_candidates")
    if not isinstance(candidates, list):
        raise ValueError("semantic batch plan requires knowledge_candidates")
    candidate_maximum = int(assignment.get("max_knowledge_candidates", 60))
    if len(candidates) > candidate_maximum:
        raise ValueError(
            "knowledge_candidates exceeds its "
            f"{candidate_maximum}-candidate limit"
        )
    if disposition == "propose_pages" and not candidates:
        raise ValueError("proposed pages require knowledge_candidates")
    labels = set()
    proposed_candidate_titles = set()
    for candidate_index, candidate in enumerate(candidates):
        if not isinstance(candidate, dict):
            raise ValueError("knowledge_candidates records must be objects")
        label = candidate.get("label")
        candidate_type = candidate.get("candidate_type")
        knowledge_shape = candidate.get("knowledge_shape")
        significance = candidate.get("significance")
        source_refs = candidate.get("evidence_source_refs")
        candidate_disposition = candidate.get("disposition")
        rationale = candidate.get("rationale")
        if not isinstance(label, str) or not label.strip():
            raise ValueError("knowledge_candidates requires a label")
        normalized_label = label.strip().casefold()
        if normalized_label in labels:
            raise ValueError("knowledge_candidates labels must be unique")
        labels.add(normalized_label)
        if candidate_type not in KNOWLEDGE_CANDIDATE_TYPES:
            raise ValueError("knowledge_candidates has an invalid candidate_type")
        # Candidate knowledge_shape was emitted by early v2 contracts. It is
        # now deprecated and deliberately ignored: the proposed page is the
        # single semantic authority for durable shape.
        entity_kind = candidate.get("entity_kind")
        aliases = candidate.get("aliases", [])
        attribution_roles = candidate.get("attribution_roles", [])
        if candidate_type == "entity":
            if entity_kind not in ENTITY_KINDS:
                raise ValueError(
                    "entity knowledge_candidates require a valid entity_kind"
                )
        elif entity_kind is not None:
            raise ValueError(
                "only entity knowledge_candidates may declare entity_kind"
            )
        if (
            not isinstance(aliases, list)
            or len(aliases) > 8
            or any(not isinstance(alias, str) or not alias.strip() for alias in aliases)
            or len({alias.strip().casefold() for alias in aliases}) != len(aliases)
            or normalized_label in {alias.strip().casefold() for alias in aliases}
        ):
            raise ValueError(
                "knowledge_candidates aliases must be unique source-supported names"
            )
        if (
            not isinstance(attribution_roles, list)
            or len(attribution_roles) > 6
            or len(set(attribution_roles)) != len(attribution_roles)
            or not set(attribution_roles) <= ATTRIBUTION_ROLES
            or (candidate_type != "entity" and attribution_roles)
        ):
            raise ValueError(
                "knowledge_candidates has invalid attribution_roles"
            )
        if significance not in KNOWLEDGE_CANDIDATE_SIGNIFICANCE:
            raise ValueError("knowledge_candidates has invalid significance")
        if (
            not isinstance(source_refs, list)
            or not source_refs
            or len(source_refs) != len(set(source_refs))
            or not set(source_refs) <= expected_sources
        ):
            raise ValueError(
                "knowledge_candidates evidence_source_refs must be bounded and unique"
            )
        if significance == "recurring_across_sources" and len(source_refs) < 2:
            raise ValueError(
                "recurring knowledge_candidates require at least two sources"
            )
        if candidate_disposition not in KNOWLEDGE_CANDIDATE_DISPOSITIONS:
            raise ValueError("knowledge_candidates has an invalid disposition")
        if not isinstance(rationale, str) or not rationale.strip():
            raise ValueError("knowledge_candidates requires a rationale")
        page_title = candidate.get("page_title")
        if candidate_disposition in {"proposed_page", "covered_by_page"}:
            if page_title not in pages_by_title:
                raise ValueError(
                    "knowledge_candidates page_title must name a proposed page"
                )
            page_sources = {
                anchor.get("source_ref")
                for anchor in pages_by_title[page_title].get(
                    "evidence_anchors", []
                )
                if isinstance(anchor, dict)
            }
            if not set(source_refs) & page_sources:
                raise ValueError(
                    "knowledge_candidates must share evidence with its page_title"
                )
        elif page_title is not None:
            raise ValueError(
                "deferred knowledge_candidates must omit page_title"
            )
        if candidate_disposition == "proposed_page":
            page = pages_by_title[page_title]
            note_type = str(page.get("note_type") or "").casefold()
            if candidate_type == "relationship":
                raise ValueError(
                    "relationship candidates must be covered by a page or deferred"
                )
            if candidate_type in {"concept", "entity", "topic"}:
                if note_type != candidate_type:
                    raise ValueError(
                        "foundational proposed_page candidate type must match its page"
                    )
            elif candidate_type == "synthesis" and note_type not in {
                "comparison",
                "project",
                "guide",
            }:
                raise ValueError(
                    "synthesis proposed_page candidate must map to a synthesis page"
                )
            if candidate_type == "topic" and significance != "recurring_across_sources":
                raise ValueError(
                    "Topic proposed_page candidates must recur across sources"
                )
            proposed_candidate_titles.add(page_title)
    if set(page_titles) != proposed_candidate_titles:
        raise ValueError(
            "every proposed page requires one matching proposed_page candidate"
        )
    candidates_by_label = {
        str(candidate.get("label") or "").strip().casefold(): candidate
        for candidate in candidates
        if isinstance(candidate, dict)
    }
    for required in assignment.get("required_entity_candidates", []):
        if not isinstance(required, dict):
            raise ValueError("required entity candidates must be objects")
        required_label = str(required.get("label") or "").strip()
        required_sources = set(required.get("source_refs") or [])
        required_roles = set(required.get("roles") or [])
        required_kind = str(required.get("entity_kind_hint") or "").strip()
        candidate = candidates_by_label.get(required_label.casefold())
        if (
            not candidate
            or candidate.get("candidate_type") != "entity"
            or candidate.get("significance") != "recurring_across_sources"
            or not required_sources
            <= set(candidate.get("evidence_source_refs") or [])
            or not required_roles
            <= set(candidate.get("attribution_roles") or [])
            or (required_kind and candidate.get("entity_kind") != required_kind)
        ):
            raise ValueError(
                "knowledge_candidates must account for each required recurring attributed entity"
            )
    if disposition == "no_page" and any(
        candidate.get("disposition") != "deferred"
        for candidate in candidates
        if isinstance(candidate, dict)
    ):
        raise ValueError(
            "no_page knowledge_candidates must all be deferred"
        )
    for page in pages:
        if not isinstance(page, dict) or page.get("action") != "create":
            continue
        if str(page.get("note_type") or "").casefold() != "topic":
            continue
        related = {
            *page.get("related_paths", []),
            *page.get("related_page_titles", []),
        }
        topic_sources = {
            anchor.get("source_ref")
            for anchor in page.get("evidence_anchors", [])
            if isinstance(anchor, dict) and anchor.get("source_ref")
        }
        if len(related) < 3 or len(topic_sources) < 2:
            raise ValueError(
                "new Topic pages require three related pages and two evidence sources"
            )

    coverage = semantic.get("source_coverage")
    if not isinstance(coverage, list):
        raise ValueError("semantic batch plan requires source_coverage")
    records: Dict[str, Dict[str, Any]] = {}
    for record in coverage:
        if not isinstance(record, dict):
            raise ValueError("source_coverage records must be objects")
        source_ref = record.get("source_ref")
        status = record.get("status")
        rationale = record.get("rationale")
        if not isinstance(source_ref, str) or not source_ref:
            raise ValueError("source_coverage requires source_ref")
        if source_ref in records:
            raise ValueError(
                f"source_coverage contains a duplicate: {source_ref}"
            )
        if status not in BATCH_SOURCE_STATUSES:
            raise ValueError(
                f"source_coverage has an invalid status: {source_ref}"
            )
        if not isinstance(rationale, str) or not rationale.strip():
            raise ValueError(
                f"source_coverage requires a rationale: {source_ref}"
            )
        records[source_ref] = record
    if set(records) != expected_sources:
        missing = sorted(expected_sources - set(records))
        extra = sorted(set(records) - expected_sources)
        detail = []
        if missing:
            detail.append("missing " + ", ".join(missing))
        if extra:
            detail.append("unexpected " + ", ".join(extra))
        raise ValueError(
            "source_coverage must account for the exact batch: "
            + "; ".join(detail)
        )
    anchored_sources = {
        anchor.get("source_ref")
        for page in pages
        if isinstance(page, dict)
        for anchor in page.get("evidence_anchors", [])
        if isinstance(anchor, dict)
    }
    contradiction = semantic.get("contradiction")
    if isinstance(contradiction, dict):
        anchored_sources.update(
            claim.get("source")
            for claim in contradiction.get("claims", [])
            if isinstance(claim, dict) and claim.get("source")
        )
    for source_ref, record in records.items():
        supported = source_ref in anchored_sources
        if record["status"] == "supports_page" and not supported:
            raise ValueError(
                "supports_page requires an exact page evidence anchor: "
                + source_ref
            )
        if record["status"] != "supports_page" and supported:
            raise ValueError(
                "an anchored source must use supports_page: " + source_ref
            )
    if disposition == "no_page" and anchored_sources:
        raise ValueError("no_page batch cannot contain supported sources")
    return assignment


def build_semantic_proposal(
    root: Path,
    semantic: Dict[str, Any],
    work_contract: Dict[str, Any],
    *,
    run_id: str,
    created_at: str,
    invoker: Dict[str, Any],
    batch_pages: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Turn bounded semantic output into the canonical proposal envelope."""

    semantic_contract = work_contract.get("semantic") or {}
    batch_semantic = (
        {**semantic, "pages": batch_pages}
        if batch_pages is not None
        else semantic
    )
    assignment = _bounded_semantic_assignment(root, batch_semantic, work_contract)
    # Context relationships are declared once for the whole semantic batch.
    # The CLI later splits independent pages into flat Review cases, so validate
    # the relationship union against the original batch rather than against
    # each one-page projection in isolation.
    epistemic = validate_semantic_epistemic(batch_semantic, assignment)
    target = assignment.get("target")
    rationale = semantic["rationale"]
    mode = assignment.get("builder_mode")
    semantic_invoker = dict(invoker)
    for semantic_key, invoker_key in (
        ("agent_host", "agent"),
        ("agent_integration", "integration"),
        ("model", "model"),
    ):
        value = semantic.get(semantic_key)
        if value is None:
            continue
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{semantic_key} must be a non-empty string")
        semantic_invoker[invoker_key] = value.strip()[:128]
    research_claim_refs: List[str] = []
    if mode in {"semantic_page_plan", "semantic_batch_plan"}:
        if semantic.get("disposition") != "propose_pages":
            raise ValueError("semantic page plan must propose_pages or use no_page")
        pages = semantic.get("pages")
        if not isinstance(pages, list) or not pages:
            raise ValueError("semantic page plan requires at least one page")
        maximum = int(assignment.get("max_pages", 5))
        if len(pages) > maximum:
            raise ValueError(
                f"semantic page plan exceeds its {maximum}-page limit"
            )
        if assignment.get("review_case_id"):
            revision_pages = batch_pages or pages
            review_target = assignment.get("target")
            target_updates = [
                page
                for page in revision_pages
                if page.get("action") == "update"
                and page.get("existing_path") == review_target
            ]
            if len(target_updates) != 1:
                raise ValueError(
                    "requested review revision requires exactly one bounded "
                    "update of its current target"
                )
            sibling_pages = [
                page for page in revision_pages if page not in target_updates
            ]
            if any(page.get("action") != "create" for page in sibling_pages):
                raise ValueError(
                    "requested review revision may add only one related create"
                )
            if len(sibling_pages) > int(
                assignment.get("revision_expansion_limit", 0)
            ):
                raise ValueError(
                    "requested review revision exceeds its related-page limit"
                )
        batch_target_by_title: Dict[str, str] = {}
        for batch_page in batch_pages or pages:
            batch_title = str(batch_page.get("title") or "").strip()
            if not batch_title:
                continue
            if batch_page.get("action") == "update":
                batch_target = batch_page.get("existing_path")
            else:
                batch_type = str(batch_page.get("note_type") or "").lower()
                batch_target = (
                    f"Wiki/{PAGE_FOLDER[batch_type]}/{_slug(batch_title)}.md"
                    if batch_type in PAGE_FOLDER
                    else None
                )
            if isinstance(batch_target, str):
                if batch_title in batch_target_by_title:
                    raise ValueError(
                        "semantic batch page titles must be unique for sibling links"
                    )
                batch_target_by_title[batch_title] = batch_target
        assignment_for_render = {
            **assignment,
            "root": str(root),
            "batch_target_by_title": batch_target_by_title,
            "batch_page_by_title": {
                str(batch_page.get("title") or "").strip(): batch_page
                for batch_page in batch_pages or pages
                if isinstance(batch_page, dict)
                and str(batch_page.get("title") or "").strip()
            },
        }
        pages = [
            _normalize_page_inline_relationships(
                root,
                page,
                assignment_for_render,
            )
            for page in pages
        ]
        rendered = [
            _render_page(
                page,
                {
                    **assignment_for_render,
                    "source_refs": (
                        sorted(
                            {
                                anchor.get("source_ref")
                                for anchor in page.get(
                                    "evidence_anchors",
                                    [],
                                )
                                if isinstance(anchor, dict)
                                and anchor.get("source_ref")
                            }
                        )
                        if mode == "semantic_batch_plan"
                        else assignment_for_render["source_refs"]
                    ),
                },
                created_at=created_at,
                invoker=semantic_invoker,
            )
            for page in pages
        ]
        paths = [item[1] for item in rendered]
        if len(paths) != len(set(paths)):
            raise ValueError("semantic page plan contains duplicate targets")
        changes = []
        for page, (operation, path, content) in zip(pages, rendered):
            change = {
                "operation": operation,
                "path": path,
                "content": content,
            }
            if operation == "create":
                template_ref = template_ref_for_note_type(
                    str(page.get("note_type") or "")
                )
                if template_ref:
                    change["template_ref"] = template_ref
            changes.append(change)
        base_targets = [
            {"path": path, "sha256": file_sha256(resolve_relative(root, path))}
            for operation, path, _ in rendered
            if operation == "replace"
        ]
        evidence_anchors = [
            anchor
            for page in pages
            for anchor in page.get("evidence_anchors", [])
        ]
        if assignment.get("research_package"):
            claim_map = {
                claim["claim_id"]: claim
                for claim in assignment["research_package"]["claims"]
            }
            research_claim_refs = sorted(
                {
                    claim_id
                    for page in pages
                    for section in [
                        *page.get("research_sections", []),
                        *page.get("research_section_updates", []),
                    ]
                    for claim_id in section.get("claim_refs", [])
                }
            )
            evidence_by_id = {
                record["evidence_id"]: record
                for record in assignment["research_package"]["records"]
            }
            evidence_anchors = []
            for claim_id in research_claim_refs:
                claim = claim_map.get(claim_id)
                if not claim or claim.get("verification_status") != "verified":
                    raise ValueError(
                        f"research claim is not verified: {claim_id}"
                    )
                for evidence_id in claim.get("evidence_refs", []):
                    record = evidence_by_id.get(evidence_id)
                    if not record or record.get("verification_status") not in {
                        "verified_exact",
                        "verified_normalized_whitespace",
                    }:
                        continue
                    anchor = {
                        "source_ref": record["source_ref"],
                        "anchor": record["exact_excerpt"],
                        "evidence_id": evidence_id,
                        "claim_id": claim_id,
                        "verification_status": record["verification_status"],
                        "source_sha256": record["source_body_sha256"],
                    }
                    if anchor not in evidence_anchors:
                        evidence_anchors.append(anchor)
        canonical_anchors = []
        for anchor in evidence_anchors:
            if anchor.get("source_ref") not in assignment["source_refs"]:
                raise ValueError("evidence anchor is outside the bounded sources")
            source_text = resolve_relative(root, anchor["source_ref"]).read_text(
                encoding="utf-8"
            )
            expected = " ".join(str(anchor.get("anchor", "")).split()).casefold()
            actual = " ".join(source_text.split()).casefold()
            if len(expected) < 12 or expected not in actual:
                raise ValueError(
                    "evidence anchor was not found verbatim in its bounded source"
                )
            canonical = dict(anchor)
            canonical["source_sha256"] = content_sha256(
                normalized_body(source_text)
            )
            canonical_anchors.append(canonical)
        evidence_anchors = canonical_anchors
        page_plan = pages
        overlap_candidates = sorted(
            {
                candidate
                for page in pages
                for candidate in _possible_page_overlap(
                    root,
                    page,
                    assignment.get("candidate_existing_paths", []),
                )
            }
        )
        contradiction = _semantic_contradiction(
            root,
            semantic.get("contradiction"),
            assignment,
            paths,
        )
    elif mode == "structured_concept":
        note = semantic.get("note")
        if not isinstance(note, dict):
            raise ValueError(
                "this assignment requires a structured note object"
            )
        content = _structured_concept(
            note,
            assignment,
            created_at=created_at,
            invoker=semantic_invoker,
        )
        changes = [{"operation": assignment["operation"], "path": target, "content": content}]
        base_targets = [{"path": target, "sha256": assignment.get("target_base_sha256")}]
        evidence_anchors = []
        page_plan = None
        overlap_candidates = []
        contradiction = None
    else:
        content = semantic.get("content")
        if not isinstance(content, str) or not content.strip():
            raise ValueError(
                "this assignment requires complete Markdown content"
            )
        changes = [{"operation": assignment["operation"], "path": target, "content": content}]
        base_targets = [{"path": target, "sha256": assignment.get("target_base_sha256")}]
        evidence_anchors = []
        page_plan = None
        overlap_candidates = []
        contradiction = None
    consulted = [
        str(item)
        for item in semantic.get("consulted_context_paths", [])
        if isinstance(item, str) and item.strip()
    ]
    relevant_context = set(assignment.get("relevant_context_paths", []))
    dependencies = [
        path
        for path in consulted
        if path in relevant_context and path not in set(paths)
    ]
    if assignment.get("source_state") == "gardening":
        dependencies = sorted(
            set(dependencies)
            | set(assignment.get("relevant_context_paths", []))
        )
    model = str(semantic_invoker.get("model") or "unknown")
    agent = {
        "host": str(semantic_invoker.get("agent") or "unknown"),
        "integration": str(
            semantic_invoker.get("integration") or "generic"
        ),
        "model": model,
    }
    provider = semantic.get("model_provider")
    if provider is None:
        provider = invoker.get("provider")
    if provider == "unknown":
        provider = None
    if provider is not None and not isinstance(provider, str):
        raise ValueError("model_provider must be a string or null")
    if provider is not None:
        agent["provider"] = provider
    reason_codes = list(assignment.get("reason_codes", []))
    if epistemic["outcome"] == "supported_with_scope":
        reason_codes.append("SEMANTIC_SCOPED")
    if epistemic["outcome"] == "needs_review" and any(
        item.get("material")
        and not (item.get("resolution") or {}).get("resolved")
        for item in epistemic["uncertainties"]
    ):
        reason_codes.extend(
            ["UNCERTAINTY_REVIEW_REQUIRED", "REVIEW_REQUIRED"]
        )
    if any(
        (item.get("resolution") or {}).get("resolved")
        for item in epistemic["uncertainties"]
    ):
        reason_codes.append("UNCERTAINTY_RESOLVED")
    source_refs = (
        sorted(
            {
                anchor.get("source_ref")
                for anchor in evidence_anchors
                if isinstance(anchor, dict) and anchor.get("source_ref")
            }
        )
        if mode == "semantic_batch_plan"
        else list(assignment["source_refs"])
    )
    if contradiction:
        reason_codes.append("CONFLICT_DETECTED")
        for claim in contradiction["claims"]:
            if claim["source"] not in source_refs:
                source_refs.append(claim["source"])
            evidence_anchors.append(
                {
                    "source_ref": claim["source"],
                    "anchor": claim["anchor"],
                    "source_sha256": claim["source_sha256"],
                }
            )
    if overlap_candidates:
        reason_codes.append("POSSIBLE_PAGE_OVERLAP")
    effective_policy = load_effective_policy(root)
    egress_attestation = semantic.get("model_egress_attestation")
    sent_paths = (
        egress_attestation.get("sent_paths")
        if isinstance(egress_attestation, dict)
        else None
    )
    egress = model_egress_evidence(
        root,
        effective_policy["knowledge_systems"],
        assignment.get(
            "allowed_context_paths",
            assignment.get("read_paths", []),
        ),
        requested_paths=consulted,
        host_sent_paths=sent_paths,
        external_model_processing=effective_policy.get("privacy", {}).get(
            "external_model_processing", "allow"
        ),
    )
    payload = {
        **protocol_fields(),
        "run_id": run_id,
        "created_at": created_at,
        "mode": effective_policy["mode"],
        "goal": str(semantic.get("goal") or rationale).strip(),
        "base_targets": base_targets,
        "changes": changes,
        "reason_codes": sorted(set(reason_codes)),
        "source_refs": sorted(set(source_refs)),
        "dependencies": dependencies,
        "semantic_contract_version": SEMANTIC_CONTRACT_VERSION,
        "epistemic": epistemic,
        "recall_cue": {
            **assignment.get("recall_cue", {}),
            "uncertainty_categories": sorted(
                {
                    item["category"]
                    for item in epistemic["uncertainties"]
                }
            ),
            "conflict_types": (
                [contradiction["conflict_type"]]
                if contradiction
                else []
            ),
            "requested_decision": epistemic["outcome"],
        },
        "model_provider": provider,
        "model_usage": semantic.get("usage"),
        "usage_measurement": {
            "source": (
                "host_reported"
                if isinstance(semantic.get("usage"), dict)
                else "not_reported"
            ),
            "assignment_estimate_is_total_provider_usage": False,
        },
        "model_egress": egress,
        "context_selection": {
            **assignment.get("context_selection", {}),
            "candidate_paths": list(
                assignment.get("relevant_context_paths", [])
            ),
            "consulted_paths": consulted,
        },
        "context_budget": dict(assignment.get("context_budget", {})),
        "agent": agent,
        "preflight_id": semantic.get("preflight_id"),
        "work_contract_id": semantic_contract["contract_id"],
        "rationale": rationale.strip(),
        "page_plan": page_plan,
        "evidence_anchors": evidence_anchors,
        **(
            {
                "gardening": {
                    "request_id": assignment.get("garden_request_id"),
                    "target": assignment.get("target"),
                    "candidate_paths": assignment.get(
                        "relevant_context_paths", []
                    ),
                    "mode": (assignment.get("gardening") or {}).get(
                        "mode", "connect"
                    ),
                    "batch_manifest_id": (assignment.get("gardening") or {}).get(
                        "batch_manifest_id"
                    ),
                    "batch_child_id": (assignment.get("gardening") or {}).get(
                        "batch_child_id"
                    ),
                    "batch_position": (assignment.get("gardening") or {}).get(
                        "batch_position"
                    ),
                    "batch_total": (assignment.get("gardening") or {}).get(
                        "batch_total"
                    ),
                }
            }
            if assignment.get("source_state") == "gardening"
            else {}
        ),
        **(
            {
                "origin_report_ref": assignment["research_package"][
                    "origin_report_ref"
                ],
                "evidence_lineage": {
                    "report_id": assignment["research_package"]["report_id"],
                    "report_ref": assignment["research_package"][
                        "origin_report_ref"
                    ],
                    "manifest_path": assignment["research_package"][
                        "manifest_path"
                    ],
                    "manifest_sha256": assignment["research_package"][
                        "manifest_sha256"
                    ],
                    "claim_refs": research_claim_refs,
                    "claims": [
                        claim
                        for claim in assignment["research_package"]["claims"]
                        if claim["claim_id"] in research_claim_refs
                    ],
                    "evidence": [
                        record
                        for record in assignment["research_package"]["records"]
                        if record["evidence_id"]
                        in {
                            evidence_id
                            for claim in assignment["research_package"]["claims"]
                            if claim["claim_id"] in research_claim_refs
                            for evidence_id in claim.get("evidence_refs", [])
                        }
                    ],
                },
            }
            if assignment.get("research_package")
            else {}
        ),
        "overlap_candidates": overlap_candidates,
        **({"contradiction": contradiction} if contradiction else {}),
        "semantic_input_sha256": content_sha256(semantic),
        **(
            {
                "review_case_id": assignment["review_case_id"],
                "review_case_revision": assignment["review_case_revision"],
                "review_case_etag": assignment.get("review_case_etag"),
            }
            if assignment.get("review_case_id")
            and any(
                change.get("path") == assignment.get("target")
                for change in changes
            )
            else {}
        ),
    }
    return normalize_proposal(payload)


def _policy_bearing_tags(policy: Dict[str, Any]) -> set[str]:
    tags = set()
    for record in [
        *policy.get("collections", []),
        *policy.get("protections", []),
    ]:
        selector = record.get("tag_selector") or {}
        tags.update(selector.get("tags") or [])
    return tags


def proposal_access_report(
    root: Path,
    proposal: Dict[str, Any],
    policy: Dict[str, Any],
    *,
    intent: str,
) -> Dict[str, Any]:
    """Evaluate every canonical proposal target through the shared PDP.

    This is a compatibility view: it does not insert fields into or rehash a
    legacy proposal.  Existing Molecular proposals receive a narrow synthetic
    request proof because their explicit command invocation predates v3.3's
    serialized human-request envelope.
    """

    compiled = policy["knowledge_systems"]
    changes = proposal.get("changes") or []
    targets = sorted(
        {
            str(path)
            for change in changes
            if isinstance(change, dict)
            for path in (change.get("path"), change.get("to"))
            if isinstance(path, str)
        }
    )
    request = proposal.get("human_request")
    if intent == "apply" and proposal.get("approved_from_proposal_id"):
        request = {
            "request_id": "approval-"
            + str(proposal.get("approved_from_proposal_id")),
            "requested_targets": targets,
            "requested_intents": ["apply"],
        }
    if not isinstance(request, dict) and proposal.get(
        "review_domain"
    ) == "molecular_zettelkasten":
        request = {
            "request_id": "legacy-" + str(proposal.get("proposal_id", "proposal")),
            "requested_targets": targets,
            "requested_intents": [intent],
        }
    policy_tags = _policy_bearing_tags(compiled)
    decisions = []
    denied_reasons = set()

    for change in changes:
        if not isinstance(change, dict):
            continue
        operation = change.get("operation")
        path = change.get("path")
        if not isinstance(path, str):
            continue
        current_tags: Optional[set[str]] = None
        target = None
        try:
            target = resolve_relative(root, path)
            if target.is_file():
                current_tags = read_frontmatter_tags(target)
        except (UnsafePathError, OSError, TagMetadataError):
            current_tags = None
        proposed_tags: Optional[set[str]] = None
        content = change.get("content")
        if isinstance(content, str) and operation in {"create", "replace"}:
            try:
                proposed_tags = frontmatter_tags(content)
            except TagMetadataError:
                proposed_tags = None

        if (
            operation == "replace"
            and current_tags is not None
            and proposed_tags is not None
            and (current_tags & policy_tags) != (proposed_tags & policy_tags)
        ):
            denied_reasons.add("ACCESS_PROTECTED_CLASSIFICATION_CHANGE")
            decisions.append(
                {
                    "allow": False,
                    "path": path,
                    "requested_intent": intent,
                    "policy_hash": compiled["policy_hash"],
                    "reason_codes": [
                        "ACCESS_PROTECTED_CLASSIFICATION_CHANGE"
                    ],
                    "operation": operation,
                }
            )
            continue

        tags = (
            proposed_tags
            if operation in {"create", "replace"}
            else current_tags
        )
        base_matches = True
        if target is not None:
            current_hash = file_sha256(target)
            declared = {
                item.get("path"): item.get("sha256")
                for item in proposal.get("base_targets", [])
                if isinstance(item, dict)
            }.get(path)
            base_matches = (
                current_hash is None
                if operation == "create"
                else current_hash is not None and current_hash == declared
            )
        context = {
            "operation": operation,
            "approved_targets": targets,
            "current_revision_matches": base_matches,
            "external_model_processing": policy.get("privacy", {}).get(
                "external_model_processing", "allow"
            ),
        }
        if isinstance(request, dict):
            context["human_request"] = request
        decision = evaluate_vault_access(
            root,
            compiled,
            path,
            intent,
            tags=tags,
            context=context,
        )
        decision["operation"] = operation
        decisions.append(decision)
        if not decision["allow"]:
            denied_reasons.update(decision["reason_codes"])

        if operation == "move" and isinstance(change.get("to"), str):
            destination = change["to"]
            destination_context = dict(context)
            destination_context["operation"] = "create"
            destination_decision = evaluate_vault_access(
                root,
                compiled,
                destination,
                intent,
                tags=current_tags,
                context=destination_context,
            )
            destination_decision["operation"] = "move_destination"
            decisions.append(destination_decision)
            if not destination_decision["allow"]:
                denied_reasons.update(destination_decision["reason_codes"])

    return {
        "allow": not denied_reasons and bool(decisions),
        "policy_hash": compiled["policy_hash"],
        "reason_codes": sorted(denied_reasons or {"ACCESS_ALLOWED"}),
        "decisions": decisions,
        "target_basis": targets,
    }


def _is_exact_durable_review_proposal(
    root: Path, proposal: Dict[str, Any]
) -> bool:
    """Grandfather only a proposal already sealed in the durable Review store."""

    proposal_id = proposal.get("proposal_id")
    if not isinstance(proposal_id, str):
        return False
    cases_root = review_cases_root(root)
    if not cases_root.is_dir():
        return False
    for candidate in cases_root.glob(
        f"case_*/proposals/{proposal_id}/proposal.json"
    ):
        try:
            stored = load_json(candidate)
        except (OSError, ValueError):
            continue
        if stored == proposal:
            return True
    return False


def validate_proposal(
    root: Path,
    payload: Dict[str, Any],
    *,
    allow_approved_molecular_synthesis: bool = False,
) -> Dict[str, Any]:
    issues: List[Dict[str, Any]] = []
    try:
        proposal = normalize_proposal(payload)
    except (ValueError, TypeError) as exc:
        return {
            "valid": False,
            "auto_eligible": False,
            "reason_codes": ["VALIDATION_FAILED"],
            "issues": [_issue("VALIDATION_FAILED", str(exc))],
            "proposal": payload,
        }

    for key, expected in protocol_fields().items():
        if proposal.get(key) != expected:
            issues.append(_issue("VALIDATION_FAILED", f"{key} must be {expected}"))
    if proposal["mode"] not in {"automatic", "review-first"}:
        issues.append(_issue("VALIDATION_FAILED", "mode must be automatic or review-first"))
    if not isinstance(proposal["changes"], list) or not proposal["changes"]:
        issues.append(_issue("VALIDATION_FAILED", "changes must be a non-empty array"))
    if not isinstance(proposal["base_targets"], list):
        issues.append(_issue("VALIDATION_FAILED", "base_targets must be an array"))

    known_codes = _known_reason_codes(root)
    for code in proposal.get("reason_codes", []):
        if code not in known_codes:
            issues.append(_issue("VALIDATION_FAILED", f"unknown reason code: {code}"))

    base_targets = {
        item.get("path"): item.get("sha256")
        for item in proposal.get("base_targets", [])
        if isinstance(item, dict) and isinstance(item.get("path"), str)
    }
    policy = load_effective_policy(root)
    molecular_issues, molecular_holds = validate_molecular_proposal(
        root,
        proposal,
        policy,
        allow_protected_synthesis=(
            allow_approved_molecular_synthesis
            or _is_exact_durable_review_proposal(root, proposal)
        ),
    )
    issues.extend(molecular_issues)
    limits = policy["limits"]
    privacy = policy.get("privacy", {})
    existing_touched = 0
    changed_lines = 0
    hold_codes = (
        set(proposal.get("reason_codes", [])) & AUTOMATIC_HOLD_CODES
    ) | molecular_holds
    access = proposal_access_report(
        root,
        proposal,
        policy,
        intent="propose",
    )
    if not access["allow"]:
        access_codes = set(access["reason_codes"]) - {"ACCESS_ALLOWED"}
        hold_codes.update(access_codes)
        issues.extend(
            _issue(
                code,
                "access policy denied proposal preparation",
            )
            for code in sorted(access_codes)
        )
    restricted_paths = tuple(
        str(item).rstrip("/") + "/"
        for item in privacy.get("restricted_paths", [])
        if isinstance(item, str) and item.strip()
    )
    restricted_sources = set(privacy.get("restricted_source_ids", []))
    source_refs = set(proposal.get("source_refs", []))
    if isinstance(proposal.get("page_plan"), list):
        evidence_issues = _validate_evidence_anchors(
            root,
            proposal.get("evidence_anchors"),
            source_refs,
        )
        issues.extend(evidence_issues)
        hold_codes.update(issue["code"] for issue in evidence_issues)
    if restricted_sources & source_refs:
        hold_codes.add("RESTRICTED_SOURCE")
    # Provider-derived projections can inform a proposal but can never be
    # auto-promoted. The managed Raw namespace is the authority boundary; this
    # avoids exposing a machine-only classifier in human-facing properties.
    for source_ref in source_refs:
        if not isinstance(source_ref, str):
            continue
        if source_ref.startswith("Raw/Memory Knowledge/"):
            hold_codes.update({"MEMORY_KNOWLEDGE_REVIEW_REQUIRED", "REVIEW_REQUIRED"})
    provider = (
        proposal.get("model_provider")
        or (proposal.get("agent") or {}).get("provider")
    )
    allowed_providers = set(privacy.get("allowed_model_providers", []))
    if allowed_providers and provider not in allowed_providers:
        hold_codes.add("RESTRICTED_SOURCE")
    if (
        privacy.get("external_model_processing") == "forbid"
        and provider not in {None, "local", "none", "deterministic"}
    ):
        hold_codes.add("RESTRICTED_SOURCE")
    if "CONFLICT_DETECTED" in proposal.get("reason_codes", []):
        contradiction_issues = _validate_contradiction(root, proposal.get("contradiction"))
        issues.extend(contradiction_issues)
        hold_codes.update(issue["code"] for issue in contradiction_issues)
    semantic_note_types = _semantic_note_types_by_path(proposal)
    seen_paths = set()
    for change in proposal.get("changes", []):
        if not isinstance(change, dict):
            issues.append(_issue("VALIDATION_FAILED", "every change must be an object"))
            continue
        operation = change.get("operation")
        rel = change.get("path")
        if not isinstance(rel, str):
            issues.append(_issue("VALIDATION_FAILED", "change path must be a string"))
            continue
        if rel in seen_paths:
            issues.append(_issue("VALIDATION_FAILED", f"duplicate change path: {rel}", rel))
            continue
        seen_paths.add(rel)
        try:
            target = resolve_relative(root, rel)
        except UnsafePathError as exc:
            issues.append(_issue("VALIDATION_FAILED", str(exc), rel))
            continue
        if not rel.startswith("Wiki/"):
            issues.append(_issue("VALIDATION_FAILED", "proposals may target only Wiki paths", rel))
        if restricted_paths and any(
            rel == prefix[:-1] or rel.startswith(prefix)
            for prefix in restricted_paths
        ):
            hold_codes.add("RESTRICTED_SOURCE")
        if operation in {"delete", "move"}:
            hold_codes.add("DESTRUCTIVE_CHANGE")
            current_hash = file_sha256(target)
            declared_base = base_targets.get(rel)
            if current_hash is None or declared_base != current_hash:
                hold_codes.add("TARGET_REVISION_CHANGED")
            if operation == "move":
                destination = change.get("to")
                if not isinstance(destination, str):
                    issues.append(_issue("VALIDATION_FAILED", "move requires a destination path", rel))
                else:
                    try:
                        destination_path = resolve_relative(root, destination)
                    except UnsafePathError as exc:
                        issues.append(_issue("VALIDATION_FAILED", str(exc), destination))
                    else:
                        if not destination.startswith("Wiki/"):
                            issues.append(
                                _issue(
                                    "VALIDATION_FAILED",
                                    "move destination must be inside Wiki",
                                    destination,
                                )
                            )
                        elif destination_path.exists():
                            hold_codes.add("TARGET_REVISION_CHANGED")
            continue
        if operation not in {"create", "replace"}:
            issues.append(_issue("VALIDATION_FAILED", f"unsupported operation: {operation}", rel))
            continue
        current_hash = file_sha256(target)
        declared_base = base_targets.get(rel)
        if operation == "create" and current_hash is not None:
            hold_codes.add("TARGET_REVISION_CHANGED")
        if operation == "replace":
            existing_touched += 1
            if current_hash is None or declared_base != current_hash:
                hold_codes.add("TARGET_REVISION_CHANGED")
            elif target.suffix == ".md":
                current_data, _ = parse_frontmatter(target.read_text(encoding="utf-8"))
                if current_data.get("status") in {"needs_review", "stale"}:
                    hold_codes.add("REVIEW_REQUIRED")
        content = change.get("content")
        if not isinstance(content, str):
            issues.append(_issue("VALIDATION_FAILED", "create/replace content must be text", rel))
            continue
        changed_lines += len(content.splitlines())
        if len(content.splitlines()) > limits["max_changed_lines_per_file"]:
            hold_codes.add("POLICY_SCOPE_EXCEEDED")
        if target.suffix == ".md":
            for note_issue in _validate_note(root, rel, content):
                issues.append(note_issue)
                hold_codes.add(note_issue["code"])
            semantic_note_type = semantic_note_types.get(rel)
            expected_template = (
                molecular_template_ref(
                    (proposal.get("molecular") or {}).get("note_type")
                )
                if proposal.get("review_domain")
                == "molecular_zettelkasten"
                else (
                    template_ref_for_note_type(semantic_note_type)
                    if semantic_note_type
                    else template_ref_for_target(rel)
                )
            )
            if operation == "create" and expected_template:
                if change.get("template_ref") != expected_template:
                    issue = _issue(
                        "INVALID_METADATA",
                        f"template_ref must be {expected_template}",
                        rel,
                    )
                    issues.append(issue)
                    hold_codes.add(issue["code"])
            current_content = (
                target.read_text(encoding="utf-8")
                if operation == "replace" and target.is_file()
                else None
            )
            structure_messages = (
                []
                if proposal.get("review_domain")
                == "molecular_zettelkasten"
                else structure_issues(
                    rel,
                    content,
                    operation=operation,
                    current_content=current_content,
                    expected_note_type=semantic_note_type,
                )
            )
            for message in structure_messages:
                issue = _issue("INVALID_METADATA", message, rel)
                issues.append(issue)
                hold_codes.add(issue["code"])

            gardening = proposal.get("gardening")
            if (
                isinstance(gardening, dict)
                and operation == "replace"
                and rel == gardening.get("target")
                and current_content is not None
            ):
                for message in _garden_structure_issues(
                    current_content,
                    content,
                    candidate_paths=gardening.get("candidate_paths", []),
                    mode=gardening.get("mode", "connect"),
                ):
                    issue = _issue("INVALID_METADATA", message, rel)
                    issues.append(issue)
                    hold_codes.add(issue["code"])

            proposed_data, _ = parse_frontmatter(content)
            proposed_origin = str(proposed_data.get("origin", "")).lower()
            allowed_origins = {"ai", "mixed"}
            if operation == "replace" and current_content:
                current_data, _ = parse_frontmatter(current_content)
                current_origin = str(current_data.get("origin", "")).lower()
                if current_origin in {"human", "mixed", "external"}:
                    allowed_origins = {"mixed"}
            if proposed_origin not in allowed_origins:
                expected = " or ".join(sorted(allowed_origins))
                issue = _issue(
                    "INVALID_METADATA",
                    (
                        f"origin must be {expected} for this "
                        f"agent-authored {operation}"
                    ),
                    rel,
                )
                issues.append(issue)
                hold_codes.add(issue["code"])

    if len(proposal.get("changes", [])) > limits["max_files_per_run"]:
        hold_codes.add("POLICY_SCOPE_EXCEEDED")
    if changed_lines > limits["max_changed_lines_per_run"]:
        hold_codes.add("POLICY_SCOPE_EXCEEDED")
    if existing_touched > limits["max_existing_notes_touched_without_review"]:
        hold_codes.add("POLICY_SCOPE_EXCEEDED")
    if len(proposal.get("changes", [])) > limits["max_auto_promotions_per_run"]:
        hold_codes.add("POLICY_SCOPE_EXCEEDED")
    if proposal["mode"] == "review-first":
        hold_codes.add("REVIEW_REQUIRED")

    fatal = [
        issue
        for issue in issues
        if issue["code"]
        in {"VALIDATION_FAILED", "MOLECULAR_PROTECTED_SYNTHESIS"}
    ]
    valid = not fatal
    auto_eligible = valid and not hold_codes
    reason_codes = sorted(set(proposal.get("reason_codes", [])) | hold_codes)
    reason_codes.append("VALIDATION_PASSED" if valid else "VALIDATION_FAILED")
    return {
        "valid": valid,
        "auto_eligible": auto_eligible,
        "reason_codes": sorted(set(reason_codes)),
        "issues": issues,
        "proposal": proposal,
        "access": access,
    }
