"""Calm, derived read models for Garden cultivation and Molecular sensemaking.

Both projections consume the existing segmented Knowledge Index and its shared
relationship view.  They do not scan notes, persist another graph, infer human
judgment as fact, or create prose.
"""

from __future__ import annotations

from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from .contracts import content_sha256
from .collection_profiles import (
    CollectionProfileError,
    profile_reference_for_collection,
)
from .knowledge_index import (
    _current_records,
    _relationship_view_from_records,
    load_collection_segment,
    project_knowledge_opportunities,
    project_relationship_view,
)


PRACTICE_VIEW_VERSION = "1.0.0"


def _system_enabled(policy: Mapping[str, Any], knowledge_system: str) -> bool:
    return any(
        item.get("enabled", True)
        and item.get("knowledge_system") == knowledge_system
        for item in policy.get("collections", [])
    )


def _empty_relationship_stats() -> Dict[str, int]:
    return {
        key: 0
        for key in (
            "resolved",
            "ambiguous",
            "unresolved",
            "external",
            "cross_collection",
            "cross_system",
        )
    }


def _segments(
    root: Path,
    policy: Mapping[str, Any],
    supplied: Optional[Iterable[Dict[str, Any]]],
) -> List[Dict[str, Any]]:
    if supplied is not None:
        return list(supplied)
    return [
        segment
        for collection in policy.get("collections", [])
        if collection.get("enabled", True)
        for segment in [
            load_collection_segment(root, collection["collection_id"])
        ]
        if segment
    ]


def _note(record: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        key: record.get(key)
        for key in (
            "path",
            "title",
            "collection_id",
            "knowledge_system",
            "object_id",
            "revision_id",
            "content_sha256",
            "type",
            "cultivation",
        )
    }


def _path_records(
    records: Sequence[Dict[str, Any]], knowledge_system: str
) -> Dict[str, List[Dict[str, Any]]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for record in records:
        if record.get("knowledge_system") == knowledge_system:
            grouped[record["path"]].append(record)
    return {
        path: sorted(items, key=lambda item: item["collection_id"])
        for path, items in sorted(grouped.items())
    }


def _garden_endpoint(value: Any) -> bool:
    return isinstance(value, Mapping) and "garden" in value.get(
        "knowledge_systems", []
    )


def _relationship_stats_for_system(
    relationships: Iterable[Mapping[str, Any]],
    knowledge_system: str,
) -> Dict[str, int]:
    selected = [
        item
        for item in relationships
        if knowledge_system
        in (item.get("from") or {}).get("knowledge_systems", [])
    ]
    stats = {
        status: sum(item.get("status") == status for item in selected)
        for status in ("resolved", "ambiguous", "unresolved", "external")
    }
    stats["cross_collection"] = sum(
        bool(item.get("cross_collection")) for item in selected
    )
    stats["cross_system"] = sum(
        bool(item.get("cross_system")) for item in selected
    )
    return stats


def _garden_home_candidate(records: Mapping[str, Sequence[Dict[str, Any]]]) -> Optional[Dict[str, Any]]:
    candidates = [
        items[0]
        for path, items in records.items()
        if Path(path).stem.casefold() in {"home", "garden home", "index"}
    ]
    if len(candidates) != 1:
        return None
    return _note(candidates[0])


def project_garden_practice(
    root: Path,
    policy: Dict[str, Any],
    *,
    segments: Optional[Iterable[Dict[str, Any]]] = None,
    garden_home: Optional[str] = None,
    _validated_records: Optional[Iterable[Dict[str, Any]]] = None,
    _relationship_view: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Project Home reachability, one next context, and secondary topology."""

    enabled = _system_enabled(policy, "garden")
    if not enabled:
        return {
            "practice_view_version": PRACTICE_VIEW_VERSION,
            "enabled": False,
            "policy_hash": policy.get("policy_hash"),
            "home": {
                "status": "system_disabled",
                "note": None,
                "suggestion": None,
            },
            "next_context": {
                "reason": "system_disabled",
                "note": None,
                "label": "Garden is not enabled",
            },
            "primary_action": {
                "kind": "open_in_obsidian",
                "label": "Continue in Obsidian",
                "path": None,
            },
            "topology": {
                "rooted": [],
                "unplaced": [],
                "dead_ends": [],
                "external_references": [],
                "unresolved_references": [],
                "counts": {
                    "notes": 0,
                    "rooted": 0,
                    "unplaced": 0,
                    "dead_ends": 0,
                    "external_references": 0,
                    "unresolved_references": 0,
                },
            },
            "model_calls": 0,
            "creates_review_cases": False,
        }
    loaded = _segments(root, policy, segments)
    records = (
        list(_validated_records)
        if _validated_records is not None
        else _current_records(root, policy, loaded)
    )
    garden_records = _path_records(records, "garden")
    configured_home = garden_home
    if configured_home is None:
        configured_home = (policy.get("user_settings") or {}).get("garden_home")
    relationship_view = dict(
        _relationship_view
        if _relationship_view is not None
        else project_relationship_view(root, policy, segments=loaded)
    )
    relationships = relationship_view["relationships"]

    adjacency: Dict[str, List[str]] = defaultdict(list)
    external: List[Dict[str, Any]] = []
    unresolved: List[Dict[str, Any]] = []
    for relationship in relationships:
        source = relationship.get("from")
        if not _garden_endpoint(source):
            continue
        source_path = source["path"]
        target = relationship.get("to")
        if (
            relationship.get("status") == "resolved"
            and relationship.get("kind") == "wikilink"
            and _garden_endpoint(target)
        ):
            if target["path"] != source_path:
                adjacency[source_path].append(target["path"])
        elif relationship.get("status") == "resolved" and target:
            external.append(
                {
                    "relationship_id": relationship["relationship_id"],
                    "from": source_path,
                    "to": target["path"],
                    "systems": target.get("knowledge_systems", []),
                    "kind": relationship.get("kind"),
                }
            )
        elif relationship.get("status") == "external":
            external.append(
                {
                    "relationship_id": relationship["relationship_id"],
                    "from": source_path,
                    "reference": relationship.get("reference"),
                    "systems": [],
                    "kind": relationship.get("kind"),
                }
            )
        elif relationship.get("status") in {"ambiguous", "unresolved"}:
            unresolved.append(
                {
                    "relationship_id": relationship["relationship_id"],
                    "from": source_path,
                    "reference": relationship.get("reference"),
                    "status": relationship.get("status"),
                    "candidate_count": relationship.get("candidate_count"),
                }
            )
    adjacency = {
        path: sorted(set(targets)) for path, targets in adjacency.items()
    }

    home_record = (
        garden_records.get(configured_home, [None])[0]
        if isinstance(configured_home, str)
        else None
    )
    if not enabled:
        home = {"status": "system_disabled", "note": None, "suggestion": None}
    elif not configured_home:
        home = {
            "status": "not_configured",
            "note": None,
            "suggestion": _garden_home_candidate(garden_records),
        }
    elif home_record is None:
        home = {
            "status": "unavailable",
            "note": {"path": configured_home},
            "suggestion": _garden_home_candidate(garden_records),
        }
    else:
        home = {
            "status": "ready",
            "note": _note(home_record),
            "suggestion": None,
        }

    rooted_paths = set()
    if home_record is not None:
        queue = deque([configured_home])
        while queue:
            path = queue.popleft()
            if path in rooted_paths or path not in garden_records:
                continue
            rooted_paths.add(path)
            queue.extend(adjacency.get(path, []))
    unplaced_paths = sorted(set(garden_records) - rooted_paths)
    dead_end_paths = sorted(
        path
        for path in rooted_paths
        if not any(
            target in rooted_paths for target in adjacency.get(path, [])
        )
    )

    def first(paths: Iterable[str]) -> Optional[Dict[str, Any]]:
        for path in paths:
            if path in garden_records:
                return _note(garden_records[path][0])
        return None

    unplaced_seed_paths = [
        path
        for path in unplaced_paths
        if (garden_records[path][0].get("cultivation") or "").casefold()
        == "seed"
    ]
    next_context: Dict[str, Any]
    if home["status"] != "ready":
        next_context = {
            "reason": "choose_home",
            "note": home.get("suggestion"),
            "label": "Choose your Garden Home",
        }
    elif unplaced_seed_paths:
        next_context = {
            "reason": "seed_awaiting_path",
            "note": first(unplaced_seed_paths),
            "label": "Place one seed on a path",
        }
    elif unplaced_paths:
        next_context = {
            "reason": "unplaced",
            "note": first(unplaced_paths),
            "label": "Connect one note to Home",
        }
    elif dead_end_paths:
        next_context = {
            "reason": "dead_end",
            "note": first(dead_end_paths),
            "label": "Continue one path",
        }
    else:
        rooted_without_home = sorted(rooted_paths - {configured_home})
        next_context = {
            "reason": "rooted_path" if rooted_without_home else "first_path",
            "note": first(rooted_without_home) or _note(home_record),
            "label": (
                "Continue cultivating"
                if rooted_without_home
                else "Plant the first path from Home"
            ),
        }

    return {
        "practice_view_version": PRACTICE_VIEW_VERSION,
        "enabled": enabled,
        "policy_hash": policy.get("policy_hash"),
        "home": home,
        "next_context": next_context,
        "primary_action": {
            "kind": "open_in_obsidian",
            "label": "Continue in Obsidian",
            "path": (next_context.get("note") or {}).get("path"),
        },
        "topology": {
            "rooted": [
                _note(garden_records[path][0]) for path in sorted(rooted_paths)
            ],
            "unplaced": [
                _note(garden_records[path][0]) for path in unplaced_paths
            ],
            "dead_ends": [
                _note(garden_records[path][0]) for path in dead_end_paths
            ],
            "external_references": sorted(
                external, key=lambda item: item["relationship_id"]
            ),
            "unresolved_references": sorted(
                unresolved, key=lambda item: item["relationship_id"]
            ),
            "counts": {
                "notes": len(garden_records),
                "rooted": len(rooted_paths),
                "unplaced": len(unplaced_paths),
                "dead_ends": len(dead_end_paths),
                "external_references": len(external),
                "unresolved_references": len(unresolved),
            },
        },
        "model_calls": 0,
        "creates_review_cases": False,
    }


_QUESTION_BY_KIND = {
    "molecular_composition": (
        "What new claim becomes possible only when you relate these Atoms?"
    ),
    "possible_tension": (
        "What distinction would let both of these ideas be true?"
    ),
    "possible_bridge": (
        "What shared principle connects these ideas without collapsing their differences?"
    ),
    "possible_connection": (
        "Is this similarity meaningful enough to become an explicit relationship?"
    ),
    "unconnected_note": (
        "What source, Atom, or idea gives this note a useful context?"
    ),
}


def _creation_capabilities(
    root: Path, policy: Mapping[str, Any], knowledge_system: str
) -> List[Dict[str, Any]]:
    capabilities = []
    allowed_by_system = {
        "garden": {"garden"},
        "molecular": {"atom", "molecule", "alloy"},
    }[knowledge_system]
    for collection in policy.get("collections", []):
        authorship_root = collection.get("authorship_root")
        if (
            authorship_root is None
            and collection.get("knowledge_system") == "garden"
        ):
            authorship_root = collection.get("creation_root")
        if (
            authorship_root is None
            and collection.get("source_profile") == "public-root-molecular"
        ):
            authorship_root = collection.get("creation_root")
        if (
            not collection.get("enabled", True)
            or collection.get("knowledge_system") != knowledge_system
            or not authorship_root
            or not collection.get("creation_root")
        ):
            continue
        try:
            profile = profile_reference_for_collection(root, collection)
        except CollectionProfileError:
            continue
        shapes = sorted(
            set(profile["capabilities"]["creation_shapes"])
            & allowed_by_system
        )
        if shapes:
            capabilities.append(
                {
                    "collection_id": collection["collection_id"],
                    "creation_root": authorship_root,
                    "shapes": shapes,
                    "destinations": {
                        shape: profile["creation_destinations"][shape]
                        for shape in shapes
                    },
                    "profile_id": profile["profile_id"],
                    "profile_version": profile["profile_version"],
                    "profile_label": profile["public_label"],
                }
            )
    return capabilities


def project_molecular_workbench(
    root: Path,
    policy: Dict[str, Any],
    *,
    segments: Optional[Iterable[Dict[str, Any]]] = None,
    _validated_records: Optional[Iterable[Dict[str, Any]]] = None,
    _relationship_view: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Project one bounded sensemaking context from current Molecular notes."""

    enabled = _system_enabled(policy, "molecular")
    if not enabled:
        counts = {kind: 0 for kind in ("Atom", "Molecule", "Alloy")}
        counts.update({"Untyped": 0, "Total": 0})
        return {
            "practice_view_version": PRACTICE_VIEW_VERSION,
            "enabled": False,
            "policy_hash": policy.get("policy_hash"),
            "selected_material": [],
            "guiding_question": (
                "What is the smallest idea here that you can state in your own words?"
            ),
            "context_opportunity": None,
            "primary_action": {
                "kind": "start_from_selection",
                "shape": None,
                "label": "Choose a creation destination",
                "enabled": False,
            },
            "creation_capabilities": [],
            "counts": counts,
            "relationship_stats": _empty_relationship_stats(),
            "model_calls": 0,
            "creates_review_cases": False,
        }
    loaded = _segments(root, policy, segments)
    records = (
        list(_validated_records)
        if _validated_records is not None
        else _current_records(root, policy, loaded)
    )
    molecular = [
        record for record in records
        if record.get("knowledge_system") == "molecular"
    ]
    opportunities = project_knowledge_opportunities(
        root,
        policy,
        segments=loaded,
        knowledge_system="molecular",
        limit=100,
        _validated_records=records,
    )
    priority = {
        "molecular_composition": 0,
        "possible_tension": 1,
        "possible_bridge": 2,
        "possible_connection": 3,
        "unconnected_note": 4,
    }
    selected_opportunity = next(
        iter(
            sorted(
                opportunities["opportunities"],
                key=lambda item: (
                    priority.get(item.get("kind"), 99),
                    -int(item.get("score") or 0),
                    item["opportunity_id"],
                ),
            )
        ),
        None,
    )
    by_membership = {
        (record["collection_id"], record["path"]): record
        for record in molecular
    }
    selected_material = []
    if selected_opportunity:
        for subject in selected_opportunity.get("subjects", []):
            record = by_membership.get(
                (subject.get("collection_id"), subject.get("path"))
            )
            selected_material.append(_note(record or subject))
    else:
        atoms = [
            record for record in molecular
            if str(record.get("type", "")).casefold() == "atom"
        ]
        selected_material = [_note(record) for record in atoms[:2]]
        if not selected_material:
            selected_material = [_note(record) for record in molecular[:2]]

    kind = (selected_opportunity or {}).get("kind")
    question = _QUESTION_BY_KIND.get(
        kind,
        "What is the smallest idea here that you can state in your own words?",
    )
    capabilities = _creation_capabilities(root, policy, "molecular")
    all_shapes = sorted(
        {
            shape
            for capability in capabilities
            for shape in capability["shapes"]
        }
    )
    preferred_shape = (
        "molecule"
        if kind == "molecular_composition" and "molecule" in all_shapes
        else "atom"
        if "atom" in all_shapes
        else all_shapes[0]
        if all_shapes
        else None
    )
    label = {
        "atom": "Distill to Atom",
        "molecule": "Relate as Molecule",
        "alloy": "Develop as Alloy",
    }.get(preferred_shape, "Choose a creation destination")
    counts = {
        kind: sum(
            str(record.get("type", "")).casefold() == kind.casefold()
            for record in molecular
        )
        for kind in ("Atom", "Molecule", "Alloy")
    }
    counts["Untyped"] = sum(not record.get("type") for record in molecular)
    counts["Total"] = len(molecular)
    relationship_view = dict(
        _relationship_view
        if _relationship_view is not None
        else project_relationship_view(root, policy, segments=loaded)
    )
    return {
        "practice_view_version": PRACTICE_VIEW_VERSION,
        "enabled": enabled,
        "policy_hash": policy.get("policy_hash"),
        "selected_material": selected_material,
        "guiding_question": question,
        "context_opportunity": selected_opportunity,
        "primary_action": {
            "kind": "start_from_selection",
            "shape": preferred_shape,
            "label": label,
            "enabled": preferred_shape is not None and bool(selected_material),
        },
        "creation_capabilities": capabilities,
        "counts": counts,
        "relationship_stats": _relationship_stats_for_system(
            relationship_view["relationships"], "molecular"
        ),
        "model_calls": 0,
        "creates_review_cases": False,
    }


def project_knowledge_practices(
    root: Path,
    policy: Dict[str, Any],
    *,
    garden_home: Optional[str] = None,
) -> Dict[str, Any]:
    """Build both calm practice views from one current index projection."""

    if not any(
        _system_enabled(policy, system) for system in ("garden", "molecular")
    ):
        return {
            "index_fingerprint": content_sha256([]),
            "garden": project_garden_practice(
                root, policy, segments=[], garden_home=garden_home
            ),
            "molecular_workbench": project_molecular_workbench(
                root, policy, segments=[]
            ),
        }
    loaded = _segments(root, policy, None)
    records = _current_records(root, policy, loaded)
    relationship_view = _relationship_view_from_records(policy, records)
    return {
        "index_fingerprint": content_sha256(
            sorted(
                str(segment.get("segment_sha256") or "")
                for segment in loaded
            )
        ),
        "garden": project_garden_practice(
            root,
            policy,
            segments=loaded,
            garden_home=garden_home,
            _validated_records=records,
            _relationship_view=relationship_view,
        ),
        "molecular_workbench": project_molecular_workbench(
            root,
            policy,
            segments=loaded,
            _validated_records=records,
            _relationship_view=relationship_view,
        ),
    }


def project_molecular_focus_map(
    root: Path,
    policy: Dict[str, Any],
    *,
    max_nodes: int = 500,
) -> Dict[str, Any]:
    """Derive the optional Workbench map from the shared Knowledge Index."""

    if not _system_enabled(policy, "molecular"):
        return {
            "enabled": False,
            "scan_performed": False,
            "derived_from": "knowledge_index",
            "graph": None,
        }
    loaded = _segments(root, policy, None)
    records = _current_records(root, policy, loaded)
    relationship_view = _relationship_view_from_records(policy, records)
    by_path = _path_records(records, "molecular")
    selected_paths = sorted(by_path)[:max_nodes]
    selected = set(selected_paths)
    nodes: List[Dict[str, Any]] = []
    for path in selected_paths:
        record = by_path[path][0]
        note_type = str(record.get("type") or "Atom").title()
        if note_type not in {"Atom", "Molecule", "Alloy"}:
            note_type = "Atom"
        lineage = record.get("lineage") or {}
        nodes.append(
            {
                "id": path[:-3] if path.endswith(".md") else path,
                "path": path,
                "title": record.get("title") or Path(path).stem,
                "type": note_type,
                "origin": record.get("origin") or "unknown",
                "status": record.get("status") or "seed",
                "verified": bool(record.get("verified")),
                "sources": list(record.get("sources") or []),
                "derived_from": list(lineage.get("derived_from") or []),
                "components": list(lineage.get("components") or []),
                "related": list(record.get("links") or []),
                "statement": record.get("summary") or "",
                "topics": list(record.get("topics") or []),
                "intended_output": record.get("intended_output"),
            }
        )
    node_by_path = {node["path"]: node for node in nodes}
    edges: List[Dict[str, Any]] = []
    seen_edges = set()
    for relationship in relationship_view["relationships"]:
        if relationship.get("status") != "resolved":
            continue
        source = (relationship.get("from") or {}).get("path")
        target = (relationship.get("to") or {}).get("path")
        if source not in selected or target not in selected or source == target:
            continue
        kind = relationship.get("kind") or "related"
        edge_key = (source, target, kind)
        if edge_key in seen_edges:
            continue
        seen_edges.add(edge_key)
        edges.append(
            {
                "source": node_by_path[source]["id"],
                "target": node_by_path[target]["id"],
                "kind": "lineage" if kind != "wikilink" else "related",
            }
        )
    inbound: Dict[str, int] = defaultdict(int)
    outbound: Dict[str, int] = defaultdict(int)
    for edge in edges:
        outbound[edge["source"]] += 1
        inbound[edge["target"]] += 1
    for node in nodes:
        node["outbound_count"] = outbound[node["id"]]
        node["inbound_count"] = inbound[node["id"]]
        node["orphan"] = not (
            node["outbound_count"] or node["inbound_count"]
        )
    return {
        "enabled": True,
        "scan_performed": True,
        "derived_from": "knowledge_index",
        "graph": {
            "nodes": nodes,
            "edges": edges,
            "counts": {
                "atoms": sum(node["type"] == "Atom" for node in nodes),
                "molecules": sum(
                    node["type"] == "Molecule" for node in nodes
                ),
                "alloys": sum(node["type"] == "Alloy" for node in nodes),
                "human": sum(node["origin"] == "human" for node in nodes),
                "ai": sum(node["origin"] == "ai" for node in nodes),
                "mixed": sum(node["origin"] == "mixed" for node in nodes),
                "orphans": sum(bool(node["orphan"]) for node in nodes),
            },
            "truncated": len(by_path) > max_nodes,
            "derived_from": "knowledge_index",
        },
    }
