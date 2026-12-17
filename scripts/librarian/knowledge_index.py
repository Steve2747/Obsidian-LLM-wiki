"""Rebuildable, collection-scoped local knowledge index segments.

The index is deliberately a derived file projection, not a database or an
authority system.  Policy and Markdown remain authoritative; a fresh access
decision is made during both discovery and result use.  This keeps Garden and
Molecular collections usable without the managed Wiki catalog while leaving
``Wiki/catalog.jsonl`` completely untouched for existing consumers.
"""

from __future__ import annotations

from .locations import knowledge_path, resolve_locations, knowledge_locator, LocationError

import json
import os
import re
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from .contracts import content_sha256
from .collection_profiles import (
    CollectionProfileError,
    profile_reference_for_collection,
    resolve_note_type,
)
from .frontmatter import parse_frontmatter
from .knowledge_systems import evaluate_note_access, normalize_tags
from .molecular import NOTE_FOLDERS, clean_link
from .paths import knowledge_index_segment_path
from .revisions import RevisionLedgerError, load_revision_observations
from .storage import UnsafePathError, atomic_write_json, resolve_relative


INDEX_VERSION = "1.0.0"
RELATIONSHIP_VIEW_VERSION = "1.0.0"
DEFAULT_MAX_FILES = 500
DEFAULT_RRF_K = 60
_WIKILINK = re.compile(r"\[\[([^\]]+)\]\]")
_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9_/-]{1,}")
_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "be",
    "by",
    "can",
    "for",
    "from",
    "how",
    "in",
    "into",
    "is",
    "not",
    "of",
    "on",
    "or",
    "the",
    "this",
    "to",
    "with",
    "you",
    "your",
}
_STRUCTURAL_TAGS = {
    "active",
    "alloy",
    "archived",
    "atom",
    "concept",
    "entity",
    "garden",
    "molecular",
    "molecule",
    "project",
    "seed",
    "topic",
    "wiki",
}
_BRIDGE_MIN_SCORE = 12
_PAIR_MIN_SCORE = 6
_TENSION_DIRECT = re.compile(
    r"\b(?:contradic(?:t|ts|ted|tion)|conflict(?:s|ing)?|disagree(?:s|ment)?|"
    r"incompatib(?:le|ility)|cannot both)\b",
    re.IGNORECASE,
)
_TENSION_QUALIFICATION = re.compile(
    r"\b(?:except|exception|unless|only if|only when|does not apply|limited to)\b",
    re.IGNORECASE,
)
_TENSION_SUPERSESSION = re.compile(
    r"\b(?:supersed(?:e|ed|es|ing)|replaced by|deprecated|obsolete|no longer)\b",
    re.IGNORECASE,
)
_TENSION_TEMPORAL_OLD = re.compile(
    r"\b(?:previously|formerly|historical(?:ly)?|legacy|before)\b",
    re.IGNORECASE,
)
_TENSION_TEMPORAL_NEW = re.compile(
    r"\b(?:currently|now|current|modern|after|since)\b",
    re.IGNORECASE,
)
_TENSION_SCOPED = re.compile(
    r"\b(?:scoped? to|scope (?:is|of)|in this context|in the context of|"
    r"context-specific|only for|outside of|under these conditions)\b",
    re.IGNORECASE,
)


class KnowledgeIndexError(ValueError):
    pass


class ScanCancelled(KnowledgeIndexError):
    pass


def _values(value: Any) -> List[str]:
    if isinstance(value, str) and value.strip():
        text = value.strip()
        # The intentionally small frontmatter parser preserves inline YAML
        # lists as scalars.  Accept that established authoring form here,
        # rather than requiring a second YAML parser just for the index.
        if text.startswith("[") and text.endswith("]"):
            return sorted({item.strip().strip("'\"") for item in text[1:-1].split(",") if item.strip()})
        return [text]
    if isinstance(value, list):
        return sorted({str(item).strip() for item in value if str(item).strip()})
    return []


def _tokens(*values: Any) -> List[str]:
    found: Set[str] = set()
    for value in values:
        if isinstance(value, (list, tuple, set)):
            found.update(_tokens(*value))
        elif value is not None:
            found.update(
                token
                for word in _WORD.findall(str(value))
                for token in [word.casefold()]
                if token not in _STOPWORDS
            )
    return sorted(found)


def _first_paragraph(body: str) -> str:
    for paragraph in re.split(r"\n\s*\n", body):
        cleaned = " ".join(
            line.strip()
            for line in paragraph.splitlines()
            if line.strip()
            and not line.lstrip().startswith(("#", "```", "<!--"))
        )
        if cleaned:
            return cleaned[:800]
    return ""


def _title(frontmatter: Mapping[str, Any], body: str, fallback: str) -> str:
    value = frontmatter.get("title")
    if isinstance(value, str) and value.strip():
        return value.strip()
    for line in body.splitlines():
        if line.startswith("# ") and line[2:].strip():
            return line[2:].strip()
    return fallback


def _links(body: str) -> List[str]:
    return sorted({clean_link(value) for value in _WIKILINK.findall(body) if clean_link(value)})


def _semantic_values(
    frontmatter: Mapping[str, Any],
    aliases: Mapping[str, Sequence[str]],
    semantic_key: str,
    fallback: Sequence[str],
) -> List[str]:
    fields = aliases.get(semantic_key, fallback)
    values: Set[str] = set()
    for field in fields:
        values.update(_values(frontmatter.get(field)))
    return sorted(values)


def _lineage(
    frontmatter: Mapping[str, Any],
    aliases: Optional[Mapping[str, Sequence[str]]] = None,
) -> Dict[str, List[str]]:
    semantics = aliases or {}
    fields = {
        "lineage": _values(frontmatter.get("lineage")),
        "derived_from": _semantic_values(
            frontmatter, semantics, "derivation", ("derived_from",)
        ),
        "components": _semantic_values(
            frontmatter, semantics, "ingredient", ("components",)
        ),
        "related": _values(frontmatter.get("related")),
    }
    return {key: value for key, value in fields.items() if value}


def _catalog_projection(root: Path) -> Dict[str, Dict[str, Any]]:
    """Read the existing catalog only as an optional compatibility projection.

    No segment relies on it: a Garden-only or Molecular-only vault can have no
    ``Wiki`` directory at all.  Matching hashes are useful provenance for the
    managed-Wiki projection without changing the legacy catalog writer.
    """
    path = root / "Wiki" / "catalog.jsonl"
    if not path.is_file() or path.is_symlink():
        return {}
    records: Dict[str, Dict[str, Any]] = {}
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            item = json.loads(line)
            if isinstance(item, dict) and isinstance(item.get("path"), str):
                records[resolve_locations(root).note_relative(item["path"])] = item
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return records


def _latest_ledger_by_locator(root: Path) -> Tuple[Dict[Tuple[str, str], Dict[str, Any]], Optional[str]]:
    try:
        observations = load_revision_observations(root)
    except RevisionLedgerError as exc:
        # A corrupted operational ledger must never turn into a new authority
        # record.  The caller fails the affected rebuild closed with this issue.
        return {}, str(exc)
    latest: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for observation in observations:
        revision = observation["revision"]
        locator = revision["locator"]["path"]
        latest[(observation["collection_id"], resolve_locations(root).note_relative(locator))] = observation
    return latest, None


def _within(path: str, boundary: str) -> bool:
    return boundary == "." or path == boundary or path.startswith(boundary + "/")


def _safe_candidates(
    root: Path,
    roots: Sequence[str],
    *,
    excluded_roots: Sequence[str] = (),
) -> Iterable[str]:
    """Yield regular Markdown files without entering excluded or symlink roots."""
    seen: Set[str] = set()
    excluded = sorted(set(excluded_roots) | {".git", ".wanderloots-llm-wiki"})
    for root_rel in sorted(set(roots)):
        if any(_within(root_rel, boundary) for boundary in excluded):
            continue
        try:
            base = knowledge_path(root, root_rel, allow_root=True)
        except (UnsafePathError, LocationError):
            continue
        if not base.is_dir() or base.is_symlink():
            continue
        for current, dirs, files in os.walk(base, followlinks=False):
            current_path = Path(current)
            dirs[:] = sorted(
                name for name in dirs
                if not (current_path / name).is_symlink()
                and not any(
                    _within(
                        knowledge_locator(root, current_path / name),
                        boundary,
                    )
                    for boundary in excluded
                )
            )
            for filename in sorted(files):
                candidate = current_path / filename
                if candidate.suffix.lower() != ".md" or candidate.is_symlink() or not candidate.is_file():
                    continue
                try:
                    relative = knowledge_locator(root, candidate)
                except ValueError:
                    continue
                if any(_within(relative, boundary) for boundary in excluded):
                    continue
                if relative not in seen:
                    seen.add(relative)
                    yield relative


def _candidate_matches_collection(
    collection: Mapping[str, Any], path: str
) -> bool:
    """Apply metadata-free shape filters required by adopted layouts."""

    if collection.get("knowledge_system") == "wiki":
        if Path(path).name == "index.md":
            return False
        for root_rel in collection.get("discovery_roots", []):
            prefix = "" if root_rel == "." else root_rel.rstrip("/") + "/"
            if path in {prefix + "index.md", prefix + "log.md"}:
                return False
            if path.startswith(prefix + "Logs/"):
                return False
    if collection.get("source_profile") != "public-root-molecular":
        return True
    return Path(path).parent.name in set(NOTE_FOLDERS.values())


def _record_for_note(
    root: Path,
    policy: Dict[str, Any],
    collection: Dict[str, Any],
    path: str,
    *,
    ledger: Mapping[Tuple[str, str], Dict[str, Any]],
    catalog: Mapping[str, Dict[str, Any]],
    collection_profile: Optional[Mapping[str, Any]],
    external_model_processing: str,
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    decision = evaluate_note_access(root, policy, path, "index")
    if not decision.get("allow") or collection["collection_id"] not in decision.get("collection_ids", []):
        return None, None
    prior = ledger.get((collection["collection_id"], path))
    if prior and prior["revision"]["deleted"]:
        return None, {
            "path": path,
            "collection_id": collection["collection_id"],
            "object_id": prior["object_id"],
            "revision_id": prior["revision"]["revision_id"],
            "reason": "ledger_tombstone",
        }
    try:
        note_path = knowledge_path(root, path)
        raw = note_path.read_bytes()
        text = raw.decode("utf-8")
    except (UnsafePathError, OSError, UnicodeDecodeError):
        return None, None
    frontmatter, body = parse_frontmatter(text)
    content_hash = content_sha256(raw)
    revision = prior.get("revision") if prior else None
    revision_id = None
    revision_state = "unobserved"
    object_id = "path:" + path
    if prior:
        object_id = prior["object_id"]
        if revision and revision.get("content_sha256") == content_hash:
            revision_id = revision["revision_id"]
            revision_state = "observed"
        else:
            revision_state = "ledger_stale"
    tags = sorted(normalize_tags(_values(frontmatter.get("tags"))))
    aliases = _values(frontmatter.get("aliases"))
    title = _title(frontmatter, body, Path(path).stem)
    semantics = (
        collection_profile.get("semantic_aliases", {})
        if collection_profile
        else {}
    )
    lineage = _lineage(frontmatter, semantics)
    note_types = _semantic_values(
        frontmatter, semantics, "note_type", ("type",)
    )
    note_type = note_types[0] if note_types else ""
    type_resolution = (
        resolve_note_type(
            collection_profile,
            path=path,
            tags=tags,
            frontmatter=frontmatter,
        )
        if collection_profile
        else None
    )
    if type_resolution:
        note_type = type_resolution["canonical_type"].title()
    topics = _semantic_values(
        frontmatter, semantics, "topic", ("topics",)
    )
    sources = _semantic_values(
        frontmatter, semantics, "source", ("sources",)
    )
    cultivation_values = _semantic_values(
        frontmatter,
        semantics,
        "cultivation",
        ("cultivation", "Cultivation", "Growth Level"),
    )
    cultivation_aliases = {
        "seed": "Seed",
        "tree": "Tree",
        # Preserve gardens that used the earlier label while presenting one
        # shared Seed → Tree → Fruit vocabulary in the index and Rail.
        "growing": "Tree",
        "fruit": "Fruit",
    }
    cultivation = next(
        (
            cultivation_aliases[value.casefold()]
            for value in cultivation_values
            if value.casefold() in cultivation_aliases
        ),
        None,
    )
    if (
        collection["knowledge_system"] == "molecular"
        and collection.get("tag_selector") is None
        and Path(path).parent.name not in set(NOTE_FOLDERS.values())
        and note_type not in NOTE_FOLDERS
    ):
        return None, None
    shape = str(frontmatter.get("knowledge_shape", frontmatter.get("shape", ""))).strip()
    entity_names = sorted(set(_values(frontmatter.get("entities")) + ([title] if note_type.casefold() == "entity" else []) + aliases))
    model = evaluate_note_access(
        root,
        policy,
        path,
        "model",
        context={
            "external_model_processing": external_model_processing,
        },
    )
    advice = evaluate_note_access(root, policy, path, "advice")
    propose = evaluate_note_access(root, policy, path, "propose")
    record: Dict[str, Any] = {
        "path": path,
        "collection_id": collection["collection_id"],
        "knowledge_system": collection["knowledge_system"],
        "authority_mode": collection["authority_mode"],
        "object_id": object_id,
        "object_ref": object_id if prior else None,
        "revision_id": revision_id,
        "revision_state": revision_state,
        "content_sha256": content_hash,
        "title": title,
        "aliases": aliases,
        "type": note_type,
        "type_resolution": type_resolution,
        "status": str(frontmatter.get("status", "")).strip(),
        "origin": str(frontmatter.get("origin", "unknown")).strip().casefold()
        or "unknown",
        "verified": bool(frontmatter.get("verified")),
        "intended_output": (
            None
            if frontmatter.get("intended_output") in (None, "null", "~", [])
            else frontmatter.get("intended_output")
        ),
        "shape": shape,
        "topics": topics,
        "sources": sources,
        "cultivation": cultivation,
        "tags": tags,
        "entities": entity_names,
        "links": _links(body),
        "lineage": lineage,
        "summary": _first_paragraph(body),
        "lexical_terms": _tokens(
            title, aliases, entity_names, tags, topics, _first_paragraph(body)
        ),
        "model_eligible": bool(model.get("allow")),
        "model_reason_codes": model.get("reason_codes", []),
        "advice_eligible": bool(advice.get("allow")),
        "advice_reason_codes": advice.get("reason_codes", []),
        "proposal_eligible_now": bool(propose.get("allow")),
        "proposal_reason_codes": propose.get("reason_codes", []),
        "molecular_note_folder": next((folder for folder in NOTE_FOLDERS.values() if f"/{folder}/" in f"/{path}"), None),
    }
    projection = catalog.get(path)
    if projection and projection.get("content_sha256") == content_hash:
        record["catalog_projection"] = {"path": path, "content_sha256": content_hash}
    return record, None


def _target_key(value: str) -> str:
    return clean_link(value).casefold().lstrip("/")


def _edge_records(records: Sequence[Dict[str, Any]]) -> List[Dict[str, str]]:
    lookup: Dict[str, Set[str]] = defaultdict(set)
    for record in records:
        path = record["path"]
        bare = path[:-3] if path.endswith(".md") else path
        for key in (path, bare, Path(bare).name, record["title"], *record["aliases"]):
            if key:
                lookup[_target_key(key)].add(path)
    edges: Set[Tuple[str, str, str]] = set()
    for record in records:
        values: List[Tuple[str, str]] = [("wikilink", value) for value in record["links"]]
        for kind, targets in record["lineage"].items():
            values.extend((kind, target) for target in targets)
        for kind, target in values:
            for destination in sorted(lookup.get(_target_key(target), set())):
                if destination != record["path"]:
                    edges.add((record["path"], destination, kind))
    collection_id = records[0]["collection_id"] if records else ""
    return [
        {
            "collection_id": collection_id,
            "from": source,
            "to": destination,
            "kind": kind,
        }
        for source, destination, kind in sorted(edges)
    ]


def _segment_payload(collection: Dict[str, Any], records: List[Dict[str, Any]], tombstones: List[Dict[str, Any]], *, scanned: int, truncated: bool, ledger_issue: Optional[str]) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "index_version": INDEX_VERSION,
        "collection_id": collection["collection_id"],
        "knowledge_system": collection["knowledge_system"],
        "policy_hash": collection.get("policy_hash"),
        "records": sorted(records, key=lambda item: item["path"]),
        "edges": _edge_records(records),
        "tombstones": sorted(tombstones, key=lambda item: item["path"]),
        "stats": {"scanned": scanned, "indexed": len(records), "tombstoned": len(tombstones), "truncated": truncated},
    }
    if ledger_issue:
        payload["ledger_issue"] = ledger_issue
    payload["segment_sha256"] = content_sha256(payload)
    return payload


def rebuild_collection_segment(
    root: Path,
    policy: Dict[str, Any],
    collection_id: str,
    *,
    max_files: int = DEFAULT_MAX_FILES,
    cancelled: Optional[Callable[[], bool]] = None,
    persist: bool = True,
    external_model_processing: str = "allow",
) -> Dict[str, Any]:
    """Build one bounded segment; disabled collections perform no scan or write."""
    if not isinstance(max_files, int) or max_files < 1:
        raise KnowledgeIndexError("max_files must be a positive integer")
    collection = next((item for item in policy.get("collections", []) if item.get("collection_id") == collection_id), None)
    if collection is None:
        raise KnowledgeIndexError(f"unknown collection: {collection_id}")
    if not collection.get("enabled", True):
        return {"collection_id": collection_id, "skipped": "system_disabled", "stats": {"scanned": 0, "indexed": 0}}
    ledger, ledger_issue = _latest_ledger_by_locator(root)
    if ledger_issue:
        # A malformed ledger cannot prove which paths were tombstoned.  Do not
        # rebuild a potentially resurrected local projection until it is
        # repaired; this is safer than silently treating it as absent.
        local_collection = dict(collection)
        local_collection["policy_hash"] = policy.get("policy_hash")
        payload = _segment_payload(
            local_collection, [], [], scanned=0, truncated=False,
            ledger_issue=ledger_issue,
        )
        if persist:
            atomic_write_json(knowledge_index_segment_path(root, collection_id), payload)
        return payload
    collection_profile: Optional[Mapping[str, Any]] = None
    if collection.get("profile_id") is not None:
        try:
            collection_profile = profile_reference_for_collection(
                root, collection
            )
        except (CollectionProfileError, OSError, KeyError) as exc:
            raise KnowledgeIndexError(
                f"collection profile is unavailable for {collection_id}: {exc}"
            ) from exc
    catalog = _catalog_projection(root) if collection.get("knowledge_system") == "wiki" else {}
    excluded_roots = [
        root_rel
        for rule in policy.get("protections", [])
        if rule.get("enabled", True) and rule.get("effect") == "no_read"
        for root_rel in rule.get("roots", [])
    ]
    records: List[Dict[str, Any]] = []
    tombstones: List[Dict[str, Any]] = []
    scanned = 0
    truncated = False
    for path in _safe_candidates(
        root,
        collection.get("discovery_roots", []),
        excluded_roots=excluded_roots,
    ):
        if not _candidate_matches_collection(collection, path):
            continue
        if cancelled and cancelled():
            raise ScanCancelled(f"index scan cancelled after {scanned} candidate(s)")
        if scanned >= max_files:
            truncated = True
            break
        scanned += 1
        record, tombstone = _record_for_note(
            root,
            policy,
            collection,
            path,
            ledger=ledger,
            catalog=catalog,
            collection_profile=collection_profile,
            external_model_processing=external_model_processing,
        )
        if record:
            records.append(record)
        if tombstone:
            tombstones.append(tombstone)
    local_collection = dict(collection)
    local_collection["policy_hash"] = policy.get("policy_hash")
    payload = _segment_payload(local_collection, records, tombstones, scanned=scanned, truncated=truncated, ledger_issue=ledger_issue)
    if persist:
        atomic_write_json(knowledge_index_segment_path(root, collection_id), payload)
    return payload


def rebuild_knowledge_index(
    root: Path,
    policy: Dict[str, Any],
    *,
    max_files_per_collection: int = DEFAULT_MAX_FILES,
    cancelled: Optional[Callable[[], bool]] = None,
    persist: bool = True,
    external_model_processing: str = "allow",
) -> Dict[str, Any]:
    """Rebuild enabled collections independently, with no global catalog dependency."""
    segments = []
    for collection in sorted(policy.get("collections", []), key=lambda item: item["collection_id"]):
        segments.append(
            rebuild_collection_segment(
                root,
                policy,
                collection["collection_id"],
                max_files=max_files_per_collection,
                cancelled=cancelled,
                persist=persist,
                external_model_processing=external_model_processing,
            )
        )
    return {"index_version": INDEX_VERSION, "policy_hash": policy.get("policy_hash"), "segments": segments}


def load_collection_segment(root: Path, collection_id: str) -> Optional[Dict[str, Any]]:
    path = knowledge_index_segment_path(root, collection_id)
    if not path.is_file() or path.is_symlink():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or payload.get("collection_id") != collection_id:
        return None
    claimed = payload.get("segment_sha256")
    unsigned = {key: value for key, value in payload.items() if key != "segment_sha256"}
    if not isinstance(claimed, str) or claimed != content_sha256(unsigned):
        return None
    return payload


def _current_records(root: Path, policy: Dict[str, Any], segments: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    enabled = {item["collection_id"] for item in policy.get("collections", []) if item.get("enabled", True)}
    records = []
    current_hashes: Dict[str, Optional[str]] = {}
    for segment in segments:
        if segment.get("collection_id") not in enabled:
            continue
        for record in segment.get("records", []):
            if not isinstance(record, dict):
                continue
            access = evaluate_note_access(root, policy, record.get("path", ""), "index")
            if not access.get("allow") or record.get("collection_id") not in access.get("collection_ids", []):
                continue
            path = record.get("path")
            if not isinstance(path, str):
                continue
            if path not in current_hashes:
                try:
                    current = knowledge_path(root, path).read_bytes()
                except (UnsafePathError, OSError):
                    current_hashes[path] = None
                else:
                    current_hashes[path] = content_sha256(current)
            if current_hashes[path] != record.get("content_sha256"):
                continue
            records.append(record)
    return sorted(records, key=lambda item: (item["path"], item["collection_id"]))


def _relationship_endpoint(records: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Collapse collection memberships into one physical-note endpoint.

    A note may deliberately participate in more than one knowledge system.
    Keeping that as membership metadata avoids inventing duplicate graph nodes
    (and duplicate edges) for the same Markdown file.
    """

    ordered = sorted(records, key=lambda item: item["collection_id"])
    representative = ordered[0]
    memberships = [
        {
            key: record.get(key)
            for key in (
                "collection_id",
                "knowledge_system",
                "object_id",
                "revision_id",
                "content_sha256",
            )
        }
        for record in ordered
    ]
    return {
        "path": representative["path"],
        "title": representative.get("title", Path(representative["path"]).stem),
        "collection_ids": sorted(
            {str(record["collection_id"]) for record in ordered}
        ),
        "knowledge_systems": sorted(
            {str(record["knowledge_system"]) for record in ordered}
        ),
        "memberships": memberships,
    }


def _relationship_reference_kind(reference: str) -> str:
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", reference.strip()):
        return "external"
    return "internal"


def _relationship_id(
    *,
    source_path: str,
    kind: str,
    reference: str,
) -> str:
    # Resolution can legitimately change when a new note is added or policy
    # changes.  Identity therefore follows the authored reference itself, not
    # its current resolved/ambiguous/unresolved projection.
    digest = content_sha256(
        {
            "kind": kind,
            "reference": _target_key(reference),
            "source_path": source_path,
        }
    )
    return "relationship_" + digest[:24]


def _relationship_view_from_records(
    policy: Dict[str, Any],
    records: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    by_path: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for record in records:
        by_path[record["path"]].append(record)

    endpoints = {
        path: _relationship_endpoint(items)
        for path, items in sorted(by_path.items())
    }
    exact: Dict[str, Set[str]] = defaultdict(set)
    named: Dict[str, Set[str]] = defaultdict(set)
    for path, items in sorted(by_path.items()):
        bare = path[:-3] if path.endswith(".md") else path
        exact[_target_key(path)].add(path)
        exact[_target_key(bare)].add(path)
        names: Set[str] = {Path(bare).name}
        for record in items:
            names.add(str(record.get("title", "")))
            names.update(str(alias) for alias in record.get("aliases", []))
        for name in names:
            if name:
                named[_target_key(name)].add(path)

    relationships: List[Dict[str, Any]] = []
    seen: Set[Tuple[str, str, str]] = set()
    for source_path, items in sorted(by_path.items()):
        source = endpoints[source_path]
        references: Set[Tuple[str, str]] = set()
        for record in items:
            references.update(("wikilink", value) for value in record.get("links", []))
            references.update(("source", value) for value in record.get("sources", []))
            for kind, targets in record.get("lineage", {}).items():
                references.update((kind, value) for value in targets)
        for kind, reference in sorted(references):
            normalized = clean_link(reference).strip()
            if not normalized:
                continue
            dedupe_key = (source_path, kind, _target_key(normalized))
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)

            matches: Set[str] = set()
            status = "unresolved"
            if _relationship_reference_kind(normalized) == "external":
                status = "external"
            else:
                matches = exact.get(_target_key(normalized), set())
                if not matches:
                    matches = named.get(_target_key(normalized), set())
                if len(matches) == 1:
                    status = "resolved"
                elif len(matches) > 1:
                    status = "ambiguous"

            target_path = next(iter(matches)) if status == "resolved" else None
            target = endpoints.get(target_path) if target_path else None
            source_collections = set(source["collection_ids"])
            source_systems = set(source["knowledge_systems"])
            target_collections = set(target["collection_ids"]) if target else set()
            target_systems = set(target["knowledge_systems"]) if target else set()
            relationship = {
                "relationship_id": _relationship_id(
                    source_path=source_path,
                    kind=kind,
                    reference=normalized,
                ),
                "kind": kind,
                "status": status,
                "reference": normalized,
                "from": source,
                "to": target,
                "cross_collection": bool(
                    target and source_collections != target_collections
                ),
                "cross_system": bool(target and source_systems != target_systems),
            }
            if status == "ambiguous":
                relationship["candidate_count"] = len(matches)
            relationships.append(relationship)

    relationships.sort(key=lambda item: item["relationship_id"])
    counts = {
        status: sum(item["status"] == status for item in relationships)
        for status in ("resolved", "ambiguous", "unresolved", "external")
    }
    counts["cross_collection"] = sum(
        bool(item["cross_collection"]) for item in relationships
    )
    counts["cross_system"] = sum(
        bool(item["cross_system"]) for item in relationships
    )
    return {
        "relationship_view_version": RELATIONSHIP_VIEW_VERSION,
        "policy_hash": policy.get("policy_hash"),
        "relationships": relationships,
        "stats": counts,
    }


def project_relationship_view(
    root: Path,
    policy: Dict[str, Any],
    *,
    segments: Optional[Iterable[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Derive one policy-safe relationship view from current index records.

    The view is computed on demand and is never persisted as another graph or
    authority artifact.  Exact vault paths win.  Short names, titles, and
    aliases resolve only when they identify one visible physical note; an
    ambiguous reference remains explicitly unresolved rather than fanning out.
    Both endpoints come exclusively from ``_current_records``, which rechecks
    enabled collections, access policy, file presence, and content hashes.
    """

    loaded = list(segments) if segments is not None else [
        segment
        for item in policy.get("collections", [])
        if item.get("enabled", True)
        for segment in [load_collection_segment(root, item["collection_id"])]
        if segment
    ]
    return _relationship_view_from_records(
        policy, _current_records(root, policy, loaded)
    )


def _rank(query_tokens: Set[str], records: Sequence[Dict[str, Any]]) -> Dict[str, List[Tuple[float, Dict[str, Any]]]]:
    phrase = " ".join(sorted(query_tokens))
    ranks: Dict[str, List[Tuple[float, Dict[str, Any]]]] = defaultdict(list)
    for record in records:
        title_aliases = _tokens(record["title"], record.get("aliases", []))
        exact_entity = phrase and phrase in {" ".join(_tokens(name)) for name in record.get("entities", [])}
        title_score = len(query_tokens & set(title_aliases)) + (3 if exact_entity else 0)
        lexical_score = len(query_tokens & set(record.get("lexical_terms", [])))
        tag_score = len(query_tokens & set(_tokens(record.get("tags", []), record.get("topics", []))))
        if title_score:
            ranks["title_alias_entity"].append((float(title_score), record))
        if lexical_score:
            ranks["lexical"].append((float(lexical_score), record))
        if tag_score:
            ranks["tag_topic"].append((float(tag_score), record))
    for values in ranks.values():
        values.sort(key=lambda item: (-item[0], item[1]["path"], item[1]["collection_id"]))
    return ranks


def _related_from_view(
    start: str,
    relationships: Sequence[Mapping[str, Any]],
    *,
    hops: int,
    limit: int,
) -> List[Dict[str, Any]]:
    if hops < 0 or hops > 2:
        raise KnowledgeIndexError("hops must be between 0 and 2")
    adjacency: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for relationship in relationships:
        if relationship.get("status") != "resolved":
            continue
        source = relationship.get("from")
        target = relationship.get("to")
        if not isinstance(source, dict) or not isinstance(target, dict):
            continue
        source_path = source.get("path")
        target_path = target.get("path")
        if not isinstance(source_path, str) or not isinstance(target_path, str):
            continue
        if source_path == target_path:
            continue
        common = {
            "kind": relationship.get("kind"),
            "relationship_id": relationship.get("relationship_id"),
            "cross_collection": bool(relationship.get("cross_collection")),
            "cross_system": bool(relationship.get("cross_system")),
        }
        adjacency[source_path].append(
            {"path": target_path, "endpoint": target, **common}
        )
        adjacency[target_path].append(
            {"path": source_path, "endpoint": source, **common}
        )
    for values in adjacency.values():
        values.sort(
            key=lambda item: (
                item["path"],
                str(item.get("kind", "")),
                str(item.get("relationship_id", "")),
            )
        )
    queue = deque([(start, 0)])
    visited = {start}
    output: List[Dict[str, Any]] = []
    while queue and len(output) < limit:
        current, depth = queue.popleft()
        if depth >= hops:
            continue
        for edge in adjacency.get(current, []):
            target_path = edge["path"]
            if target_path in visited:
                continue
            visited.add(target_path)
            endpoint = edge["endpoint"]
            output.append(
                {
                    "path": target_path,
                    "kind": edge["kind"],
                    "hops": depth + 1,
                    "relationship_id": edge["relationship_id"],
                    "collection_ids": endpoint.get("collection_ids", []),
                    "knowledge_systems": endpoint.get("knowledge_systems", []),
                    "cross_collection": edge["cross_collection"],
                    "cross_system": edge["cross_system"],
                }
            )
            queue.append((target_path, depth + 1))
            if len(output) >= limit:
                break
    return output


def query_knowledge_index(
    root: Path,
    policy: Dict[str, Any],
    query: str,
    *,
    segments: Optional[Iterable[Dict[str, Any]]] = None,
    limit: int = 10,
    hops: int = 1,
) -> Dict[str, Any]:
    """Search local segments with transparent deterministic reciprocal-rank fusion."""
    if not isinstance(query, str) or not query.strip():
        raise KnowledgeIndexError("query must be non-empty text")
    if not isinstance(limit, int) or limit < 1:
        raise KnowledgeIndexError("limit must be a positive integer")
    loaded = list(segments) if segments is not None else [
        segment for item in policy.get("collections", [])
        if item.get("enabled", True)
        for segment in [load_collection_segment(root, item["collection_id"])] if segment
    ]
    records = _current_records(root, policy, loaded)
    ranks = _rank(set(_tokens(query)), records)
    fused: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for ranker, values in sorted(ranks.items()):
        for rank, (_, record) in enumerate(values, start=1):
            key = (record["collection_id"], record["path"])
            entry = fused.setdefault(key, {"record": record, "score": 0.0, "rrf": []})
            contribution = 1.0 / (DEFAULT_RRF_K + rank)
            entry["score"] += contribution
            entry["rrf"].append({"ranker": ranker, "rank": rank, "contribution": contribution})
    # Reuse the already revalidated records so a query does not hash every
    # visible note a second time merely to derive its relationship projection.
    relationship_view = _relationship_view_from_records(policy, records)
    all_relationships = relationship_view["relationships"]
    references_by_source: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for relationship in all_relationships:
        source_path = relationship.get("from", {}).get("path")
        if isinstance(source_path, str):
            references_by_source[source_path].append(relationship)
    results = []
    for entry in sorted(fused.values(), key=lambda item: (-item["score"], item["record"]["path"], item["record"]["collection_id"]))[:limit]:
        result = dict(entry["record"])
        result["score"] = entry["score"]
        result["rrf"] = entry["rrf"]
        result["relationships"] = _related_from_view(
            result["path"], all_relationships, hops=hops, limit=20
        )
        result["relationship_references"] = references_by_source.get(
            result["path"], []
        )
        results.append(result)
    return {"query": query, "fusion": {"algorithm": "reciprocal_rank_fusion", "k": DEFAULT_RRF_K, "rankers": sorted(ranks)}, "results": results}


def model_context_for_results(
    root: Path,
    policy: Dict[str, Any],
    results: Iterable[Mapping[str, Any]],
    *,
    external_model_processing: str = "allow",
) -> List[Dict[str, Any]]:
    """Produce egress-safe metadata only; ``no_model`` records never enter it."""
    allowed: List[Dict[str, Any]] = []
    fields = ("path", "collection_id", "object_id", "revision_id", "title", "aliases", "type", "status", "shape", "topics", "tags", "entities", "links", "lineage", "summary")
    for result in results:
        path = result.get("path")
        if not isinstance(path, str):
            continue
        access = evaluate_note_access(
            root,
            policy,
            path,
            "model",
            context={
                "external_model_processing": external_model_processing,
            },
        )
        if not access.get("allow") or result.get("collection_id") not in access.get("collection_ids", []):
            continue
        allowed.append({field: result[field] for field in fields if field in result})
    return allowed


def _opportunity_subject(record: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "collection_id": record["collection_id"],
        "path": record["path"],
        "object_id": record.get("object_id"),
        "revision_id": record.get("revision_id"),
        "content_sha256": record["content_sha256"],
        "title": record["title"],
    }


def _shared_signals(
    left: Mapping[str, Any], right: Mapping[str, Any]
) -> Tuple[int, List[Dict[str, Any]]]:
    signals: List[Dict[str, Any]] = []
    score = 0
    weighted = (
        ("entities", 5),
        ("topics", 4),
        ("tags", 3),
    )
    for field, weight in weighted:
        overlap = sorted(
            set(_tokens(left.get(field, [])))
            & set(_tokens(right.get(field, [])))
        )
        if field == "tags":
            overlap = [
                item for item in overlap if item not in _STRUCTURAL_TAGS
            ]
        if overlap:
            score += weight * len(overlap)
            signals.append({"kind": f"shared_{field}", "values": overlap})
    lexical = sorted(
        set(left.get("lexical_terms", []))
        & set(right.get("lexical_terms", []))
    )
    if len(lexical) >= 3:
        score += min(len(lexical), 8)
        signals.append(
            {"kind": "shared_lexical_terms", "values": lexical[:8]}
        )
    return score, signals


def _support_tier(*, score: int) -> str:
    """Return a deliberately qualitative, non-authoritative support label."""

    if score >= _BRIDGE_MIN_SCORE:
        return "strong"
    if score >= _PAIR_MIN_SCORE:
        return "moderate"
    return "limited"


def _local_neighborhoods(
    edges: Iterable[Tuple[str, str, str]],
    collection_id: str,
) -> Dict[str, Set[str]]:
    """Return the current same-collection one-hop neighborhood for each note."""

    neighborhoods: Dict[str, Set[str]] = defaultdict(set)
    for collection, source, target in edges:
        if collection != collection_id:
            continue
        neighborhoods[source].add(target)
        neighborhoods[target].add(source)
    return neighborhoods


def _is_possible_bridge(
    left: Mapping[str, Any],
    right: Mapping[str, Any],
    signals: Sequence[Mapping[str, Any]],
    score: int,
    neighborhoods: Mapping[str, Set[str]],
) -> bool:
    """Require both strong overlap and distinct existing local contexts."""

    if score < _BRIDGE_MIN_SCORE:
        return False
    strong_signal_kinds = {
        signal.get("kind")
        for signal in signals
        if signal.get("kind")
        in {"shared_entities", "shared_topics", "shared_tags", "shared_lexical_terms"}
    }
    if len(strong_signal_kinds) < 2:
        return False
    left_neighbors = neighborhoods.get(left["path"], set())
    right_neighbors = neighborhoods.get(right["path"], set())
    # A bridge needs two existing, meaningfully different local contexts.  A
    # pair of equally isolated notes is a possible connection, not a bridge.
    return (
        bool(left_neighbors)
        and bool(right_neighbors)
        and len(left_neighbors ^ right_neighbors) >= 2
    )


def _tension_cues(record: Mapping[str, Any]) -> Set[str]:
    """Extract only explicit textual cues; never infer tension from antonyms."""

    text = " ".join(
        str(record.get(key) or "") for key in ("title", "summary")
    )
    cues = set()
    if _TENSION_DIRECT.search(text):
        cues.add("explicit_conflict")
    if _TENSION_QUALIFICATION.search(text):
        cues.add("explicit_qualification")
    if _TENSION_SUPERSESSION.search(text):
        cues.add("explicit_supersession")
    if _TENSION_TEMPORAL_OLD.search(text):
        cues.add("temporal_past")
    if _TENSION_TEMPORAL_NEW.search(text):
        cues.add("temporal_current")
    if _TENSION_SCOPED.search(text):
        cues.add("explicit_scope")
    return cues


def _is_possible_tension(
    left: Mapping[str, Any], right: Mapping[str, Any], score: int
) -> Tuple[bool, List[str]]:
    """Gate tension on explicit conflict/qualification/supersession evidence.

    Temporal and scope wording is intentionally stricter: it must occur on
    both sides with a past/current contrast or an explicit scoped qualifier.
    This remains advisory language, not a contradiction classifier.
    """

    if score < _PAIR_MIN_SCORE:
        return False, []
    left_cues = _tension_cues(left)
    right_cues = _tension_cues(right)
    all_cues = left_cues | right_cues
    direct = {
        "explicit_conflict",
        "explicit_qualification",
        "explicit_supersession",
    }
    if all_cues & direct:
        return True, sorted(all_cues)
    temporal_contrast = (
        "temporal_past" in all_cues and "temporal_current" in all_cues
    )
    scoped_pair = (
        "explicit_scope" in left_cues and "explicit_scope" in right_cues
    )
    if temporal_contrast or scoped_pair:
        return True, sorted(all_cues)
    return False, []


def _opportunity(
    *,
    policy_hash: str,
    kind: str,
    collection_id: str,
    knowledge_system: str,
    subjects: Sequence[Mapping[str, Any]],
    evidence_basis: str,
    reason_codes: Sequence[str],
    signals: Sequence[Mapping[str, Any]],
    score: int,
    guidance: str,
) -> Dict[str, Any]:
    subject_records = [_opportunity_subject(item) for item in subjects]
    identity = {
        "kind": kind,
        "collection_id": collection_id,
        "subjects": [
            {
                "object_id": item.get("object_id"),
                "revision_id": item.get("revision_id"),
                "path": item["path"],
                "content_sha256": item["content_sha256"],
            }
            for item in subject_records
        ],
        "signals": list(signals),
    }
    return {
        "opportunity_version": "1.0.0",
        "opportunity_id": "opportunity_" + content_sha256(identity)[:24],
        "kind": kind,
        "collection_id": collection_id,
        "knowledge_system": knowledge_system,
        "policy_hash": policy_hash,
        "subjects": subject_records,
        "evidence_basis": evidence_basis,
        "reason_codes": sorted(set(reason_codes)),
        "signals": list(signals),
        "score": score,
        "support_tier": _support_tier(score=score),
        "guidance": guidance,
        "allowed_actions": ["compare", "open", "save", "dismiss"],
        "creates_review_case": False,
        "model_calls": 0,
    }


def opportunity_status(
    root: Path,
    policy: Dict[str, Any],
    opportunity: Mapping[str, Any],
) -> Dict[str, Any]:
    """Recheck an advisory opportunity without treating it as authority."""

    reasons = []
    if opportunity.get("policy_hash") != policy.get("policy_hash"):
        reasons.append("OPPORTUNITY_POLICY_CHANGED")
    for subject in opportunity.get("subjects", []):
        if not isinstance(subject, Mapping):
            reasons.append("OPPORTUNITY_SUBJECT_INVALID")
            continue
        path = subject.get("path")
        if not isinstance(path, str):
            reasons.append("OPPORTUNITY_SUBJECT_INVALID")
            continue
        access = evaluate_note_access(root, policy, path, "advice")
        if not access.get("allow"):
            reasons.append("OPPORTUNITY_ACCESS_CHANGED")
            continue
        try:
            current_hash = content_sha256(
                knowledge_path(root, path).read_bytes()
            )
        except (UnsafePathError, OSError):
            reasons.append("OPPORTUNITY_SUBJECT_MISSING")
            continue
        if current_hash != subject.get("content_sha256"):
            reasons.append("OPPORTUNITY_REVISION_CHANGED")
    return {
        "opportunity_id": opportunity.get("opportunity_id"),
        "status": "stale" if reasons else "current",
        "reason_codes": sorted(set(reasons)),
    }


def _select_opportunity_presentation(
    candidates: Sequence[Dict[str, Any]], budget: int
) -> List[Dict[str, Any]]:
    """Keep the attention budget separate from the complete eligible pool.

    The first pass gives each intent/kind one deterministic slot in rank order;
    the second fills the remaining budget by rank.  The projection remains an
    advisory list, so this changes presentation breadth rather than authority.
    """

    ranked = sorted(
        candidates,
        key=lambda item: (
            -item["score"],
            item["kind"],
            item["opportunity_id"],
        ),
    )
    selected: List[Dict[str, Any]] = []
    selected_ids: Set[str] = set()
    seen_kinds: Set[str] = set()
    for candidate in ranked:
        if candidate["kind"] in seen_kinds:
            continue
        selected.append(candidate)
        selected_ids.add(candidate["opportunity_id"])
        seen_kinds.add(candidate["kind"])
        if len(selected) == budget:
            return selected
    for candidate in ranked:
        if candidate["opportunity_id"] in selected_ids:
            continue
        selected.append(candidate)
        if len(selected) == budget:
            break
    return selected


def project_knowledge_opportunities(
    root: Path,
    policy: Dict[str, Any],
    *,
    segments: Optional[Iterable[Dict[str, Any]]] = None,
    collection_id: Optional[str] = None,
    knowledge_system: Optional[str] = None,
    limit: int = 12,
    offset: int = 0,
    _validated_records: Optional[Iterable[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Project bounded, zero-call connection advice from current segments.

    These records suggest attention only.  They never assert a relationship,
    modify Markdown, or create Review work.
    """

    if not isinstance(limit, int) or limit < 1 or limit > 100:
        raise KnowledgeIndexError("opportunity limit must be between 1 and 100")
    if not isinstance(offset, int) or offset < 0:
        raise KnowledgeIndexError("opportunity offset must be zero or greater")
    if knowledge_system is not None and knowledge_system not in {
        "wiki",
        "garden",
        "molecular",
    }:
        raise KnowledgeIndexError("unknown opportunity knowledge system")
    loaded = list(segments) if segments is not None else [
        segment
        for item in policy.get("collections", [])
        if item.get("enabled", True)
        for segment in [load_collection_segment(root, item["collection_id"])]
        if segment
    ]
    indexed_records = [
        record
        for segment in loaded
        for record in segment.get("records", [])
        if isinstance(record, dict)
    ]
    segment_truncated = any(
        bool((segment.get("stats") or {}).get("truncated"))
        for segment in loaded
    )
    # Practice projections can share one already revalidated record set.  The
    # underscored argument is deliberately internal: callers must not bypass
    # the current-file and access checks performed by ``_current_records``.
    current_records = (
        list(_validated_records)
        if _validated_records is not None
        else _current_records(root, policy, loaded)
    )
    if collection_id is not None:
        indexed_records = [
            item for item in indexed_records
            if item.get("collection_id") == collection_id
        ]
        current_records = [
            item for item in current_records
            if item["collection_id"] == collection_id
        ]
    if knowledge_system is not None:
        indexed_records = [
            item for item in indexed_records
            if item.get("knowledge_system") == knowledge_system
        ]
        current_records = [
            item for item in current_records
            if item.get("knowledge_system") == knowledge_system
        ]
    # Opportunities are advice, so their eligible pool is re-evaluated through
    # the shared PDP at projection time rather than trusting stale index flags.
    records = []
    for record in current_records:
        access = evaluate_note_access(root, policy, record["path"], "advice")
        if (
            access.get("allow")
            and record["collection_id"] in access.get("collection_ids", [])
        ):
            records.append(record)
    by_collection: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for record in records:
        by_collection[record["collection_id"]].append(record)
    current_paths: Dict[str, Set[str]] = defaultdict(set)
    for record in records:
        current_paths[record["collection_id"]].add(record["path"])
    edges = {
        (edge.get("collection_id"), edge.get("from"), edge.get("to"))
        for segment in loaded
        for edge in segment.get("edges", [])
        if isinstance(edge, dict)
        and edge.get("from")
        in current_paths.get(edge.get("collection_id", ""), set())
        and edge.get("to")
        in current_paths.get(edge.get("collection_id", ""), set())
    }
    candidates = []
    for selected_collection, items in sorted(by_collection.items()):
        system = items[0]["knowledge_system"]
        neighborhoods = _local_neighborhoods(edges, selected_collection)
        connected = {
            path
            for collection, source, target in edges
            if collection == selected_collection
            for path in (source, target)
        }
        for record in items:
            if record["path"] in connected:
                continue
            candidates.append(
                _opportunity(
                    policy_hash=policy["policy_hash"],
                    kind="unconnected_note",
                    collection_id=selected_collection,
                    knowledge_system=system,
                    subjects=[record],
                    evidence_basis=(
                        "source_backed"
                        if system == "wiki" and record.get("sources")
                        else "note_linked"
                    ),
                    reason_codes=["OPPORTUNITY_UNCONNECTED"],
                    signals=[{"kind": "explicit_connections", "count": 0}],
                    score=1,
                    guidance=(
                        "Review this note for a meaningful human-authored "
                        "connection; leaving it unconnected is also valid."
                    ),
                )
            )
        for index, left in enumerate(items):
            for right in items[index + 1 :]:
                if (
                    (selected_collection, left["path"], right["path"])
                    in edges
                    or (
                        selected_collection,
                        right["path"],
                        left["path"],
                    )
                    in edges
                ):
                    continue
                score, signals = _shared_signals(left, right)
                if score < _PAIR_MIN_SCORE:
                    continue
                molecular_pair = (
                    system == "molecular"
                    and left.get("type") == "Atom"
                    and right.get("type") == "Atom"
                )
                bridge_pair = _is_possible_bridge(
                    left,
                    right,
                    signals,
                    score,
                    neighborhoods,
                )
                kind = (
                    "molecular_composition"
                    if molecular_pair
                    else "possible_bridge"
                    if bridge_pair
                    else "possible_connection"
                )
                evidence_basis = (
                    "source_backed"
                    if system == "wiki"
                    and left.get("sources")
                    and right.get("sources")
                    else "note_linked"
                )
                candidates.append(
                    _opportunity(
                        policy_hash=policy["policy_hash"],
                        kind=kind,
                        collection_id=selected_collection,
                        knowledge_system=system,
                        subjects=[left, right],
                        evidence_basis=evidence_basis,
                        reason_codes=[
                            "OPPORTUNITY_MOLECULAR_COMPOSITION"
                            if molecular_pair
                            else "OPPORTUNITY_POSSIBLE_BRIDGE"
                            if bridge_pair
                            else "OPPORTUNITY_POSSIBLE_CONNECTION"
                        ],
                        signals=(
                            [
                                *signals,
                                {
                                    "kind": "different_local_neighborhoods",
                                    "count": len(
                                        neighborhoods.get(left["path"], set())
                                        ^ neighborhoods.get(right["path"], set())
                                    ),
                                },
                            ]
                            if bridge_pair and not molecular_pair
                            else signals
                        ),
                        score=score,
                        guidance=(
                            "Consider whether these atoms belong in a "
                            "human-authored Molecule."
                            if molecular_pair
                            else "Possible bridge: these notes share strong signals "
                            "but sit in different local neighborhoods. Compare them; "
                            "do not infer a relationship from this advice."
                            if bridge_pair
                            else "Compare these notes and decide whether an "
                            "explicit human-authored connection is useful."
                        ),
                    )
                )
                if bridge_pair and molecular_pair:
                    candidates.append(
                        _opportunity(
                            policy_hash=policy["policy_hash"],
                            kind="possible_bridge",
                            collection_id=selected_collection,
                            knowledge_system=system,
                            subjects=[left, right],
                            evidence_basis=evidence_basis,
                            reason_codes=["OPPORTUNITY_POSSIBLE_BRIDGE"],
                            signals=[
                                *signals,
                                {
                                    "kind": "different_local_neighborhoods",
                                    "count": len(
                                        neighborhoods.get(left["path"], set())
                                        ^ neighborhoods.get(right["path"], set())
                                    ),
                                },
                            ],
                            score=score,
                            guidance=(
                                "Possible bridge: these notes share strong signals "
                                "but sit in different local neighborhoods. Compare "
                                "them; do not infer a relationship from this advice."
                            ),
                        )
                    )
                tension, tension_cues = _is_possible_tension(left, right, score)
                if tension:
                    candidates.append(
                        _opportunity(
                            policy_hash=policy["policy_hash"],
                            kind="possible_tension",
                            collection_id=selected_collection,
                            knowledge_system=system,
                            subjects=[left, right],
                            evidence_basis=evidence_basis,
                            reason_codes=["OPPORTUNITY_POSSIBLE_TENSION"],
                            signals=[
                                *signals,
                                {
                                    "kind": "explicit_tension_cues",
                                    "values": tension_cues,
                                },
                            ],
                            score=score,
                            guidance=(
                                "Possible tension: explicit qualification, conflict, "
                                "supersession, temporal, or scope language merits a "
                                "comparison. This is not a contradiction finding."
                            ),
                        )
                    )
    ordered = _select_opportunity_presentation(
        candidates, max(1, len(candidates))
    )
    selected = ordered[offset : offset + limit]
    eligible_collections = sorted(
        {record["collection_id"] for record in records}
    )
    return {
        "opportunity_version": "1.0.0",
        "policy_hash": policy.get("policy_hash"),
        "collection_id": collection_id,
        "knowledge_system": knowledge_system,
        "opportunities": selected,
        "eligible_pool": {
            "complete": not segment_truncated,
            "segment_truncated": segment_truncated,
            "indexed_records": len(indexed_records),
            "current_records": len(current_records),
            "eligible_records": len(records),
            "ineligible_records": max(0, len(indexed_records) - len(records)),
            "collection_ids": eligible_collections,
            "candidate_opportunities": len(candidates),
        },
        "counts": {
            "available": len(candidates),
            "returned": len(selected),
        },
        "attention_limit": limit,
        "presentation_budget": {
            "limit": limit,
            "offset": offset,
            "returned": len(selected),
            "remaining": max(0, len(candidates) - offset - len(selected)),
            "selection": "ranked_intent_diversified",
        },
        "next_offset": (
            offset + len(selected)
            if offset + len(selected) < len(candidates)
            else None
        ),
        "truncated": offset + len(selected) < len(candidates),
        "model_calls": 0,
        "creates_review_cases": False,
    }
