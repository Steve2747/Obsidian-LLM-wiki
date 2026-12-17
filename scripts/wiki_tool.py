#!/usr/bin/env python3

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

from librarian.frontmatter import frontmatter_structure_issues
from librarian.templates import ALLOWED_WIKI_TAGS


ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "Raw"
SCHEMA = ROOT / "Schema"
WIKI = ROOT / "Wiki"
SOURCE_MANIFEST = SCHEMA / "source-manifest.jsonl"
SOURCE_SCHEMA_VERSION = 1

ALLOWED_TAGS = ALLOWED_WIKI_TAGS
REQUIRED_FIELDS = ["tags", "topics", "status", "created", "updated", "sources", "source_count"]
FRONTMATTER_ORDER = ["tags", "topics", "status", "created", "updated", "sources", "source_count", "aliases"]
COMPILED_PREFIXES = [
    "Wiki/Topics/",
    "Wiki/Concepts/",
    "Wiki/Entities/",
    "Wiki/Projects/",
    "Wiki/Logs/",
]


def configure_root(root: str | None) -> None:
    global ROOT, RAW, SCHEMA, WIKI, SOURCE_MANIFEST
    from librarian.locations import resolve_locations
    if root or ROOT:
        ROOT = resolve_locations(Path(root) if root else ROOT).library_root
        from librarian.isolation import require_runtime
        require_runtime(ROOT)
        RAW = ROOT / "Raw"
        SCHEMA = ROOT / "Schema"
        WIKI = ROOT / "Wiki"
        SOURCE_MANIFEST = SCHEMA / "source-manifest.jsonl"


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def today_iso() -> str:
    return datetime.now().date().isoformat()


def strip_quotes(value: str):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    if value == "[]":
        return []
    if value.isdigit():
        return int(value)
    return value


def parse_frontmatter(text: str):
    if not text.startswith("---\n"):
        return OrderedDict(), text
    lines = text.splitlines()
    end = None
    for index in range(1, len(lines)):
        if lines[index] == "---":
            end = index
            break
    if end is None:
        return OrderedDict(), text
    data = OrderedDict()
    key = None
    for line in lines[1:end]:
        if not line.strip():
            continue
        if line.startswith("  - ") or line.startswith("- "):
            if key:
                data.setdefault(key, []).append(strip_quotes(line.split("- ", 1)[1]))
            continue
        if line.startswith((" ", "\t")):
            # Nested mapping details belong to the current top-level property.
            # The maintenance tool only needs top-level scalar/list values.
            continue
        if ":" not in line:
            key = None
            continue
        key, raw = line.split(":", 1)
        key = key.strip()
        raw = raw.strip()
        data[key] = [] if raw == "" else strip_quotes(raw)
    body = "\n".join(lines[end + 1 :]).lstrip("\n")
    return data, body


def dump_frontmatter(data) -> str:
    ordered = OrderedDict()
    for key in FRONTMATTER_ORDER:
        if key in data:
            ordered[key] = data[key]
    for key, value in data.items():
        if key not in ordered:
            ordered[key] = value
    lines = ["---"]
    for key, value in ordered.items():
        if isinstance(value, list):
            lines.append(f"{key}:")
            for item in value:
                lines.append(f'  - "{item}"')
        else:
            lines.append(f"{key}: {value}")
    lines.append("---")
    return "\n".join(lines)


def clean_link(value: str) -> str:
    value = value.strip()
    if value.startswith("[[") and value.endswith("]]"):
        value = value[2:-2]
    value = value.split("|", 1)[0]
    value = value.split("#", 1)[0]
    value = value.strip()
    return value[:-3] if value.endswith(".md") else value


def ensure_wikilink(value: str) -> str:
    value = value.strip()
    if value.startswith("[[") and value.endswith("]]"):
        return value
    if value.endswith(".md"):
        value = value[:-3]
    return f"[[{value}]]"


def wiki_md_files():
    if not WIKI.exists():
        return
    for path in sorted(WIKI.rglob("*.md")):
        if path.name == "index.md" or path.name == "log.md":
            continue
        yield path


def compiled_md_files():
    for path in wiki_md_files():
        rel = path.relative_to(ROOT).as_posix()
        if any(rel.startswith(prefix) for prefix in COMPILED_PREFIXES):
            yield path


def raw_md_files():
    if not RAW.exists():
        return
    for path in sorted(RAW.rglob("*.md")):
        if path == RAW / "index.md":
            continue
        yield path


def build_link_targets():
    targets = set()
    for path in ROOT.rglob("*.md"):
        rel = path.relative_to(ROOT).with_suffix("").as_posix()
        targets.add(rel)
        targets.add(path.stem)
    return targets


def extract_links(text: str):
    return [clean_link(match) for match in re.findall(r"\[\[([^\]]+)\]\]", text)]


def extract_title(data, body: str, path: Path) -> str:
    title = data.get("title") or data.get("Title")
    if isinstance(title, str) and title.strip():
        return title.strip()
    for line in body.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return path.stem.replace("-", " ").title()


def extract_summary(body: str) -> str:
    seen_title = False
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("# "):
            seen_title = True
            continue
        if line.startswith("## "):
            break
        if seen_title:
            return line
    return ""


def canonical_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def normalize_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "1", "done", "processed"}
    return bool(value)


def scalar_to_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(str(item) for item in value)
    return str(value)


def raw_source_fields(data):
    return {
        "source_title": scalar_to_text(data.get("Title") or data.get("title")),
        "author": scalar_to_text(data.get("Author") or data.get("author")),
        "reference": scalar_to_text(data.get("Reference") or data.get("reference")),
        "created": scalar_to_text(data.get("Created") or data.get("created")),
        "processed": normalize_bool(data.get("Processed") or data.get("processed")),
    }


def manifest_required_fields():
    return {
        "schema_version",
        "path",
        "sha256",
        "body_sha256",
        "metadata_sha256",
        "size_bytes",
        "source_title",
        "author",
        "reference",
        "created",
        "processed",
        "first_seen_at",
        "last_scanned_at",
        "covered_sha256",
        "covered_body_sha256",
        "covered_metadata_sha256",
        "coverage",
        "coverage_status",
        "present",
        "removed_at",
    }


def raw_record(path: Path, coverage_map: dict[str, list[str]], old_record=None, timestamp: str | None = None):
    timestamp = timestamp or now_iso()
    text = read_text(path)
    data, body = parse_frontmatter(text)
    rel = path.relative_to(ROOT).as_posix()
    coverage = sorted(set(coverage_map.get(path.relative_to(ROOT).with_suffix("").as_posix(), [])))
    record = OrderedDict()
    record["schema_version"] = SOURCE_SCHEMA_VERSION
    record["path"] = rel
    record["sha256"] = sha256_text(text)
    record["body_sha256"] = sha256_text(body)
    record["metadata_sha256"] = sha256_text(canonical_json(data))
    record["size_bytes"] = len(text.encode("utf-8"))
    record.update(raw_source_fields(data))
    record["first_seen_at"] = (old_record or {}).get("first_seen_at") or timestamp
    record["last_scanned_at"] = timestamp
    record["covered_sha256"] = (old_record or {}).get("covered_sha256", "")
    record["covered_body_sha256"] = (old_record or {}).get("covered_body_sha256", "")
    record["covered_metadata_sha256"] = (old_record or {}).get("covered_metadata_sha256", "")
    record["coverage"] = coverage
    record["coverage_status"] = "covered" if coverage else "missing_coverage"
    record["present"] = True
    record["removed_at"] = ""
    return record


def load_source_manifest():
    records = OrderedDict()
    errors = []
    if not SOURCE_MANIFEST.exists():
        return records, errors
    for lineno, line in enumerate(SOURCE_MANIFEST.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line, object_pairs_hook=OrderedDict)
        except json.JSONDecodeError as exc:
            errors.append(f"{SOURCE_MANIFEST.relative_to(ROOT).as_posix()}:{lineno}: invalid JSON: {exc}")
            continue
        path = record.get("path")
        if not isinstance(path, str) or not path:
            errors.append(f"{SOURCE_MANIFEST.relative_to(ROOT).as_posix()}:{lineno}: missing path")
            continue
        if path in records:
            errors.append(f"{SOURCE_MANIFEST.relative_to(ROOT).as_posix()}:{lineno}: duplicate path `{path}`")
            continue
        records[path] = record
    return records, errors


def write_source_manifest(records) -> None:
    ordered = [records[key] for key in sorted(records)]
    lines = [json.dumps(record, ensure_ascii=False, sort_keys=True) for record in ordered]
    write_text(SOURCE_MANIFEST, ("\n".join(lines) + "\n") if lines else "")


def build_source_coverage_map():
    coverage = {}
    weak_sources = []
    raw_targets = {path.relative_to(ROOT).with_suffix("").as_posix() for path in raw_md_files()}
    for path in compiled_md_files():
        data, _ = parse_frontmatter(read_text(path))
        rel = path.relative_to(ROOT).as_posix()
        for source in data.get("sources", []):
            cleaned = clean_link(source)
            if cleaned.startswith("Raw/"):
                normalized = cleaned[:-3] if cleaned.endswith(".md") else cleaned
                coverage.setdefault(normalized, []).append(rel)
                if normalized not in raw_targets:
                    weak_sources.append({"wiki_path": rel, "source": source, "reason": "missing_raw"})
            else:
                weak_sources.append({"wiki_path": rel, "source": source, "reason": "non_raw_source"})
    for key in list(coverage):
        coverage[key] = sorted(set(coverage[key]))
    return coverage, weak_sources


def scan_sources(update: bool = False, accept_covered: bool = False):
    old_records, errors = load_source_manifest()
    if errors:
        return None, errors
    coverage_map, weak_sources = build_source_coverage_map()
    timestamp = now_iso()
    records = OrderedDict()
    for path in raw_md_files():
        rel = path.relative_to(ROOT).as_posix()
        record = raw_record(path, coverage_map, old_records.get(rel), timestamp)
        if accept_covered and record["coverage"]:
            record["covered_sha256"] = record["sha256"]
            record["covered_body_sha256"] = record["body_sha256"]
            record["covered_metadata_sha256"] = record["metadata_sha256"]
        records[rel] = record
    for rel, old in old_records.items():
        if rel in records:
            continue
        removed = OrderedDict(old)
        removed["schema_version"] = SOURCE_SCHEMA_VERSION
        removed["last_scanned_at"] = timestamp
        removed["present"] = False
        removed["removed_at"] = removed.get("removed_at") or timestamp
        removed["coverage_status"] = "removed"
        records[rel] = removed
    if update:
        write_source_manifest(records)
    return {"records": list(records.values()), "weak_sources": weak_sources}, []


def source_delta_records():
    manifest, errors = load_source_manifest()
    if errors:
        return None, errors
    coverage_map, weak_sources = build_source_coverage_map()
    current = OrderedDict()
    for path in raw_md_files():
        rel = path.relative_to(ROOT).as_posix()
        current[rel] = raw_record(path, coverage_map, manifest.get(rel), now_iso())
    grouped = OrderedDict((key, []) for key in ("new", "content_changed", "metadata_changed", "missing_coverage", "removed", "covered"))
    for rel in sorted(set(manifest) | set(current)):
        old = manifest.get(rel)
        record = current.get(rel)
        if record is None:
            if old:
                grouped["removed"].append(old)
            continue
        if old is None or not old.get("present", True):
            grouped["new"].append(record)
            if not record["coverage"]:
                grouped["missing_coverage"].append(record)
            continue
        if not record["coverage"]:
            grouped["missing_coverage"].append(record)
            continue
        if old.get("covered_body_sha256") == record["body_sha256"] and old.get("covered_metadata_sha256") == record["metadata_sha256"]:
            grouped["covered"].append(record)
        elif old.get("covered_body_sha256") and old.get("covered_body_sha256") != record["body_sha256"]:
            grouped["content_changed"].append(record)
        elif old.get("covered_metadata_sha256") and old.get("covered_metadata_sha256") != record["metadata_sha256"]:
            grouped["metadata_changed"].append(record)
        else:
            grouped["new"].append(record)
    actionable_paths = {
        item.get("path")
        for key in ("new", "content_changed", "metadata_changed", "missing_coverage", "removed")
        for item in grouped[key]
    }
    return {"delta": grouped, "weak_sources": weak_sources, "actionable_count": len([p for p in actionable_paths if p])}, []


def coverage_report(path_arg: str | None = None):
    coverage_map, weak_sources = build_source_coverage_map()
    entries = []
    for path in raw_md_files():
        rel = path.relative_to(ROOT).as_posix()
        key = path.relative_to(ROOT).with_suffix("").as_posix()
        entries.append({"path": rel, "coverage": coverage_map.get(key, []), "coverage_status": "covered" if coverage_map.get(key) else "missing_coverage"})
    if path_arg:
        cleaned = clean_link(path_arg)
        cleaned = cleaned[:-3] if cleaned.endswith(".md") else cleaned
        entries = [entry for entry in entries if entry["path"] == cleaned or entry["path"] == f"{cleaned}.md" or entry["path"][:-3] == cleaned]
    return {"raw_sources": entries, "weak_sources": weak_sources}


def lint_source_manifest():
    records, errors = load_source_manifest()
    if errors:
        return errors
    issues = []
    required = manifest_required_fields()
    current_paths = {path.relative_to(ROOT).as_posix(): path for path in raw_md_files()}
    coverage_map, _ = build_source_coverage_map()
    for rel, record in records.items():
        for field in sorted(required - set(record)):
            issues.append(f"{SOURCE_MANIFEST.relative_to(ROOT).as_posix()}: {rel}: missing `{field}`")
        if record.get("schema_version") != SOURCE_SCHEMA_VERSION:
            issues.append(f"{SOURCE_MANIFEST.relative_to(ROOT).as_posix()}: {rel}: unsupported schema_version `{record.get('schema_version')}`")
        path = current_paths.get(rel)
        if record.get("present", True):
            if path is None:
                issues.append(f"{SOURCE_MANIFEST.relative_to(ROOT).as_posix()}: {rel}: marked present but Raw file is missing")
                continue
            actual = raw_record(path, coverage_map, record, record.get("last_scanned_at") or now_iso())
            for field in ("sha256", "body_sha256", "metadata_sha256", "size_bytes", "coverage", "coverage_status"):
                if record.get(field) != actual.get(field):
                    issues.append(f"{SOURCE_MANIFEST.relative_to(ROOT).as_posix()}: {rel}: `{field}` does not match current Raw file")
        else:
            if path is not None:
                issues.append(f"{SOURCE_MANIFEST.relative_to(ROOT).as_posix()}: {rel}: marked removed but Raw file exists")
    for rel in sorted(set(current_paths) - set(records)):
        issues.append(f"{SOURCE_MANIFEST.relative_to(ROOT).as_posix()}: missing Raw manifest record `{rel}`")
    return issues


def sync_source_count(path: Path):
    data, body = parse_frontmatter(read_text(path))
    if not data:
        return False
    desired = len(data.get("sources", []))
    if data.get("source_count") != desired:
        data["source_count"] = desired
        write_text(path, dump_frontmatter(data) + "\n\n" + body.rstrip() + "\n")
        return True
    return False


def lint_paths(paths, allowed_unresolved_links=None):
    link_targets = build_link_targets()
    compiled_paths = {path.resolve() for path in compiled_md_files()}
    allowed_unresolved_links = {
        clean_link(value)
        for value in (allowed_unresolved_links or [])
        if clean_link(value)
    }
    issues = []
    seen_names = {}
    for path in paths:
        if not path.exists():
            issues.append(f"{path.relative_to(ROOT).as_posix()}: missing file")
            continue
        rel = path.relative_to(ROOT).as_posix()
        text = read_text(path)
        data, body = parse_frontmatter(text)
        if not data:
            issues.append(f"{rel}: missing frontmatter")
            continue
        issues.extend(
            f"{rel}: {message}"
            for message in frontmatter_structure_issues(text)
        )
        for field in REQUIRED_FIELDS:
            if field not in data:
                issues.append(f"{rel}: missing `{field}`")
        tags = data.get("tags", [])
        if not isinstance(tags, list) or not tags:
            issues.append(f"{rel}: invalid `tags`")
        else:
            for tag in tags:
                if tag not in ALLOWED_TAGS:
                    issues.append(f"{rel}: invalid tag `{tag}`")
        for list_field in ("topics", "sources"):
            values = data.get(list_field, [])
            if not isinstance(values, list):
                issues.append(f"{rel}: `{list_field}` must be a list")
                continue
            for item in values:
                cleaned = clean_link(item)
                if (
                    cleaned
                    and cleaned not in link_targets
                    and cleaned not in allowed_unresolved_links
                ):
                    guidance = " Use a wikilink to an existing Wiki/Topics hub (for example [[Wiki/Topics/agents]]), or include that hub in the same proposal." if list_field == 'topics' else ''
                    issues.append(f"{rel}: unresolved {list_field[:-1]} link `{item}`" + guidance)
        if data.get("source_count") != len(data.get("sources", [])):
            issues.append(f"{rel}: `source_count` does not match `sources`")
        name_key = (path.parent.relative_to(ROOT).as_posix(), path.stem.lower())
        if name_key in seen_names:
            issues.append(f"{rel}: duplicate normalized name with `{seen_names[name_key]}`")
        seen_names[name_key] = rel
        related_links = []
        in_related = False
        for line in body.splitlines():
            if line.startswith("## Related"):
                in_related = True
                continue
            if in_related and line.startswith("## "):
                break
            if in_related:
                related_links.extend(extract_links(line))
        # A genuinely empty Wiki has nothing for its first durable page to link
        # to. Preserve the graph requirement as soon as a second compiled page
        # exists instead of forcing a fake link during bootstrap.
        has_related_candidate = any(
            candidate != path.resolve() for candidate in compiled_paths
        )
        if not related_links and has_related_candidate:
            issues.append(f"{rel}: missing related links")
        normalized_related = [clean_link(link) for link in related_links]
        duplicate_related = sorted(
            {
                link
                for link in normalized_related
                if link and normalized_related.count(link) > 1
            }
        )
        if duplicate_related:
            issues.append(
                f"{rel}: duplicate Related link(s): "
                + ", ".join(f"`{link}`" for link in duplicate_related)
            )
        if re.search(r"(?m)^##\s+.+?\n{3,}", body):
            issues.append(
                f"{rel}: extra blank line immediately after an H2 heading"
            )
        for link in extract_links(body):
            if link not in link_targets and link not in allowed_unresolved_links:
                issues.append(f"{rel}: unresolved body link `{link}`")
    return issues


def iter_catalog_entries():
    for path in compiled_md_files():
        data, body = parse_frontmatter(read_text(path))
        if not data:
            continue
        rel = path.relative_to(ROOT).as_posix()
        links = sorted(set(extract_links(body)))
        yield {
            "path": rel,
            "title": extract_title(data, body, path),
            "type": data.get("type"),
            "tags": data.get("tags", []),
            "topics": data.get("topics", []),
            "aliases": data.get("aliases", []),
            "origin": data.get("origin"),
            "status": data.get("status", "seed"),
            "summary": extract_summary(body),
            "links": links,
            "sources": data.get("sources", []),
            "source_count": len(data.get("sources", [])),
            "content_sha256": sha256_text(read_text(path)),
        }


def write_catalog(entries):
    lines = [json.dumps(entry, ensure_ascii=False, sort_keys=True) for entry in entries]
    write_text(WIKI / "catalog.jsonl", ("\n".join(lines) + "\n") if lines else "")


def link_for_catalog(entry):
    return f"[[{entry['path'][:-3]}|{entry['title']}]]"


def write_index(path: Path, title: str, intro: str, entries):
    lines = [f"# {title}", "", intro, ""]
    if entries:
        for entry in entries:
            lines.append(f"- {link_for_catalog(entry)} - {entry['summary']}")
    else:
        lines.append("- No notes yet.")
    lines.append("")
    write_text(path, "\n".join(lines))


def rebuild_indexes(entries):
    by_prefix = {
        "topics": [e for e in entries if e["path"].startswith("Wiki/Topics/")],
        "concepts": [e for e in entries if e["path"].startswith("Wiki/Concepts/")],
        "entities": [e for e in entries if e["path"].startswith("Wiki/Entities/")],
        "projects": [e for e in entries if e["path"].startswith("Wiki/Projects/")],
        "logs": [e for e in entries if e["path"].startswith("Wiki/Logs/")],
    }
    top_lines = [
        "# LLM Wiki",
        "",
        "This is the approved Gold layer: compiled, source-traceable knowledge for humans and agents.",
        "",
        "![[LLM Wiki Library.base#Wiki]]",
        "",
        "## Sections",
        "",
        "- [[Wiki/Topics/index|Topics]]",
        "- [[Wiki/Concepts/index|Concepts]]",
        "- [[Wiki/Entities/index|Entities]]",
        "- [[Wiki/Projects/index|Projects]]",
        "- [[Wiki/Logs/index|Logs]]",
        "",
        "## Project Pages",
        "",
    ]
    if by_prefix["projects"]:
        for entry in by_prefix["projects"]:
            top_lines.append(f"- {link_for_catalog(entry)} - {entry['summary']}")
    else:
        top_lines.append("- No project pages yet.")
    top_lines.extend(
        [
            "",
            "## Recently updated",
            "",
            "![[LLM Wiki Library.base#Recently updated]]",
            "",
            "Return to [[LLM Wiki Home]] or open [[Review/index|Review]].",
            "",
        ]
    )
    write_text(WIKI / "index.md", "\n".join(top_lines))
    write_index(WIKI / "Topics" / "index.md", "Topic Index", "Topic hubs for semantic routing.", by_prefix["topics"])
    write_index(WIKI / "Concepts" / "index.md", "Concept Index", "Reusable concept pages.", by_prefix["concepts"])
    write_index(WIKI / "Entities" / "index.md", "Entity Index", "People, organizations, products, and named things.", by_prefix["entities"])
    write_index(WIKI / "Projects" / "index.md", "Project Index", "Active workstreams and outcomes.", by_prefix["projects"])
    write_index(WIKI / "Logs" / "index.md", "Log Index", "Operational logs and maintenance notes.", by_prefix["logs"])


def append_log(title: str, details: str):
    path = WIKI / "log.md"
    existing = read_text(path) if path.exists() else "# Wiki Log\n"
    if not existing.endswith("\n"):
        existing += "\n"
    timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
    write_text(path, existing + f"\n## {timestamp} - {title}\n\n{details.strip()}\n")


def build():
    changed = 0
    for path in compiled_md_files():
        changed += int(sync_source_count(path))
    entries = list(iter_catalog_entries())
    write_catalog(entries)
    rebuild_indexes(entries)
    return changed


def search_catalog(query: str, tag: str | None):
    catalog_path = WIKI / "catalog.jsonl"
    if not catalog_path.exists():
        print("catalog missing")
        return 1
    query_l = query.lower()
    matches = []
    for line in catalog_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        if tag and tag not in entry.get("tags", []):
            continue
        haystack = " ".join(
            [
                entry.get("path", ""),
                entry.get("title", ""),
                entry.get("summary", ""),
                " ".join(entry.get("tags", [])),
                " ".join(entry.get("topics", [])),
            ]
        ).lower()
        if query_l in haystack:
            matches.append(entry)
    for entry in matches:
        print(f"{entry['path']}: {entry['title']} [{', '.join(entry['tags'])}]")
    return 0


def staged_files():
    result = subprocess.run(
        ["git", "diff", "--cached", "--relative", "--name-only", "--diff-filter=ACM", "--", "Wiki/"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return []
    files = []
    for line in result.stdout.splitlines():
        path = ROOT / line
        if path.exists() and line.startswith("Wiki/") and line.endswith(".md") and path.name not in {"index.md", "log.md"}:
            files.append(path)
    return files


def print_json(payload):
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


def print_source_records(records):
    for record in records:
        coverage = ", ".join(record.get("coverage", [])) or "no coverage"
        print(f"{record['path']}: {record.get('coverage_status', 'unknown')} ({coverage})")


def print_source_delta(payload):
    for key in ("new", "content_changed", "metadata_changed", "missing_coverage", "removed", "covered"):
        records = payload["delta"].get(key, [])
        print(f"{key}: {len(records)}")
        for record in records:
            print(f"  - {record['path']}")


def doctor():
    checks = []

    def add(status: str, label: str, detail: str = ""):
        checks.append((status, label, detail))

    for rel in ("Raw/Sources", "Raw/Files", "Wiki", "Schema", "scripts"):
        path = ROOT / rel
        add("ok" if path.exists() else "fail", f"{rel} exists", "" if path.exists() else "missing")

    add("ok" if sys.version_info >= (3, 8) else "warn", "Python runtime", sys.version.split()[0])

    raw_count = len(list(raw_md_files()))
    compiled_count = len(list(compiled_md_files()))
    add("ok", "Raw source notes", str(raw_count))
    add("ok" if compiled_count else "warn", "compiled Wiki notes", str(compiled_count))

    if (WIKI / "catalog.jsonl").exists():
        add("ok", "Wiki/catalog.jsonl", "present")
    else:
        add("warn", "Wiki/catalog.jsonl", "run `python3 scripts/wiki_tool.py build`")

    if SOURCE_MANIFEST.exists():
        issues = lint_source_manifest()
        add("ok" if not issues else "fail", "source manifest", "clean" if not issues else f"{len(issues)} issue(s)")
    else:
        add("warn", "source manifest", "run `python3 scripts/wiki_tool.py source-scan --update --accept-covered`")

    lint_issues = lint_paths(list(compiled_md_files()))
    add("ok" if not lint_issues else "fail", "compiled note lint", "clean" if not lint_issues else f"{len(lint_issues)} issue(s)")

    if (ROOT / "bonus" / "local-llm").exists():
        ollama = shutil.which("ollama")
        if not ollama:
            add("warn", "Ollama CLI", "not found; install Ollama for local LLM drafts")
        else:
            result = subprocess.run(["ollama", "list"], cwd=ROOT, capture_output=True, text=True, timeout=5, check=False)
            if result.returncode == 0:
                models = max(len(result.stdout.splitlines()) - 1, 0)
                add("ok", "Ollama CLI", f"{models} model(s) available")
            else:
                add("warn", "Ollama CLI", "installed but not reachable; open Ollama or run `ollama serve`")

    if (ROOT / "bonus" / "pdf-ingest").exists():
        docling = shutil.which("docling") or str(Path.home() / ".local" / "bin" / "docling")
        if docling and Path(docling).exists():
            add("ok", "Docling CLI", docling)
        else:
            add("warn", "Docling CLI", "not found; PDF fixture test still works")

    for status, label, detail in checks:
        suffix = f" - {detail}" if detail else ""
        print(f"[{status}] {label}{suffix}")
    return 1 if any(status == "fail" for status, _, _ in checks) else 0


def main():
    from librarian.cli import add_librarian_parser, run_librarian
    from librarian.okf import OkfError, audit_okf, export_okf

    parser = argparse.ArgumentParser()
    parser.add_argument("--root", help="override repo root")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("build")
    lint_parser = sub.add_parser("lint")
    lint_parser.add_argument("paths", nargs="*")
    lint_parser.add_argument(
        "--allow-unresolved-link",
        action="append",
        default=[],
        help=(
            "temporarily allow an exact unresolved Wiki link backed by an "
            "active Review proposal"
        ),
    )
    sub.add_parser("lint-staged")
    search_parser = sub.add_parser("search-catalog")
    search_parser.add_argument("--query", required=True)
    search_parser.add_argument("--tag")
    log_parser = sub.add_parser("log")
    log_parser.add_argument("--title", required=True)
    log_parser.add_argument("--details", required=True)
    scan_parser = sub.add_parser("source-scan")
    scan_parser.add_argument("--update", action="store_true")
    scan_parser.add_argument("--accept-covered", action="store_true")
    scan_parser.add_argument("--format", choices=["text", "json"], default="text")
    delta_parser = sub.add_parser("source-delta")
    delta_parser.add_argument("--format", choices=["text", "json"], default="text")
    coverage_parser = sub.add_parser("source-coverage")
    coverage_parser.add_argument("path", nargs="?")
    coverage_parser.add_argument("--format", choices=["text", "json"], default="text")
    sub.add_parser("source-lint")
    sub.add_parser("doctor")
    okf_parser = sub.add_parser(
        "okf", help="audit or export Open Knowledge Format compatibility"
    )
    okf_actions = okf_parser.add_subparsers(dest="okf_command", required=True)
    okf_audit = okf_actions.add_parser("audit")
    okf_audit.add_argument(
        "--format", choices=["text", "json"], default="text"
    )
    okf_export = okf_actions.add_parser("export")
    okf_export.add_argument("--out", required=True)
    okf_export.add_argument(
        "--format", choices=["text", "json"], default="text"
    )
    add_librarian_parser(sub)
    args = parser.parse_args()
    configure_root(args.root)

    if args.command == "build":
        print(f"updated_source_count={build()}")
        return 0
    if args.command == "lint":
        paths = [ROOT / p for p in args.paths] if args.paths else list(compiled_md_files())
        issues = lint_paths(paths, args.allow_unresolved_link)
        if issues:
            print("\n".join(issues))
            return 1
        print("lint ok")
        return 0
    if args.command == "lint-staged":
        paths = staged_files()
        issues = lint_paths(paths)
        if issues:
            print("\n".join(issues))
            return 1
        print("lint ok")
        return 0
    if args.command == "search-catalog":
        return search_catalog(args.query, args.tag)
    if args.command == "log":
        append_log(args.title, args.details)
        return 0
    if args.command == "source-scan":
        payload, errors = scan_sources(update=args.update, accept_covered=args.accept_covered)
        if errors:
            print("\n".join(errors))
            return 1
        if args.format == "json":
            print_json(payload)
        else:
            print_source_records(payload["records"])
            if payload["weak_sources"]:
                print("\nWeak sources:")
                for item in payload["weak_sources"]:
                    print(f"{item['wiki_path']}: {item['source']} ({item['reason']})")
        return 0
    if args.command == "source-delta":
        payload, errors = source_delta_records()
        if errors:
            print("\n".join(errors))
            return 1
        if args.format == "json":
            print_json(payload)
        else:
            print_source_delta(payload)
        return 2 if payload["actionable_count"] else 0
    if args.command == "source-coverage":
        payload = coverage_report(args.path)
        if args.format == "json":
            print_json(payload)
        else:
            for entry in payload["raw_sources"]:
                coverage = ", ".join(entry["coverage"]) or "no coverage"
                print(f"{entry['path']}: {entry['coverage_status']} ({coverage})")
            if payload["weak_sources"]:
                print("\nWeak sources:")
                for item in payload["weak_sources"]:
                    print(f"{item['wiki_path']}: {item['source']} ({item['reason']})")
        return 0
    if args.command == "source-lint":
        issues = lint_source_manifest()
        if issues:
            print("\n".join(issues))
            return 1
        print("source lint ok")
        return 0
    if args.command == "doctor":
        return doctor()
    if args.command == "okf":
        if args.okf_command == "audit":
            payload = audit_okf(ROOT)
            if args.format == "json":
                print_json(payload)
            else:
                print(
                    f"okf_version={payload['okf_version']} "
                    f"concepts={payload['concept_count']} "
                    f"mapping_required={payload['mapping_required']}"
                )
                for issue in payload["issues"]:
                    print(
                        f"- {issue['path']}: "
                        + ", ".join(issue["issues"])
                    )
            return 0
        try:
            payload = export_okf(ROOT, Path(args.out))
        except OkfError as exc:
            print(f"error={exc}")
            return 1
        if args.format == "json":
            print_json(payload)
        else:
            print(
                f"okf_version={payload['okf_version']} "
                f"concepts={payload['concept_count']} "
                f"destination={payload['destination']}"
            )
        return 0
    if args.command == "librarian":
        return run_librarian(args, ROOT)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
