"""Immutable, provider-neutral intake for exported memory knowledge.

This module deliberately accepts a file supplied by the caller.  It never
contacts a memory provider and treats every rendering as untrusted Raw input.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any, Dict, Optional
from urllib.parse import quote

from .apply import apply_changes_with_checkpoint, human_log_changes
from .contracts import content_sha256
from .logs import index_receipt
from .paths import receipt_path
from .runs import RunRecorder, load_receipts, utc_now
from .settings import load_effective_policy
from .storage import resolve_relative
from .transactions import file_sha256, finalize_transaction


BUNDLE_VERSION = "1.0.0"
PROJECTION_ROOT = "Raw/Memory Knowledge"
SAFE_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class KnowledgeProjectionError(ValueError):
    pass


def _text(value: Any, field: str, maximum: int, required: bool = False) -> Optional[str]:
    if value is None:
        if required:
            raise KnowledgeProjectionError(f"{field} is required")
        return None
    result = " ".join(str(value).split())
    if required and not result:
        raise KnowledgeProjectionError(f"{field} is required")
    if len(result) > maximum:
        raise KnowledgeProjectionError(f"{field} is longer than {maximum} characters")
    return result or None


def _token(value: Any, field: str) -> str:
    result = _text(value, field, 128, required=True)
    assert result is not None
    if not SAFE_TOKEN.fullmatch(result):
        raise KnowledgeProjectionError(f"{field} must use letters, numbers, dot, underscore, or hyphen")
    return result


def _timestamp(value: Any, field: str, required: bool = False) -> Optional[str]:
    result = _text(value, field, 64, required)
    if result is None:
        return None
    try:
        parsed = datetime.fromisoformat(result.replace("Z", "+00:00"))
    except ValueError as exc:
        raise KnowledgeProjectionError(f"{field} must be an ISO timestamp") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _strings(value: Any, field: str, maximum: int) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > maximum:
        raise KnowledgeProjectionError(f"{field} must be an array of at most {maximum} strings")
    output = []
    for item in value:
        normalized = _text(item, field, 1000, required=True)
        assert normalized is not None
        if normalized not in output:
            output.append(normalized)
    return sorted(output)


def _markdown(value: Any, state: str) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise KnowledgeProjectionError("rendered_markdown must be text")
    result = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if state == "active" and not result:
        raise KnowledgeProjectionError("active projections require rendered_markdown")
    if len(result) > 2_000_000:
        raise KnowledgeProjectionError("rendered_markdown exceeds the 2,000,000 character limit")
    return result + ("\n" if result else "")


def _normalize_projection(value: Any) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise KnowledgeProjectionError("each projection must be an object")
    state = str(value.get("state") or "active").strip().lower()
    if state not in {"active", "deleted"}:
        raise KnowledgeProjectionError("projection state must be active or deleted")
    rendered = _markdown(value.get("rendered_markdown"), state)
    digest = content_sha256(rendered)
    if value.get("content_sha256") not in {None, digest}:
        raise KnowledgeProjectionError("content_sha256 does not match rendered_markdown")
    stale = value.get("is_stale")
    if stale not in {True, False, None}:
        raise KnowledgeProjectionError("is_stale must be true, false, or null")
    return {
        "projection_id": _text(value.get("projection_id"), "projection_id", 256, True),
        "projection_type": _text(value.get("projection_type"), "projection_type", 128, True),
        "title": _text(value.get("title"), "title", 300, True),
        "state": state,
        "projection_path": _text(value.get("projection_path"), "projection_path", 1000),
        "query": _text(value.get("query"), "query", 2000),
        "tags": _strings(value.get("tags"), "tags", 100),
        "provider_updated_at": _timestamp(value.get("provider_updated_at"), "provider_updated_at"),
        "rendered_markdown": rendered,
        "content_sha256": digest,
        "is_stale": stale,
        "evidence_refs": _strings(value.get("evidence_refs"), "evidence_refs", 200),
        "lineage_refs": _strings(value.get("lineage_refs"), "lineage_refs", 200),
        "declared_capabilities": _strings(
            value.get("declared_capabilities"),
            "declared_capabilities",
            20,
        ),
    }


def _hindsight_page(page: Any) -> Dict[str, Any]:
    if not isinstance(page, dict):
        raise KnowledgeProjectionError("each Hindsight page must be an object")
    identifier = (
        page.get("id")
        or page.get("page_id")
        or page.get("mental_model_id")
    )
    return {
        "projection_id": identifier,
        "projection_type": page.get("projection_type") or "knowledge_page",
        "title": (
            page.get("title")
            or page.get("name")
            or page.get("path")
            or identifier
        ),
        "state": page.get("state")
        or ("deleted" if page.get("deleted") else "active"),
        "projection_path": page.get("path") or page.get("projection_path"),
        "query": page.get("query"),
        "tags": page.get("tags") or [],
        "provider_updated_at": (
            page.get("updated_at")
            or page.get("provider_updated_at")
            or page.get("timestamp")
        ),
        # Current Hindsight page reads carry both a clean body and a rendered
        # Markdown envelope with provider-owned frontmatter. Prefer the body so
        # machine metadata stays in the receipt instead of being repeated in
        # the human-readable Raw note. Older exports with only markdown or
        # content remain compatible.
        "rendered_markdown": (
            page["rendered_markdown"]
            if "rendered_markdown" in page
            else page["body"]
            if "body" in page
            else page["markdown"]
            if "markdown" in page
            else page.get("content")
        ),
        "content_sha256": page.get("content_sha256"),
        "is_stale": page.get("is_stale"),
        "evidence_refs": page.get("evidence_refs") or page.get("source_refs") or [],
        "lineage_refs": page.get("lineage_refs") or [],
        "declared_capabilities": page.get("declared_capabilities")
        or ["export", "list", "read", "stale_signal"],
    }


def normalize_bundle(payload: Any, adapter: str = "generic") -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise KnowledgeProjectionError("knowledge bundle must be an object")
    if adapter == "hindsight":
        pages = payload.get(
            "pages",
            payload.get("knowledge_pages", payload.get("items")),
        )
        if not isinstance(pages, list):
            raise KnowledgeProjectionError("Hindsight export requires a pages array")
        payload = {
            "bundle_version": BUNDLE_VERSION,
            "provider": "hindsight",
            "instance": payload.get("instance") or payload.get("bank_id"),
            "scope": payload.get("scope") or "knowledge-pages",
            "captured_at": payload.get("captured_at")
            or payload.get("exported_at")
            or utc_now(),
            "complete": payload.get("complete", False),
            "projections": [_hindsight_page(page) for page in pages],
        }
    elif adapter != "generic":
        raise KnowledgeProjectionError("adapter must be generic or hindsight")
    else:
        payload = deepcopy(payload)
    if payload.get("bundle_version") != BUNDLE_VERSION:
        raise KnowledgeProjectionError(f"bundle_version must be {BUNDLE_VERSION}")
    projections = payload.get("projections")
    if not isinstance(projections, list) or len(projections) > 1000:
        raise KnowledgeProjectionError(
            "projections must be an array of at most 1000 items"
        )
    if not isinstance(payload.get("complete"), bool):
        raise KnowledgeProjectionError("complete must be true or false")
    result = {
        "bundle_version": BUNDLE_VERSION,
        "provider": _token(payload.get("provider"), "provider").lower(),
        "instance": _token(payload.get("instance"), "instance"),
        "scope": _token(payload.get("scope"), "scope"),
        "captured_at": _timestamp(
            payload.get("captured_at"), "captured_at", True
        ),
        "complete": payload["complete"],
        "projections": [_normalize_projection(item) for item in projections],
    }
    ids = [item["projection_id"] for item in result["projections"]]
    if len(ids) != len(set(ids)):
        raise KnowledgeProjectionError("projection_id values must be unique within a bundle")
    return result


def load_bundle(path: Path, adapter: str = "generic") -> Dict[str, Any]:
    try:
        return normalize_bundle(json.loads(path.read_text(encoding="utf-8")), adapter)
    except (OSError, json.JSONDecodeError) as exc:
        raise KnowledgeProjectionError(f"cannot read knowledge bundle: {exc}") from exc


def _slug(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-._").lower()
    return (slug or "projection")[:80]


def _locator(bundle: Dict[str, Any], projection_id: str) -> str:
    parts = [
        bundle["provider"],
        bundle["instance"],
        bundle["scope"],
        projection_id,
    ]
    return "memory-projection://" + "/".join(
        quote(part, safe="") for part in parts
    )


def _receipt_records(root: Path) -> list[Dict[str, Any]]:
    """Return verified projection records from the existing receipt spine.

    Machine hashes and provider identifiers belong in durable receipts, not in
    the properties a person sees in Obsidian.  Older v1.96 receipts without a
    ``snapshots`` array remain valid; they simply cannot seed the new index.
    """

    records: list[Dict[str, Any]] = []
    for receipt in load_receipts(root).values():
        operation = receipt.get("operation") or {}
        if (
            operation.get("type") != "memory_knowledge_projection_import"
            or receipt.get("verdict") not in {"continue", "pass"}
        ):
            continue
        for snapshot in operation.get("snapshots", []):
            if not isinstance(snapshot, dict):
                continue
            record = dict(snapshot)
            record.update(
                {
                    "provider": operation.get("provider"),
                    "instance": operation.get("instance"),
                    "scope": operation.get("scope"),
                    "captured_at": operation.get("captured_at"),
                    "receipt_id": receipt.get("receipt_id"),
                }
            )
            records.append(record)
    return records


def _latest(root: Path, bundle: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    latest: Dict[str, Dict[str, Any]] = {}
    for record in _receipt_records(root):
        if any(
            record.get(key) != bundle[key]
            for key in ("provider", "instance", "scope")
        ):
            continue
        projection_id = record.get("projection_id")
        if not isinstance(projection_id, str):
            continue
        previous = latest.get(projection_id)
        if previous is None or (
            str(record.get("captured_at") or ""),
            str(record.get("path") or ""),
        ) > (
            str(previous.get("captured_at") or ""),
            str(previous.get("path") or ""),
        ):
            latest[projection_id] = record
    return latest


def _render(bundle: Dict[str, Any], item: Dict[str, Any]) -> str:
    def value(candidate: Any) -> str:
        return json.dumps(candidate, ensure_ascii=False)

    # Human-facing properties stay deliberately small. Exact hashes, provider
    # instance/scope, predecessor, and projection IDs live in the receipt.
    lines = [
        "---",
        f"title: {value(item['title'])}",
        'type: "Memory Knowledge Projection"',
        "origin: ai",
        f"status: {'active' if item['state'] == 'active' else 'removed'}",
        f"Reference: {value(_locator(bundle, item['projection_id']))}",
        f"Created: {value(bundle['captured_at'][:10])}",
        "tags:",
        "  - memory-knowledge-projection",
        "---",
        "",
        f"# {item['title']}",
        "",
        "> [!warning] Derived memory knowledge",
        "> This source-faithful provider snapshot is not approved Wiki knowledge.",
        "",
        "## Provider rendering",
        "",
    ]
    if item["state"] == "active":
        lines.append(item["rendered_markdown"].rstrip())
    else:
        lines.append(
            "The provider omitted this projection from a complete export. "
            "This non-destructive tombstone preserves history for review."
        )
    lines.extend(
        [
            "",
            "## About this snapshot",
            "",
            f"- Provider: {bundle['provider']}",
            f"- Provider path: {item.get('projection_path') or 'not supplied'}",
            f"- Provider query: {item.get('query') or 'not supplied'}",
            f"- Provider stale signal: {item.get('is_stale')}",
            f"- Evidence references: {', '.join(item['evidence_refs']) or 'none supplied'}",
            f"- Lineage references: {', '.join(item['lineage_refs']) or 'none supplied'}",
            "",
        ]
    )
    return "\n".join(lines)


def _tombstone(record: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "projection_id": record["projection_id"],
        "projection_type": record.get("projection_type") or "knowledge_page",
        "title": record.get("title") or record["projection_id"],
        "state": "deleted",
        "projection_path": None,
        "query": None,
        "tags": [],
        "provider_updated_at": None,
        "rendered_markdown": "",
        "content_sha256": content_sha256(""),
        "is_stale": None,
        "evidence_refs": [],
        "lineage_refs": [],
        "declared_capabilities": [],
    }


def _watermark(root: Path, bundle: Dict[str, Any]) -> Optional[str]:
    values = [
        str((receipt.get("operation") or {}).get("captured_at"))
        for receipt in load_receipts(root).values()
        if receipt.get("verdict") in {"pass", "continue"}
        and (receipt.get("operation") or {}).get("type")
        == "memory_knowledge_projection_import"
        and all(
            (receipt.get("operation") or {}).get(key) == bundle[key]
            for key in ("provider", "instance", "scope")
        )
    ]
    return max(values) if values else None


def plan_import(root: Path, bundle: Dict[str, Any]) -> Dict[str, Any]:
    latest = _latest(root, bundle)
    items = list(bundle["projections"])
    supplied = {item["projection_id"] for item in items}
    if bundle["complete"]:
        items.extend(
            _tombstone(record)
            for ident, record in sorted(latest.items())
            if ident not in supplied and record.get("state") != "deleted"
        )
    changes, unchanged, tombstones = [], [], []
    planned_paths: set[str] = set()
    for item in items:
        previous = latest.get(item["projection_id"])
        snapshot = content_sha256(
            {
                **{
                    key: bundle[key]
                    for key in ("provider", "instance", "scope")
                },
                **item,
            }
        )
        if previous and previous.get("snapshot_sha256") == snapshot:
            unchanged.append(item["projection_id"])
            continue
        if previous and bundle["captured_at"] <= str(
            previous.get("captured_at") or ""
        ):
            raise KnowledgeProjectionError(
                "changed projection bundles must be newer than their latest "
                "imported snapshot"
            )
        version = int(previous.get("version", 0)) + 1 if previous else 1
        rel = "/".join(
            [
                PROJECTION_ROOT,
                _slug(bundle["provider"]),
                _slug(bundle["instance"] + "-" + bundle["scope"]),
                f"{_slug(item['projection_id'])}--v{version:03d}.md",
            ]
        )
        target = resolve_relative(root, rel)
        if rel in planned_paths:
            raise KnowledgeProjectionError(
                "projection identifiers collide after safe filename normalization"
            )
        if target.exists():
            raise KnowledgeProjectionError(
                f"immutable Raw snapshot path already exists without a matching receipt: {rel}"
            )
        planned_paths.add(rel)
        changes.append(
            {
                "operation": "create",
                "path": rel,
                "content": _render(bundle, item),
                "base_sha256": file_sha256(target),
                "projection_id": item["projection_id"],
                "projection_type": item["projection_type"],
                "title": item["title"],
                "state": item["state"],
                "projection_path": item["projection_path"],
                "provider_updated_at": item["provider_updated_at"],
                "content_sha256": item["content_sha256"],
                "snapshot_sha256": snapshot,
                "predecessor_sha256": (
                    previous.get("snapshot_sha256") if previous else None
                ),
                "is_stale": item["is_stale"],
                "evidence_refs": item["evidence_refs"],
                "lineage_refs": item["lineage_refs"],
                "version": version,
            }
        )
        if item["state"] == "deleted":
            tombstones.append(item["projection_id"])
    watermark = _watermark(root, bundle)
    if changes and watermark and bundle["captured_at"] <= watermark:
        raise KnowledgeProjectionError(
            "changed projection bundles must be newer than the last accepted export"
        )
    return {
        "provider": bundle["provider"],
        "instance": bundle["instance"],
        "scope": bundle["scope"],
        "captured_at": bundle["captured_at"],
        "complete": bundle["complete"],
        "bundle_sha256": content_sha256(bundle),
        "changes": changes,
        "unchanged": unchanged,
        "tombstones": tombstones,
        "counts": {
            "imported": len(changes) - len(tombstones),
            "tombstoned": len(tombstones),
            "unchanged": len(unchanged),
        },
    }


def projection_status(root: Path) -> Dict[str, Any]:
    records = _receipt_records(root)
    return {
        "enabled": bool(
            load_effective_policy(root)
            .get("memory_knowledge_projections", {})
            .get("enabled")
        ),
        "export_only": True,
        "live_provider_connection": False,
        "snapshot_count": len(records),
        "records": records,
    }


def import_bundle(
    root: Path,
    path: Path,
    *,
    adapter: str,
    dry_run: bool,
    trigger: str,
    backend: str,
    invoker: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    bundle = load_bundle(path, adapter)
    plan = plan_import(root, bundle)
    if dry_run:
        return {"dry_run": True, "adapter": adapter, "plan": plan}
    policy = load_effective_policy(root)
    if not policy.get("memory_knowledge_projections", {}).get("enabled"):
        raise KnowledgeProjectionError(
            "Memory Knowledge Projections are off; enable them in "
            "LLM Wiki Settings.md first"
        )
    try:
        input_label = path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        input_label = f"external-export:{path.name}"
    recorder = RunRecorder.start(
        root,
        goal="import memory knowledge projections",
        mode=policy["mode"],
        trigger=trigger,
        backend=backend,
        invoker=invoker,
        scope={
            "eligible_inputs": [input_label],
            "explicit_exclusions": [
                "provider credentials",
                "provider mutation",
                "direct Wiki mutation",
            ],
            "targets": [change["path"] for change in plan["changes"]],
        },
    )
    snapshots = [
        {
            key: change.get(key)
            for key in (
                "projection_id",
                "projection_type",
                "title",
                "state",
                "path",
                "projection_path",
                "provider_updated_at",
                "content_sha256",
                "snapshot_sha256",
                "predecessor_sha256",
                "is_stale",
                "evidence_refs",
                "lineage_refs",
                "version",
            )
        }
        for change in plan["changes"]
    ]
    operation = {
        "type": "memory_knowledge_projection_import",
        "adapter": adapter,
        "provider": plan["provider"],
        "instance": plan["instance"],
        "scope": plan["scope"],
        "captured_at": plan["captured_at"],
        "bundle_sha256": plan["bundle_sha256"],
        "counts": plan["counts"],
        "snapshots": snapshots,
        "export_only": True,
        "live_provider_connection": False,
    }
    if not plan["changes"]:
        receipt = recorder.finalize(
            "pass", ["MEMORY_KNOWLEDGE_UNCHANGED"], operation=operation
        )
        index_receipt(root, receipt)
        return {"dry_run": False, "adapter": adapter, "plan": plan, "receipt": receipt}
    codes = {"MEMORY_KNOWLEDGE_IMPORTED"}
    if plan["tombstones"]:
        codes.add("MEMORY_KNOWLEDGE_TOMBSTONED")
    try:
        finished = utc_now()
        durable = [
            {
                key: value
                for key, value in change.items()
                if key in {"operation", "path", "content", "base_sha256"}
            }
            for change in plan["changes"]
        ]
        durable.extend(
            human_log_changes(
                root,
                finished,
                "Imported memory knowledge projections into Raw: "
                f"{plan['counts']['imported']} changed, "
                f"{plan['counts']['tombstoned']} tombstoned",
                "continue",
                sorted(codes),
                recorder.run["receipt_id"],
            )
        )
        checkpoint, git_result = apply_changes_with_checkpoint(
            root,
            recorder,
            durable,
            "continue",
            allowed_paths=[change["path"] for change in plan["changes"]],
        )
        transaction = dict(checkpoint)
        transaction["phase"] = "finalized"
        receipt = recorder.finalize(
            "continue",
            sorted(codes),
            affected_paths=[change["path"] for change in durable],
            transaction=transaction,
            finished_at=finished,
            terminal_state="proposed",
            git=git_result,
            operation=operation,
        )
        index_receipt(root, receipt)
        finalize_transaction(root, recorder.run_id)
    except Exception:
        if not receipt_path(root, recorder.run["receipt_id"]).is_file():
            failure = recorder.finalize(
                "failed",
                ["VALIDATION_FAILED"],
                operation={**operation, "failure_stage": "apply"},
            )
            index_receipt(root, failure)
        raise
    return {"dry_run": False, "adapter": adapter, "plan": plan, "receipt": receipt}
