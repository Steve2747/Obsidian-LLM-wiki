from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from .contracts import content_sha256
from .frontmatter import parse_frontmatter
from .storage import UnsafePathError, atomic_write_text, resolve_relative


DEFAULT_ROOT = "Wiki/Molecular-Zettelkasten"
NOTE_FOLDERS = {
    "Atom": "Atoms",
    "Molecule": "Molecules",
    "Alloy": "Alloys",
}
TEMPLATE_REFS = {
    "Atom": "_templates/Atom (Literature Note) Template.md",
    "Molecule": "_templates/Molecule (Permanent Note) Template.md",
    "Alloy": "_templates/Alloy (Publishable Note) Template.md",
}
SYNTHESIS_SECTIONS = {
    "Atom": "In my own words",
    "Molecule": "My insight or application",
    "Alloy": "Connecting argument",
}
WIKILINK = re.compile(r"\[\[([^\]]+)\]\]")


def clean_link(value: Any) -> str:
    result = str(value).strip()
    if result.startswith("[[") and result.endswith("]]"):
        result = result[2:-2]
    result = result.split("|", 1)[0].split("#", 1)[0].strip()
    if result.endswith(".md"):
        result = result[:-3]
    return result


def _list(value: Any) -> List[Any]:
    return value if isinstance(value, list) else []


def _looks_like_molecular_root(path: Path) -> bool:
    return path.is_dir() and any(
        (path / folder).is_dir()
        for folder in NOTE_FOLDERS.values()
    )


def discover_molecular_roots(root: Path) -> List[str]:
    wiki = root / "Wiki"
    if not wiki.is_dir():
        return []
    candidates = []
    default = root / DEFAULT_ROOT
    if default.is_dir():
        candidates.append(DEFAULT_ROOT)
    for child in sorted(wiki.iterdir()):
        if child == default or not _looks_like_molecular_root(child):
            continue
        candidates.append(child.relative_to(root).as_posix())
    return sorted(set(candidates))


def resolve_molecular_root(
    root: Path,
    configured: str = "inherit",
) -> Dict[str, Any]:
    discovered = discover_molecular_roots(root)
    if configured != "inherit":
        return {
            "root": configured.rstrip("/"),
            "configured": True,
            "discovered": discovered,
            "ambiguous": False,
        }
    return {
        "root": discovered[0] if len(discovered) == 1 else DEFAULT_ROOT,
        "configured": False,
        "discovered": discovered,
        "ambiguous": len(discovered) > 1,
    }


def template_ref(note_type: str) -> Optional[str]:
    return TEMPLATE_REFS.get(note_type)


def expected_target(root_rel: str, note_type: str) -> str:
    return f"{root_rel.rstrip('/')}/{NOTE_FOLDERS[note_type]}/"


def _section(body: str, heading: str) -> str:
    match = re.search(
        rf"^##\s+{re.escape(heading)}\s*$\n(.*?)(?=^##\s+|\Z)",
        body,
        re.MULTILINE | re.DOTALL,
    )
    return match.group(1).strip() if match else ""


def _body_links(body: str) -> List[str]:
    return sorted(
        {
            clean_link(match)
            for match in WIKILINK.findall(body)
            if clean_link(match)
        }
    )


def _resolve_note(root: Path, link: str) -> Optional[Path]:
    cleaned = clean_link(link)
    if not cleaned:
        return None
    try:
        candidate = resolve_relative(
            root,
            cleaned if cleaned.endswith(".md") else cleaned + ".md",
        )
    except UnsafePathError:
        return None
    return candidate if candidate.is_file() else None


def _sources_for_note(root: Path, link: str) -> List[str]:
    path = _resolve_note(root, link)
    if path is None:
        return []
    data, _ = parse_frontmatter(path.read_text(encoding="utf-8"))
    return sorted(
        {
            clean_link(value)
            for value in data.get("sources", [])
            if clean_link(value)
        }
    )


def _title(body: str, fallback: str) -> str:
    for line in body.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def _normal_statement(body: str, note_type: str) -> str:
    value = _section(body, SYNTHESIS_SECTIONS[note_type])
    return " ".join(re.sub(r"^[*-]\s+", "", value).lower().split())


def _existing_statements(
    root: Path,
    root_rel: str,
    note_type: str,
    excluded: Set[str],
) -> Dict[str, str]:
    folder = root / expected_target(root_rel, note_type)
    result = {}
    if not folder.is_dir():
        return result
    for path in sorted(folder.glob("*.md")):
        rel = path.relative_to(root).as_posix()
        if rel in excluded:
            continue
        _, body = parse_frontmatter(path.read_text(encoding="utf-8"))
        statement = _normal_statement(body, note_type)
        if statement:
            result[statement] = rel
    return result


def _graph_edges_from_content(
    rel: str,
    content: str,
    root_rel: str,
) -> List[Tuple[str, str]]:
    data, body = parse_frontmatter(content)
    source = rel[:-3] if rel.endswith(".md") else rel
    targets = [
        clean_link(value)
        for value in (
            _list(data.get("derived_from"))
            + _list(data.get("components"))
            + _body_links(body)
        )
    ]
    prefix = root_rel.rstrip("/") + "/"
    return sorted(
        {
            (source, target)
            for target in targets
            if target.startswith(prefix)
        }
    )


def _has_cycle(edges: Iterable[Tuple[str, str]]) -> bool:
    graph: Dict[str, Set[str]] = defaultdict(set)
    for source, target in edges:
        graph[source].add(target)
    visiting: Set[str] = set()
    visited: Set[str] = set()

    def visit(node: str) -> bool:
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        if any(visit(child) for child in graph.get(node, set())):
            return True
        visiting.remove(node)
        visited.add(node)
        return False

    return any(visit(node) for node in sorted(graph))


def _existing_edges(root: Path, root_rel: str) -> List[Tuple[str, str]]:
    base = root / root_rel
    if not base.is_dir():
        return []
    edges = []
    for path in sorted(base.rglob("*.md")):
        if path.name == "index.md":
            continue
        edges.extend(
            _graph_edges_from_content(
                path.relative_to(root).as_posix(),
                path.read_text(encoding="utf-8"),
                root_rel,
            )
        )
    return edges


def validate_molecular_proposal(
    root: Path,
    proposal: Dict[str, Any],
    policy: Dict[str, Any],
    *,
    allow_protected_synthesis: bool = False,
) -> Tuple[List[Dict[str, Any]], Set[str]]:
    issues: List[Dict[str, Any]] = []
    hold_codes: Set[str] = set()
    molecular = proposal.get("molecular")
    if proposal.get("review_domain") != "molecular_zettelkasten":
        return issues, hold_codes
    if not policy["molecular_zettelkasten"]["enabled"]:
        return (
            [
                {
                    "code": "VALIDATION_FAILED",
                    "message": (
                        "Molecular Zettelkasten is off; enable it before "
                        "submitting Molecular proposals"
                    ),
                }
            ],
            {"MOLECULAR_DISABLED"},
        )
    if not isinstance(molecular, dict):
        return (
            [
                {
                    "code": "VALIDATION_FAILED",
                    "message": "Molecular proposals require molecular metadata",
                }
            ],
            set(),
        )
    note_type = molecular.get("note_type")
    if note_type not in NOTE_FOLDERS:
        return (
            [
                {
                    "code": "VALIDATION_FAILED",
                    "message": "molecular note_type must be Atom, Molecule, or Alloy",
                }
            ],
            set(),
        )
    root_rel = policy["molecular_zettelkasten"]["root"]
    selected_seed_sources = {
        clean_link(value)
        for value in _list(molecular.get("selected_seed_sources"))
        if clean_link(value)
    }
    prefix = expected_target(root_rel, note_type)
    changes = proposal.get("changes", [])
    paths = {
        change.get("path")
        for change in changes
        if isinstance(change, dict)
        and isinstance(change.get("path"), str)
    }
    excluded = {path for path in paths if isinstance(path, str)}
    if len(changes) != 1:
        issues.append(
            {
                "code": "VALIDATION_FAILED",
                "message": (
                    "each Molecular proposal must contain exactly one note; "
                    "submit connections as separate reviewable candidates"
                ),
            }
        )
    statements = _existing_statements(
        root,
        root_rel,
        note_type,
        excluded,
    )
    proposed_edges = []
    for change in changes:
        rel = change.get("path")
        if not isinstance(rel, str) or not rel.startswith(prefix):
            issues.append(
                {
                    "code": "VALIDATION_FAILED",
                    "message": (
                        f"{note_type} changes must stay under {prefix}"
                    ),
                    "path": rel,
                }
            )
            continue
        if change.get("operation") not in {"create", "replace"}:
            hold_codes.add("DESTRUCTIVE_CHANGE")
            continue
        content = change.get("content")
        if not isinstance(content, str):
            continue
        data, body = parse_frontmatter(content)
        if not allow_protected_synthesis:
            protected_heading = SYNTHESIS_SECTIONS[note_type]
            proposed_synthesis = _normal_statement(body, note_type)
            current_synthesis = ""
            current_target = root / rel
            if change.get("operation") == "replace" and current_target.is_file():
                _, current_body = parse_frontmatter(
                    current_target.read_text(encoding="utf-8")
                )
                current_synthesis = _normal_statement(current_body, note_type)
            changed_protected_synthesis = (
                change.get("operation") == "create"
                and proposed_synthesis not in {"", "-", "tbd", "todo"}
            ) or (
                change.get("operation") == "replace"
                and proposed_synthesis != current_synthesis
            )
            if changed_protected_synthesis:
                issues.append(
                    {
                        "code": "MOLECULAR_PROTECTED_SYNTHESIS",
                        "message": (
                            f"{protected_heading} is human-owned; an AI proposal "
                            "may preserve it unchanged but may not author or revise it"
                        ),
                        "path": rel,
                    }
                )
                hold_codes.add("MOLECULAR_PROTECTED_SYNTHESIS")
        if data.get("type") != note_type:
            issues.append(
                {
                    "code": "INVALID_METADATA",
                    "message": f"type must be {note_type}",
                    "path": rel,
                }
            )
        if not _list(data.get("author")):
            issues.append(
                {
                    "code": "INVALID_METADATA",
                    "message": "Molecular notes require at least one author",
                    "path": rel,
                }
            )
        expected_template = template_ref(note_type)
        if change.get("operation") == "create" and (
            change.get("template_ref") != expected_template
        ):
            issues.append(
                {
                    "code": "INVALID_METADATA",
                    "message": f"template_ref must be {expected_template}",
                    "path": rel,
                }
            )
        derived = [
            clean_link(value)
            for value in _list(data.get("derived_from"))
            if clean_link(value)
        ]
        declared = [
            clean_link(value)
            for value in _list(molecular.get("derived_from"))
            if clean_link(value)
        ]
        if not derived or sorted(set(derived)) != sorted(set(declared)):
            issues.append(
                {
                    "code": "MOLECULAR_LINEAGE_REQUIRED",
                    "message": (
                        "derived_from frontmatter must match the proposal's "
                        "immediate lineage"
                    ),
                    "path": rel,
                }
            )
        unresolved = [
            item
            for item in derived
            if _resolve_note(root, item) is None
            and f"{item}.md" not in paths
            and item not in {path[:-3] for path in paths if path.endswith(".md")}
        ]
        if unresolved:
            issues.append(
                {
                    "code": "MOLECULAR_LINEAGE_REQUIRED",
                    "message": "unresolved lineage: " + ", ".join(unresolved),
                    "path": rel,
                }
            )
        if note_type == "Atom" and any(
            item.startswith(root_rel.rstrip("/") + "/") for item in derived
        ):
            issues.append(
                {
                    "code": "MOLECULAR_LINEAGE_REQUIRED",
                    "message": "an Atom must derive from approved Wiki knowledge",
                    "path": rel,
                }
            )
        if note_type == "Atom":
            for item in derived:
                if item.startswith(root_rel.rstrip("/") + "/"):
                    continue
                lineage_path = _resolve_note(root, item)
                if lineage_path is None:
                    continue
                lineage_data, _ = parse_frontmatter(
                    lineage_path.read_text(encoding="utf-8")
                )
                lineage_status = str(lineage_data.get("status") or "seed").casefold()
                if lineage_status == "archived":
                    issues.append(
                        {
                            "code": "MOLECULAR_LINEAGE_REQUIRED",
                            "message": "archived Wiki knowledge cannot seed a Molecular note",
                            "path": rel,
                        }
                    )
                elif lineage_status != "active" and item not in selected_seed_sources:
                    issues.append(
                        {
                            "code": "MOLECULAR_SEED_SELECTION_REQUIRED",
                            "message": (
                                "automated Molecular proposals require active Wiki knowledge; "
                                f"explicitly select seed source {item} to use it"
                            ),
                            "path": rel,
                        }
                    )
        if note_type == "Molecule":
            atoms = {
                item
                for item in derived
                if item.startswith(
                    f"{root_rel.rstrip('/')}/{NOTE_FOLDERS['Atom']}/"
                )
            }
            if len(atoms) < 2:
                issues.append(
                    {
                        "code": "MOLECULAR_LINEAGE_REQUIRED",
                        "message": "a Molecule needs at least two component Atoms",
                        "path": rel,
                    }
                )
        if note_type == "Alloy" and not any(
            item.startswith(
                f"{root_rel.rstrip('/')}/{NOTE_FOLDERS['Molecule']}/"
            )
            for item in derived
        ):
            issues.append(
                {
                    "code": "MOLECULAR_LINEAGE_REQUIRED",
                    "message": "an Alloy needs at least one component Molecule",
                    "path": rel,
                }
            )
        sources = {
            clean_link(value)
            for value in _list(data.get("sources"))
            if clean_link(value)
        }
        lineage_sources = {
            source
            for item in derived
            for source in _sources_for_note(root, item)
        }
        if not sources:
            issues.append(
                {
                    "code": "MOLECULAR_SOURCE_REQUIRED",
                    "message": "Molecular notes require factual Raw sources",
                    "path": rel,
                }
            )
        elif lineage_sources and not lineage_sources.issubset(sources):
            issues.append(
                {
                    "code": "MOLECULAR_SOURCE_REQUIRED",
                    "message": (
                        "sources must preserve the factual source union from "
                        "immediate lineage"
                    ),
                    "path": rel,
                }
            )
        synthesis = _normal_statement(body, note_type)
        if not synthesis or synthesis in {"-", "tbd", "todo"}:
            issues.append(
                {
                    "code": "MOLECULAR_EMPTY_SYNTHESIS",
                    "message": (
                        f"{SYNTHESIS_SECTIONS[note_type]} must contain "
                        "substantive text"
                    ),
                    "path": rel,
                }
            )
        elif synthesis in statements:
            issues.append(
                {
                    "code": "MOLECULAR_DUPLICATE",
                    "message": (
                        "a Molecular note already expresses this statement: "
                        f"{statements[synthesis]}"
                    ),
                    "path": rel,
                }
            )
        related = _section(body, "Related ideas") or _section(
            body,
            "Related molecules",
        )
        if not _body_links(related):
            issues.append(
                {
                    "code": "MOLECULAR_ORPHAN",
                    "message": "the note needs at least one explicit related link",
                    "path": rel,
                }
            )
        proposed_edges.extend(
            _graph_edges_from_content(rel, content, root_rel)
        )
    if _has_cycle([*_existing_edges(root, root_rel), *proposed_edges]):
        issues.append(
            {
                "code": "MOLECULAR_CYCLE",
                "message": "derived_from/components would create a cycle",
            }
        )
    for issue in issues:
        if issue["code"] != "VALIDATION_FAILED":
            hold_codes.add(issue["code"])
    if (
        policy["molecular_zettelkasten"].get("agent_proposals") == "off"
        and not proposal.get("approved_from_proposal_id")
    ):
        hold_codes.add("REVIEW_REQUIRED")
    elif not proposal.get("approved_from_proposal_id"):
        hold_codes.add("MOLECULAR_CANDIDATE")
        hold_codes.add("REVIEW_REQUIRED")
    return issues, hold_codes


def _node(root: Path, path: Path, root_rel: str) -> Dict[str, Any]:
    data, body = parse_frontmatter(path.read_text(encoding="utf-8"))
    rel = path.relative_to(root).as_posix()
    derived = [
        clean_link(value)
        for value in _list(data.get("derived_from"))
        if clean_link(value)
    ]
    components = [
        clean_link(value)
        for value in _list(data.get("components"))
        if clean_link(value)
    ]
    explicit = [
        link
        for link in _body_links(body)
        if link.startswith(root_rel.rstrip("/") + "/")
    ]
    inferred_type = {
        folder: note_type
        for note_type, folder in NOTE_FOLDERS.items()
    }.get(path.parent.name, path.parent.name.rstrip("s"))
    return {
        "id": rel[:-3] if rel.endswith(".md") else rel,
        "path": rel,
        "title": _title(body, path.stem),
        "type": data.get("type") or inferred_type,
        "origin": data.get("origin", "unknown"),
        "status": data.get("status", "seed"),
        "verified": bool(data.get("verified")),
        "sources": _list(data.get("sources")),
        "derived_from": derived,
        "components": components,
        "related": explicit,
        "statement": (
            _section(
                body,
                SYNTHESIS_SECTIONS.get(
                    data.get("type"),
                    "In my own words",
                ),
            )
        ),
        "topics": _list(data.get("topics")),
        "intended_output": (
            None
            if data.get("intended_output") in (None, "null", "~", [])
            else data.get("intended_output")
        ),
    }


def molecular_graph(
    root: Path,
    root_rel: str,
    *,
    max_nodes: int = 500,
) -> Dict[str, Any]:
    base = root / root_rel
    nodes = []
    if base.is_dir():
        for path in sorted(base.rglob("*.md")):
            if path.name == "index.md":
                continue
            if path.parent.name not in NOTE_FOLDERS.values():
                continue
            nodes.append(_node(root, path, root_rel))
            if len(nodes) >= max_nodes:
                break
    known = {node["id"] for node in nodes}
    edges = []
    inbound: Dict[str, int] = defaultdict(int)
    for node in nodes:
        for target in sorted(
            set(
                node["derived_from"]
                + node["components"]
                + node["related"]
            )
        ):
            if target in known:
                edges.append(
                    {
                        "source": node["id"],
                        "target": target,
                        "kind": (
                            "lineage"
                            if target
                            in set(node["derived_from"] + node["components"])
                            else "related"
                        ),
                    }
                )
                inbound[target] += 1
    for node in nodes:
        node["outbound_count"] = sum(
            edge["source"] == node["id"] for edge in edges
        )
        node["inbound_count"] = inbound[node["id"]]
        node["orphan"] = (
            node["outbound_count"] == 0 and node["inbound_count"] == 0
        )
    return {
        "root": root_rel,
        "nodes": nodes,
        "edges": edges,
        "counts": {
            "atoms": sum(node["type"] == "Atom" for node in nodes),
            "molecules": sum(node["type"] == "Molecule" for node in nodes),
            "alloys": sum(node["type"] == "Alloy" for node in nodes),
            "human": sum(node["origin"] == "human" for node in nodes),
            "ai": sum(node["origin"] == "ai" for node in nodes),
            "mixed": sum(node["origin"] == "mixed" for node in nodes),
            "orphans": sum(node["orphan"] for node in nodes),
        },
        "truncated": len(nodes) >= max_nodes,
    }


def lint_molecular_notes(
    root: Path,
    policy: Dict[str, Any],
) -> Dict[str, Any]:
    config = policy["molecular_zettelkasten"]
    if not config["enabled"]:
        return {
            "enabled": False,
            "scan_performed": False,
            "root": config["root"],
            "issues": [],
            "legacy_compatible": [],
            "checked": 0,
        }
    base = root / config["root"]
    issues = []
    legacy = []
    checked = 0
    if base.is_dir():
        for path in sorted(base.rglob("*.md")):
            if (
                path.name == "index.md"
                or path.parent.name not in NOTE_FOLDERS.values()
            ):
                continue
            checked += 1
            rel = path.relative_to(root).as_posix()
            data, body = parse_frontmatter(
                path.read_text(encoding="utf-8")
            )
            if not data:
                issues.append(
                    {
                        "path": rel,
                        "code": "INVALID_METADATA",
                        "message": "missing frontmatter",
                    }
                )
                continue
            if not any(
                key in data
                for key in (
                    "type",
                    "origin",
                    "author",
                    "derived_from",
                    "generated",
                    "verified",
                )
            ):
                legacy.append(rel)
                continue
            expected_type = {
                folder: note_type
                for note_type, folder in NOTE_FOLDERS.items()
            }[path.parent.name]
            required = {
                "type",
                "tags",
                "topics",
                "status",
                "created",
                "updated",
                "sources",
                "source_count",
                "origin",
                "author",
                "derived_from",
                "generated",
                "verified",
            }
            missing = sorted(required - set(data))
            if missing:
                issues.append(
                    {
                        "path": rel,
                        "code": "INVALID_METADATA",
                        "message": "missing: " + ", ".join(missing),
                    }
                )
            if data.get("type") != expected_type:
                issues.append(
                    {
                        "path": rel,
                        "code": "INVALID_METADATA",
                        "message": f"type must be {expected_type}",
                    }
                )
            if data.get("origin") not in {
                "human",
                "ai",
                "mixed",
                "external",
            }:
                issues.append(
                    {
                        "path": rel,
                        "code": "INVALID_METADATA",
                        "message": "invalid origin",
                    }
                )
            sources = _list(data.get("sources"))
            if data.get("source_count") != len(sources):
                issues.append(
                    {
                        "path": rel,
                        "code": "INVALID_METADATA",
                        "message": "source_count must equal sources",
                    }
                )
            if not _list(data.get("derived_from")):
                issues.append(
                    {
                        "path": rel,
                        "code": "MOLECULAR_LINEAGE_REQUIRED",
                        "message": "derived_from is empty",
                    }
                )
            statement = _normal_statement(body, expected_type)
            if not statement or statement in {"-", "tbd", "todo"}:
                issues.append(
                    {
                        "path": rel,
                        "code": "MOLECULAR_EMPTY_SYNTHESIS",
                        "message": (
                            f"{SYNTHESIS_SECTIONS[expected_type]} is empty"
                        ),
                    }
                )
    return {
        "enabled": True,
        "scan_performed": True,
        "root": config["root"],
        "issues": issues,
        "legacy_compatible": legacy,
        "checked": checked,
    }


def molecular_status(root: Path, policy: Dict[str, Any]) -> Dict[str, Any]:
    config = policy["molecular_zettelkasten"]
    root_info = resolve_molecular_root(root, config["root"])
    if not config["enabled"]:
        return {
            "enabled": False,
            "root": root_info["root"],
            "root_ambiguous": root_info["ambiguous"],
            "discovered_roots": root_info["discovered"],
            "scan_performed": False,
            "graph": None,
        }
    return {
        "enabled": True,
        "root": root_info["root"],
        "root_ambiguous": root_info["ambiguous"],
        "discovered_roots": root_info["discovered"],
        "scan_performed": True,
        "graph": molecular_graph(root, root_info["root"]),
    }


def render_molecular_base(root_rel: str) -> str:
    root_rel = root_rel.rstrip("/")
    atom = f"{root_rel}/Atoms"
    molecule = f"{root_rel}/Molecules"
    alloy = f"{root_rel}/Alloys"
    return f"""filters:
  and:
    - 'file.ext == "md"'
    - or:
        - 'file.inFolder("Review/Inbox")'
        - 'file.inFolder("{root_rel}")'
formulas:
  why: 'if(case_type == "molecular_atom", "Atom candidate", if(case_type == "molecular_molecule", "Molecule candidate", if(case_type == "molecular_alloy", "Alloy candidate", if(case_type == "molecular_connection", "Connection candidate", if(case_type == "molecular_orphan", "Needs connection", "")))))'
  kind: 'if(type, type, if(case_type == "molecular_atom", "Atom", if(case_type == "molecular_molecule", "Molecule", if(case_type == "molecular_alloy", "Alloy", "Connection"))))'
properties:
  file.name:
    displayName: "Note"
  formula.kind:
    displayName: "Type"
  formula.why:
    displayName: "Why"
  origin:
    displayName: "Origin"
  candidate_origin:
    displayName: "Origin"
  updated:
    displayName: "Updated"
  review_action:
    displayName: "Decision"
  derived_from:
    displayName: "Lineage"
  intended_output:
    displayName: "Output"
views:
  - type: table
    name: "Candidates"
    filters:
      and:
        - 'file.inFolder("Review/Inbox")'
        - 'review_domain == "molecular_zettelkasten"'
        - 'review_status != "resolved"'
    order:
      - target
      - formula.kind
      - candidate_origin
      - formula.why
      - file.mtime
  - type: table
    name: "Atoms"
    filters:
      and:
        - 'file.inFolder("{atom}")'
    order:
      - file.name
      - origin
      - sources
      - updated
  - type: table
    name: "Molecules"
    filters:
      and:
        - 'file.inFolder("{molecule}")'
    order:
      - file.name
      - origin
      - derived_from
      - updated
  - type: table
    name: "Alloys"
    filters:
      and:
        - 'file.inFolder("{alloy}")'
    order:
      - file.name
      - origin
      - intended_output
      - updated
  - type: table
    name: "Human"
    filters:
      and:
        - 'file.inFolder("{root_rel}")'
        - 'origin == "human"'
    order:
      - file.name
      - type
      - topics
      - updated
  - type: table
    name: "AI"
    filters:
      and:
        - 'file.inFolder("{root_rel}")'
        - 'origin == "ai"'
    order:
      - file.name
      - type
      - verified
      - updated
  - type: table
    name: "Mixed"
    filters:
      and:
        - 'file.inFolder("{root_rel}")'
        - 'origin == "mixed"'
    order:
      - file.name
      - type
      - verified
      - updated
  - type: table
    name: "Needs connection"
    filters:
      and:
        - 'file.inFolder("Review/Inbox")'
        - 'review_domain == "molecular_zettelkasten"'
        - 'case_type == "molecular_orphan"'
        - 'review_status != "resolved"'
    order:
      - target
      - formula.kind
      - candidate_origin
      - formula.why
      - file.mtime
  - type: table
    name: "Ready to combine"
    filters:
      and:
        - 'file.inFolder("Review/Inbox")'
        - 'review_domain == "molecular_zettelkasten"'
        - 'case_type == "molecular_connection"'
        - 'review_status != "resolved"'
    order:
      - target
      - formula.kind
      - candidate_origin
      - formula.why
      - file.mtime
"""


def render_molecular_home(root_rel: str) -> str:
    return f"""---
type: "Molecular Zettelkasten Home"
status: "active"
---

# Molecular Zettelkasten Home

> [!summary] Capture → Organize → Distill → Express
> Sources become Atoms in your own words. Connections become Molecules with
> your insight. Molecules become Alloys when you are ready to express or teach.

## Candidates

![[Molecular Zettelkasten.base#Candidates]]

## Your map

- [[{root_rel}/index|Open the Molecular Zettelkasten]]
- ![[Molecular Zettelkasten.base#Human]]
- ![[Molecular Zettelkasten.base#AI]]

## Build in your own words

- [[_templates/Atom (Literature Note) Template|Create an Atom]]
- [[_templates/Molecule (Permanent Note) Template|Connect a Molecule]]
- [[_templates/Alloy (Publishable Note) Template|Sequence an Alloy]]

AI suggestions remain candidates. They do not replace your own explanation,
application, intuition, or editorial decision.
"""


def render_molecular_index(root: Path, root_rel: str) -> str:
    graph = molecular_graph(root, root_rel)
    lines = [
        "# Molecular Zettelkasten",
        "",
        "Optional Gold-layer knowledge forms for distillation, connection, and expression.",
        "",
        "![[Molecular Zettelkasten.base#Candidates]]",
        "",
    ]
    for note_type, key in (
        ("Atoms", "Atom"),
        ("Molecules", "Molecule"),
        ("Alloys", "Alloy"),
    ):
        lines.extend([f"## {note_type}", ""])
        matches = [
            node for node in graph["nodes"] if node["type"] == key
        ]
        if matches:
            lines.extend(
                f"- [[{node['id']}|{node['title']}]]"
                for node in matches
            )
        else:
            lines.append("- No notes yet.")
        lines.append("")
    return "\n".join(lines)


def project_molecular_surfaces(
    root: Path,
    policy: Dict[str, Any],
) -> Dict[str, Any]:
    prepared = prepare_molecular_surfaces(root, policy)
    for change in prepared.get("changes", []):
        atomic_write_text(
            resolve_relative(root, change["path"]),
            change["content"],
        )
    return {
        key: value
        for key, value in prepared.items()
        if key != "changes"
    }


def prepare_molecular_surfaces(
    root: Path,
    policy: Dict[str, Any],
) -> Dict[str, Any]:
    config = policy["molecular_zettelkasten"]
    if not config["enabled"]:
        return {
            "enabled": False,
            "changed_files": [],
            "preserved_files": [],
            "scan_performed": False,
            "changes": [],
        }
    root_rel = config["root"]
    generated = {
        "Molecular Zettelkasten.base": render_molecular_base(root_rel),
        "Molecular Zettelkasten Home.md": render_molecular_home(root_rel),
        f"{root_rel}/index.md": render_molecular_index(root, root_rel),
    }
    changed = []
    preserved = []
    changes = []
    for rel, content in generated.items():
        path = resolve_relative(root, rel)
        if path.exists():
            preserved.append(rel)
            continue
        changes.append(
            {
                "operation": "create",
                "path": rel,
                "content": content.rstrip() + "\n",
                "base_sha256": None,
            }
        )
        changed.append(rel)
    return {
        "enabled": True,
        "changed_files": changed,
        "preserved_files": preserved,
        "scan_performed": True,
        "changes": changes,
    }
