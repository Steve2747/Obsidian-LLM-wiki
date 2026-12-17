from __future__ import annotations

import difflib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .contracts import load_json
from .frontmatter import parse_frontmatter
from .learning import learning_snapshot
from .memory import memory_ack
from .memory_readiness import memory_readiness
from .knowledge_index import load_collection_segment
from .knowledge_practice import (
    project_knowledge_practices,
)
from .knowledge_systems import load_knowledge_registry
from .journeys import JourneyStateError, journey_snapshot
from .paths import (
    memory_acks_root,
    receipt_path,
    review_case_path,
    runs_root,
)
from .review import (
    classify_review_lane,
    decision_confirmation,
    list_cases,
    review_card,
)
from .review_projection import (
    review_interaction_guard,
    review_projection_path,
)
from .revisions import RevisionLedgerError, pending_revision_attributions
from .runs import load_receipts
from .settings import load_effective_policy
from .status import status_snapshot
from .storage import read_json, resolve_relative
from .upgrade_resolution import (
    consolidation_offer,
    migration_status,
    upgrade_case_projection,
)


def _parse_time(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _age_days(value: Optional[str]) -> Optional[int]:
    parsed = _parse_time(value)
    if parsed is None:
        return None
    return max(0, (datetime.now(timezone.utc) - parsed).days)


def _jsonl_records(path: Path) -> tuple[List[Dict[str, Any]], int]:
    """Read an existing durable index without making it a new authority."""

    if not path.is_file():
        return [], 0
    records: List[Dict[str, Any]] = []
    errors = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            errors += 1
            continue
        if isinstance(value, dict):
            records.append(value)
        else:
            errors += 1
    return records, errors


def _knowledge_analytics(
    root: Path,
    snapshot: Dict[str, Any],
) -> Dict[str, Any]:
    """Summarize existing manifest/catalog surfaces for the Dashboard."""

    raw_paths = {
        path.relative_to(root).as_posix()
        for path in (root / "Raw").rglob("*.md")
        if path.name != "index.md"
    } if (root / "Raw").exists() else set()
    manifest_path = root / "Schema" / "source-manifest.jsonl"
    manifest, manifest_errors = _jsonl_records(manifest_path)
    current_manifest = [
        record
        for record in manifest
        if record.get("present", True)
        and record.get("path") in raw_paths
    ]
    covered = [
        record
        for record in current_manifest
        if record.get("coverage_status") == "covered"
        and record.get("coverage")
    ]
    current_coverage = [
        record
        for record in covered
        if record.get("covered_body_sha256")
        and record.get("covered_body_sha256") == record.get("body_sha256")
    ]

    catalog_path = root / "Wiki" / "catalog.jsonl"
    catalog, catalog_errors = _jsonl_records(catalog_path)
    current_catalog = [
        record
        for record in catalog
        if isinstance(record.get("path"), str)
        and (root / record["path"]).is_file()
    ]
    source_traceable = [
        record
        for record in current_catalog
        if int(record.get("source_count") or 0) > 0
    ]
    source_links = sum(
        int(record.get("source_count") or 0)
        for record in current_catalog
    )
    receipts = list(load_receipts(root).values())
    reported_usage = [
        receipt.get("usage")
        for receipt in receipts
        if isinstance(receipt.get("usage"), dict)
    ]
    usage_totals = {
        key: sum(
            int(usage.get(key) or 0)
            for usage in reported_usage
            if isinstance(usage.get(key), (int, float))
        )
        for key in (
            "input_tokens",
            "output_tokens",
            "cached_tokens",
            "total_tokens",
            "model_calls",
        )
    }
    raw_total = snapshot["layers"]["raw"]["count"]
    wiki_total = snapshot["layers"]["wiki"]["count"]
    return {
        "sources": {
            "manifest_available": manifest_path.is_file(),
            "manifest_errors": manifest_errors,
            "total": raw_total,
            "tracked": len(current_manifest),
            "covered": len(covered),
            "covered_current": len(current_coverage),
            "untracked": max(0, raw_total - len(current_manifest)),
            "coverage_percent": (
                round((len(covered) / raw_total) * 100)
                if raw_total
                else 100
            ),
        },
        "wiki": {
            "catalog_available": catalog_path.is_file(),
            "catalog_errors": catalog_errors,
            "total": wiki_total,
            "cataloged": len(current_catalog),
            "uncataloged": max(0, wiki_total - len(current_catalog)),
            "source_traceable": len(source_traceable),
            "source_links": source_links,
            "traceability_percent": (
                round((len(source_traceable) / len(current_catalog)) * 100)
                if current_catalog
                else (100 if wiki_total == 0 else 0)
            ),
        },
        "efficiency": {
            "receipt_count": len(receipts),
            "reported_receipts": len(reported_usage),
            "unknown_receipts": len(receipts) - len(reported_usage),
            **usage_totals,
        },
    }


def _reason_details(root: Path, codes: List[str]) -> List[Dict[str, str]]:
    registry = load_json(root / "Schema" / "librarian-reason-codes.json")["codes"]
    return [
        {
            "code": code,
            "severity": registry.get(code, {}).get("severity", "info"),
            "message": registry.get(code, {}).get("message", code),
        }
        for code in codes
    ]


def _case_summary(root: Path, case: Dict[str, Any]) -> Dict[str, Any]:
    revisions = case.get("proposal_revisions", [])
    migration = (
        upgrade_case_projection(root, case)
        if case.get("case_type") == "upgrade_collision"
        else None
    )
    proposal = None
    if revisions:
        proposal_path = review_case_path(
            root,
            case["case_id"],
            "proposals",
            revisions[-1],
            "proposal.json",
        )
        proposal = read_json(proposal_path)
    card = review_card(case, proposal)
    display = _proposal_display_metadata(case, proposal)
    waiting_for_librarian = bool(
        (case.get("payload") or {}).get("modification_request")
    )
    return {
        "case_id": case["case_id"],
        "review_domain": case.get("review_domain", "wiki"),
        "case_type": case["case_type"],
        "target": card["target"],
        "status": case["status"],
        "waiting_for_librarian": waiting_for_librarian,
        "actionable": (
            case["status"] not in {"resolved", "deferred"}
            and not waiting_for_librarian
        ),
        "case_revision": case["case_revision"],
        "etag": case.get("etag"),
        "proposal_revision": (
            revisions[-1]
            if revisions
            else (migration or {}).get("merge_candidate_id")
        ),
        "proposal_id": proposal.get("proposal_id") if proposal else None,
        "proposal_run_id": proposal.get("run_id") if proposal else None,
        "proposal_revision_count": len(revisions),
        "priority": case.get("priority", "normal"),
        "created_at": case.get("created_at"),
        "updated_at": case.get("updated_at"),
        "age_days": _age_days(case.get("created_at")),
        "updated_age_days": _age_days(case.get("updated_at")),
        "evidence_count": len(case.get("evidence", [])),
        "new_evidence_count": int(
            case.get("new_evidence_count", 0)
        ),
        "dependency_count": len(case.get("dependencies", [])),
        "dependencies": case.get("dependencies", []),
        "originating_runs": case.get("originating_runs", []),
        "reason_codes": case.get("reason_codes", []),
        "reasons": _reason_details(root, case.get("reason_codes", [])),
        "decision": case.get("decision"),
        "review_card": card,
        "display": display,
        "review_lane": classify_review_lane(case, proposal),
        "interaction_guard": review_interaction_guard(root, case),
        "migration": (
            {
                "upgrade_id": migration.get("upgrade_id"),
                "binary": migration.get("binary"),
                "merge_ready": migration.get("merge_ready"),
                "actions": migration.get("actions"),
            }
            if migration
            else None
        ),
    }


def _string_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _related_wikilinks(content: str) -> List[str]:
    """Recover explicit Related links from rendered Wiki Markdown."""

    if not isinstance(content, str):
        return []
    _, body = parse_frontmatter(content)
    match = re.search(
        r"(?ms)^##\s+Related\s*$\n(.*?)(?=^##\s+|\Z)",
        body,
    )
    if not match:
        return []
    links = []
    for path in re.findall(r"\[\[([^\]|#]+)", match.group(1)):
        path = path.strip()
        if path.startswith("Wiki/") and path != "Wiki/index":
            links.append(path)
    return list(dict.fromkeys(links))


def _proposal_display_metadata(
    case: Dict[str, Any],
    proposal: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Project human-facing metadata from the exact proposal content."""

    proposal = proposal or {}
    changes = proposal.get("changes", [])
    frontmatter: Dict[str, Any] = {}
    proposal_content = ""
    for change in changes:
        content = change.get("content")
        if not isinstance(content, str) or not content.startswith("---\n"):
            continue
        frontmatter, _ = parse_frontmatter(content)
        proposal_content = content
        break
    page_plan = proposal.get("page_plan") or []
    first_page = page_plan[0] if page_plan and isinstance(page_plan[0], dict) else {}
    topics = _string_list(frontmatter.get("topics")) or _string_list(
        first_page.get("topics")
    )
    tags = _string_list(frontmatter.get("tags"))
    related = _string_list(first_page.get("related_paths"))
    if not related:
        related = [
            str(path)
            for path in proposal.get("dependencies", [])
            if isinstance(path, str) and path.startswith("Wiki/")
        ]
    if not related:
        related = _related_wikilinks(proposal_content)
    related = [
        path
        for path in related
        if path not in {case.get("target"), "Wiki/index"}
    ]
    operation = changes[0].get("operation") if changes else None
    maturity = str(frontmatter.get("status") or first_page.get("status") or "seed")
    knowledge_shape = frontmatter.get("knowledge_shape") or first_page.get(
        "knowledge_shape"
    )
    evidence_count = len(proposal.get("evidence_anchors") or [])
    source_count = int(frontmatter.get("source_count") or len(proposal.get("source_refs") or []))
    _, proposal_body = parse_frontmatter(proposal_content) if proposal_content else ({}, "")
    word_count = len(re.findall(r"\b\w+\b", proposal_body))
    reason_codes = set(case.get("reason_codes") or [])
    seed_health = {
        "maturity": maturity,
        "checks": [
            {"label": "Verified source anchor", "ok": evidence_count > 0},
            {"label": "Factual source trail", "ok": source_count > 0},
            {"label": "Useful relationship", "ok": bool(related)},
            {"label": "Substantive enough to grow", "ok": word_count >= 80},
            {"label": "No unresolved overlap", "ok": "POSSIBLE_PAGE_OVERLAP" not in reason_codes},
            {"label": "No unresolved contradiction", "ok": case.get("case_type") != "contradiction"},
        ],
    }
    seed_health["ready_to_activate"] = all(
        item["ok"] for item in seed_health["checks"]
    )
    return {
        "topics": list(dict.fromkeys(topics))[:8],
        "tags": list(dict.fromkeys(tags))[:8],
        "note_type": frontmatter.get("type") or first_page.get("note_type"),
        "knowledge_shape": knowledge_shape,
        "maturity": maturity,
        "seed_health": seed_health,
        "origin": frontmatter.get("origin") or "unknown",
        "operation": operation,
        "related_paths": list(dict.fromkeys(related))[:8],
        "review_domain": case.get("review_domain", "wiki"),
    }


def _current_review_run(cases: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    active = [
        case
        for case in cases
        if case.get("status") in {"awaiting_review", "deferred", "stale", "failed"}
        and (case.get("proposal_run_id") or case.get("originating_runs"))
    ]
    if not active:
        return None
    newest = max(active, key=lambda item: item.get("updated_at") or "")
    run_id = newest.get("proposal_run_id") or newest["originating_runs"][-1]
    members = [
        case
        for case in active
        if case.get("proposal_run_id") == run_id
        or run_id in case.get("originating_runs", [])
    ]
    if not members:
        return None
    standard = [
        case
        for case in members
        if case.get("review_lane") == "standard"
    ]
    return {
        "run_id": run_id,
        "proposal_count": len(members),
        "standard_count": len(standard),
        "routine_count": len(standard),
        "cases": [
            {
                "case_id": case["case_id"],
                "case_revision": case["case_revision"],
                "proposal_id": case.get("proposal_id"),
                "title": case.get("review_card", {}).get("title"),
                "review_lane": case.get("review_lane"),
                "standard": case in standard,
                "routine": case in standard,
            }
            for case in members
        ],
    }


def _run_summaries(root: Path) -> Dict[str, List[Dict[str, Any]]]:
    active = []
    completed = []
    active_runs = runs_root(root)
    if not active_runs.exists():
        return {"active": active, "recent": completed}
    for run_path in sorted(active_runs.glob("run_*/run.json"), reverse=True):
        run = read_json(run_path)
        terminal_receipt = (
            receipt_path(root, run["receipt_id"])
            if run.get("receipt_id")
            else None
        )
        if terminal_receipt is not None and terminal_receipt.exists():
            receipt = read_json(terminal_receipt)
            eligibility = receipt.get("memory_eligibility") or {}
            episode_id = eligibility.get("episode_ref")
            acknowledgement = memory_ack(root, episode_id) if episode_id else {}
            memory_status = acknowledgement.get("status")
            if not memory_status:
                if eligibility.get("state") != "eligible":
                    memory_status = "off"
                elif eligibility.get("handling") == "deferred":
                    memory_status = "deferred"
                else:
                    memory_status = eligibility.get("provider_status", "unknown")
            operation = receipt.get("operation") or {}
            if operation.get("type") == "memory_acknowledge":
                memory_status = operation.get("provider_status", memory_status)
            completed.append(
                {
                    "run_id": run.get("run_id"),
                    "goal": run.get("goal"),
                    "trigger": run.get("trigger"),
                    "started_at": run.get("started_at"),
                    "finished_at": receipt.get("finished_at"),
                    "verdict": receipt.get("verdict"),
                    "reason_codes": receipt.get("reason_codes", []),
                    "reason_details": receipt.get("reason_details", []),
                    "receipt_id": receipt.get("receipt_id"),
                    "git_status": (receipt.get("git") or {}).get("status", "unavailable"),
                    "memory_status": memory_status,
                    "memory_handling": eligibility.get("handling", "off"),
                    "episode_id": episode_id,
                    "affected_paths": receipt.get(
                        "affected_paths",
                        [],
                    ),
                    "case_id": receipt.get("case_id"),
                    "proposal_id": receipt.get("proposal_id"),
                    "operation": operation,
                    "usage": receipt.get("usage"),
                    "undo_eligible": bool(
                        receipt.get("verdict") == "pass"
                        and receipt.get("case_id") is None
                        and receipt.get("proposal_id") is not None
                        and (receipt.get("transaction") or {}).get(
                            "changes"
                        )
                        and operation.get("type") != "undo"
                    ),
                }
            )
        else:
            events_path = run_path.parent / "events.jsonl"
            events = []
            if events_path.exists():
                events = [
                    json.loads(line)
                    for line in events_path.read_text(encoding="utf-8").splitlines()
                    if line.strip()
                ]
            checkpoint = read_json(run_path.parent / "checkpoint.json")
            active.append(
                {
                    "run_id": run.get("run_id"),
                    "goal": run.get("goal"),
                    "trigger": run.get("trigger"),
                    "started_at": run.get("started_at"),
                    "state": events[-1]["state"] if events else "discovered",
                    "safe_resume_point": checkpoint.get("phase"),
                }
            )
    active.sort(key=lambda item: item.get("started_at") or "", reverse=True)
    completed.sort(key=lambda item: item.get("finished_at") or "", reverse=True)
    return {"active": active[:10], "recent": completed[:20]}


def _memory_summary(root: Path) -> Dict[str, Any]:
    acknowledgements = []
    ack_root = memory_acks_root(root)
    if ack_root.exists():
        acknowledgements = [
            read_json(path)
            for path in sorted(ack_root.glob("episode_*.json"))
        ]
    acknowledgements.sort(
        key=lambda item: (
            item.get("acknowledged_at") or "",
            item.get("episode_id") or "",
        ),
        reverse=True,
    )
    by_status: Dict[str, int] = {}
    for acknowledgement in acknowledgements:
        status = acknowledgement.get("status", "unknown")
        by_status[status] = by_status.get(status, 0) + 1
    return {
        "acknowledgement_count": len(acknowledgements),
        "by_status": by_status,
        "latest_status": (
            acknowledgements[0].get("status")
            if acknowledgements
            else None
        ),
        "readiness": memory_readiness(root),
    }


def _latest_decision_confirmation(
    cases: List[Dict[str, Any]],
    receipts: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Project the newest durable decision without creating UI-only state."""

    cases_by_id = {case.get("case_id"): case for case in cases}
    for receipt in sorted(
        receipts,
        key=lambda item: item.get("finished_at") or "",
        reverse=True,
    ):
        case = cases_by_id.get(receipt.get("case_id"))
        if not case:
            continue
        confirmation = decision_confirmation(case, receipt)
        if confirmation:
            return confirmation
    return None


def _knowledge_experience_summary(
    root: Path, policy: Dict[str, Any]
) -> Dict[str, Any]:
    compiled = policy["knowledge_systems"]
    registry = load_knowledge_registry(root)
    collections = []
    known_records = []
    for collection in compiled["collections"]:
        if not collection.get("enabled", True):
            continue
        segment = load_collection_segment(
            root, collection["collection_id"]
        )
        current_segment = bool(
            segment
            and segment.get("policy_hash") == compiled["policy_hash"]
            and not segment.get("ledger_issue")
        )
        records = segment.get("records", []) if current_segment else []
        known_records.extend(
            record for record in records if isinstance(record, dict)
        )
        collections.append(
            {
                "collection_id": collection["collection_id"],
                "knowledge_system": collection["knowledge_system"],
                "authority_mode": collection["authority_mode"],
                "discovery_roots": collection["discovery_roots"],
                "creation_root": collection.get("creation_root"),
                "authorship_root": collection.get("authorship_root"),
                "tag_selected": bool(collection.get("tag_selector")),
                "index_ready": current_segment,
                "indexed_notes": len(records),
                "index_truncated": bool(
                    (segment or {}).get("stats", {}).get("truncated")
                ),
            }
        )
    enabled_systems = sorted(
        {item["knowledge_system"] for item in collections}
    )
    systems = [
        {
            "knowledge_system": system,
            "label": registry["knowledge_systems"][system]["label"],
            "description": registry["knowledge_systems"][system][
                "description"
            ],
            "collection_count": sum(
                item["knowledge_system"] == system
                for item in collections
            ),
            "indexed_notes": sum(
                item["indexed_notes"]
                for item in collections
                if item["knowledge_system"] == system
            ),
        }
        for system in enabled_systems
    ]
    return {
        "systems": systems,
        "collections": collections,
        "ai_boundaries": {
            "policy_hash": compiled["policy_hash"],
            "known_indexed_notes": len(known_records),
            "locally_indexed": sum(
                bool(record.get("path")) for record in known_records
            ),
            "model_eligible": sum(
                bool(record.get("model_eligible"))
                for record in known_records
            ),
            "advice_eligible": sum(
                bool(record.get("advice_eligible"))
                for record in known_records
            ),
            "proposal_eligible_now": sum(
                bool(record.get("proposal_eligible_now"))
                for record in known_records
            ),
            "proposal_requires_explicit_request": sum(
                "ACCESS_HUMAN_REQUEST_REQUIRED"
                in record.get("proposal_reason_codes", [])
                for record in known_records
            ),
            "path_no_read_rules": sum(
                rule.get("effect") == "no_read"
                for rule in compiled["protections"]
                if rule.get("enabled", True)
            ),
            "tag_local_only_rules": sum(
                rule.get("effect") == "no_model"
                and bool(rule.get("tag_selector"))
                for rule in compiled["protections"]
                if rule.get("enabled", True)
            ),
            "tag_no_write_rules": sum(
                rule.get("effect") == "no_write"
                and bool(rule.get("tag_selector"))
                for rule in compiled["protections"]
                if rule.get("enabled", True)
            ),
            "tag_boundary_disclosure": (
                "Tags can limit model use, advice, and writes only after "
                "local metadata inspection; path no-read rules prevent "
                "content from being opened."
            ),
            "guarantee_scope": (
                "These controls govern Agentic Librarian operations, not "
                "unrelated tools with direct filesystem access."
            ),
        },
    }


def rail_snapshot(root: Path) -> Dict[str, Any]:
    snapshot = status_snapshot(root)
    durable_cases = list_cases(root)
    receipts = list(load_receipts(root).values())
    latest_confirmation = _latest_decision_confirmation(
        durable_cases,
        receipts,
    )
    cases = [_case_summary(root, case) for case in durable_cases]
    cases.sort(
        key=lambda case: (
            case["status"] == "resolved",
            case["priority"] not in {"critical", "high"},
            case.get("created_at") or "",
        )
    )
    waiting = [
        case for case in cases if case["status"] in {"awaiting_review", "deferred", "stale", "failed"}
    ]
    ages = [case["age_days"] for case in waiting if case["age_days"] is not None]
    policy = load_effective_policy(root)
    practice = project_knowledge_practices(
        root,
        policy["knowledge_systems"],
        garden_home=policy.get("user_settings", {}).get("garden_home"),
    )
    molecular = {
        "enabled": practice["molecular_workbench"]["enabled"],
        "scan_performed": False,
        "graph": None,
        "derived_from": "knowledge_index_on_demand",
    }
    knowledge = _knowledge_experience_summary(root, policy)
    available_journeys = {
        (
            "molecular_zettelkasten"
            if item["knowledge_system"] == "molecular"
            else item["knowledge_system"]
        )
        for item in knowledge["systems"]
    }
    try:
        journeys = journey_snapshot(root, available=available_journeys)
    except (JourneyStateError, OSError, ValueError) as exc:
        journeys = {
            "version": None,
            "journeys": [],
            "error": str(exc)[:500],
        }
    try:
        attribution = {
            "available": True,
            "pending": pending_revision_attributions(root),
            "error": None,
        }
    except (RevisionLedgerError, OSError, ValueError) as exc:
        attribution = {
            "available": False,
            "pending": [],
            "error": str(exc)[:500],
        }
    current_review_run = _current_review_run(cases)
    presentation = {
        key: value
        for key, value in policy.get("user_settings", {}).items()
        if key.startswith("rail_") or key == "obsidian_open_mode"
    }
    from .locations import resolve_locations, MANAGED, ROOT_FILES
    locations = resolve_locations(root)
    migration = migration_status(root)
    return {
        "product": {
            "name": presentation.get("rail_app_name", "Agentic Librarian"),
            "vault_name": None if locations.library_only else locations.vault_root.name,
            "note_locations": {"library_relative": locations.library_relative, "managed_prefixes": sorted(MANAGED), "root_files": sorted(ROOT_FILES)},
            "kit_version": policy["kit_version"],
            "mode": policy["mode"],
            "memory_enabled": bool(
                policy.get("memory", {}).get("enabled")
            ),
            "git_enabled": bool(policy.get("git", {}).get("enabled")),
            "automation_preference": policy.get("user_settings", {}).get(
                "automation_preference",
                "manual",
            ),
            "presentation": presentation,
        },
        **snapshot,
        "review": {
            **snapshot["review"],
            "oldest_age_days": max(ages) if ages else None,
            "backlog_limit": policy["limits"]["max_pending_review_cases"],
            "backlog_warning": len(waiting) >= policy["limits"]["max_pending_review_cases"],
            "current_run": current_review_run,
            "last_confirmation": latest_confirmation,
        },
        "cases": cases,
        "analytics": _knowledge_analytics(root, snapshot),
        "runs": _run_summaries(root),
        "memory": _memory_summary(root),
        "migration": migration,
        "consolidation": consolidation_offer(root, migration),
        "molecular": molecular,
        "practice": practice,
        "knowledge": knowledge,
        "journeys": journeys,
        "revision_attribution": attribution,
        "guidance": (
            learning_snapshot(root)
            if policy.get("memory", {}).get("enabled")
            else {
                "generated_at": None,
                "guidance": [],
                "counts": {},
            }
        ),
    }


def case_detail(root: Path, case_id: str) -> Dict[str, Any]:
    case_path = review_case_path(root, case_id, "case.json")
    case = read_json(case_path)
    if not case:
        raise FileNotFoundError(case_id)
    summary = _case_summary(root, case)
    proposal_id = summary["proposal_revision"]
    proposal = None
    previous_proposal = None
    previous_proposal_id = None
    validation = None
    diffs = []
    proposed_changes = []
    migration = None
    if proposal_id:
        base = review_case_path(root, case_id, "proposals", proposal_id)
        proposal = read_json(base / "proposal.json")
        validation = read_json(base / "validation.json")
        revisions = case.get("proposal_revisions", [])
        if len(revisions) > 1:
            previous_proposal_id = revisions[-2]
            previous_proposal = read_json(
                review_case_path(
                    root,
                    case_id,
                    "proposals",
                    previous_proposal_id,
                    "proposal.json",
                )
            )
        for change in proposal.get("changes", []):
            rel = change.get("path", "")
            before = ""
            comparison_path = None
            if rel.startswith("Wiki/"):
                target = resolve_relative(root, rel)
                if target.exists() and target.is_file():
                    before = target.read_text(encoding="utf-8")
            if not before and previous_proposal:
                prior_change = next(
                    (
                        item
                        for item in previous_proposal.get("changes", [])
                        if isinstance(item, dict)
                        and item.get("path") == rel
                        and isinstance(item.get("content"), str)
                    ),
                    None,
                )
                if prior_change:
                    comparison_path = "Previous proposal revision"
                    before = prior_change["content"]
            if not before and change.get("operation") == "create":
                overlap_candidates = (
                    summary.get("review_card", {}).get(
                        "overlap_candidates",
                        [],
                    )
                )
                for candidate in overlap_candidates:
                    if not str(candidate).startswith("Wiki/"):
                        continue
                    comparison_target = resolve_relative(root, candidate)
                    if comparison_target.exists() and comparison_target.is_file():
                        comparison_path = str(candidate)
                        before = comparison_target.read_text(encoding="utf-8")
                        break
            after = change.get("content", "") if change.get("operation") != "delete" else ""
            current_frontmatter, _ = parse_frontmatter(before)
            proposed_changes.append(
                {
                    "operation": change.get("operation"),
                    "path": change.get("to") or rel,
                    "current_content": before,
                    "current_origin": current_frontmatter.get("origin") or "unknown",
                    "comparison_path": comparison_path,
                    "content": after,
                }
            )
            diffs.append(
                {
                    "operation": change.get("operation"),
                    "path": rel,
                    "to": change.get("to"),
                    "comparison_path": comparison_path,
                    "diff": "".join(
                        difflib.unified_diff(
                            before.splitlines(keepends=True),
                            after.splitlines(keepends=True),
                            fromfile=f"current/{rel}",
                            tofile=f"proposed/{change.get('to') or rel}",
                        )
                    ),
                }
            )
    if case.get("case_type") == "upgrade_collision":
        migration = upgrade_case_projection(root, case)
        artifacts = migration.get("artifacts") or {}

        def add_migration_diff(
            before_name: str,
            after_name: str,
            label: str,
        ) -> None:
            before = (artifacts.get(before_name) or {}).get("text")
            after = (artifacts.get(after_name) or {}).get("text")
            if not isinstance(before, str) or not isinstance(after, str):
                return
            diffs.append(
                {
                    "operation": "compare",
                    "path": case.get("target", ""),
                    "to": label,
                    "label": label,
                    "diff": "".join(
                        difflib.unified_diff(
                            before.splitlines(keepends=True),
                            after.splitlines(keepends=True),
                            fromfile=before_name,
                            tofile=after_name,
                        )
                    ),
                }
            )

        add_migration_diff("base", "mine", "Base → Mine")
        add_migration_diff("base", "v2", "Base → v2")
        add_migration_diff("mine", "merge", "Mine → Merge")
        merge = artifacts.get("merge") or {}
        mine = artifacts.get("mine") or {}
        update = artifacts.get("v2") or {}
        displayed = merge if isinstance(merge.get("text"), str) else update
        if (
            isinstance(mine.get("text"), str)
            and isinstance(displayed.get("text"), str)
        ):
            proposed_changes.append(
                {
                    "operation": (
                        "merge" if displayed is merge else "upgrade_compare"
                    ),
                    "path": case.get("target", ""),
                    "current_content": mine["text"],
                    "current_origin": "human",
                    "content": displayed["text"],
                }
            )
        if isinstance(merge.get("text"), str):
            proposal = {
                "proposal_id": migration.get("merge_candidate_id"),
                "goal": "Apply the human-reviewed migration merge",
                "source_refs": [
                    artifact["ref"]
                    for name in ("base", "mine", "v2")
                    for artifact in [artifacts.get(name) or {}]
                    if isinstance(artifact.get("ref"), str)
                ],
                "dependencies": [case.get("target")],
                "agent": {
                    "integration": "deterministic-migration-review",
                    "model": "none",
                },
            }
        elif isinstance(update.get("text"), str):
            proposal = {
                "proposal_id": f"upgrade_{case['case_id']}",
                "goal": (
                    "Compare your current file with the shipped update. "
                    "Only a genuine overlapping change requires your decision."
                ),
                "source_refs": [
                    artifact["ref"]
                    for name in ("base", "mine", "v2")
                    for artifact in [artifacts.get(name) or {}]
                    if isinstance(artifact.get("ref"), str)
                ],
                "dependencies": [case.get("target")],
                "agent": {
                    "integration": "deterministic-migration-review",
                    "model": "none",
                },
            }
        validation = {
            "valid": True,
            "target_hash_locked": True,
            "binary": migration.get("binary"),
            "merge_state": migration.get("merge_candidate_state"),
            "available_actions": migration.get("actions"),
        }
    if not proposal and case.get("case_type") == "learning_proposal":
        candidate_ref = (case.get("payload") or {}).get("candidate_ref")
        candidate = (
            read_json(resolve_relative(root, candidate_ref))
            if isinstance(candidate_ref, str)
            else {}
        )
        if candidate:
            rel = candidate.get("target", "")
            target = resolve_relative(root, rel)
            before = (
                target.read_text(encoding="utf-8")
                if target.is_file()
                else ""
            )
            after = candidate.get("content", "")
            proposed_changes.append(
                {
                    "operation": "replace",
                    "path": rel,
                    "current_content": before,
                    "current_origin": "unknown",
                    "content": after,
                }
            )
            diffs.append(
                {
                    "operation": "replace",
                    "path": rel,
                    "to": None,
                    "diff": "".join(
                        difflib.unified_diff(
                            before.splitlines(keepends=True),
                            after.splitlines(keepends=True),
                            fromfile=f"current/{rel}",
                            tofile=f"candidate/{rel}",
                        )
                    ),
                }
            )
            proposal = {
                "proposal_id": candidate.get("change_id"),
                "goal": candidate.get("rationale"),
                "source_refs": candidate.get(
                    "evidence_decisions",
                    [],
                ),
                "dependencies": candidate.get(
                    "replay_fixtures",
                    [],
                ),
                "agent": {
                    "integration": "receipt-backed-learning",
                    "model": "reviewed-guidance",
                },
            }
            validation = {
                "candidate_version": candidate.get(
                    "candidate_version"
                ),
                "target": rel,
                "activation": "explicit_fixture_gated",
                "replay_fixtures": candidate.get(
                    "replay_fixtures",
                    [],
                ),
            }
    receipts = [
        receipt
        for receipt in load_receipts(root).values()
        if receipt.get("run_id") in set(
            case.get("originating_runs", [])
        )
        or receipt.get("case_id") == case_id
    ]
    receipts.sort(
        key=lambda receipt: receipt.get("finished_at") or "",
        reverse=True,
    )
    related_receipt = receipts[0] if receipts else {}
    memory_eligibility = related_receipt.get(
        "memory_eligibility",
        {},
    )
    artifact_refs = {
        "raw": sorted(
            {
                item.get("source")
                for item in case.get("evidence", [])
                if isinstance(item, dict)
                and isinstance(item.get("source"), str)
                and item["source"].startswith("Raw/")
            }
            | {
                item
                for item in (proposal or {}).get(
                    "source_refs",
                    [],
                )
                if isinstance(item, str)
                and item.startswith("Raw/")
            }
        ),
        "review": [
            review_projection_path(root, case),
            *(
                [
                    artifact["ref"]
                    for artifact in (
                        (migration or {}).get("artifacts") or {}
                    ).values()
                    if isinstance(artifact.get("ref"), str)
                ]
                if migration
                else []
            ),
        ],
        "wiki": sorted(
            {
                entry["path"]
                for entry in diffs
                if isinstance(entry.get("path"), str)
                and entry["path"].startswith("Wiki/")
            }
            | (
                {summary["target"]}
                if isinstance(summary.get("target"), str)
                and summary["target"].startswith("Wiki/")
                else set()
            )
        ),
        "report": [
            proposal["origin_report_ref"]
        ]
        if proposal and isinstance(proposal.get("origin_report_ref"), str)
        else [],
    }
    card = (
        review_card(case, proposal or {})
        if migration
        else summary.get("review_card") or review_card(case, proposal or {})
    )
    if migration:
        summary["review_card"] = card
    display = _proposal_display_metadata(case, proposal)
    if migration:
        display.update(
            {
                "origin": None,
                "maturity": None,
                "knowledge_shape": "upgrade decision",
                "operation": "compare",
                "seed_health": None,
            }
        )
    return {
        "case": summary,
        "evidence": case.get("evidence", []),
        "evidence_summary": card.get("evidence_summary"),
        "evidence_items": card.get("evidence_items", []),
        "technical_lineage": (
            proposal.get("evidence_lineage")
            if proposal and isinstance(proposal.get("evidence_lineage"), dict)
            else (case.get("payload") or {}).get("evidence_lineage")
        ),
        "payload": case.get("payload", {}),
        "proposal": {
            "proposal_id": proposal.get("proposal_id"),
            "goal": proposal.get("goal"),
            "source_refs": proposal.get("source_refs", []),
            "dependencies": proposal.get("dependencies", []),
            "agent": proposal.get("agent", {}),
        }
        if proposal
        else None,
        "validation": validation,
        "diffs": diffs,
        "revision_comparison": (
            {
                "previous_proposal_id": previous_proposal_id,
                "current_proposal_id": proposal.get("proposal_id"),
                "requested_feedback": (
                    (case.get("payload") or {})
                    .get("last_completed_modification_request", {})
                    .get("feedback")
                ),
            }
            if previous_proposal_id and proposal
            else None
        ),
        "proposed_changes": proposed_changes,
        "display": display,
        "artifact_refs": artifact_refs,
        "receipt": {
            key: related_receipt.get(key)
            for key in (
                "receipt_id",
                "verdict",
                "reason_codes",
                "git",
                "finished_at",
            )
        }
        if related_receipt
        else None,
        "memory": {
            "state": memory_eligibility.get("state"),
            "reason": memory_eligibility.get("reason"),
            "scope": (
                memory_eligibility.get("scope_hint") or {}
            ).get("scope"),
            "handling": memory_eligibility.get("handling"),
            "provider_status": memory_eligibility.get(
                "provider_status"
            ),
            "episode_id": memory_eligibility.get("episode_ref"),
        }
        if memory_eligibility
        else None,
        "migration": migration,
    }


def _collapsed_whitespace_with_offsets(value: str) -> tuple[str, List[int]]:
    """Collapse whitespace while retaining a map to the captured source."""

    collapsed: List[str] = []
    offsets: List[int] = []
    in_whitespace = False
    for index, character in enumerate(value):
        if character.isspace():
            if collapsed and not in_whitespace:
                collapsed.append(" ")
                offsets.append(index)
            in_whitespace = True
            continue
        collapsed.append(character)
        offsets.append(index)
        in_whitespace = False
    while collapsed and collapsed[-1] == " ":
        collapsed.pop()
        offsets.pop()
    return "".join(collapsed), offsets


def _excerpt_locations(content: str, excerpt: str) -> Dict[str, Any]:
    """Resolve an evidence excerpt without changing the immutable capture."""

    excerpt = str(excerpt or "").strip()
    if not excerpt:
        return {"match_status": "unavailable", "match_count": 0, "locations": []}
    spans: List[tuple[int, int]] = []
    cursor = 0
    while True:
        start = content.find(excerpt, cursor)
        if start < 0:
            break
        spans.append((start, start + len(excerpt)))
        cursor = start + max(1, len(excerpt))
    match_basis = "exact"
    if not spans:
        collapsed_content, offsets = _collapsed_whitespace_with_offsets(content)
        collapsed_excerpt, _ = _collapsed_whitespace_with_offsets(excerpt)
        cursor = 0
        while collapsed_excerpt:
            start = collapsed_content.find(collapsed_excerpt, cursor)
            if start < 0:
                break
            end = start + len(collapsed_excerpt)
            spans.append((offsets[start], offsets[end - 1] + 1))
            cursor = start + max(1, len(collapsed_excerpt))
        match_basis = "normalized_whitespace"
    lines = content.splitlines()
    locations = []
    for start, end in spans[:5]:
        line_start = content.count("\n", 0, start) + 1
        line_end = content.count("\n", 0, end) + 1
        context_start = max(1, line_start - 1)
        context_end = min(len(lines), line_end + 1)
        locations.append(
            {
                "line_start": line_start,
                "line_end": line_end,
                "context": "\n".join(lines[context_start - 1 : context_end]).strip(),
            }
        )
    return {
        "match_status": (
            "unavailable"
            if not spans
            else "ambiguous"
            if len(spans) > 1
            else match_basis
        ),
        "match_count": len(spans),
        "locations": locations,
    }


def source_evidence_context(
    detail: Dict[str, Any],
    source_ref: str,
    content: str,
) -> Dict[str, Any]:
    """Project readable Review evidence for one Raw artifact.

    Machine hashes and durable evidence identifiers remain in the technical
    lineage. This projection contains only the passages, claims, and human
    locators needed to inspect why the source matters to the current Review.
    """

    items: List[Dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for entry in detail.get("evidence_items", []):
        if not isinstance(entry, dict) or entry.get("source") != source_ref:
            continue
        excerpt = str(entry.get("full_excerpt") or entry.get("excerpt") or "").strip()
        anchor = str(entry.get("anchor") or "").strip()
        key = (excerpt, anchor)
        if key in seen:
            continue
        seen.add(key)
        items.append(
            {
                "excerpt": excerpt,
                "anchor": anchor or None,
                "claim_statements": list(entry.get("claim_statements") or []),
                "relation": entry.get("relation"),
                "verification_status": entry.get("status"),
                **_excerpt_locations(content, excerpt),
            }
        )
    if not items:
        for entry in detail.get("evidence", []):
            if not isinstance(entry, dict) or entry.get("source") != source_ref:
                continue
            excerpt = str(entry.get("anchor") or "").strip()
            key = (excerpt, "")
            if key in seen:
                continue
            seen.add(key)
            items.append(
                {
                    "excerpt": excerpt,
                    "anchor": None,
                    "claim_statements": [],
                    "relation": entry.get("relation"),
                    "verification_status": entry.get("verification_status"),
                    **_excerpt_locations(content, excerpt),
                }
            )
    report_refs = list((detail.get("artifact_refs") or {}).get("report") or [])
    source_refs = list((detail.get("proposal") or {}).get("source_refs") or [])
    return {
        "case_id": (detail.get("case") or {}).get("case_id"),
        "source_ref": source_ref,
        "mode": "report" if source_ref in report_refs else "source",
        "items": items,
        "related_sources": source_refs if source_ref in report_refs else [],
        "origin_report_ref": report_refs[0] if report_refs else None,
    }


def status_markdown(root: Path) -> str:
    state = rail_snapshot(root)
    layers = state["layers"]
    lines = [
        "# Agentic Librarian Status",
        "",
        "| Layer | Medallion | Count |",
        "|---|---|---:|",
        f"| Raw | Bronze | {layers['raw']['count']} |",
        f"| Review | Silver | {layers['review']['count']} |",
        f"| Wiki | Gold | {layers['wiki']['count']} |",
        "",
        "## Review Inbox",
        "",
    ]
    active = [case for case in state["cases"] if case["status"] != "resolved"]
    if not active:
        lines.append("No cases need attention.")
    else:
        lines.extend(
            f"- **{case['status']}** — `{case['case_id']}` — {case['target']} "
            f"({', '.join(case['reason_codes'])})"
            for case in active
        )
    lines.extend(["", f"Receipts: {state['receipts']['count']}", ""])
    return "\n".join(lines)
