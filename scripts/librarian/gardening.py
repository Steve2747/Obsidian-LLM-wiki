from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .contracts import content_sha256
from .frontmatter import parse_frontmatter
from .knowledge_systems import evaluate_note_access
from .paths import RUNTIME_DIR, review_cases_root
from .storage import atomic_write_json, resolve_relative
from .templates import template_ref_for_target
from .transactions import file_sha256


GARDEN_REQUEST = f"{RUNTIME_DIR}/garden-request.json"
GARDEN_BATCH_MANIFEST = f"{RUNTIME_DIR}/garden-batch-manifest.json"
GARDEN_INTENTS = {"connect", "grow", "consolidate", "archive"}
GARDEN_BATCH_INTENTS = {"connect", "grow", "consolidate"}
GARDEN_DEFAULT_REVIEW_CAPACITY = 3
GARDEN_BATCH_MIN_SCORE = 8
GARDEN_BRIDGE_MIN_SCORE = 12


def _tokens(value: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]{3,}", value.casefold())
        if token not in {"and", "for", "from", "into", "the", "this", "with"}
    }


def _clean_link(value: str) -> str:
    cleaned = value.strip().strip("[]").split("|", 1)[0].split("#", 1)[0]
    return cleaned[:-3] if cleaned.endswith(".md") else cleaned


def _values(value: Any) -> List[str]:
    if isinstance(value, str) and value.strip():
        cleaned = value.strip()
        if cleaned.startswith("[") and cleaned.endswith("]"):
            return [
                item.strip().strip("'\"")
                for item in cleaned[1:-1].split(",")
                if item.strip()
            ]
        return [cleaned]
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return []


def _title(data: Dict[str, Any], body: str, fallback: str) -> str:
    if isinstance(data.get("title"), str) and data["title"].strip():
        return data["title"].strip()
    for line in body.splitlines():
        if line.startswith("# ") and line[2:].strip():
            return line[2:].strip()
    return fallback


def _summary(body: str) -> str:
    paragraphs = [" ".join(part.split()) for part in body.split("\n\n")]
    return next((part[:800] for part in paragraphs if part and not part.startswith("#")), "")


def _wikilinks(body: str) -> set[str]:
    return {
        _clean_link(value)
        for value in re.findall(r"\[\[([^\]]+)\]\]", body)
        if _clean_link(value)
    }


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )


def _seal_manifest(manifest: Dict[str, Any]) -> Dict[str, Any]:
    sealed = dict(manifest)
    sealed["content_sha256"] = content_sha256(
        {key: value for key, value in sealed.items() if key != "content_sha256"}
    )
    return sealed


def _manifest_is_current(manifest: Dict[str, Any]) -> bool:
    declared = manifest.get("content_sha256")
    return isinstance(declared, str) and declared == content_sha256(
        {key: value for key, value in manifest.items() if key != "content_sha256"}
    )


def _request_review_records(root: Path, request_id: str) -> List[Dict[str, Any]]:
    """Find durable Review cases that already own this Garden request."""

    records = []
    cases_root = review_cases_root(root)
    if not cases_root.is_dir():
        return records
    for proposal_path in sorted(
        cases_root.glob("case_*/proposals/*/proposal.json")
    ):
        try:
            proposal = json.loads(proposal_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if (proposal.get("gardening") or {}).get("request_id") != request_id:
            continue
        case_path = proposal_path.parents[2] / "case.json"
        try:
            case = json.loads(case_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            case = {}
        records.append(
            {
                "case_id": case.get("case_id"),
                "status": case.get("status", "unknown"),
                "proposal_id": proposal.get("proposal_id"),
            }
        )
    return records


def _catalog(root: Path) -> List[Dict[str, Any]]:
    path = root / "Wiki" / "catalog.jsonl"
    if not path.is_file():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict) and isinstance(record.get("path"), str):
            records.append(record)
    return records


def _existing_raw_sources(root: Path, record: Dict[str, Any]) -> List[str]:
    refs = []
    for item in record.get("sources", []):
        cleaned = _clean_link(str(item))
        for candidate in (cleaned, cleaned + ".md"):
            if candidate.startswith("Raw/") and (root / candidate).is_file():
                refs.append(candidate)
                break
    return sorted(set(refs))


def _managed_wiki_collection(
    policy: Dict[str, Any], collection_id: Optional[str] = None
) -> Dict[str, Any] | None:
    """Return the one collection this managed-gardener run may touch."""

    collections = [
        item
        for item in policy.get("collections", [])
        if item.get("enabled", True)
        and item.get("knowledge_system") == "wiki"
        and item.get("authority_mode") == "managed"
    ]
    if collection_id is not None:
        collections = [
            item for item in collections
            if item.get("collection_id") == collection_id
        ]
    return collections[0] if len(collections) == 1 else None


def _managed_collection_problem(
    policy: Dict[str, Any], collection_id: Optional[str] = None
) -> str | None:
    collections = [
        item
        for item in policy.get("collections", [])
        if item.get("enabled", True)
        and item.get("knowledge_system") == "wiki"
        and item.get("authority_mode") == "managed"
    ]
    if collection_id is not None:
        selected = [
            item for item in collections
            if item.get("collection_id") == collection_id
        ]
        if len(selected) != 1:
            return (
                "the selected collection is not one enabled managed Wiki "
                "collection"
            )
        return None
    if not collections:
        return "no enabled managed Wiki collection is available"
    if len(collections) != 1:
        return "managed Wiki ownership is ambiguous; select one collection first"
    return None


def _managed_wiki_paths(root: Path, collection: Dict[str, Any]) -> Iterable[str]:
    """Enumerate regular Markdown candidates without opening protected files."""

    excluded = {".git", ".wanderloots-llm-wiki"}
    seen = set()
    for root_rel in sorted(set(collection.get("discovery_roots", []))):
        try:
            base = resolve_relative(root, root_rel)
        except Exception:
            continue
        if not base.is_dir() or base.is_symlink():
            continue
        for current, dirs, files in os.walk(base, followlinks=False):
            current_path = Path(current)
            dirs[:] = sorted(
                name
                for name in dirs
                if name not in excluded and not (current_path / name).is_symlink()
            )
            for name in sorted(files):
                candidate = current_path / name
                if (
                    candidate.suffix.lower() != ".md"
                    or candidate.is_symlink()
                    or not candidate.is_file()
                ):
                    continue
                try:
                    rel = candidate.relative_to(root.resolve()).as_posix()
                except ValueError:
                    continue
                if rel in seen or Path(rel).name in {"index.md", "log.md"}:
                    continue
                if "/Logs/" in f"/{rel}":
                    continue
                seen.add(rel)
                yield rel


def _managed_garden_records(
    root: Path,
    policy: Dict[str, Any],
    collection: Dict[str, Any],
    *,
    external_model_processing: str = "allow",
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Return the complete currently eligible pool and explicit exclusions."""

    records = []
    findings = []
    collection_id = collection["collection_id"]
    for path in _managed_wiki_paths(root, collection):
        advice = evaluate_note_access(root, policy, path, "advice")
        propose = evaluate_note_access(root, policy, path, "propose")
        model = evaluate_note_access(
            root,
            policy,
            path,
            "model",
            context={
                "external_model_processing": external_model_processing,
            },
        )
        allowed = (
            advice.get("allow")
            and propose.get("allow")
            and model.get("allow")
            and advice.get("collection_ids") == [collection_id]
            and propose.get("collection_ids") == [collection_id]
            and model.get("collection_ids") == [collection_id]
        )
        if not allowed:
            findings.append(
                {
                    "path": path,
                    "kind": "excluded_by_access",
                    "actionable": False,
                    "reason_codes": sorted(
                        set(advice.get("reason_codes", []))
                        | set(propose.get("reason_codes", []))
                        | set(model.get("reason_codes", []))
                    ),
                }
            )
            continue
        try:
            text = (root / path).read_text(encoding="utf-8")
        except OSError:
            findings.append(
                {
                    "path": path,
                    "kind": "missing_during_scan",
                    "actionable": False,
                    "reason_codes": ["GARDEN_TARGET_CHANGED"],
                }
            )
            continue
        data, body = parse_frontmatter(text)
        records.append(
            {
                "path": path,
                "title": _title(data, body, Path(path).stem),
                "summary": _summary(body),
                "topics": _values(data.get("topics")),
                "aliases": _values(data.get("aliases")),
                "sources": _values(data.get("sources")),
                "status": str(data.get("status") or "seed").casefold(),
                "links": sorted(_wikilinks(body)),
                "sha256": file_sha256(root / path),
            }
        )
    return sorted(records, key=lambda item: item["path"]), findings


def _pair_score(left: Dict[str, Any], right: Dict[str, Any]) -> int:
    left_tokens = _tokens(
        " ".join(
            str(left.get(key, ""))
            for key in ("title", "summary", "topics", "aliases")
        )
    )
    right_tokens = _tokens(
        " ".join(
            str(right.get(key, ""))
            for key in ("title", "summary", "topics", "aliases")
        )
    )
    shared_topics = {
        _clean_link(item) for item in left.get("topics", [])
    } & {_clean_link(item) for item in right.get("topics", [])}
    return 4 * len(shared_topics) + len(left_tokens & right_tokens)


def _explicit_tension(left: Dict[str, Any], right: Dict[str, Any]) -> bool:
    """Report only explicit cue language; never infer tension from antonyms."""

    text = " ".join(
        str(record.get(key, ""))
        for record in (left, right)
        for key in ("title", "summary")
    )
    return bool(
        re.search(
            r"\b(?:contradic(?:t|tion)|conflict|disagree|incompatib|"
            r"supersed|replaced by|deprecated|obsolete|no longer|except|"
            r"unless|only if|only when|does not apply|limited to)\b",
            text,
            re.IGNORECASE,
        )
    )


def _batch_child_request(
    *,
    manifest_id: str,
    position: int,
    total: int,
    target: Dict[str, Any],
    candidates: List[Dict[str, Any]],
    intent: str,
    created_at: str,
) -> Dict[str, Any]:
    candidate_paths = [item["path"] for item in candidates]
    source_refs = target["source_refs"]
    request_id = "garden_" + content_sha256(
        {
            "manifest_id": manifest_id,
            "position": position,
            "target": target["path"],
            "target_sha256": target["sha256"],
            "candidates": candidate_paths,
            "intent": intent,
        }
    )[:24]
    return {
        "request_version": "1.0.0",
        "request_id": request_id,
        "created_at": created_at,
        "target": target["path"],
        "intent": intent,
        "target_sha256": target["sha256"],
        "candidate_paths": candidate_paths,
        "candidate_hashes": {item["path"]: item["sha256"] for item in candidates},
        "source_refs": source_refs,
        "batch_manifest_id": manifest_id,
        "batch_child_id": "garden_child_" + content_sha256(
            {"manifest_id": manifest_id, "position": position, "request_id": request_id}
        )[:20],
        "batch_position": position,
        "batch_total": total,
    }


def scan_garden_candidates(
    root: Path,
    *,
    target: Optional[str] = None,
    intent: str = "connect",
    candidate_limit: int = 6,
) -> Dict[str, Any]:
    """Find one note-bounded, high-signal Garden opportunity."""

    if intent not in GARDEN_INTENTS:
        raise ValueError("garden intent must be connect, grow, consolidate, or archive")
    if intent == "archive" and not target:
        return {
            "verdict": "no_work",
            "reason": "archive requires one explicit Wiki target",
            "model_calls": 0,
        }

    records = _catalog(root)
    by_path = {record["path"]: record for record in records}
    targets = [target] if target else sorted(by_path)
    ranked = []
    for target_path in targets:
        record = by_path.get(target_path)
        if not record or not (root / target_path).is_file():
            continue
        sources = _existing_raw_sources(root, record)
        if not sources:
            continue
        existing_links = {_clean_link(str(item)) for item in record.get("links", [])}
        query = _tokens(
            " ".join(
                str(record.get(key, ""))
                for key in ("title", "summary", "topics", "aliases")
            )
        )
        topics = {_clean_link(str(item)) for item in record.get("topics", [])}
        candidates = []
        for other in records:
            other_path = other["path"]
            if other_path == target_path or _clean_link(other_path) in existing_links:
                continue
            other_topics = {
                _clean_link(str(item)) for item in other.get("topics", [])
            }
            overlap = query & _tokens(
                " ".join(
                    str(other.get(key, ""))
                    for key in ("title", "summary", "topics", "aliases")
                )
            )
            shared_topics = topics & other_topics
            if not shared_topics and len(overlap) < 2:
                continue
            score = 4 * len(shared_topics) + len(overlap)
            candidates.append((-score, other_path))
        candidates = [path for _, path in sorted(candidates)[:candidate_limit]]
        status = str(record.get("status") or "seed").casefold()
        if intent == "grow" and status != "seed":
            continue
        if intent == "archive" and status == "archived":
            continue
        if candidates or intent in {"grow", "archive"}:
            ranked.append((-len(candidates), target_path, candidates, sources))
    if not ranked:
        return {
            "verdict": "no_work",
            "reason": f"no high-signal {intent} candidates",
            "model_calls": 0,
        }
    _, target_path, candidates, sources = sorted(ranked)[0]
    request = {
        "request_version": "1.0.0",
        "request_id": "garden_"
        + content_sha256(
            {
                "target": target_path,
                "target_sha256": file_sha256(root / target_path),
                "candidates": candidates,
                "intent": intent,
            }
        )[:24],
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace(
            "+00:00", "Z"
        ),
        "target": target_path,
        "intent": intent,
        "target_sha256": file_sha256(root / target_path),
        "candidate_paths": candidates,
        "candidate_hashes": {
            path: file_sha256(root / path) for path in candidates
        },
        "source_refs": sources,
    }
    return {"verdict": "work_required", "request": request, "model_calls": 0}


def scan_managed_garden_pool(
    root: Path,
    policy: Dict[str, Any],
    *,
    intent: str = "connect",
    review_capacity: int = GARDEN_DEFAULT_REVIEW_CAPACITY,
    exhaustive: bool = False,
    candidate_limit: int = 6,
    collection_id: Optional[str] = None,
    external_model_processing: str = "allow",
) -> Dict[str, Any]:
    """Plan a manual, complete-pool managed Wiki Garden run.

    This planner deliberately does not use Rail or its presentation budget. It
    only prepares a manifest; the existing one-target request remains the
    active semantic contract and is consumed one child at a time.
    """

    if intent not in GARDEN_BATCH_INTENTS:
        return {
            "verdict": "blocked",
            "reason": "batch preparation supports connect, grow, or consolidate",
            "reason_codes": ["GARDEN_BATCH_INTENT_UNSUPPORTED"],
            "model_calls": 0,
        }
    if not isinstance(review_capacity, int) or review_capacity < 1:
        raise ValueError("garden review capacity must be a positive integer")
    problem = _managed_collection_problem(policy, collection_id)
    if problem:
        return {
            "verdict": "blocked",
            "reason": problem,
            "reason_codes": ["GARDEN_MANAGED_COLLECTION_REQUIRED"],
            "model_calls": 0,
        }
    collection = _managed_wiki_collection(policy, collection_id)
    assert collection is not None
    records, exclusions = _managed_garden_records(
        root,
        policy,
        collection,
        external_model_processing=external_model_processing,
    )
    findings: List[Dict[str, Any]] = list(exclusions)
    candidates_by_target: List[Dict[str, Any]] = []
    seen_tensions = set()
    for target in records:
        sources = _existing_raw_sources(root, target)
        if not sources:
            findings.append(
                {
                    "path": target["path"],
                    "kind": "missing_raw_sources",
                    "actionable": False,
                    "reason_codes": ["GARDEN_SOURCE_REQUIRED"],
                }
            )
            continue
        related = []
        for other in records:
            if other["path"] == target["path"] or _clean_link(other["path"]) in target["links"]:
                continue
            score = _pair_score(target, other)
            if score < GARDEN_BATCH_MIN_SCORE:
                continue
            pair = tuple(sorted((target["path"], other["path"])))
            if _explicit_tension(target, other):
                if pair not in seen_tensions:
                    seen_tensions.add(pair)
                    findings.append(
                        {
                            "paths": list(pair),
                            "kind": "possible_tension",
                            "actionable": False,
                            "reason_codes": ["GARDEN_POSSIBLE_TENSION"],
                            "guidance": (
                                "Possible tension is report-only. Reconcile the source "
                                "context through ordinary Review; do not mutate it as a "
                                "Garden class."
                            ),
                        }
                    )
                continue
            related.append({**other, "score": score})
        related.sort(key=lambda item: (-item["score"], item["path"]))
        status = target["status"]
        if intent == "grow" and status != "seed":
            findings.append(
                {
                    "path": target["path"],
                    "kind": "maturity_not_seed",
                    "actionable": False,
                    "reason_codes": ["GARDEN_GROW_SEED_REQUIRED"],
                }
            )
            continue
        if not related:
            findings.append(
                {
                    "path": target["path"],
                    "kind": "no_high_signal_candidate",
                    "actionable": False,
                    "reason_codes": ["GARDEN_HIGHER_GATE_NOT_MET"],
                }
            )
            continue
        selected_related = related[:candidate_limit]
        strongest = selected_related[0]["score"]
        findings.append(
            {
                "path": target["path"],
                "candidate_paths": [item["path"] for item in selected_related],
                "kind": (
                    "possible_bridge"
                    if intent == "connect" and strongest >= GARDEN_BRIDGE_MIN_SCORE
                    else "possible_connection"
                ),
                "actionable": True,
                "support_tier": "strong" if strongest >= GARDEN_BRIDGE_MIN_SCORE else "moderate",
                "reason_codes": ["GARDEN_HIGH_SIGNAL"],
            }
        )
        candidates_by_target.append(
            {
                **target,
                "source_refs": sources,
                "candidates": selected_related,
                "score": strongest,
            }
        )
    candidates_by_target.sort(key=lambda item: (-item["score"], item["path"]))
    prepared = (
        candidates_by_target
        if exhaustive
        else candidates_by_target[:review_capacity]
    )
    return {
        "verdict": "work_required" if prepared else "no_work",
        "reason": None if prepared else f"no high-signal {intent} candidates",
        "model_calls": 0,
        "collection_id": collection["collection_id"],
        "intent": intent,
        "complete_pool": {
            "complete": True,
            "scanned": len(records) + len(exclusions),
            "eligible": len(records),
            "excluded": len(exclusions),
            "actionable": len(candidates_by_target),
        },
        "findings": sorted(
            findings,
            key=lambda item: (
                str(item.get("path") or ""),
                str(item.get("paths") or ""),
                item["kind"],
            ),
        ),
        "prepared_targets": prepared,
        "review_capacity": review_capacity,
        "exhaustive": exhaustive,
    }


def prepare_managed_garden_batch(
    root: Path,
    policy: Dict[str, Any],
    *,
    intent: str = "connect",
    review_capacity: int = GARDEN_DEFAULT_REVIEW_CAPACITY,
    exhaustive: bool = False,
    collection_id: Optional[str] = None,
    external_model_processing: str = "allow",
) -> Dict[str, Any]:
    """Persist a grouped manual manifest and stage only its first child."""

    manifest_path = root / GARDEN_BATCH_MANIFEST
    if manifest_path.is_file():
        try:
            previous_manifest = json.loads(
                manifest_path.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError):
            previous_manifest = {}
        if previous_manifest.get("state") != "exhausted":
            return {
                "verdict": "blocked",
                "reason": (
                    "a managed Garden batch is still active; stage its next "
                    "child or finish the batch before preparing another"
                ),
                "reason_codes": ["GARDEN_ACTIVE_REQUEST"],
                "model_calls": 0,
            }
    active_path = root / GARDEN_REQUEST
    if active_path.is_file():
        try:
            active_request = json.loads(active_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            active_request = {}
        active_request_id = active_request.get("request_id")
        if not isinstance(active_request_id, str) or not _request_review_records(
            root, active_request_id
        ):
            return {
                "verdict": "blocked",
                "reason": "an active Garden request must reach Review before staging a batch",
                "reason_codes": ["GARDEN_ACTIVE_REQUEST"],
                "model_calls": 0,
            }
    scan = scan_managed_garden_pool(
        root,
        policy,
        intent=intent,
        review_capacity=review_capacity,
        exhaustive=exhaustive,
        collection_id=collection_id,
        external_model_processing=external_model_processing,
    )
    if scan["verdict"] != "work_required":
        return scan
    created_at = _utc_now()
    prepared = scan.pop("prepared_targets")
    identity = {
        "collection_id": scan["collection_id"],
        "intent": intent,
        "policy_hash": policy.get("policy_hash"),
        "targets": [
            {
                "path": item["path"],
                "sha256": item["sha256"],
                "candidates": [
                    {
                        "path": candidate["path"],
                        "sha256": candidate["sha256"],
                    }
                    for candidate in item["candidates"]
                ],
            }
            for item in prepared
        ],
        "exhaustive": exhaustive,
        "review_capacity": review_capacity,
    }
    manifest_id = "garden_batch_" + content_sha256(identity)[:24]
    children = [
        _batch_child_request(
            manifest_id=manifest_id,
            position=index,
            total=len(prepared),
            target=target,
            candidates=target["candidates"],
            intent=intent,
            created_at=created_at,
        )
        for index, target in enumerate(prepared, start=1)
    ]
    manifest = _seal_manifest({
        "manifest_version": "1.0.0",
        "manifest_id": manifest_id,
        "created_at": created_at,
        "manual": True,
        "collection_id": scan["collection_id"],
        "policy_hash": policy.get("policy_hash"),
        "intent": intent,
        "complete_pool": scan["complete_pool"],
        "findings": scan["findings"],
        "review_capacity": review_capacity,
        "exhaustive": exhaustive,
        "children": children,
        "active_child_id": children[0]["batch_child_id"],
        "state": "staged",
        "sequential_consumption": {
            "mode": "one_active_child_request",
            "advance": "run librarian garden --next after resolving or deliberately deferring the active child",
            "auto_apply": False,
        },
    })
    atomic_write_json(manifest_path, manifest)
    atomic_write_json(active_path, children[0])
    return {
        "verdict": "work_required",
        "model_calls": 0,
        "manifest": manifest,
        "request": children[0],
    }


def advance_managed_garden_batch(root: Path) -> Dict[str, Any]:
    """Explicitly stage the next child; no review decision is inferred here."""

    path = root / GARDEN_BATCH_MANIFEST
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {
            "verdict": "blocked",
            "reason": "no staged managed Garden batch exists",
            "reason_codes": ["GARDEN_BATCH_NOT_FOUND"],
            "model_calls": 0,
        }
    if not _manifest_is_current(manifest):
        return {
            "verdict": "blocked",
            "reason": "the managed Garden batch manifest hash is invalid",
            "reason_codes": ["GARDEN_BATCH_INVALID"],
            "model_calls": 0,
        }
    children = manifest.get("children")
    active = manifest.get("active_child_id")
    if not isinstance(children, list) or not active:
        return {
            "verdict": "no_work",
            "reason": "the managed Garden batch is already exhausted",
            "model_calls": 0,
        }
    current_index = next(
        (
            index
            for index, child in enumerate(children)
            if isinstance(child, dict) and child.get("batch_child_id") == active
        ),
        None,
    )
    if current_index is None:
        return {
            "verdict": "blocked",
            "reason": "the managed Garden batch has no valid active child",
            "reason_codes": ["GARDEN_BATCH_INVALID"],
            "model_calls": 0,
        }
    current_request_id = children[current_index].get("request_id")
    if not isinstance(current_request_id, str) or not _request_review_records(
        root, current_request_id
    ):
        return {
            "verdict": "blocked",
            "reason": (
                "the active Garden child must reach the ordinary Review inbox "
                "before the next child is staged"
            ),
            "reason_codes": ["GARDEN_ACTIVE_REQUEST"],
            "model_calls": 0,
        }
    next_index = current_index + 1
    if next_index >= len(children):
        manifest["active_child_id"] = None
        manifest["state"] = "exhausted"
        manifest = _seal_manifest(manifest)
        atomic_write_json(path, manifest)
        return {
            "verdict": "no_work",
            "reason": "the managed Garden batch is exhausted",
            "manifest": manifest,
            "model_calls": 0,
        }
    next_child = children[next_index]
    manifest["active_child_id"] = next_child["batch_child_id"]
    manifest["state"] = "staged"
    manifest = _seal_manifest(manifest)
    atomic_write_json(path, manifest)
    atomic_write_json(root / GARDEN_REQUEST, next_child)
    return {
        "verdict": "work_required",
        "manifest": manifest,
        "request": next_child,
        "model_calls": 0,
    }


def prepare_garden_request(
    root: Path,
    *,
    target: Optional[str] = None,
    intent: str = "connect",
) -> Dict[str, Any]:
    result = scan_garden_candidates(root, target=target, intent=intent)
    if result["verdict"] == "work_required":
        atomic_write_json(root / GARDEN_REQUEST, result["request"])
    return result


def active_garden_assignment(root: Path, preflight_id: str) -> Optional[Dict[str, Any]]:
    request_path = root / GARDEN_REQUEST
    if not request_path.is_file():
        return None
    try:
        request = json.loads(request_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    batch_manifest_id = request.get("batch_manifest_id")
    if batch_manifest_id is not None:
        try:
            manifest = json.loads(
                (root / GARDEN_BATCH_MANIFEST).read_text(encoding="utf-8")
            )
        except (json.JSONDecodeError, OSError):
            return None
        if (
            not _manifest_is_current(manifest)
            or
            manifest.get("manifest_id") != batch_manifest_id
            or manifest.get("active_child_id") != request.get("batch_child_id")
        ):
            return None
    request_id = request.get("request_id")
    if isinstance(request_id, str) and _request_review_records(root, request_id):
        return None
    target = request.get("target")
    intent = request.get("intent", "connect")
    candidates = request.get("candidate_paths")
    if (
        not isinstance(target, str)
        or not isinstance(candidates, list)
        or intent not in GARDEN_INTENTS
    ):
        return None
    if not (root / target).is_file() or file_sha256(root / target) != request.get(
        "target_sha256"
    ):
        return None
    expected_candidates = request.get("candidate_hashes") or {}
    if any(
        not isinstance(path, str)
        or not (root / path).is_file()
        or file_sha256(root / path) != expected_candidates.get(path)
        for path in candidates
    ):
        return None
    sources = [
        source
        for source in request.get("source_refs", [])
        if isinstance(source, str) and (root / source).is_file()
    ]
    if not sources:
        return None
    source_hashes = {source: file_sha256(root / source) for source in sources}
    metadata, _ = parse_frontmatter((root / target).read_text(encoding="utf-8"))
    return {
        "assignment_id": "assignment_"
        + content_sha256(
            {"preflight_id": preflight_id, "garden_request": request["request_id"]}
        )[:20],
        "garden_request_id": request["request_id"],
        "source_refs": sources,
        "source_hashes": source_hashes,
        "source_sha256": content_sha256(source_hashes),
        "proposal_created_at": request["created_at"],
        "source_state": "gardening",
        "target": target,
        "operation": "replace",
        "target_base_sha256": request["target_sha256"],
        "template_ref": template_ref_for_target(target),
        "source_title": str(metadata.get("title") or Path(target).stem),
        "candidate_existing_paths": [target],
        "relevant_context_paths": candidates,
        "evidence_source_refs": sources,
        "read_paths": sorted(
            {*sources, target, *candidates, "Wiki/catalog.jsonl", "Wiki/index.md"}
        ),
        "allowed_actions": ["update"],
        "builder_mode": "semantic_page_plan",
        "reason_codes": ["REVIEW_REQUIRED"],
        "gardening": {
            "mode": intent,
            **(
                {
                    "batch_manifest_id": batch_manifest_id,
                    "batch_child_id": request.get("batch_child_id"),
                    "batch_position": request.get("batch_position"),
                    "batch_total": request.get("batch_total"),
                    "sequential": True,
                }
                if batch_manifest_id is not None
                else {}
            ),
            "instruction": {
                "connect": (
                    "Add only natural inline wikilinks and a concise Related update "
                    "where the bounded candidate genuinely improves comprehension. "
                    "Preserve all other wording and structure."
                ),
                "grow": (
                    "Grow this evidence-backed seed only with substantive knowledge "
                    "already supported by its bounded Raw sources. Preserve useful "
                    "human wording and do not promote it to active merely for length."
                ),
                "consolidate": (
                    "Prepare one bounded target to become the stronger semantic home "
                    "for genuinely duplicate or fragmented knowledge. Preserve factual "
                    "sources and link the compared candidate; do not delete anything."
                ),
                "archive": (
                    "Set only this explicitly selected note to archived maturity. "
                    "Preserve its body, sources, links, and history exactly; never delete it."
                ),
            }[intent],
        },
    }
