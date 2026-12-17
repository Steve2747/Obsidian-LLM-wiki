from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from . import KIT_VERSION, PROTOCOL_VERSION, SCHEMA_VERSION
from .contracts import content_sha256
from .paths import source_index_path
from .storage import atomic_write_text, file_lock


HASH_METHOD = "sha256-normalized-body-v1"
TRACKING_PARAMETERS = {
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
}


def canonical_locator(value: str | None) -> str | None:
    """Return a conservative source-family locator for URLs and DOIs."""

    if not isinstance(value, str) or not value.strip():
        return None
    candidate = value.strip()
    doi = candidate
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if doi.casefold().startswith(prefix):
            doi = doi[len(prefix) :]
            break
    if re.fullmatch(r"10\.\d{4,9}/\S+", doi, re.IGNORECASE):
        return "https://doi.org/" + doi.rstrip("/.").casefold()
    parsed = urlsplit(candidate)
    if parsed.scheme.casefold() not in {"http", "https"} or not parsed.netloc:
        return candidate
    query = [
        (key, val)
        for key, val in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.casefold().startswith("utm_")
        and key.casefold() not in TRACKING_PARAMETERS
    ]
    path = parsed.path or "/"
    if path != "/":
        path = path.rstrip("/")
    return urlunsplit(
        (
            parsed.scheme.casefold(),
            parsed.netloc.casefold(),
            path,
            urlencode(query, doseq=True),
            "",
        )
    )


def normalized_body(text: str) -> str:
    text = text[1:] if text.startswith("\ufeff") else text
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if text.startswith("---\n"):
        closing = text.find("\n---\n", 4)
        if closing >= 0:
            text = text[closing + 5 :]
    lines = [line.rstrip() for line in text.split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines) + ("\n" if lines else "")


def _frontmatter_scalar(text: str, field: str) -> Optional[str]:
    text = text[1:] if text.startswith("\ufeff") else text
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.startswith("---\n"):
        return None
    closing = text.find("\n---\n", 4)
    if closing < 0:
        return None
    pattern = re.compile(rf"^{re.escape(field)}:\s*(.*?)\s*$", re.MULTILINE | re.IGNORECASE)
    match = pattern.search(text[4:closing])
    if not match:
        return None
    value = match.group(1).strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        value = value[1:-1]
    return value or None


def source_metadata(root: Path, path: Path) -> Dict[str, Any]:
    """Return conservative source metadata plus how each value was obtained.

    Raw files are intentionally permissive. Missing optional metadata never
    becomes invented bibliographic data: titles may be derived from filenames,
    capture time may fall back to the observed file timestamp, and absent
    locators remain unknown.
    """

    text = path.read_text(encoding="utf-8-sig")
    rel = path.relative_to(root).as_posix()
    warnings: List[str] = []
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if normalized.startswith("---\n") and normalized.find("\n---\n", 4) < 0:
        warnings.append("frontmatter_unclosed")

    supplied_title = _frontmatter_scalar(normalized, "Title")
    title = supplied_title or Path(rel).stem
    title_basis = "supplied" if supplied_title else "derived_filename"
    if not supplied_title:
        warnings.append("title_derived_from_filename")

    supplied_locator = _frontmatter_scalar(normalized, "Reference")
    locator = canonical_locator(supplied_locator)
    locator_basis = "supplied" if locator else "unknown"
    if not locator:
        warnings.append("locator_unknown")

    # Explicit attribution is useful provenance and a bounded entity hint.
    # Keep only source-supplied values; never infer an identity from prose,
    # filenames, URLs, or account names. The legacy creator scalar remains for
    # compatibility while attributed_entities carries the generalized form.
    attribution_fields = (
        ("Author", "author", "agent"),
        ("Creator", "creator", "agent"),
        ("Publisher", "publisher", "organization"),
        ("Channel", "channel", "agent"),
        ("Maintainer", "maintainer", "agent"),
        ("Organization", "organization", "organization"),
    )
    attributed_entities: List[Dict[str, str]] = []
    seen_attributions: set[tuple[str, str]] = set()
    for field, role, entity_kind_hint in attribution_fields:
        label = _frontmatter_scalar(normalized, field)
        if not label:
            continue
        key = (label.casefold(), role)
        if key in seen_attributions:
            continue
        seen_attributions.add(key)
        attributed_entities.append(
            {
                "label": label,
                "role": role,
                "entity_kind_hint": entity_kind_hint,
            }
        )
    supplied_creator = next(
        (
            item["label"]
            for item in attributed_entities
            if item["role"] in {"author", "creator"}
        ),
        None,
    )

    supplied_created = _frontmatter_scalar(normalized, "Created")
    if supplied_created and re.fullmatch(r"\d{4}-\d{2}-\d{2}", supplied_created):
        captured_at = f"{supplied_created}T00:00:00Z"
        captured_basis = "supplied"
    else:
        captured_at = datetime.fromtimestamp(
            path.stat().st_mtime,
            timezone.utc,
        ).isoformat(timespec="seconds").replace("+00:00", "Z")
        captured_basis = "filesystem_mtime"
        warnings.append(
            "capture_time_derived_from_filesystem"
            if not supplied_created
            else "invalid_created_date_used_filesystem_time"
        )

    parts = Path(rel).parts
    source_type = (
        parts[1].casefold()
        if len(parts) > 2 and parts[0] == "Raw"
        else "raw"
    )
    return {
        "title": title.strip() or Path(rel).stem,
        "source_type": source_type,
        "locator": locator,
        "creator": supplied_creator,
        "attributed_entities": attributed_entities,
        "captured_at": captured_at,
        "basis": {
            "title": title_basis,
            "locator": locator_basis,
            "creator": "supplied" if supplied_creator else "unknown",
            "attribution": "supplied" if attributed_entities else "unknown",
            "captured_at": captured_basis,
        },
        "warnings": sorted(set(warnings)),
        "text": text,
    }


def source_record(root: Path, path: Path) -> Dict[str, Any]:
    metadata = source_metadata(root, path)
    text = metadata.pop("text")
    rel = path.relative_to(root).as_posix()
    locator = metadata["locator"]
    identity_seed = locator or rel
    body_sha256 = content_sha256(normalized_body(text))
    source_family_id = (
        f"srcfam_{content_sha256('source-family-v1' + chr(0) + identity_seed)[:20]}"
    )
    source_id = (
        f"src_{content_sha256('source-version-v1' + chr(0) + identity_seed + chr(0) + body_sha256)[:24]}"
    )
    return {
        "kit_version": KIT_VERSION,
        "schema_version": SCHEMA_VERSION,
        "protocol_version": PROTOCOL_VERSION,
        "source_id": source_id,
        "source_family_id": source_family_id,
        "path": rel,
        "locator": locator,
        "captured_at": metadata["captured_at"],
        "metadata": {
            "title": metadata["title"],
            "creator": metadata["creator"],
            "attributed_entities": metadata["attributed_entities"],
            "basis": metadata["basis"],
            "warnings": metadata["warnings"],
        },
        "hash_method": HASH_METHOD,
        "body_sha256": body_sha256,
        "stored_file_sha256": content_sha256(path.read_bytes()),
        "duplicate_of": None,
        "supersedes": None,
        "superseded_by": None,
        "version_index": 1,
    }


def load_source_index(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    records: List[Dict[str, Any]] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        payload = json.loads(line)
        if not isinstance(payload, dict):
            raise ValueError(f"{path}:{number}: expected an object")
        records.append(payload)
    return records


def _covered_distribution_baseline(
    root: Path,
    path_allowed: Optional[Callable[[str], bool]] = None,
) -> List[Dict[str, Any]]:
    """Recognize already-compiled, hash-matching sources in a fresh package."""

    manifest = root / "Schema" / "source-manifest.jsonl"
    if not manifest.is_file():
        return []
    records: List[Dict[str, Any]] = []
    try:
        lines = manifest.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for line in lines:
        if not line.strip():
            continue
        try:
            seed = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(seed, dict):
            continue
        rel = seed.get("path")
        coverage = seed.get("coverage")
        expected = seed.get("covered_sha256") or seed.get("sha256")
        if (
            not isinstance(rel, str)
            or not rel.startswith("Raw/")
            or (path_allowed is not None and not path_allowed(rel))
            or seed.get("coverage_status") != "covered"
            or not isinstance(expected, str)
            or not isinstance(coverage, list)
            or not coverage
            or not all(
                isinstance(item, str) and item.startswith("Wiki/")
                for item in coverage
            )
        ):
            continue
        source = (root / rel).resolve()
        coverage_paths = [(root / item).resolve() for item in coverage]
        try:
            source.relative_to(root)
            for path in coverage_paths:
                path.relative_to(root)
        except ValueError:
            continue
        if (
            not source.is_file()
            or content_sha256(source.read_bytes()) != expected
            or not all(path.is_file() for path in coverage_paths)
        ):
            continue
        records.append(source_record(root, source))
    return records


def source_index_records(
    root: Path,
    path_allowed: Optional[Callable[[str], bool]] = None,
) -> List[Dict[str, Any]]:
    """Return only sources already accepted into the operational index."""
    index_path = source_index_path(root)
    records = (
        load_source_index(index_path)
        if index_path.exists()
        else _covered_distribution_baseline(root, path_allowed)
    )
    return [
        record
        for record in records
        if path_allowed is None or path_allowed(record["path"])
    ]


def scan_source_state(
    root: Path,
    update: bool = True,
    *,
    path_allowed: Optional[Callable[[str], bool]] = None,
) -> Dict[str, Any]:
    index_path = source_index_path(root)
    previous = source_index_records(root, path_allowed)
    previous_by_path = {record["path"]: record for record in previous}
    raw_root = root / "Raw"
    paths = (
        sorted(
            path
            for path in raw_root.rglob("*.md")
            if path != raw_root / "index.md"
            and (
                path_allowed is None
                or path_allowed(path.relative_to(root).as_posix())
            )
        )
        if raw_root.exists()
        else []
    )
    records: List[Dict[str, Any]] = []
    read_errors: List[Dict[str, str]] = []
    for path in paths:
        try:
            records.append(source_record(root, path))
        except (OSError, UnicodeError) as exc:
            read_errors.append(
                {
                    "path": path.relative_to(root).as_posix(),
                    "error": f"source is not readable UTF-8 Markdown: {exc}",
                }
            )

    records_by_family: Dict[str, List[Dict[str, Any]]] = {}
    for record in records:
        records_by_family.setdefault(
            record["source_family_id"],
            [],
        ).append(record)
    for family_records in records_by_family.values():
        ordered = sorted(
            family_records,
            key=lambda item: (
                item["captured_at"],
                item["path"],
            ),
        )
        unique_versions = []
        for record in ordered:
            if record["source_id"] not in {
                item["source_id"] for item in unique_versions
            }:
                unique_versions.append(record)
        version_positions = {
            record["source_id"]: index
            for index, record in enumerate(unique_versions)
        }
        for record in ordered:
            position = version_positions[record["source_id"]]
            record["version_index"] = position + 1
            record["supersedes"] = (
                unique_versions[position - 1]["source_id"]
                if position > 0
                else None
            )
            record["superseded_by"] = (
                unique_versions[position + 1]["source_id"]
                if position + 1 < len(unique_versions)
                else None
            )

    first_by_body: Dict[str, str] = {}
    for record in records:
        body_hash = record["body_sha256"]
        if body_hash in first_by_body:
            duplicate_of = first_by_body[body_hash]
            if duplicate_of != record["source_id"]:
                record["duplicate_of"] = duplicate_of
        else:
            first_by_body[body_hash] = record["source_id"]

    changes: List[Dict[str, Any]] = []
    reasons = set()
    previous_by_identity = {
        (record.get("locator") or record["path"], record.get("body_sha256")): record
        for record in previous
    }
    previous_by_locator: Dict[str, List[Dict[str, Any]]] = {}
    for old in previous:
        if old.get("locator"):
            previous_by_locator.setdefault(old["locator"], []).append(old)
    for record in records:
        old = previous_by_path.get(record["path"])
        if old is None:
            identity = (
                record.get("locator") or record["path"],
                record["body_sha256"],
            )
            if identity in previous_by_identity:
                changes.append(
                    {
                        "path": record["path"],
                        "state": "unchanged",
                        "source_id": record["source_id"],
                        "same_capture_as": previous_by_identity[identity]["path"],
                    }
                )
                reasons.add("SOURCE_UNCHANGED")
            elif (
                record.get("locator")
                and record["locator"] in previous_by_locator
            ):
                changes.append(
                    {
                        "path": record["path"],
                        "state": "new_version",
                        "source_id": record["source_id"],
                        "supersedes": record.get("supersedes"),
                    }
                )
                reasons.add("SOURCE_NEW")
            else:
                changes.append(
                    {
                        "path": record["path"],
                        "state": "new",
                        "source_id": record["source_id"],
                    }
                )
                reasons.add("SOURCE_NEW")
        elif old.get("stored_file_sha256") != record["stored_file_sha256"]:
            changes.append({"path": record["path"], "state": "drift", "source_id": record["source_id"]})
            reasons.add("SOURCE_DRIFT")
        elif old.get("body_sha256") == record["body_sha256"]:
            changes.append({"path": record["path"], "state": "unchanged", "source_id": record["source_id"]})
            reasons.add("SOURCE_UNCHANGED")
        if record.get("duplicate_of"):
            reasons.add("DUPLICATE_SOURCE")

    current_paths = {path.relative_to(root).as_posix() for path in paths}
    for old in previous:
        if old["path"] not in current_paths:
            changes.append({"path": old["path"], "state": "removed", "source_id": old["source_id"]})
            reasons.add("SOURCE_DRIFT")

    for issue in read_errors:
        changes.append({"path": issue["path"], "state": "invalid", "error": issue["error"]})
        reasons.add("INVALID_METADATA")

    actionable = [
        change
        for change in changes
        if change["state"] in {
            "new",
            "new_version",
            "drift",
            "removed",
            "invalid",
        }
    ]
    if not actionable:
        reasons.add("NOTHING_NEW")

    if update:
        text = "".join(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n" for record in records)
        with file_lock(root, "source-index"):
            atomic_write_text(index_path, text)

    counts: Dict[str, int] = {}
    for change in changes:
        counts[change["state"]] = counts.get(change["state"], 0) + 1
    return {
        "records": records,
        "changes": changes,
        "counts": counts,
        "actionable_count": len(actionable),
        "reason_codes": sorted(reasons),
        "errors": read_errors,
    }
