from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List

from .contracts import content_sha256
from .paths import evidence_index_path
from .sources import canonical_locator, normalized_body, source_record
from .storage import UnsafePathError, resolve_relative


RESEARCH_MANIFEST_NAME = "evidence-manifest.json"
RESEARCH_SCHEMA_VERSION = "1.0.0"
CLAIM_TYPES = {"factual", "inference", "editorial"}
RELATIONS = {"supports", "qualifies", "contradicts"}
REVIEW_MODES = {
    "same_agent",
    "subagent",
    "separate_agent",
    "separate_profile",
    "none",
}


class ResearchPackageError(ValueError):
    pass


def _stable_anchor_matches(body: str, anchor: str) -> bool | None:
    """Verify Obsidian-stable anchors; leave descriptive locators untouched."""

    value = anchor.strip()
    block = re.fullmatch(r"#?(\^[A-Za-z0-9_-]+)", value)
    if block:
        marker = re.escape(block.group(1))
        return bool(re.search(rf"(?m)(?:^|[ \t]){marker}[ \t]*$", body))
    heading = re.fullmatch(r"(#{1,6})\s+(.+)", value)
    if heading:
        level = re.escape(heading.group(1))
        title = re.escape(heading.group(2).strip())
        return bool(re.search(rf"(?mi)^{level}[ \t]+{title}[ \t]*$", body))
    return None


def research_manifest_paths(root: Path) -> List[Path]:
    reports = root / "Raw" / "reports"
    return (
        sorted(reports.rglob(RESEARCH_MANIFEST_NAME))
        if reports.is_dir()
        else []
    )


def load_evidence_index(root: Path) -> List[Dict[str, Any]]:
    path = evidence_index_path(root)
    if not path.is_file():
        return []
    records: List[Dict[str, Any]] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ResearchPackageError(f"{path}:{number}: {exc}") from exc
        if not isinstance(payload, dict):
            raise ResearchPackageError(f"{path}:{number}: expected an object")
        records.append(payload)
    return records


def evidence_index_text(records: Iterable[Dict[str, Any]]) -> str:
    return "".join(
        json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n"
        for record in sorted(records, key=lambda item: str(item.get("evidence_id", "")))
    )


def _safe_raw_ref(root: Path, value: Any, *, label: str) -> tuple[str, Path]:
    if not isinstance(value, str) or not value.startswith("Raw/"):
        raise ResearchPackageError(f"{label} must be a path inside Raw/")
    if value.endswith("/" + RESEARCH_MANIFEST_NAME):
        raise ResearchPackageError(f"{label} cannot use a manifest as evidence")
    try:
        path = resolve_relative(root, value)
    except UnsafePathError as exc:
        raise ResearchPackageError(str(exc)) from exc
    try:
        path.resolve().relative_to((root / "Raw").resolve())
    except ValueError as exc:
        raise ResearchPackageError(f"{label} must remain inside Raw/") from exc
    return value, path


def _require_string(payload: Dict[str, Any], key: str, label: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ResearchPackageError(f"{label}.{key} must be a non-empty string")
    return value.strip()


def validate_research_manifest(
    root: Path,
    manifest_path: Path,
) -> Dict[str, Any]:
    """Validate the portable package contract without a JSON Schema runtime."""

    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ResearchPackageError(f"{manifest_path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ResearchPackageError("research manifest must be a JSON object")
    if payload.get("schema_version") != RESEARCH_SCHEMA_VERSION:
        raise ResearchPackageError(
            f"schema_version must be {RESEARCH_SCHEMA_VERSION}"
        )
    _require_string(payload, "package_version", "manifest")
    report = payload.get("report")
    if not isinstance(report, dict):
        raise ResearchPackageError("manifest.report must be an object")
    _require_string(report, "report_id", "report")
    report_ref, report_file = _safe_raw_ref(
        root,
        report.get("path"),
        label="report.path",
    )
    expected_parent = manifest_path.parent.resolve()
    if report_file.parent.resolve() != expected_parent:
        raise ResearchPackageError("report.path must be beside its manifest")
    if not report_file.is_file():
        raise ResearchPackageError(f"originating report is missing: {report_ref}")

    review = payload.get("review")
    if not isinstance(review, dict) or review.get("mode") not in REVIEW_MODES:
        raise ResearchPackageError("review.mode is invalid")
    sources = payload.get("sources")
    claims = payload.get("claims")
    evidence = payload.get("evidence")
    completion = payload.get("completion")
    if not isinstance(sources, list) or not sources:
        raise ResearchPackageError("sources must be a non-empty array")
    if not isinstance(claims, list) or not claims:
        raise ResearchPackageError("claims must be a non-empty array")
    if not isinstance(evidence, list) or not evidence:
        raise ResearchPackageError("evidence must be a non-empty array")
    if not isinstance(completion, dict):
        raise ResearchPackageError("completion must be an object")
    if completion.get("status") not in {"complete", "partial"}:
        raise ResearchPackageError("completion.status must be complete or partial")
    unresolved = completion.get("unresolved_items")
    if not isinstance(unresolved, list) or not all(
        isinstance(item, str) for item in unresolved
    ):
        raise ResearchPackageError("completion.unresolved_items must be a string array")

    source_refs = set()
    for index, source in enumerate(sources):
        if not isinstance(source, dict):
            raise ResearchPackageError(f"sources[{index}] must be an object")
        source_ref, _ = _safe_raw_ref(
            root,
            source.get("source_ref"),
            label=f"sources[{index}].source_ref",
        )
        if source_ref == report_ref:
            raise ResearchPackageError("originating report cannot be an evidence source")
        if source_ref in source_refs:
            raise ResearchPackageError(f"duplicate source_ref: {source_ref}")
        source_refs.add(source_ref)

    evidence_keys = set()
    used_by: Dict[str, set[str]] = {}
    for index, item in enumerate(evidence):
        if not isinstance(item, dict):
            raise ResearchPackageError(f"evidence[{index}] must be an object")
        key = _require_string(item, "evidence_id", f"evidence[{index}]")
        if key in evidence_keys:
            raise ResearchPackageError(f"duplicate evidence_id: {key}")
        evidence_keys.add(key)
        source_ref = _require_string(item, "source_ref", f"evidence[{index}]")
        if source_ref not in source_refs:
            raise ResearchPackageError(
                f"evidence {key} references undeclared source: {source_ref}"
            )
        excerpt = _require_string(item, "exact_excerpt", f"evidence[{index}]")
        if len(excerpt) > 2000:
            raise ResearchPackageError(f"evidence {key} excerpt exceeds 2000 characters")
        if item.get("relation") not in RELATIONS:
            raise ResearchPackageError(f"evidence {key} has invalid relation")
        if item.get("verification_status") != "researcher_captured":
            raise ResearchPackageError(
                f"evidence {key} verification_status must be researcher_captured"
            )
        claims_for_item = item.get("used_by_claims")
        if not isinstance(claims_for_item, list) or not claims_for_item:
            raise ResearchPackageError(f"evidence {key} needs used_by_claims")
        used_by[key] = set(claims_for_item)

    claim_ids = set()
    claim_evidence_refs: Dict[str, set[str]] = {}
    for index, claim in enumerate(claims):
        if not isinstance(claim, dict):
            raise ResearchPackageError(f"claims[{index}] must be an object")
        claim_id = _require_string(claim, "claim_id", f"claims[{index}]")
        if claim_id in claim_ids:
            raise ResearchPackageError(f"duplicate claim_id: {claim_id}")
        claim_ids.add(claim_id)
        _require_string(claim, "statement", f"claims[{index}]")
        if claim.get("claim_type") not in CLAIM_TYPES:
            raise ResearchPackageError(f"claim {claim_id} has invalid claim_type")
        if claim.get("confidence") not in {"low", "medium", "high"}:
            raise ResearchPackageError(f"claim {claim_id} has invalid confidence")
        refs = claim.get("evidence_refs")
        if not isinstance(refs, list):
            raise ResearchPackageError(f"claim {claim_id} evidence_refs must be an array")
        if claim.get("claim_type") in {"factual", "inference"} and not refs:
            raise ResearchPackageError(
                f"{claim.get('claim_type')} claim {claim_id} needs evidence"
            )
        unknown = set(refs) - evidence_keys
        if unknown:
            raise ResearchPackageError(
                f"claim {claim_id} references unknown evidence: {sorted(unknown)}"
            )
        for key in refs:
            if claim_id not in used_by.get(key, set()):
                raise ResearchPackageError(
                    f"evidence {key} does not declare claim {claim_id} in used_by_claims"
                )
        claim_evidence_refs[claim_id] = set(refs)
    undeclared_claims = {
        claim_id
        for values in used_by.values()
        for claim_id in values
        if claim_id not in claim_ids
    }
    if undeclared_claims:
        raise ResearchPackageError(
            f"evidence references unknown claims: {sorted(undeclared_claims)}"
        )
    for evidence_id, declared_claims in used_by.items():
        for claim_id in declared_claims:
            if evidence_id not in claim_evidence_refs.get(claim_id, set()):
                raise ResearchPackageError(
                    f"claim {claim_id} does not reference evidence {evidence_id}"
                )
    return payload


def verify_research_package(root: Path, manifest_path: Path) -> Dict[str, Any]:
    """Verify excerpts and return hidden machine lineage plus a concise summary."""

    manifest = validate_research_manifest(root, manifest_path)
    report = manifest["report"]
    source_defs = {item["source_ref"]: item for item in manifest["sources"]}
    claims = {item["claim_id"]: item for item in manifest["claims"]}
    records: List[Dict[str, Any]] = []
    package_key_to_durable: Dict[str, str] = {}
    for item in manifest["evidence"]:
        source_ref = item["source_ref"]
        source_path = root / source_ref
        status = "source_unavailable"
        body_hash = None
        stored_hash = None
        source_id = None
        if source_path.is_file():
            source = source_record(root, source_path)
            source_id = source["source_id"]
            body_hash = source["body_sha256"]
            stored_hash = source["stored_file_sha256"]
            body = normalized_body(source_path.read_text(encoding="utf-8"))
            excerpt = item["exact_excerpt"].strip()
            if excerpt in body:
                status = "verified_exact"
            elif " ".join(excerpt.split()) in " ".join(body.split()):
                status = "verified_normalized_whitespace"
            else:
                status = "quote_mismatch"
            anchor_match = _stable_anchor_matches(
                body,
                str(item.get("anchor") or ""),
            )
            if status.startswith("verified_") and anchor_match is False:
                status = "anchor_mismatch"
        identity = {
            "source_id": source_id,
            "source_ref": source_ref,
            "source_body_sha256": body_hash,
            "excerpt": item["exact_excerpt"].strip(),
            "anchor": str(item.get("anchor") or "").strip(),
        }
        durable_id = f"evidence_{content_sha256(identity)[:24]}"
        package_key_to_durable[item["evidence_id"]] = durable_id
        records.append(
            {
                "evidence_id": durable_id,
                "package_evidence_id": item["evidence_id"],
                "source_id": source_id,
                "source_ref": source_ref,
                "source_title": str(
                    source_defs[source_ref].get("title") or Path(source_ref).stem
                ),
                "source_locator": canonical_locator(
                    source_defs[source_ref].get("locator")
                ),
                "source_body_sha256": body_hash,
                "source_file_sha256": stored_hash,
                "exact_excerpt": item["exact_excerpt"].strip(),
                "excerpt_sha256": content_sha256(item["exact_excerpt"].strip()),
                "anchor": str(item.get("anchor") or "").strip() or None,
                "relation": item["relation"],
                "verification_status": status,
                "origin_report_id": report["report_id"],
                "origin_report_ref": report["path"],
                "origin_claim_ids": sorted(set(item["used_by_claims"])),
            }
        )

    claim_lineage = []
    held_claims = []
    for claim_id, claim in claims.items():
        refs = [package_key_to_durable[key] for key in claim["evidence_refs"]]
        relevant = [record for record in records if record["evidence_id"] in refs]
        verified = [
            record
            for record in relevant
            if record["verification_status"]
            in {"verified_exact", "verified_normalized_whitespace"}
        ]
        needs_evidence = claim["claim_type"] in {"factual", "inference"}
        status = "verified" if not needs_evidence or verified else "held"
        if status == "held":
            held_claims.append(claim_id)
        claim_lineage.append(
            {
                "claim_id": claim_id,
                "statement": claim["statement"].strip(),
                "claim_type": claim["claim_type"],
                "confidence": claim.get("confidence"),
                "evidence_refs": refs,
                "verification_status": status,
            }
        )
    verified_records = [
        record
        for record in records
        if record["verification_status"]
        in {"verified_exact", "verified_normalized_whitespace"}
    ]
    return {
        "manifest_path": manifest_path.relative_to(root).as_posix(),
        "manifest_sha256": content_sha256(manifest_path.read_bytes()),
        "report_id": report["report_id"],
        "origin_report_ref": report["path"],
        "review": manifest["review"],
        "source_refs": sorted({record["source_ref"] for record in records}),
        "source_hashes": {
            record["source_ref"]: record["source_file_sha256"]
            for record in records
            if record["source_file_sha256"]
        },
        "records": records,
        "claims": claim_lineage,
        "verified_evidence_count": len(verified_records),
        "evidence_count": len(records),
        "verified_claim_count": len(claim_lineage) - len(held_claims),
        "claim_count": len(claim_lineage),
        "held_claim_ids": held_claims,
        "valid_for_proposal": not held_claims,
    }


def research_package_for_path(root: Path, rel: str) -> Dict[str, Any] | None:
    path = root / rel
    for manifest_path in research_manifest_paths(root):
        package_dir = manifest_path.parent.resolve()
        try:
            path.resolve().relative_to(package_dir)
        except ValueError:
            continue
        return verify_research_package(root, manifest_path)
    return None
