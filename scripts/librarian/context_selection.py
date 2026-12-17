"""Deterministic, authority-neutral context selection for Librarian work.

The selector deliberately returns thin catalog records and reasons, never file
bodies.  Callers decide which authorized paths are required immediately and
which remain expandable.  This keeps retrieval policy separate from model
context assembly and gives the richer Knowledge Index a future provider seam
without making it a v2 dependency.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Sequence


CONTEXT_SELECTION_VERSION = "1.0.0"
SUPPORTED_CONTEXT_PROVIDERS = {"wiki_catalog"}
_STOPWORDS = {
    "and",
    "for",
    "from",
    "into",
    "the",
    "this",
    "with",
}
_WORD = re.compile(r"[a-z0-9]+")


def _tokens(value: Any) -> set[str]:
    return {
        token
        for token in _WORD.findall(str(value).casefold())
        if len(token) >= 3 and token not in _STOPWORDS
    }


def _identity(value: Any) -> str:
    return " ".join(_WORD.findall(str(value).casefold())).strip()


def _record_identities(record: Mapping[str, Any]) -> List[tuple[str, str]]:
    values: List[tuple[str, str]] = []
    title = str(record.get("title") or "").strip()
    if title:
        values.append(("title", title))
    aliases = record.get("aliases", [])
    if isinstance(aliases, list):
        values.extend(
            ("alias", str(value).strip())
            for value in aliases
            if isinstance(value, str) and value.strip()
        )
    path = str(record.get("path") or "").strip()
    if path:
        stem = Path(path[:-3] if path.endswith(".md") else path).name
        if stem:
            values.append(("path_stem", stem.replace("-", " ")))
    unique: List[tuple[str, str]] = []
    seen = set()
    for kind, value in values:
        key = (kind, _identity(value))
        if not key[1] or key in seen:
            continue
        seen.add(key)
        unique.append((kind, value))
    return unique


def _identity_present(normalized_query: str, identity: str) -> bool:
    if not identity:
        return False
    return bool(
        re.search(
            r"(?:^|\s)" + re.escape(identity) + r"(?:$|\s)",
            normalized_query,
        )
    )


def _clean_reference(value: str) -> str:
    value = value.strip()
    if value.startswith("[[") and value.endswith("]]" ):
        value = value[2:-2]
    value = value.split("|", 1)[0].split("#", 1)[0].strip()
    return value[:-3] if value.endswith(".md") else value


def _thin_record(
    record: Mapping[str, Any],
    *,
    score: float,
    reasons: Sequence[str],
    exact_identities: Sequence[str],
) -> Dict[str, Any]:
    thin = {
        key: record[key]
        for key in (
            "path",
            "title",
            "aliases",
            "type",
            "summary",
            "topics",
            "tags",
            "sources",
        )
        if key in record
    }
    thin.update({
        "selection_score": round(score, 6),
        "selection_reasons": list(reasons),
        "exact_identities": list(exact_identities),
    })
    return thin


def select_catalog_context(
    records: Sequence[Mapping[str, Any]],
    query_text: str,
    *,
    exclude: Iterable[str] = (),
    required_paths: Iterable[str] = (),
    source_refs: Iterable[str] = (),
    limit: int = 8,
) -> Dict[str, Any]:
    """Select thin Wiki candidates with exact identity resolution first.

    Exact title, unique alias, and path-stem mentions are pinned ahead of the
    existing deterministic lexical/provenance ranking.  Ambiguous identities
    never become exact pins.  Selection is advisory only: it authorizes no
    read, relationship, proposal, or write by itself.
    """

    required = {str(path) for path in required_paths}
    excluded = set(exclude) - required
    query_tokens = _tokens(query_text)
    normalized_query = _identity(query_text)
    source_keys = {_clean_reference(item) for item in source_refs}

    identity_paths: Dict[str, set[str]] = {}
    identities_by_path: Dict[str, List[tuple[str, str]]] = {}
    corpus_tokens: Dict[str, set[str]] = {}
    document_frequency: Dict[str, int] = {}
    usable: List[Mapping[str, Any]] = []
    for record in records:
        path = str(record.get("path") or "")
        if not path or path in excluded:
            continue
        usable.append(record)
        identities = _record_identities(record)
        identities_by_path[path] = identities
        for _, value in identities:
            normalized = _identity(value)
            if normalized:
                identity_paths.setdefault(normalized, set()).add(path)
        tokens = _tokens(
            " ".join(
                str(record.get(key, ""))
                for key in (
                    "title",
                    "summary",
                    "path",
                    "type",
                    "topics",
                    "tags",
                    "aliases",
                    "links",
                )
            )
        )
        corpus_tokens[path] = tokens
        for token in tokens:
            document_frequency[token] = document_frequency.get(token, 0) + 1

    corpus_size = max(1, len(usable))
    ranked: List[
        tuple[
            int,
            int,
            int,
            float,
            str,
            Mapping[str, Any],
            List[str],
            List[str],
        ]
    ] = []
    for record in usable:
        path = str(record["path"])
        tokens = corpus_tokens[path]
        overlap = query_tokens & tokens
        score = sum(
            1.0
            + math.log(
                (corpus_size + 1)
                / (document_frequency.get(token, 0) + 1)
            )
            for token in overlap
        )
        title_tokens = _tokens(
            f"{record.get('title', '')} {record.get('path', '')} "
            f"{record.get('aliases', '')}"
        )
        score += 1.5 * len(query_tokens & title_tokens)
        record_sources = {
            _clean_reference(str(item))
            for item in record.get("sources", [])
        }
        provenance_matches = len(source_keys & record_sources)
        score += 5.0 * provenance_matches
        topic_tokens = _tokens(str(record.get("topics", "")))
        score += 2.0 * len(query_tokens & topic_tokens)

        exact_identities = sorted(
            {
                value
                for _, value in identities_by_path[path]
                if len(_identity(value)) >= 3
                and len(identity_paths.get(_identity(value), set())) == 1
                and _identity_present(normalized_query, _identity(value))
            },
            key=lambda value: (-len(value), value.casefold(), value),
        )
        reasons: List[str] = []
        if path in required:
            reasons.append("required_target")
        if exact_identities:
            reasons.append("exact_identity")
        if provenance_matches:
            reasons.append("source_provenance")
        if overlap:
            reasons.append("lexical_rank")
        if not reasons:
            continue
        ranked.append(
            (
                0 if path in required else 1,
                0 if exact_identities else 1,
                0 if provenance_matches else 1,
                -score,
                path,
                record,
                reasons,
                exact_identities,
            )
        )

    selected = sorted(ranked)[: max(len(required), limit)]
    candidates = [
        _thin_record(
            record,
            score=-negative_score,
            reasons=reasons,
            exact_identities=exact_identities,
        )
        for _, _, _, negative_score, _, record, reasons, exact_identities in selected
    ]
    return {
        "selection_version": CONTEXT_SELECTION_VERSION,
        "provider": "wiki_catalog",
        "candidates": candidates,
        "selected_paths": [str(item["path"]) for item in candidates],
        "diagnostics": {
            "catalog_records_considered": len(usable),
            "selected_count": len(candidates),
            "exact_identity_count": sum(
                bool(item["exact_identities"]) for item in candidates
            ),
            "ambiguous_identity_count": sum(
                1
                for identity, paths in identity_paths.items()
                if len(paths) > 1 and _identity_present(normalized_query, identity)
            ),
        },
    }


def select_context(
    query_text: str,
    *,
    catalog_records: Sequence[Mapping[str, Any]],
    provider: str = "wiki_catalog",
    exclude: Iterable[str] = (),
    required_paths: Iterable[str] = (),
    source_refs: Iterable[str] = (),
    limit: int = 8,
) -> Dict[str, Any]:
    """Versioned provider seam for bounded context selection.

    v2 intentionally ships only the authoritative catalog fallback. ADR-006
    may add a fresh Knowledge Index provider behind this same thin result
    contract after its completeness, freshness, access, and scale gates pass.
    """

    if provider not in SUPPORTED_CONTEXT_PROVIDERS:
        raise ValueError(f"unsupported context selection provider: {provider}")
    return select_catalog_context(
        catalog_records,
        query_text,
        exclude=exclude,
        required_paths=required_paths,
        source_refs=source_refs,
        limit=limit,
    )
