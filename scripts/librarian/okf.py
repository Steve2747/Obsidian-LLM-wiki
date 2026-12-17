from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .contracts import content_sha256, load_json
from .paths import source_index_path
from .frontmatter import parse_frontmatter
from .sources import normalized_body
from .storage import atomic_write_json, atomic_write_text


class OkfError(RuntimeError):
    pass


RESERVED = {"index.md", "log.md"}
STATUS_MAP = {
    "seed": "draft",
    "needs_review": "draft",
    "active": "stable",
    "canonical": "stable",
    "stale": "deprecated",
    "deprecated": "deprecated",
    "draft": "draft",
    "stable": "stable",
}


def _concept_paths(root: Path) -> List[Path]:
    wiki = root / "Wiki"
    if not wiki.exists():
        return []
    return [
        path
        for path in sorted(wiki.rglob("*.md"))
        if path.name not in RESERVED and not path.name.startswith("log-")
    ]


def _frontmatter_lines(text: str) -> List[str]:
    if not text.startswith("---\n"):
        return []
    lines = text.splitlines()
    try:
        end = lines[1:].index("---") + 1
    except ValueError:
        return []
    return lines[1:end]


def _nested_map(lines: List[str], key: str) -> Dict[str, str]:
    result = {}
    start = next(
        (index for index, line in enumerate(lines) if line == f"{key}:"),
        None,
    )
    if start is None:
        return result
    for line in lines[start + 1 :]:
        if line and not line.startswith((" ", "\t")):
            break
        stripped = line.strip()
        if not stripped or stripped.startswith("- "):
            continue
        if ":" in stripped:
            child, value = stripped.split(":", 1)
            result[child.strip()] = value.strip().strip("\"'")
    return result


def _verified(lines: List[str]) -> List[Dict[str, str]]:
    start = next(
        (index for index, line in enumerate(lines) if line == "verified:"),
        None,
    )
    if start is None:
        return []
    events = []
    current = None
    for line in lines[start + 1 :]:
        if line and not line.startswith((" ", "\t")):
            break
        stripped = line.strip()
        if stripped.startswith("- by:"):
            current = {"by": stripped.split(":", 1)[1].strip().strip("\"'")}
            events.append(current)
        elif current is not None and stripped.startswith("at:"):
            current["at"] = stripped.split(":", 1)[1].strip().strip("\"'")
    return events


def _title_and_description(body: str, fallback: str) -> Tuple[str, str]:
    title = fallback
    description = ""
    saw_title = False
    for raw in body.splitlines():
        line = raw.strip()
        if line.startswith("# ") and not saw_title:
            title = line[2:].strip()
            saw_title = True
            continue
        if saw_title and line and not line.startswith(("#", "-", "*", ">")):
            description = line
            break
    return title, description[:500]


def audit_okf(root: Path) -> Dict[str, Any]:
    issues = []
    concepts = _concept_paths(root)
    ready = 0
    for path in concepts:
        rel = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8")
        data, _ = parse_frontmatter(text)
        note_issues = []
        if not data:
            note_issues.append("missing_frontmatter")
        if not isinstance(data.get("type"), str) or not data.get("type"):
            note_issues.append("missing_type")
        sources = data.get("sources", [])
        if sources and not isinstance(sources, list):
            note_issues.append("unmappable_sources")
        if data.get("status") not in STATUS_MAP:
            note_issues.append("status_requires_extension_mapping")
        if not data.get("generated"):
            note_issues.append("missing_generated")
        if "verified" not in data:
            note_issues.append("missing_verified")
        if note_issues:
            issues.append({"path": rel, "issues": note_issues})
        else:
            ready += 1
    return {
        "okf_version": "0.2",
        "direction": "export-only",
        "read_only": True,
        "concept_count": len(concepts),
        "ready_without_mapping": ready,
        "mapping_required": len(concepts) - ready,
        "issues": issues,
        "raw_bodies_included": False,
    }


def _source_records(root: Path) -> Dict[str, Dict[str, Any]]:
    result = {}
    path = source_index_path(root)
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            result[record.get("path")] = record
    return result


def _yaml_scalar(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return json.dumps(str(value), ensure_ascii=False)


def _source_resource(value: str) -> str:
    cleaned = value.strip()
    if cleaned.startswith("[[") and cleaned.endswith("]]"):
        cleaned = cleaned[2:-2]
    cleaned = cleaned.split("|", 1)[0].split("#", 1)[0].strip()
    if not cleaned.endswith(".md"):
        cleaned += ".md"
    return cleaned


def _plain_link_value(value: Any) -> str:
    cleaned = str(value).strip()
    if cleaned.startswith("[[") and cleaned.endswith("]]"):
        cleaned = cleaned[2:-2]
    return cleaned.split("|", 1)[0].strip()


def _markdown_links(body: str, source_rel: Path) -> str:
    def replace(match: re.Match) -> str:
        value = match.group(1)
        target, _, label = value.partition("|")
        target = target.split("#", 1)[0].strip()
        display = label.strip() or Path(target).name
        if target.startswith("Wiki/"):
            exported = Path(target[len("Wiki/") :]).with_suffix(".md")
            href = os.path.relpath(
                exported.as_posix(),
                start=source_rel.parent.as_posix() or ".",
            )
            return f"[{display}]({href})"
        if target.startswith("Raw/"):
            return f"{display} (`{target}`)"
        return f"[{display}]({target}.md)"

    return re.sub(r"\[\[([^\]]+)\]\]", replace, body)


def _render_concept(
    root: Path,
    path: Path,
    source_index: Dict[str, Dict[str, Any]],
) -> Tuple[str, Dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    data, body = parse_frontmatter(text)
    lines = _frontmatter_lines(text)
    rel = path.relative_to(root / "Wiki")
    title, description = _title_and_description(body, path.stem)
    note_type = data.get("type") or (
        str(data.get("tags", ["Concept"])[0]).title()
        if isinstance(data.get("tags"), list) and data.get("tags")
        else "Concept"
    )
    output = [
        "---",
        f"type: {_yaml_scalar(note_type)}",
        f"title: {_yaml_scalar(title)}",
    ]
    if description:
        output.append(f"description: {_yaml_scalar(description)}")
    tags = data.get("tags", [])
    if isinstance(tags, list) and tags:
        output.append(
            "tags: [" + ", ".join(_yaml_scalar(tag) for tag in tags) + "]"
        )
    sources = data.get("sources", [])
    mapped_sources = []
    if isinstance(sources, list) and sources:
        output.append("sources:")
        for index, value in enumerate(sources, start=1):
            resource = _source_resource(str(value))
            record = source_index.get(resource, {})
            if not record:
                raw_path = root / resource
                body_sha = (
                    content_sha256(
                        normalized_body(raw_path.read_text(encoding="utf-8"))
                    )
                    if raw_path.is_file()
                    else None
                )
            else:
                body_sha = record.get("body_sha256")
            source_id = record.get("source_id") or f"source-{index}"
            output.extend(
                [
                    f"  - id: {_yaml_scalar(source_id)}",
                    f"    resource: {_yaml_scalar(resource)}",
                ]
            )
            if body_sha:
                output.append(
                    f"    x-llm-wiki-body-sha256: {_yaml_scalar(body_sha)}"
                )
            mapped_sources.append(
                {
                    "id": source_id,
                    "resource": resource,
                    "body_sha256": body_sha,
                }
            )
    generated = _nested_map(lines, "generated")
    if generated.get("by"):
        output.append("generated:")
        output.append(f"  by: {_yaml_scalar(generated['by'])}")
        if generated.get("at"):
            output.append(f"  at: {_yaml_scalar(generated['at'])}")
    verified = _verified(lines)
    if verified:
        output.append("verified:")
        for event in verified:
            output.append(f"  - by: {_yaml_scalar(event['by'])}")
            if event.get("at"):
                output.append(f"    at: {_yaml_scalar(event['at'])}")
    status = str(data.get("status", "stable"))
    output.append(f"status: {_yaml_scalar(STATUS_MAP.get(status, 'stable'))}")
    if data.get("stale_after"):
        output.append(f"stale_after: {_yaml_scalar(data['stale_after'])}")
    output.append(f"x-llm-wiki-origin: {_yaml_scalar(data.get('origin'))}")
    output.append(f"x-llm-wiki-status: {_yaml_scalar(status)}")
    topics = data.get("topics", [])
    if isinstance(topics, list):
        output.append(
            "x-llm-wiki-topics: ["
            + ", ".join(
                _yaml_scalar(_plain_link_value(topic))
                for topic in topics
            )
            + "]"
        )
    for key in ["author", "created", "updated", "source_count", "aliases"]:
        if key in data:
            value = data[key]
            if isinstance(value, list):
                rendered = "[" + ", ".join(_yaml_scalar(item) for item in value) + "]"
            else:
                rendered = _yaml_scalar(value)
            output.append(f"x-llm-wiki-{key.replace('_', '-')}: {rendered}")
    output.extend(["---", "", _markdown_links(body, rel), ""])
    rendered = "\n".join(output)
    record = {
        "source_path": path.relative_to(root).as_posix(),
        "export_path": rel.as_posix(),
        "sha256": content_sha256(rendered),
        "sources": mapped_sources,
    }
    return rendered, record


def export_okf(root: Path, destination: Path) -> Dict[str, Any]:
    root = root.resolve()
    destination = destination.expanduser().resolve()
    try:
        destination.relative_to(root)
    except ValueError:
        pass
    else:
        raise OkfError("OKF export must be outside the LLM Wiki vault")
    if destination.exists() and any(destination.iterdir()):
        raise OkfError("OKF export destination must be empty")
    destination.mkdir(parents=True, exist_ok=True)
    source_index = _source_records(root)
    records = []
    for path in _concept_paths(root):
        rendered, record = _render_concept(root, path, source_index)
        target = destination / record["export_path"]
        atomic_write_text(target, rendered)
        records.append(record)
    links = [
        f"- [{Path(record['export_path']).stem}]({record['export_path']})"
        for record in records
    ]
    index = "\n".join(
        [
            "---",
            'okf_version: "0.2"',
            "---",
            "",
            "# LLM Wiki OKF Export",
            "",
            "A separate export generated without Raw source bodies.",
            "",
            *links,
            "",
        ]
    )
    atomic_write_text(destination / "index.md", index)
    manifest = {
        "okf_version": "0.2",
        "source": "LLM Wiki Agentic Librarian",
        "concept_count": len(records),
        "raw_bodies_included": False,
        "records": records,
    }
    manifest["content_sha256"] = content_sha256(manifest)
    atomic_write_json(destination / "export-manifest.json", manifest)
    return {
        "ok": True,
        "destination": destination.as_posix(),
        **manifest,
    }
