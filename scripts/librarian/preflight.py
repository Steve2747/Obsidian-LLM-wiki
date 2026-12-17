from __future__ import annotations

import json
import re
import difflib
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List

from . import (
    KIT_VERSION,
    PROTOCOL_VERSION,
    SCHEMA_VERSION,
    SEMANTIC_CONTRACT_VERSION,
    SEMANTIC_VALIDATOR_VERSION,
)
from .contracts import content_sha256, load_json, validate_contract_bundle
from .context_selection import CONTEXT_SELECTION_VERSION, select_context
from .frontmatter import parse_frontmatter
from .gardening import (
    GARDEN_BATCH_MANIFEST,
    GARDEN_REQUEST,
    active_garden_assignment,
)
from .obsidian_surface import update_home_status
from .paths import RUNTIME_DIR, review_case_rel
from .profile import editorial_contract, load_librarian_profile
from .review import list_cases
from .review_projection import (
    _editable_changes,
    _generated_projection_case_id,
    _latest_proposal,
    _proposal_edits,
    collect_review_actions,
    rebuild_review_projection,
    review_projection_path,
)
from .settings import load_effective_policy, settings_report
from .molecular import molecular_status, project_molecular_surfaces
from .learning import select_applicable_guidance
from .research_evidence import (
    ResearchPackageError,
    load_evidence_index,
    research_manifest_paths,
    verify_research_package,
)
from .revisions import (
    RevisionLedgerError,
    append_revision_observation,
    observe_between_librarian_runs,
)
from .knowledge_activity import related_handoff_activities_by_path
from .runs import load_receipts
from .knowledge_systems import (
    evaluate_note_access,
    evaluate_vault_access,
    legacy_knowledge_policy,
)
from .knowledge_index import (
    load_collection_segment,
    rebuild_collection_segment,
)
from .sources import scan_source_state, source_metadata
from .storage import LockUnavailable, UnsafePathError, file_lock, resolve_relative
from .templates import template_contracts, template_ref_for_target
from .transactions import file_sha256
from .transactions import incomplete_transactions


HOME_SETTINGS_PATTERN = re.compile(
    r"<!-- llm-wiki:settings-sha256:([a-f0-9]{64}|none) -->"
)


def semantic_runtime_path(root: Path, value: str) -> Path:
    """Keep semantic scratch reads and writes in the lexical runtime subtree."""
    root = root.resolve()
    rel = Path(value)
    runtime_parts = Path(RUNTIME_DIR).parts
    if rel.is_absolute() or ".." in rel.parts or rel.parts[:len(runtime_parts)] != runtime_parts:
        raise UnsafePathError(f"unsafe semantic runtime path: {value}")
    path = root
    for part in rel.parts:
        path = path / part
        if path.is_symlink():
            raise UnsafePathError(f"semantic runtime symlinks are unsupported: {value}; retain the files and inspect runtime links before retrying")
    return resolve_relative(root, value)


def _declared_edit_agents(actor_type: str) -> List[Dict[str, str]] | None:
    if actor_type == "mixed":
        return [
            {
                "agent_id": "declared-human",
                "role": "editor",
                "kind": "human",
            },
            {
                "agent_id": "declared-ai",
                "role": "editor",
                "kind": "ai",
            },
        ]
    if actor_type in {"human", "ai", "external"}:
        return [
            {
                "agent_id": f"declared-{actor_type}",
                "role": "editor",
                "kind": actor_type,
            }
        ]
    return None


def _schema_clone(value: Any) -> Any:
    """Return a JSON-safe deep copy without adding a runtime dependency."""

    return json.loads(json.dumps(value))


def _wiki_edit_observations(
    root: Path,
    paths: Iterable[str],
    *,
    actor_type: str,
) -> List[Dict[str, Any]]:
    """Describe direct Wiki edits from acknowledged provenance checkpoints.

    Explicit host attribution may identify human, AI, mixed, or external work;
    otherwise the result remains unknown. Git HEAD is retained only as optional
    diff and recovery context, never as the between-run baseline or actor proof.
    """

    observations: List[Dict[str, Any]] = []
    if (
        (root / "Schema" / "librarian-policy.json").is_file()
        and (root / "Schema" / "librarian-settings.schema.json").is_file()
    ):
        compiled_policy = load_effective_policy(root)["knowledge_systems"]
    else:
        compiled_policy = legacy_knowledge_policy()
    receipts = load_receipts(root)
    related_handoffs = related_handoff_activities_by_path(root)
    for rel in sorted(set(paths)):
        access = evaluate_note_access(
            root,
            compiled_policy,
            rel,
            "local_read",
        )
        if not access["allow"]:
            observations.append(
                {
                    "path": rel,
                    "actor_type": "unknown",
                    "learning_state": "not_observed",
                    "access": access,
                    "delta": {
                        "classification": "unknown",
                        "reason": "access_denied",
                    },
                }
            )
            continue
        current_path = root / rel
        if not current_path.is_file():
            continue
        current = current_path.read_text(encoding="utf-8")
        result = subprocess.run(
            ["git", "-C", str(root), "show", f"HEAD:{rel}"],
            capture_output=True,
            text=True,
            check=False,
        )
        before = result.stdout if result.returncode == 0 else None
        excerpt: List[str] = []
        if before is not None:
            excerpt = list(
                difflib.unified_diff(
                    before.splitlines(),
                    current.splitlines(),
                    fromfile=f"HEAD/{rel}",
                    tofile=f"WORKTREE/{rel}",
                    lineterm="",
                    n=2,
                )
            )[:80]
        agents = _declared_edit_agents(actor_type)
        related_activity_ids = related_handoffs.get(rel, [])
        try:
            ledger = observe_between_librarian_runs(
                root,
                collection_id=access["collection_id"],
                locator=rel,
                receipts=receipts,
                agents=agents,
                assertion_basis=(
                    "host_attestation"
                    if actor_type != "unknown"
                    else "unknown"
                ),
                acknowledged=True,
                learning_state="observed_not_promoted",
                activity_tool_id="agentic-librarian/preflight",
                related_activity_ids=related_activity_ids,
            )
        except (OSError, RevisionLedgerError) as exc:
            ledger = {
                "baseline": None,
                "observation": None,
                "delta": {
                    "classification": "unknown",
                    "reason": "ledger_unavailable",
                    "detail": str(exc)[:500],
                },
            }
        observations.append(
            {
                "path": rel,
                "actor_type": ledger["delta"]["classification"],
                "declared_actor_type": actor_type,
                "before_sha256": (
                    (ledger.get("baseline") or {})
                    .get("revision", {})
                    .get("content_sha256")
                ),
                "after_sha256": content_sha256(current),
                "exact_diff_available": before is not None,
                "diff_excerpt": excerpt,
                "learning_state": "observed_not_promoted",
                "access": access,
                "ledger": ledger,
                "delta": ledger["delta"],
                "git_head_context": {
                    "available": before is not None,
                    "content_sha256": (
                        content_sha256(before) if before is not None else None
                    ),
                },
            }
        )
    return observations


def _active_semantic_response_schema(
    root: Path,
    assignment: Dict[str, Any],
    semantic_stub: Dict[str, Any],
) -> Dict[str, Any]:
    """Narrow the canonical semantic schema to one active assignment.

    The shipped schema remains authoritative. This projection makes the
    actual agent handoff self-describing so generic agents do not need hidden
    fixture knowledge or exploratory reads of Schema/.
    """

    canonical = json.loads(
        (root / "Schema" / "librarian-semantic-proposal.schema.json").read_text(
            encoding="utf-8"
        )
    )
    properties = canonical["properties"]
    common = [
        "semantic_contract_version",
        "preflight_id",
        "input_fingerprint",
        "contract_id",
        "assignment_id",
        "goal",
        "rationale",
        "agent_host",
        "agent_integration",
        "model",
        "model_provider",
        "usage",
        "consulted_context_paths",
        "epistemic_outcome",
        "confidence",
        "context_decisions",
        "scope_limits",
        "uncertainties",
    ]
    active_properties = {key: _schema_clone(properties[key]) for key in common}
    for key in (
        "semantic_contract_version",
        "preflight_id",
        "input_fingerprint",
        "contract_id",
        "assignment_id",
    ):
        active_properties[key] = {
            "const": semantic_stub[key],
            "description": f"Copy the active {key} exactly.",
        }
    required_reads = list(assignment["read_paths"])
    allowed_reads = list(
        assignment.get("allowed_context_paths", required_reads)
    )
    active_properties["consulted_context_paths"] = {
        "type": "array",
        "items": {"type": "string", "enum": allowed_reads},
        "minItems": len(required_reads),
        "maxItems": len(allowed_reads),
        "uniqueItems": True,
        "description": (
            "Include every required read_path and only the expandable paths actually "
            "opened. Do not copy unopened candidates or add exploratory paths."
        ),
    }
    required = [
        "semantic_contract_version",
        "preflight_id",
        "input_fingerprint",
        "contract_id",
        "assignment_id",
        "rationale",
        "consulted_context_paths",
        "epistemic_outcome",
        "context_decisions",
        "scope_limits",
        "uncertainties",
    ]
    related_context = list(assignment.get("relevant_context_paths", []))
    context_decisions = active_properties["context_decisions"]
    context_decisions["minItems"] = 0
    context_decisions["maxItems"] = len(related_context)
    if related_context:
        context_decisions["items"]["properties"]["path"]["enum"] = related_context
    # The local $ref is resolved against the copied canonical definitions.
    # Narrowing of resolution paths is also enforced deterministically because
    # JSON Schema cannot safely rewrite a shared $ref per assignment.
    mode = assignment["builder_mode"]
    if mode in {"semantic_page_plan", "semantic_batch_plan"}:
        page_schema = _schema_clone(properties["pages"])
        page_schema["maxItems"] = int(assignment.get("max_pages", 5))
        page_properties = page_schema["items"]["properties"]
        page_properties["action"]["enum"] = [
            action
            for action in ("create", "update")
            if action in assignment.get("allowed_actions", [])
        ]
        update_paths = list(assignment.get("candidate_existing_paths", []))
        if update_paths:
            page_properties["existing_path"]["enum"] = update_paths
        related_paths = list(assignment.get("relevant_context_paths", []))
        if related_paths:
            page_properties["related_paths"]["items"]["enum"] = related_paths
        else:
            page_properties["related_paths"]["maxItems"] = 0
        topic_paths = [
            path for path in related_paths if path.startswith("Wiki/Topics/")
        ]
        if topic_paths:
            page_properties["topics"]["items"]["enum"] = topic_paths
        else:
            page_properties["topics"]["maxItems"] = 0
        evidence_sources = list(
            assignment.get("evidence_source_refs", assignment["source_refs"])
        )
        page_properties["evidence_anchors"]["items"]["properties"][
            "source_ref"
        ]["enum"] = evidence_sources
        if mode != "semantic_batch_plan" and int(
            assignment.get("max_pages", 1)
        ) <= 1:
            page_properties.pop("related_page_titles", None)
        active_properties["disposition"] = _schema_clone(properties["disposition"])
        active_properties["disposition"]["description"] = (
            "Use propose_pages when at least one independently useful page is warranted; "
            "use no_page only when the entire assignment warrants none."
        )
        active_properties["pages"] = page_schema
        required.extend(["disposition", "pages"])
        if mode == "semantic_batch_plan":
            candidates = _schema_clone(properties["knowledge_candidates"])
            candidates["items"]["properties"].pop("knowledge_shape", None)
            candidate_maximum = int(
                assignment.get(
                    "max_knowledge_candidates",
                    min(60, max(12, len(assignment["source_refs"]) * 6)),
                )
            )
            candidates["maxItems"] = candidate_maximum
            candidates["items"]["properties"]["evidence_source_refs"][
                "items"
            ]["enum"] = list(assignment["source_refs"])
            candidates["description"] += (
                " Every proposed page must be represented by at least one "
                "proposed_page candidate. Durable knowledge_shape belongs on "
                "the proposed page only; do not duplicate it in this ledger. "
                "Candidate/page compatibility is exact: concept maps to a "
                "Concept page, entity to Entity, topic to Topic, and synthesis "
                "to Guide, Comparison, or Project. Relationship candidates "
                "must be covered or deferred, never proposed as standalone "
                "Relationship pages."
            )
            active_properties["knowledge_candidates"] = candidates
            required.append("knowledge_candidates")
            coverage = _schema_clone(properties["source_coverage"])
            source_count = len(assignment["source_refs"])
            coverage["minItems"] = source_count
            coverage["maxItems"] = source_count
            coverage["items"]["properties"]["source_ref"]["enum"] = list(
                assignment["source_refs"]
            )
            coverage["items"]["properties"]["status"]["enum"] = list(
                assignment.get("coverage_statuses", [])
            )
            coverage["description"] = (
                "Exactly one record per source_ref. supports_page is valid only when "
                "that source has an exact evidence anchor in at least one proposed page."
            )
            active_properties["source_coverage"] = coverage
            required.append("source_coverage")
        active_properties["contradiction"] = _schema_clone(
            properties["contradiction"]
        )
    elif mode == "structured_concept":
        active_properties["note"] = _schema_clone(properties["note"])
        required.append("note")
    else:
        active_properties["content"] = _schema_clone(properties["content"])
        required.append("content")
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": (
            "https://llm-wiki.local/schema/active-semantic-response/"
            + assignment["assignment_id"]
        ),
        "title": "Active Librarian Semantic Response",
        "description": (
            "Return one object matching this narrowed contract. Meaning is proposed by "
            "the agent; hashes, operational metadata, validation, Review, and writes "
            "remain owned by the deterministic core."
        ),
        "type": "object",
        "required": required,
        "properties": active_properties,
        "$defs": _schema_clone(canonical.get("$defs", {})),
        "additionalProperties": False,
    }


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )


def _file_hashes(paths: Iterable[Path], root: Path) -> Dict[str, str]:
    return {
        path.relative_to(root).as_posix(): content_sha256(path.read_bytes())
        for path in sorted(set(paths))
        if path.is_file()
    }


def _path_content_allowed(
    root: Path, compiled_policy: Dict[str, Any], path: str
) -> bool:
    decision = evaluate_vault_access(
        root, compiled_policy, path, "discover"
    )
    return not set(decision.get("reason_codes", [])) & {
        "ACCESS_NO_READ",
        "ACCESS_UNSAFE_PATH",
    }


def _input_hashes(
    root: Path,
    compiled_policy: Dict[str, Any],
) -> Dict[str, Dict[str, str]]:
    raw = root / "Raw"
    review = root / "Review" / "Inbox"
    working = root / "Review" / "Working"
    wiki = root / "Wiki"
    settings = root / "LLM Wiki Settings.md"
    profile = root / "Librarian Profile.md"
    templates = root / "_templates"
    garden_request = root / GARDEN_REQUEST
    garden_manifest = root / GARDEN_BATCH_MANIFEST
    return {
        "raw": _file_hashes(
            (
                path
                for path in raw.rglob("*")
                if path.is_file()
                and (
                    path.suffix == ".md"
                    or path.name == "evidence-manifest.json"
                )
                and path != raw / "index.md"
                and _path_content_allowed(
                    root,
                    compiled_policy,
                    path.relative_to(root).as_posix(),
                )
            )
            if raw.exists()
            else [],
            root,
        ),
        "review": _file_hashes(
            (
                path
                for path in review.glob("*.md")
                if _generated_projection_case_id(path)
                and _path_content_allowed(
                    root,
                    compiled_policy,
                    path.relative_to(root).as_posix(),
                )
            )
            if review.exists()
            else [],
            root,
        ),
        "working": _file_hashes(
            (
                path
                for path in working.rglob("*.md")
                if _path_content_allowed(
                    root,
                    compiled_policy,
                    path.relative_to(root).as_posix(),
                )
            )
            if working.exists()
            else [],
            root,
        ),
        "wiki": _file_hashes(
            (
                path
                for path in wiki.rglob("*.md")
                if path.name not in {"index.md", "log.md"}
                and not path.name.startswith("log-")
                and any(
                    path.relative_to(root).as_posix().startswith(prefix)
                    for prefix in (
                        "Wiki/Topics/",
                        "Wiki/Concepts/",
                        "Wiki/Entities/",
                        "Wiki/Projects/",
                        "Wiki/Logs/",
                    )
                )
                and _path_content_allowed(
                    root,
                    compiled_policy,
                    path.relative_to(root).as_posix(),
                )
            )
            if wiki.exists()
            else [],
            root,
        ),
        "molecular": _file_hashes(
            (
                path
                for path in (wiki / "Zettelkasten").rglob("*.md")
                if _path_content_allowed(
                    root,
                    compiled_policy,
                    path.relative_to(root).as_posix(),
                )
            )
            if (wiki / "Zettelkasten").exists()
            else [],
            root,
        ),
        "settings": _file_hashes([settings] if settings.is_file() else [], root),
        "profile": _file_hashes([profile] if profile.is_file() else [], root),
        "templates": _file_hashes(
            templates.glob("*-note.md") if templates.exists() else [], root
        ),
        "garden": _file_hashes(
            [
                path
                for path in (garden_request, garden_manifest)
                if path.is_file()
            ],
            root,
        ),
    }


def _catalog_hashes(root: Path) -> Dict[str, str]:
    path = root / "Wiki" / "catalog.jsonl"
    records: Dict[str, str] = {}
    if not path.is_file():
        return records
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        rel = record.get("path")
        digest = record.get("content_sha256")
        if isinstance(rel, str) and isinstance(digest, str):
            records[rel] = digest
    return records


def _catalog_records(root: Path) -> List[Dict[str, Any]]:
    path = root / "Wiki" / "catalog.jsonl"
    records: List[Dict[str, Any]] = []
    if not path.is_file():
        return records
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict) and isinstance(payload.get("path"), str):
            records.append(payload)
    return records


def _clean_reference(value: str) -> str:
    value = value.strip()
    if value.startswith("[[") and value.endswith("]]"):
        value = value[2:-2]
    value = value.split("|", 1)[0].split("#", 1)[0].strip()
    return value[:-3] if value.endswith(".md") else value


def _existing_raw_reference(root: Path, value: str) -> str | None:
    """Resolve one catalog source link without searching outside Raw."""

    cleaned = _clean_reference(value)
    if not cleaned.startswith("Raw/"):
        return None
    for candidate in (cleaned, cleaned + ".md"):
        if (root / candidate).is_file():
            return candidate
    return None


def _context_source_refs(
    root: Path,
    records: List[Dict[str, Any]],
    context_paths: Iterable[str],
    *,
    limit: int = 6,
) -> List[str]:
    """Expose bounded Raw provenance for adjacent compiled notes.

    The semantic agent already receives the adjacent Wiki pages. Supplying a
    small, explicit set of their Raw sources lets it ground a possible
    contradiction without falling back to an exploratory search.
    """

    wanted = set(context_paths)
    refs: List[str] = []
    for record in records:
        if record.get("path") not in wanted:
            continue
        for value in record.get("sources", []):
            if not isinstance(value, str):
                continue
            resolved = _existing_raw_reference(root, value)
            if resolved and resolved not in refs:
                refs.append(resolved)
            if len(refs) >= limit:
                return sorted(refs)
    return sorted(refs)


def _source_title(root: Path, rel: str) -> str:
    path = root / rel
    if not path.is_file():
        return Path(rel).stem
    metadata, _ = parse_frontmatter(path.read_text(encoding="utf-8-sig"))
    return str(
        metadata.get("Title")
        or metadata.get("title")
        or Path(rel).stem
    ).strip()


def _relevant_context(
    records: List[Dict[str, Any]],
    query_text: str,
    *,
    exclude: set[str],
    source_refs: Iterable[str] = (),
    limit: int = 8,
) -> List[str]:
    return select_context(
        query_text,
        catalog_records=records,
        exclude=exclude,
        source_refs=source_refs,
        limit=limit,
    )["selected_paths"]


def _merge_context_candidates(
    selections: Iterable[Dict[str, Any]],
    *,
    required_paths: Iterable[str] = (),
    limit: int,
) -> List[Dict[str, Any]]:
    """Merge already-thin selector output without reopening Wiki pages."""

    required = set(required_paths)
    by_path: Dict[str, Dict[str, Any]] = {}
    for selection in selections:
        for candidate in selection.get("candidates", []):
            path = str(candidate.get("path") or "")
            if not path:
                continue
            current = by_path.get(path)
            if current is None or float(candidate.get("selection_score", 0)) > float(
                current.get("selection_score", 0)
            ):
                by_path[path] = dict(candidate)
            else:
                current["selection_reasons"] = sorted(
                    set(current.get("selection_reasons", []))
                    | set(candidate.get("selection_reasons", []))
                )
                current["exact_identities"] = sorted(
                    set(current.get("exact_identities", []))
                    | set(candidate.get("exact_identities", []))
                )

    return sorted(
        by_path.values(),
        key=lambda item: (
            0 if str(item.get("path")) in required else 1,
            0 if "exact_identity" in item.get("selection_reasons", []) else 1,
            0 if "source_provenance" in item.get("selection_reasons", []) else 1,
            -float(item.get("selection_score", 0)),
            str(item.get("path")),
        ),
    )[: max(len(required), limit)]


def _file_bytes(root: Path, paths: Iterable[str]) -> int:
    total = 0
    for rel in set(paths):
        path = root / rel
        if path.is_file():
            total += path.stat().st_size
    return total


def _context_budget(
    root: Path,
    assignment: Dict[str, Any],
    *,
    max_model_tokens: int,
) -> Dict[str, Any]:
    """Report and enforce the deterministic portion of model input context.

    The host can add system instructions and cached conversation state, so the
    estimate is intentionally labelled as assigned input rather than total
    provider usage.  The output reserve prevents the assignment alone from
    consuming the full configured run budget.
    """

    required_paths = list(assignment.get("read_paths", []))
    expandable_paths = sorted(
        set(assignment.get("expandable_context_paths", []))
        | set(assignment.get("expandable_evidence_refs", []))
    )
    thin_payload = {
        key: assignment.get(key)
        for key in (
            "source_records",
            "context_candidates",
            "editorial_profile",
            "template_contracts",
            "applicable_guidance",
            "required_entity_candidates",
        )
        if assignment.get(key) is not None
    }
    required_bytes = _file_bytes(root, required_paths)
    expandable_bytes = _file_bytes(root, expandable_paths)
    thin_bytes = len(
        json.dumps(thin_payload, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
    )
    estimated_input_tokens = (required_bytes + thin_bytes + 3) // 4
    instruction_profiles = {}
    for name, rels in {
        "generic_repo_agent": [
            "AGENTS.md",
            ".agents/skills/llm-wiki-librarian/SKILL.md",
        ],
        "hermes_bridge": [
            "AGENTS.md",
            ".hermes/plugins/agentic-librarian/skills/agentic-librarian/SKILL.md",
        ],
    }.items():
        byte_count = _file_bytes(root, rels)
        instruction_profiles[name] = {
            "known_static_bytes": byte_count,
            "estimated_tokens": (byte_count + 3) // 4,
            "paths": rels,
        }
    output_reserve = min(10_000, max(2_000, max_model_tokens // 5))
    assigned_input_limit = max(1, max_model_tokens - output_reserve)
    return {
        "budget_version": "1.0.0",
        "required_file_bytes": required_bytes,
        "expandable_file_bytes": expandable_bytes,
        "thin_contract_bytes": thin_bytes,
        "estimated_assigned_input_tokens": estimated_input_tokens,
        "known_instruction_profiles": instruction_profiles,
        "max_assigned_input_tokens": assigned_input_limit,
        "max_model_tokens_per_run": max_model_tokens,
        "output_token_reserve": output_reserve,
        "status": (
            "within_budget"
            if estimated_input_tokens <= assigned_input_limit
            else "split_required"
        ),
        "enforced_scope": "deterministic_assignment_only",
        "total_provider_context_enforced": False,
        "unmeasured_host_context": [
            "provider system instructions",
            "tool schemas",
            "prior conversation and tool history",
            "host-managed memory or background agents",
        ],
    }


def _bounded_semantic_contract(root: Path, **kwargs: Any) -> Dict[str, Any]:
    """Pack one frozen ordinary batch without truncating a source's evidence."""
    changes = kwargs["raw_changes"]
    bounded = changes[:kwargs["limit"]]
    contract = _build_semantic_contract(root, **kwargs)
    # Research packages and requested revisions retain their indivisible contracts.
    # Only ordinary Raw batches are repacked; the final budget remains authoritative.
    split = any(item.get("code") == "CONTEXT_SPLIT_REQUIRED" for item in contract["blockers"])
    if split and len(bounded) > 1 and not kwargs["review_cases"] and not list(research_manifest_paths(root)):
        for count in range(len(bounded) - 1, 0, -1):
            candidate = _build_semantic_contract(root, **{**kwargs, "raw_changes": bounded[:count]})
            if candidate["assignments"] and not any(item.get("code") == "CONTEXT_SPLIT_REQUIRED" for item in candidate["blockers"]):
                contract = candidate
                break
    selected = {ref for assignment in contract["assignments"] for ref in assignment.get("source_refs", [])}
    remainder = [item["path"] for item in changes if item["path"] not in selected]
    contract["source_selection"] = {
        "selected_count": len(selected),
        "remainder_count": len(remainder),
        "remainder_paths": remainder[:kwargs["limit"]],
        "remainder_paths_truncated": len(remainder) > kwargs["limit"],
        "policy": "deterministic_prefix_within_existing_file_and_input_limits",
        "instruction": "Unselected sources remain unchanged and eligible on the next run after this frozen batch reaches a terminal disposition.",
    }
    return contract


def _build_semantic_contract(
    root: Path,
    *,
    preflight_id: str,
    input_fingerprint: str,
    raw_changes: List[Dict[str, Any]],
    review_cases: List[Dict[str, Any]],
    limit: int,
    max_model_tokens: int,
) -> Dict[str, Any]:
    catalog = _catalog_records(root)
    profile = load_librarian_profile(root)
    templates = template_contracts(root)
    assignments: List[Dict[str, Any]] = []
    source_assignments: List[Dict[str, Any]] = []
    blockers: List[Dict[str, str]] = []
    blockers.extend(
        {"path": profile["path"], "reason": issue}
        for issue in profile["issues"]
    )
    blockers.extend(
        {"path": contract["path"], "reason": issue}
        for contract in templates.values()
        for issue in contract["issues"]
    )
    configuration_blocked = bool(blockers)
    prior_manifests = {
        record.get("package_manifest_sha256")
        for record in load_evidence_index(root)
        if isinstance(record, dict)
    }
    package_paths: set[str] = set()
    for manifest_path in research_manifest_paths(root):
        try:
            package = verify_research_package(root, manifest_path)
        except ResearchPackageError as exc:
            blockers.append(
                {
                    "source_ref": manifest_path.relative_to(root).as_posix(),
                    "reason": f"Research package validation failed: {exc}",
                }
            )
            continue
        package_inputs = {
            package["manifest_path"],
            package["origin_report_ref"],
            *package["source_refs"],
        }
        package_paths.update(package_inputs)
        changed_paths = {item["path"] for item in raw_changes}
        if (
            package["manifest_sha256"] in prior_manifests
            and not (changed_paths & package_inputs)
        ):
            continue
        if not package["valid_for_proposal"]:
            blockers.append(
                {
                    "source_ref": package["manifest_path"],
                    "reason": (
                        f"Research package held: {len(package['held_claim_ids'])} "
                        "factual claim(s) lack verified original-source evidence."
                    ),
                }
            )
            continue
        query = "\n".join(
            str(claim.get("statement") or "") for claim in package["claims"]
        )
        selection = select_context(
            query,
            catalog_records=catalog,
            exclude=set(),
            source_refs=package["source_refs"],
        )
        context = list(selection["selected_paths"])
        source_hashes = dict(package["source_hashes"])
        source_hashes[package["manifest_path"]] = package["manifest_sha256"]
        source_hashes[package["origin_report_ref"]] = content_sha256(
            (root / package["origin_report_ref"]).read_bytes()
        )
        assignment_seed = {
            "preflight_id": preflight_id,
            "manifest_path": package["manifest_path"],
            "manifest_sha256": package["manifest_sha256"],
        }
        assignments.append(
            {
                "assignment_id": (
                    f"assignment_{content_sha256(assignment_seed)[:20]}"
                ),
                "source_refs": list(package["source_refs"]),
                "source_hashes": source_hashes,
                "source_sha256": content_sha256(source_hashes),
                "source_observed_at": datetime.fromtimestamp(
                    manifest_path.stat().st_mtime,
                    timezone.utc,
                ).isoformat(timespec="seconds").replace("+00:00", "Z"),
                # Kept for direct-builder compatibility. Canonical CLI submit
                # stamps every proposal at actual generation time.
                "proposal_created_at": datetime.fromtimestamp(
                    manifest_path.stat().st_mtime,
                    timezone.utc,
                ).isoformat(timespec="seconds").replace("+00:00", "Z"),
                "proposal_timestamp_policy": "semantic_submit_time",
                "source_state": "research_package",
                "target": None,
                "operation": "create",
                "target_base_sha256": None,
                "template_ref": None,
                "source_title": str(
                    Path(package["origin_report_ref"]).stem
                ),
                "candidate_existing_paths": context,
                "relevant_context_paths": context,
                "context_selection": selection,
                "context_candidates": list(selection["candidates"]),
                "evidence_source_refs": list(package["source_refs"]),
                "read_paths": sorted(package_inputs),
                "expandable_context_paths": context,
                "expandable_evidence_refs": [],
                "allowed_actions": ["create", "update", "no_page"],
                "builder_mode": "semantic_page_plan",
                "reason_codes": ["SOURCE_NEW", "REVIEW_REQUIRED"],
                "research_package": package,
            }
        )
    for change in raw_changes[:limit]:
        source_ref = change["path"]
        if source_ref in package_paths:
            continue
        state = change["state"]
        if state == "invalid":
            blockers.append(
                {
                    "source_ref": source_ref,
                    "reason": str(
                        change.get("error")
                        or "Raw source is not readable UTF-8 Markdown."
                    ),
                }
            )
            continue
        if state == "removed" or not (root / source_ref).is_file():
            blockers.append(
                {
                    "source_ref": source_ref,
                    "reason": (
                        "Removed sources require reconciliation against their "
                        "existing Wiki dependents."
                    ),
                }
            )
            continue
        source_key = _clean_reference(source_ref)
        existing = sorted(
            {
                record["path"]
                for record in catalog
                if source_key
                in {
                    _clean_reference(str(item))
                    for item in record.get("sources", [])
                }
            }
        )
        normalized_metadata = source_metadata(root, root / source_ref)
        normalized_metadata.pop("text", None)
        title = normalized_metadata["title"]
        _, source_body = parse_frontmatter(
            (root / source_ref).read_text(encoding="utf-8")
        )
        selection = select_context(
            f"{title}\n{source_body}",
            catalog_records=catalog,
            required_paths=existing,
            source_refs=[source_ref],
        )
        context = list(selection["selected_paths"])
        evidence_source_refs = sorted(
            {
                source_ref,
                *_context_source_refs(root, catalog, context),
            }
        )
        target = existing[0] if len(existing) == 1 else None
        operation = "replace" if target else "create"
        template = template_ref_for_target(target) if target else None
        assignment_seed = {
            "preflight_id": preflight_id,
            "source_ref": source_ref,
            "source_title": title,
        }
        source_assignments.append(
            {
                "assignment_id": (
                    f"assignment_{content_sha256(assignment_seed)[:20]}"
                ),
                "source_refs": [source_ref],
                "source_hashes": {
                    source_ref: content_sha256(
                        (root / source_ref).read_bytes()
                    )
                },
                "source_sha256": content_sha256(
                    (root / source_ref).read_bytes()
                ),
                "source_observed_at": datetime.fromtimestamp(
                    (root / source_ref).stat().st_mtime,
                    timezone.utc,
                ).isoformat(timespec="seconds").replace(
                    "+00:00",
                    "Z",
                ),
                # Kept for direct-builder compatibility. Canonical CLI submit
                # stamps every proposal at actual generation time.
                "proposal_created_at": datetime.fromtimestamp(
                    (root / source_ref).stat().st_mtime,
                    timezone.utc,
                ).isoformat(timespec="seconds").replace(
                    "+00:00",
                    "Z",
                ),
                "proposal_timestamp_policy": "semantic_submit_time",
                "source_state": state,
                "target": target,
                "operation": operation,
                "target_base_sha256": (
                    file_sha256(root / target) if target else None
                ),
                "template_ref": template,
                "source_title": title,
                "source_metadata": normalized_metadata,
                "existing_paths": existing,
                "candidate_existing_paths": context,
                "relevant_context_paths": context,
                "context_selection": selection,
                "context_candidates": list(selection["candidates"]),
                "evidence_source_refs": evidence_source_refs,
                "read_paths": sorted({source_ref, *existing}),
                "expandable_context_paths": sorted(
                    set(context) - set(existing)
                ),
                "expandable_evidence_refs": sorted(
                    set(evidence_source_refs) - {source_ref}
                ),
                "allowed_actions": ["create", "update", "no_page"],
                "builder_mode": "semantic_page_plan",
                "reason_codes": [
                    (
                        "SOURCE_DRIFT"
                        if state == "drift"
                        else "REVIEW_REQUIRED" if state == "uncovered" else "SOURCE_NEW"
                    )
                ],
            }
        )
    if source_assignments:
        source_refs = sorted(
            {
                source_ref
                for item in source_assignments
                for source_ref in item["source_refs"]
            }
        )
        source_hashes = {
            source_ref: digest
            for item in source_assignments
            for source_ref, digest in item.get("source_hashes", {}).items()
        }
        direct_existing_paths = sorted(
            {
                path
                for item in source_assignments
                for path in item.get("existing_paths", [])
            }
        )
        context_limit = max(12, min(40, limit * 2))
        context_candidates = _merge_context_candidates(
            (
                item.get("context_selection", {})
                for item in source_assignments
            ),
            required_paths=direct_existing_paths,
            limit=context_limit,
        )
        candidate_paths = [
            str(candidate["path"]) for candidate in context_candidates
        ]
        evidence_source_refs = sorted(
            {
                source_ref
                for item in source_assignments
                for source_ref in item.get("evidence_source_refs", [])
            }
        )
        read_paths = sorted({*source_refs, *direct_existing_paths})
        expandable_context_paths = sorted(
            set(candidate_paths) - set(direct_existing_paths)
        )
        expandable_evidence_refs = sorted(
            set(evidence_source_refs) - set(source_refs)
        )
        batch_seed = {
            "preflight_id": preflight_id,
            "source_hashes": source_hashes,
        }
        attribution_index: Dict[str, Dict[str, Any]] = {}
        for item in source_assignments:
            metadata = item.get("source_metadata", {})
            for attributed in metadata.get("attributed_entities", []):
                if not isinstance(attributed, dict):
                    continue
                label = str(attributed.get("label") or "").strip()
                role = str(attributed.get("role") or "").strip()
                kind = str(attributed.get("entity_kind_hint") or "").strip()
                if not label or not role or not kind:
                    continue
                key = label.casefold()
                record = attribution_index.setdefault(
                    key,
                    {
                        "label": label,
                        "source_refs": [],
                        "roles": [],
                        "entity_kind_hint": kind,
                    },
                )
                record["source_refs"].extend(item["source_refs"])
                record["roles"].append(role)
                if record["entity_kind_hint"] != kind:
                    record["entity_kind_hint"] = "unknown"
        required_entity_candidates = [
            {
                "label": record["label"],
                "source_refs": sorted(set(record["source_refs"])),
                "roles": sorted(set(record["roles"])),
                "entity_kind_hint": record["entity_kind_hint"],
                "basis": "recurring_explicit_attribution",
            }
            for record in attribution_index.values()
            if len(set(record["source_refs"])) >= 2
        ]
        required_entity_candidates.sort(
            key=lambda item: item["label"].casefold()
        )
        assignments.append(
            {
                "assignment_id": (
                    f"assignment_{content_sha256(batch_seed)[:20]}"
                ),
                "source_refs": source_refs,
                "source_hashes": source_hashes,
                "source_sha256": content_sha256(source_hashes),
                "proposal_created_at": max(
                    item["proposal_created_at"]
                    for item in source_assignments
                ),
                "source_state": (
                    source_assignments[0]["source_state"]
                    if len(source_assignments) == 1
                    else "batch"
                ),
                "source_records": [
                    {
                        "source_ref": item["source_refs"][0],
                        "source_state": item["source_state"],
                        "source_title": item["source_title"],
                        "source_metadata": item.get("source_metadata", {}),
                    }
                    for item in source_assignments
                ],
                "target": (
                    source_assignments[0].get("target")
                    if len(source_assignments) == 1
                    else None
                ),
                "operation": (
                    source_assignments[0]["operation"]
                    if len(source_assignments) == 1
                    else "create"
                ),
                "target_base_sha256": (
                    source_assignments[0].get("target_base_sha256")
                    if len(source_assignments) == 1
                    else None
                ),
                "template_ref": (
                    source_assignments[0].get("template_ref")
                    if len(source_assignments) == 1
                    else None
                ),
                "source_title": (
                    source_assignments[0]["source_title"]
                    if len(source_assignments) == 1
                    else f"{len(source_refs)} Raw sources"
                ),
                "candidate_existing_paths": candidate_paths,
                "relevant_context_paths": candidate_paths,
                "context_selection": {
                    "selection_version": CONTEXT_SELECTION_VERSION,
                    "provider": "wiki_catalog",
                    "diagnostics": {
                        "source_selection_count": len(source_assignments),
                        "selected_count": len(context_candidates),
                        "required_target_count": len(direct_existing_paths),
                    },
                },
                "context_candidates": context_candidates,
                "evidence_source_refs": evidence_source_refs,
                "read_paths": read_paths,
                "expandable_context_paths": expandable_context_paths,
                "expandable_evidence_refs": expandable_evidence_refs,
                "allowed_actions": ["create", "update", "no_page"],
                "builder_mode": (
                    "semantic_page_plan"
                    if len(source_assignments) == 1
                    else "semantic_batch_plan"
                ),
                "max_pages": (
                    5
                    if len(source_assignments) == 1
                    else min(12, max(5, len(source_refs) * 2))
                ),
                "max_knowledge_candidates": (
                    0
                    if len(source_assignments) == 1
                    else min(60, max(12, len(source_refs) * 6))
                ),
                "required_entity_candidates": (
                    []
                    if len(source_assignments) == 1
                    else required_entity_candidates
                ),
                "coverage_statuses": [
                    "supports_page",
                    "duplicate",
                    "deferred",
                    "out_of_scope",
                ],
                "reason_codes": sorted(
                    {
                        code
                        for item in source_assignments
                        for code in item.get("reason_codes", [])
                    }
                ),
            }
        )
    garden_assignment = active_garden_assignment(root, preflight_id)
    if garden_assignment is not None:
        assignments.append(garden_assignment)
    review_assignments = []
    for case in review_cases:
        proposal = _latest_proposal(root, case)
        proposal_id = proposal.get("proposal_id")
        request = (case.get("payload") or {}).get("modification_request") or {}
        sources = [
            source
            for source in proposal.get("source_refs", [])
            if (root / source).is_file()
        ]
        proposal_changes = [
            change
            for change in proposal.get("changes", [])
            if isinstance(change, dict)
            and isinstance(change.get("path"), str)
        ]
        pending_targets = {
            change["path"]
            for change in proposal_changes
            if change.get("operation") in {"create", "replace"}
            and change["path"].startswith("Wiki/")
        }
        candidates = sorted(
            {
                path
                for path in [
                    case.get("target"),
                    *proposal.get("overlap_candidates", []),
                    *proposal.get("dependencies", []),
                    *[
                        change.get("path")
                        for change in proposal.get("changes", [])
                    ],
                ]
                if isinstance(path, str)
                and path.startswith("Wiki/")
                and ((root / path).is_file() or path in pending_targets)
            }
        )
        feedback = str(request.get("feedback") or "")
        requested_targets = [path for path in candidates if path in feedback]
        case_target = case.get("target")
        current_case_target = (
            case_target
            if isinstance(case_target, str)
            and case_target in candidates
            else None
        )
        target = (
            requested_targets[0]
            if len(requested_targets) == 1
            else current_case_target
            if current_case_target
            else candidates[0]
            if len(candidates) == 1
            else None
        )
        if not sources or not target:
            blockers.append(
                {
                    "case_id": case["case_id"],
                    "reason": (
                        "A requested review revision needs current source evidence "
                        "and one unambiguous existing Wiki target."
                    ),
                }
            )
            continue
        projection = review_projection_path(root, case)
        proposal_ref = (
            review_case_rel(
                case["case_id"],
                "proposals",
                str(proposal_id),
                "proposal.json",
            )
            if proposal_id
            else None
        )
        base_change = next(
            (
                change
                for change in proposal_changes
                if change.get("path") == target
            ),
            None,
        )
        revision_base = (
            {
                "proposal_id": proposal_id,
                "proposal_ref": proposal_ref,
                "proposal_sha256": proposal.get("content_sha256"),
                "change_operation": base_change.get("operation"),
                "change_content_sha256": content_sha256(
                    base_change.get("content", "")
                ),
            }
            if proposal_ref
            and base_change
            and not (root / target).is_file()
            else None
        )
        source_hashes = {
            source: content_sha256((root / source).read_bytes())
            for source in sources
        }
        assignment_seed = {
            "preflight_id": preflight_id,
            "case_id": case["case_id"],
            "case_revision": case["case_revision"],
        }
        review_assignments.append(
            {
                "assignment_id": (
                    f"assignment_{content_sha256(assignment_seed)[:20]}"
                ),
                "review_case_id": case["case_id"],
                "review_case_revision": case["case_revision"],
                "review_case_etag": case.get("etag"),
                "review_feedback": feedback,
                "source_refs": sources,
                "source_hashes": source_hashes,
                "source_sha256": content_sha256(source_hashes),
                "proposal_created_at": case.get("updated_at") or _utc_now(),
                "proposal_timestamp_policy": "semantic_submit_time",
                "source_state": "review_feedback",
                "target": target,
                "operation": "replace",
                "target_base_sha256": file_sha256(root / target),
                "revision_base": revision_base,
                "template_ref": template_ref_for_target(target),
                "source_title": f"Requested revision for {Path(target).stem}",
                "candidate_existing_paths": candidates,
                "relevant_context_paths": candidates,
                "context_selection": {
                    "selection_version": CONTEXT_SELECTION_VERSION,
                    "provider": "review_case",
                    "diagnostics": {
                        "selected_count": len(candidates),
                        "required_target_count": 1,
                    },
                },
                "context_candidates": [
                    {
                        "path": path,
                        "title": Path(path).stem,
                        "selection_reasons": [
                            "required_target" if path == target else "review_context"
                        ],
                        "selection_score": 1.0 if path == target else 0.0,
                        "exact_identities": [],
                    }
                    for path in candidates
                ],
                "evidence_source_refs": sources,
                "read_paths": sorted(
                    {
                        *sources,
                        target,
                        projection,
                        *([proposal_ref] if proposal_ref else []),
                    }
                ),
                "expandable_context_paths": sorted(
                    set(candidates) - {target}
                ),
                "expandable_evidence_refs": [],
                "allowed_actions": (
                    ["update", "create"]
                    if revision_base
                    else ["update"]
                ),
                "max_pages": 2 if revision_base else 1,
                "revision_expansion_limit": 1 if revision_base else 0,
                "builder_mode": "semantic_page_plan",
                "reason_codes": ["REVIEW_REQUIRED"],
            }
        )
    # A semantic submit is bound to one frozen input fingerprint. Expose only
    # one active assignment family at a time so applying one result cannot make
    # a sibling assignment from the same preflight stale. Ordinary Raw sources
    # are already compiled together above; Research Packages remain internally
    # multi-source and requested Review revisions remain deliberately narrow.
    assignments = (
        review_assignments[:1]
        if review_assignments
        else assignments[:1]
    )
    if configuration_blocked:
        assignments = []
    for assignment in assignments:
        assignment["allowed_context_paths"] = sorted(
            set(assignment.get("read_paths", []))
            | set(assignment.get("expandable_context_paths", []))
            | set(assignment.get("expandable_evidence_refs", []))
        )
        assignment["editorial_profile"] = editorial_contract(root)
        assignment["template_contracts"] = templates
        source_types = {
            str((record.get("source_metadata") or {}).get("source_type") or "")
            for record in assignment.get("source_records", [])
        }
        if not source_types:
            source_types = {
                Path(source).parts[1].casefold()
                for source in assignment.get("source_refs", [])
                if len(Path(source).parts) > 2
                and Path(source).parts[0] == "Raw"
            }
        assignment["applicable_guidance"] = select_applicable_guidance(
            root,
            topics=[
                path
                for path in assignment.get("relevant_context_paths", [])
                if path.startswith("Wiki/Topics/")
            ],
            source_types=source_types,
        )
        molecular = molecular_status(root, load_effective_policy(root))
        bounded_paths = {
            (str(path)[:-3] if str(path).endswith(".md") else str(path))
            for path in [
                assignment.get("target"),
                *assignment.get("relevant_context_paths", []),
            ]
            if isinstance(path, str)
        }
        assignment["molecular_lineage"] = [
            {
                key: node.get(key)
                for key in ("path", "title", "type", "origin", "derived_from")
            }
            for node in ((molecular.get("graph") or {}).get("nodes", []))
            if bounded_paths & set(node.get("derived_from", []))
        ][:12]
        assignment["recall_cue"] = {
            "system": "librarian",
            "review_domain": "wiki",
            "operation": assignment.get("operation", "compile"),
            "topics": [
                path
                for path in assignment.get("relevant_context_paths", [])
                if path.startswith("Wiki/Topics/")
            ],
            "uncertainty_categories": [],
            "conflict_types": [],
            "requested_decision": "compile_or_route",
        }
        assignment["context_budget"] = _context_budget(
            root,
            assignment,
            max_model_tokens=max_model_tokens,
        )
    eligible_assignments = []
    for assignment in assignments:
        if assignment["context_budget"]["status"] == "split_required":
            blockers.append(
                {
                    "assignment_id": assignment["assignment_id"],
                    "reason": (
                        "Assigned semantic input exceeds the deterministic context "
                        "budget; split the work before invoking a model."
                    ),
                    "code": "CONTEXT_SPLIT_REQUIRED",
                    "source_refs": assignment.get("source_refs", []),
                    "context_budget": assignment["context_budget"],
                    "recovery": (
                        "Use preflight --max-sources 1 (and the same submit option) to isolate work. "
                        "If one source still exceeds this budget, retain its original bytes and stop model dispatch. "
                        "Choose a host with a verified larger context and explicitly review the configured budget, "
                        "or capture a separately identified narrower original source; never truncate or overwrite Raw."
                    ),
                }
            )
            continue
        eligible_assignments.append(assignment)
    assignments = eligible_assignments
    contract_id = "contract_" + content_sha256(
        {
            "semantic_contract_version": SEMANTIC_CONTRACT_VERSION,
            "preflight_id": preflight_id,
            "input_fingerprint": input_fingerprint,
            "assignments": assignments,
            "blockers": blockers,
        }
    )[:24]
    for assignment in assignments:
        semantic_stub: Dict[str, Any] = {
            "semantic_contract_version": SEMANTIC_CONTRACT_VERSION,
            "preflight_id": preflight_id,
            "input_fingerprint": input_fingerprint,
            "contract_id": contract_id,
            "assignment_id": assignment["assignment_id"],
            "rationale": "",
            "consulted_context_paths": list(assignment["read_paths"]),
            "epistemic_outcome": "",
            "context_decisions": [
                {"path": path, "decision": "", "rationale": ""}
                for path in assignment.get("relevant_context_paths", [])
            ],
            "scope_limits": [],
            "uncertainties": [],
        }
        if assignment["builder_mode"] in {
            "semantic_page_plan",
            "semantic_batch_plan",
        }:
            # The agent must choose between proposing pages and recording that
            # no independently useful page is warranted.  Keep this blank so
            # the fill-blank-fields-only contract does not preclude no_page.
            semantic_stub["disposition"] = ""
            semantic_stub["pages"] = []
            if assignment["builder_mode"] == "semantic_batch_plan":
                semantic_stub["knowledge_candidates"] = []
                semantic_stub["source_coverage"] = []
        elif assignment["builder_mode"] == "structured_concept":
            semantic_stub["note"] = {
                "title": "",
                "summary": "",
                "details_markdown": "",
            }
        else:
            semantic_stub["content"] = ""
        assignment["submission"] = {
            "semantic_stub": semantic_stub,
            "response_schema": _active_semantic_response_schema(
                root,
                assignment,
                semantic_stub,
            ),
            "fill_blank_fields_only": True,
            "allowed_optional_fields": {
                "goal": "string",
                "agent_host": "string",
                "agent_integration": "string",
                "model": "string",
                "model_provider": "string|null",
                "usage": {
                    "input_tokens": "nonnegative integer",
                    "output_tokens": "nonnegative integer",
                    "cached_tokens": "nonnegative integer",
                    "total_tokens": "nonnegative integer",
                    "model_calls": "nonnegative integer",
                },
                "note.aliases": "string[]",
                "note.status": ["seed", "active"],
                "note.related_paths": list(
                    assignment["relevant_context_paths"]
                ),
                "note.topics": [
                    path
                    for path in assignment["relevant_context_paths"]
                    if path.startswith("Wiki/Topics/")
                ],
                "note.tags": ["concept"],
                "pages": {
                    "maximum": int(assignment.get("max_pages", 5)),
                    "create_types": [
                        "concept",
                        "entity",
                        "topic",
                        "comparison",
                        "project",
                        "guide",
                    ],
                    "knowledge_shapes": {
                        "concept": ["mechanism", "principle", "mental_model", "pattern", "anti_pattern", "taxonomy"],
                        "guide": ["workflow", "method", "playbook", "pattern", "anti_pattern", "decision_framework"],
                        "comparison": ["decision_framework"],
                        "topic": ["taxonomy"],
                    },
                    "update_paths": list(
                        assignment.get("candidate_existing_paths", [])
                    ),
                    "update_scope": {
                        "default": "targeted",
                        "full_rewrite_requires": "full_rewrite_reason",
                    },
                    "related_paths": list(
                        assignment.get("relevant_context_paths", [])
                    ),
                    "related_page_titles": (
                        "exact titles of genuinely related sibling pages in this batch"
                        if assignment["builder_mode"] == "semantic_batch_plan"
                        or int(assignment.get("max_pages", 1)) > 1
                        else []
                    ),
                    "topics": [
                        path
                        for path in assignment.get(
                            "relevant_context_paths",
                            [],
                        )
                        if path.startswith("Wiki/Topics/")
                    ],
                    "evidence_sources": list(assignment["source_refs"]),
                    **(
                        {
                            "research_claims": [
                                {
                                    "claim_id": claim["claim_id"],
                                    "statement": claim["statement"],
                                    "claim_type": claim["claim_type"],
                                    "verification_status": claim[
                                        "verification_status"
                                    ],
                                }
                                for claim in assignment[
                                    "research_package"
                                ]["claims"]
                            ],
                            "research_fields": [
                                "research_sections",
                                "research_section_updates",
                            ],
                        }
                        if assignment.get("research_package")
                        else {}
                    ),
                },
                "knowledge_candidates": {
                    "required_for": "semantic_batch_plan",
                    "maximum": int(
                        assignment.get("max_knowledge_candidates", 60)
                    ),
                    "threshold": (
                        "Include significant knowledge that is central to one "
                        "source or recurs across two or more sources; omit "
                        "passing mentions."
                    ),
                    "rule": (
                        "Account for each candidate as proposed_page, "
                        "covered_by_page, or deferred. Every proposed page "
                        "must have a matching proposed_page candidate. Entity "
                        "candidates require entity_kind; aliases and attribution "
                        "roles must be source-supported. Put durable knowledge_shape "
                        "only on a proposed page, not on this coverage ledger. "
                        "Evidence-backed profile-prioritized seeds should "
                        "be proposed when they improve retrieval rather than being "
                        "silently compressed into synthesis."
                    ),
                    "required_attributed_entities": list(
                        assignment.get("required_entity_candidates", [])
                    ),
                },
                "source_coverage": {
                    "required_for": "semantic_batch_plan",
                    "source_refs": list(assignment["source_refs"]),
                    "statuses": list(
                        assignment.get("coverage_statuses", [])
                    ),
                    "rule": (
                        "Return exactly one record per source_ref. Use "
                        "supports_page only when at least one proposed page "
                        "contains an exact evidence anchor from that source."
                    ),
                },
                "contradiction": {
                    "evidence_sources": list(
                        assignment.get(
                            "evidence_source_refs",
                            assignment["source_refs"],
                        )
                    ),
                    "affected_notes": list(
                        assignment.get("candidate_existing_paths", [])
                    ),
                    "primary_choices": [
                        "keep_both",
                        "prefer_claim_a",
                        "prefer_claim_b",
                        "not_a_contradiction",
                        "decide_later",
                    ],
                },
            },
            "rule": (
                "response_schema is authoritative. Copy semantic_stub identifiers "
                "and bounded paths exactly, fill its blank semantic fields, and omit "
                "optional fields unless their values satisfy the schema and allowlist. "
                "Never rename keys or add frontmatter."
            ),
        }
    resumable_submissions = []
    semantic_input_dir = semantic_runtime_path(root, f"{RUNTIME_DIR}/semantic-input")
    for assignment in assignments:
        marker_path = semantic_runtime_path(root, f"{RUNTIME_DIR}/semantic-validation/{contract_id}-{assignment['assignment_id']}.json")
        if not marker_path.is_file() or not semantic_input_dir.is_dir():
            continue
        try:
            marker = load_json(marker_path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        for candidate_path in sorted(semantic_input_dir.glob("*.json")):
            candidate_path = semantic_runtime_path(root, candidate_path.relative_to(root).as_posix())
            try:
                candidate = load_json(candidate_path)
            except (OSError, ValueError, json.JSONDecodeError):
                continue
            if not (
                candidate.get("preflight_id") == preflight_id
                and candidate.get("input_fingerprint") == input_fingerprint
                and candidate.get("contract_id") == contract_id
                and candidate.get("assignment_id")
                == assignment["assignment_id"]
                and content_sha256(candidate)
                in set(marker.get("failed_semantic_sha256", []))
            ):
                continue
            upgraded = (
                int(marker.get("semantic_validator_version", 1))
                < SEMANTIC_VALIDATOR_VERSION
            )
            resumable_submissions.append(
                {
                    "assignment_id": assignment["assignment_id"],
                    "semantic_input_path": (
                        candidate_path.relative_to(root).as_posix()
                    ),
                    "semantic_input_sha256": content_sha256(candidate),
                    "requires_source_reread": False,
                    "validation_errors": marker.get(
                        "validation_errors", []
                    ),
                    "validator_refresh_required": upgraded,
                    "instruction": (
                        "Resubmit this unchanged preserved input once to receive "
                        "the complete current-validator diagnostic; do not reread "
                        "sources."
                        if upgraded
                        else "Correct only the reported structural fields in this "
                        "preserved input; do not reread or reanalyze sources."
                    ),
                }
            )
            break
    return {
        "semantic_contract_version": SEMANTIC_CONTRACT_VERSION,
        "contract_id": contract_id,
        "assignments": assignments,
        "resumable_submissions": resumable_submissions,
        "blockers": blockers[:20],
        "normal_path": {
            "read_only": sorted(
                {
                    path
                    for assignment in assignments
                    for path in assignment["read_paths"]
                }
            ),
            "do_not_explore": [
                "scripts/**",
                "tests/**",
                "Schema/*.schema.json",
                "help output or example proposals",
            ],
            "submit_contract": "Schema/librarian-semantic-proposal.schema.json",
            "stop_conditions": [
                "contract or input fingerprint changed",
                "required evidence is unavailable",
                "target or source revision changed",
                "deterministic validation holds or fails",
            ],
        },
    }


def _prior_settings_hash(root: Path) -> str | None:
    home = root / "LLM Wiki Home.md"
    if not home.is_file():
        return None
    match = HOME_SETTINGS_PATTERN.search(home.read_text(encoding="utf-8"))
    return None if not match or match.group(1) == "none" else match.group(1)


def _bounded(values: Iterable[str], limit: int) -> List[str]:
    return sorted(set(values))[:limit]


def _blocked_payload(
    *,
    checked_at: str,
    automation_id: str | None,
    trigger: str,
    backend: str,
    reasons: List[str],
    interrupted: List[str],
    diagnostics: List[str],
) -> Dict[str, Any]:
    fingerprint = "0" * 64
    return {
        "kit_version": KIT_VERSION,
        "schema_version": SCHEMA_VERSION,
        "protocol_version": PROTOCOL_VERSION,
        "preflight_id": f"preflight_{content_sha256([reasons, interrupted])[:24]}",
        "checked_at": checked_at,
        "automation_id": automation_id,
        "trigger": trigger,
        "backend": backend,
        "verdict": "blocked",
        "reason_codes": sorted(set(["PREFLIGHT_BLOCKED", *reasons])),
        "input_fingerprint": fingerprint,
        "changes": {
            "raw": [],
            "review": [],
            "working": [],
            "wiki": [],
            "settings": [],
        },
        "interrupted_runs": interrupted,
        "work_contract": {
            "actions": ["recover_or_repair"],
            "semantic_work_required": False,
            "review_sync_required": False,
            "diagnostics": diagnostics[:20],
        },
        "model_calls": 0,
        "memory_calls": 0,
    }


def _segment_records(
    segment: Dict[str, Any] | None,
) -> Dict[str, Dict[str, Any]]:
    if not isinstance(segment, dict):
        return {}
    return {
        item["path"]: item
        for item in segment.get("records", [])
        if isinstance(item, dict) and isinstance(item.get("path"), str)
    }


def _standalone_collection_preflight(
    root: Path,
    *,
    effective_policy: Dict[str, Any],
    checked_at: str,
    automation_id: str | None,
    trigger: str,
    backend: str,
    edit_actor: str,
    include_review: bool = True,
) -> Dict[str, Any]:
    """Refresh human-owned collections without invoking the Wiki pipeline."""

    compiled = effective_policy["knowledge_systems"]
    limit = int(effective_policy["limits"]["max_files_per_run"])
    external = effective_policy.get("privacy", {}).get(
        "external_model_processing", "allow"
    )
    receipts = load_receipts(root)
    collection_changes = []
    segment_hashes = {}
    for collection in sorted(
        (
            item
            for item in compiled["collections"]
            if item.get("enabled", True)
            and item["knowledge_system"] in {"garden", "molecular"}
        ),
        key=lambda item: item["collection_id"],
    ):
        collection_id = collection["collection_id"]
        previous = load_collection_segment(root, collection_id)
        current = rebuild_collection_segment(
            root,
            compiled,
            collection_id,
            max_files=limit,
            external_model_processing=external,
        )
        if current.get("ledger_issue"):
            return _blocked_payload(
                checked_at=checked_at,
                automation_id=automation_id,
                trigger=trigger,
                backend=backend,
                reasons=["REVISION_LEDGER_INVALID"],
                interrupted=[],
                diagnostics=[str(current["ledger_issue"])],
            )
        segment_hashes[collection_id] = current.get("segment_sha256")
        before = _segment_records(previous)
        after = _segment_records(current)
        changed_paths = sorted(
            path
            for path in set(before) | set(after)
            if (before.get(path) or {}).get("content_sha256")
            != (after.get(path) or {}).get("content_sha256")
        )
        current_paths = [path for path in changed_paths if path in after]
        observations = {
            item["path"]: item
            for item in _wiki_edit_observations(
                root,
                current_paths,
                actor_type=edit_actor,
            )
        }
        for path in changed_paths:
            prior = before.get(path)
            latest = after.get(path)
            state = (
                "baseline"
                if previous is None and latest is not None
                else "added"
                if prior is None
                else "removed"
                if latest is None
                else "modified"
            )
            observation = observations.get(path)
            if state == "removed":
                agents = _declared_edit_agents(edit_actor)
                try:
                    tombstone = append_revision_observation(
                        root,
                        collection_id=collection_id,
                        locator=path,
                        content=None,
                        object_id=(
                            prior.get("object_id")
                            if prior.get("revision_id")
                            else None
                        ),
                        agents=agents,
                        assertion_basis=(
                            "host_attestation"
                            if edit_actor != "unknown"
                            else "unknown"
                        ),
                        acknowledged=True,
                        learning_state="observed_not_promoted",
                        activity_tool_id="agentic-librarian/preflight",
                    )
                    observation = {
                        "path": path,
                        "actor_type": edit_actor,
                        "declared_actor_type": edit_actor,
                        "learning_state": "observed_not_promoted",
                        "delta": {
                            "classification": edit_actor,
                            "reason": (
                                "explicit_host_attestation"
                                if edit_actor != "unknown"
                                else "no_trusted_lineage_for_exact_hash"
                            ),
                        },
                        "ledger": {"observation": tombstone},
                    }
                except (OSError, RevisionLedgerError) as exc:
                    observation = {
                        "path": path,
                        "actor_type": "unknown",
                        "declared_actor_type": edit_actor,
                        "learning_state": "not_observed",
                        "delta": {
                            "classification": "unknown",
                            "reason": "ledger_unavailable",
                            "detail": str(exc)[:500],
                        },
                    }
            collection_changes.append(
                {
                    "collection_id": collection_id,
                    "knowledge_system": collection["knowledge_system"],
                    "path": path,
                    "state": state,
                    "before_sha256": (
                        prior or {}
                    ).get("content_sha256"),
                    "after_sha256": (
                        latest or {}
                    ).get("content_sha256"),
                    "observation": observation,
                }
            )

    review_changes: List[str] = []
    review_sync = False
    if include_review and list_cases(root):
        projection = rebuild_review_projection(root)
        collected = collect_review_actions(root)
        diagnostics = list(projection["stale_human_inputs"]) + [
            f"{item['path']}: {item['error']}"
            for item in collected["issues"]
        ]
        if diagnostics:
            return _blocked_payload(
                checked_at=checked_at,
                automation_id=automation_id,
                trigger=trigger,
                backend=backend,
                reasons=["REVIEW_INPUT_STALE"],
                interrupted=[],
                diagnostics=diagnostics,
            )
        review_changes = [
            item["projection_path"] for item in collected["actions"]
        ]
        review_sync = bool(review_changes)

    prior_settings = _prior_settings_hash(root)
    settings_path = root / "LLM Wiki Settings.md"
    current_settings = (
        content_sha256(settings_path.read_bytes())
        if settings_path.is_file()
        else None
    )
    settings_changed = bool(
        prior_settings is not None
        and current_settings
        and current_settings != prior_settings
    )
    fingerprint = content_sha256(
        {
            "segments": segment_hashes,
            "settings": current_settings,
            "review": review_changes,
        }
    )
    reasons = []
    if collection_changes:
        reasons.extend(
            ["KNOWLEDGE_COLLECTION_CHANGED", "KNOWLEDGE_INDEX_REFRESHED"]
        )
    if settings_changed:
        reasons.append("SETTINGS_UPDATED")
    if review_sync:
        reasons.append("REVIEW_INPUT_READY")
    verdict = "work_required" if review_sync else "no_work"
    reasons.append(
        "PREFLIGHT_WORK_REQUIRED" if review_sync else "PREFLIGHT_NO_WORK"
    )
    return {
        "kit_version": KIT_VERSION,
        "schema_version": SCHEMA_VERSION,
        "protocol_version": PROTOCOL_VERSION,
        "preflight_id": f"preflight_{fingerprint[:24]}",
        "checked_at": checked_at,
        "automation_id": automation_id,
        "trigger": trigger,
        "backend": backend,
        "verdict": verdict,
        "reason_codes": sorted(set(reasons)),
        "input_fingerprint": fingerprint,
        "changes": {
            "raw": [],
            "review": _bounded(review_changes, limit),
            "working": [],
            "wiki": [],
            "settings": (
                ["LLM Wiki Settings.md"] if settings_changed else []
            ),
        },
        "collection_changes": collection_changes[:limit],
        "interrupted_runs": [],
        "work_contract": (
            {
                "actions": ["sync_review"],
                "semantic_work_required": False,
                "review_sync_required": True,
                "collection_changes": collection_changes[:limit],
            }
            if review_sync
            else None
        ),
        "model_calls": 0,
        "memory_calls": 0,
    }


def _valid_receipts(root: Path) -> List[Dict[str, Any]]:
    try:
        receipts = list(load_receipts(root).values())
    except (OSError, ValueError, KeyError) as exc:
        raise ValueError("Receipt integrity failed: unreadable canonical receipt; preserve it and run Doctor") from exc
    if any(receipt.get("content_sha256") != content_sha256({key: value for key, value in receipt.items() if key != "content_sha256"}) for receipt in receipts):
        raise ValueError("Receipt integrity failed: a canonical receipt content hash changed; preserve it and run Doctor")
    return receipts


def _protected_source_dispositions(root: Path, raw_scan: Dict[str, Any], receipts: List[Dict[str, Any]]) -> set[str]:
    """Reuse managed coverage, canonical cases and receipts; never clear indexes."""
    protected: set[str] = set()
    current = {item["path"]: item for item in raw_scan["records"]}
    for record in _catalog_records(root):
        path = root / record["path"]
        if path.is_file() and record.get("content_sha256") == content_sha256(path.read_bytes()):
            protected.update(ref for value in record.get("sources", []) if (ref := _existing_raw_reference(root, str(value))))
    for case in list_cases(root):
        proposal = _latest_proposal(root, case) or {}
        for ref in proposal.get("source_refs", []):
            if ref in current and (case.get("status") in {"awaiting_review", "stale", "failed"} or proposal.get("source_hashes", {}).get(ref) == current[ref]["stored_file_sha256"]):
                protected.add(ref)
    for receipt in receipts:
        operation = receipt.get("operation") or {}
        if receipt.get("verdict") != "pass" or operation.get("type") != "semantic_no_page":
            continue
        hashes = operation.get("source_hashes")
        for ref in operation.get("source_refs", []):
            if ref in current and (not isinstance(hashes, dict) or hashes.get(ref) == current[ref]["stored_file_sha256"]):
                # Legacy receipts did not retain source hashes. Exclude them
                # conservatively from explicit backlog replay; changed inputs
                # still enter the normal drift/new-version path.
                protected.add(ref)
    return protected


def _scheduled_zero_progress(assignment: Dict[str, Any], receipts: List[Dict[str, Any]]) -> bool:
    return any(
        receipt.get("verdict") == "pass"
        and (receipt.get("operation") or {}).get("type") == "semantic_no_page"
        and (receipt.get("operation") or {}).get("progress", {}).get("terminal_source_count") == 0
        and (receipt.get("operation") or {}).get("progress", {}).get("assignment_source_hashes") == assignment.get("source_hashes")
        for receipt in receipts
    )


def run_preflight(
    root: Path,
    *,
    automation_id: str | None = None,
    trigger: str = "manual",
    backend: str = "filesystem",
    edit_actor: str = "unknown",
    max_sources: int | None = None,
    reconcile_uncovered: bool = False,
) -> Dict[str, Any]:
    root = root.resolve()
    if edit_actor not in {"human", "ai", "mixed", "external", "unknown"}:
        raise ValueError(
            "edit_actor must be human, ai, mixed, external, or unknown"
        )
    checked_at = _utc_now()
    try:
        for rel in (f"{RUNTIME_DIR}/semantic-input", f"{RUNTIME_DIR}/semantic-validation", f"{RUNTIME_DIR}/locks/preflight.lock", f"{RUNTIME_DIR}/locks/preflight.claim"):
            semantic_runtime_path(root, rel)
        lock = file_lock(root, "preflight", blocking=False)
        lock.__enter__()
    except UnsafePathError as exc:
        return _blocked_payload(checked_at=checked_at, automation_id=automation_id, trigger=trigger, backend=backend, reasons=[], interrupted=[], diagnostics=[str(exc)])
    except LockUnavailable:
        return _blocked_payload(
            checked_at=checked_at,
            automation_id=automation_id,
            trigger=trigger,
            backend=backend,
            reasons=[],
            interrupted=[],
            diagnostics=["another preflight is already running"],
        )
    try:
        # Preflight owns the reserved scratch location so a generic host can
        # write one bounded semantic payload without a separate setup call.
        semantic_runtime_path(root, f"{RUNTIME_DIR}/semantic-input").mkdir(
            parents=True,
            exist_ok=True,
        )
        interrupted = sorted(
            checkpoint["run_id"] for checkpoint in incomplete_transactions(root)
        )
        from .organization import pending_organization
        pending = pending_organization(root)
        interrupted += ['organization:'+item['plan_id'] for item in pending]
        contract_issues = validate_contract_bundle(root)
        if interrupted or contract_issues:
            return _blocked_payload(
                checked_at=checked_at,
                automation_id=automation_id,
                trigger=trigger,
                backend=backend,
                reasons=["INTERRUPTED_RUN"] if interrupted else [],
                interrupted=interrupted,
                diagnostics=contract_issues,
            )

        effective_policy = load_effective_policy(root)
        limit = int(effective_policy["limits"]["max_files_per_run"])
        if max_sources is not None:
            if not 1 <= max_sources <= limit:
                return _blocked_payload(checked_at=checked_at, automation_id=automation_id, trigger=trigger, backend=backend, reasons=[], interrupted=[], diagnostics=[f"max_sources must be between 1 and the policy limit {limit}. Retry with --max-sources in that range; the command cannot raise the policy budget."])
            limit = max_sources
        wiki_enabled = any(
            item.get("enabled", True)
            and item.get("knowledge_system") == "wiki"
            for item in effective_policy["knowledge_systems"]["collections"]
        )
        nonwiki_enabled = any(
            item.get("enabled", True)
            and item.get("knowledge_system") in {"garden", "molecular"}
            for item in effective_policy["knowledge_systems"]["collections"]
        )
        if not wiki_enabled:
            return _standalone_collection_preflight(
                root,
                effective_policy=effective_policy,
                checked_at=checked_at,
                automation_id=automation_id,
                trigger=trigger,
                backend=backend,
                edit_actor=edit_actor,
            )
        collection_projection = None
        if nonwiki_enabled:
            collection_projection = _standalone_collection_preflight(
                root,
                effective_policy=effective_policy,
                checked_at=checked_at,
                automation_id=automation_id,
                trigger=trigger,
                backend=backend,
                edit_actor=edit_actor,
                include_review=False,
            )
            if collection_projection["verdict"] == "blocked":
                return collection_projection

        prior_settings = _prior_settings_hash(root)
        project_molecular_surfaces(
            root,
            effective_policy,
        )
        projection = rebuild_review_projection(root)
        collected = collect_review_actions(root)
        if projection["stale_human_inputs"] or collected["issues"]:
            diagnostics = list(projection["stale_human_inputs"]) + [
                f"{item['path']}: {item['error']}"
                for item in collected["issues"]
            ]
            return _blocked_payload(
                checked_at=checked_at,
                automation_id=automation_id,
                trigger=trigger,
                backend=backend,
                reasons=["REVIEW_INPUT_STALE"],
                interrupted=[],
                diagnostics=diagnostics,
            )

        hashes = _input_hashes(
            root, effective_policy["knowledge_systems"]
        )
        fingerprint = (
            content_sha256(
                {
                    "legacy_inputs": hashes,
                    "collection_projection": collection_projection[
                        "input_fingerprint"
                    ],
                }
            )
            if collection_projection
            else content_sha256(hashes)
        )
        preflight_id = f"preflight_{fingerprint[:24]}"
        policy = effective_policy
        if reconcile_uncovered or max_sources is not None:
            fingerprint = content_sha256({"inputs": fingerprint, "max_sources": max_sources, "reconcile_uncovered": reconcile_uncovered})
            preflight_id = f"preflight_{fingerprint[:24]}"
        raw_scan = scan_source_state(
            root,
            update=False,
            path_allowed=lambda path: _path_content_allowed(
                root,
                effective_policy["knowledge_systems"],
                path,
            ),
        )
        actionable_raw = [
            item
            for item in raw_scan["changes"]
            if item["state"] in {
                "new",
                "new_version",
                "drift",
                "removed",
                "invalid",
            }
        ]
        receipts = []
        if reconcile_uncovered or trigger == "scheduled":
            try:
                receipts = _valid_receipts(root)
            except ValueError as exc:
                return _blocked_payload(checked_at=checked_at, automation_id=automation_id, trigger=trigger, backend=backend, reasons=[], interrupted=[], diagnostics=[str(exc)])
        if reconcile_uncovered:
            protected = _protected_source_dispositions(root, raw_scan, receipts)
            actionable_raw.extend(
                {**item, "state": "uncovered"}
                for item in raw_scan["changes"]
                if item["state"] == "unchanged" and item["path"] not in protected
            )
        indexed_manifest_hashes = {
            record.get("package_manifest_sha256")
            for record in load_evidence_index(root)
            if isinstance(record, dict)
        }
        actionable_paths = {item["path"] for item in actionable_raw}
        manifest_changes = []
        for manifest_path in research_manifest_paths(root):
            rel = manifest_path.relative_to(root).as_posix()
            if not _path_content_allowed(
                root, effective_policy["knowledge_systems"], rel
            ):
                continue
            digest = content_sha256(manifest_path.read_bytes())
            if digest not in indexed_manifest_hashes and rel not in actionable_paths:
                manifest_changes.append({"path": rel, "state": "new_version"})
        actionable_inputs = actionable_raw + manifest_changes
        raw_changes = [item["path"] for item in actionable_inputs]
        review_changes = [
            item["projection_path"] for item in collected["actions"]
        ]
        working_changes: List[str] = []
        semantic_review: List[str] = []
        for case in list_cases(root):
            if case.get("status") not in {"awaiting_review", "stale", "failed"}:
                continue
            proposal = _latest_proposal(root, case)
            edits, _ = _proposal_edits(root, case, proposal)
            working_changes.extend(edit["working_path"] for edit in edits)
            if case.get("status") in {"stale", "failed"} or (
                case.get("payload") or {}
            ).get("modification_request"):
                semantic_review.append(case["case_id"])

        catalog = _catalog_hashes(root)
        wiki_changes = [
            rel
            for rel, digest in hashes["wiki"].items()
            if catalog.get(rel) != digest
        ]
        wiki_edit_observations = _wiki_edit_observations(
            root,
            wiki_changes,
            actor_type=edit_actor,
        )
        current_settings = next(iter(hashes["settings"].values()), None)
        settings_changed = bool(
            current_settings and current_settings != prior_settings
        )
        settings = settings_report(root)
        garden_work = active_garden_assignment(root, preflight_id) is not None

        reasons: List[str] = []
        actions: List[str] = []
        if raw_changes:
            reasons.extend(
                code
                for code in raw_scan["reason_codes"]
                if code in {"SOURCE_NEW", "SOURCE_DRIFT"}
            )
            if manifest_changes:
                reasons.append("SOURCE_NEW")
            if any(item["state"] == "uncovered" for item in actionable_raw):
                reasons.append("REVIEW_REQUIRED")
            actions.append("scan_and_prepare_proposals")
        if review_changes:
            reasons.append("REVIEW_INPUT_READY")
            actions.append("sync_review")
        if working_changes and not review_changes:
            reasons.append("WORKING_EDIT_DETECTED")
        if semantic_review:
            reasons.append("REVIEW_REQUIRED")
            actions.append("refresh_review_proposals")
        if wiki_changes:
            reasons.append("MANUAL_WIKI_EDIT")
            actions.append("lint_and_reconcile_manual_wiki_edits")
        if settings_changed:
            reasons.append("SETTINGS_UPDATED")
        if garden_work:
            reasons.append("REVIEW_REQUIRED")
            actions.append("garden_wiki_links")
        if collection_projection and collection_projection.get(
            "collection_changes"
        ):
            reasons.extend(
                [
                    "KNOWLEDGE_COLLECTION_CHANGED",
                    "KNOWLEDGE_INDEX_REFRESHED",
                ]
            )
        if not settings["valid"]:
            reasons.append("SETTINGS_INVALID")

        semantic_work = bool(
            raw_changes or semantic_review or wiki_changes or garden_work
        )
        review_sync = bool(review_changes)
        work_required = semantic_work or review_sync
        verdict = "work_required" if work_required else "no_work"
        reasons.append(
            "PREFLIGHT_WORK_REQUIRED" if work_required else "PREFLIGHT_NO_WORK"
        )
        changes = {
            "raw": _bounded(raw_changes, limit),
            "review": _bounded(review_changes, limit),
            "working": _bounded(working_changes, limit),
            "wiki": _bounded(wiki_changes, limit),
            "settings": ["LLM Wiki Settings.md"] if settings_changed else [],
        }
        work_contract = (
            {
                "actions": sorted(set(actions)),
                "semantic_work_required": semantic_work,
                "review_sync_required": review_sync,
                "raw_paths": changes["raw"],
                "review_paths": changes["review"],
                "working_paths": changes["working"],
                "wiki_paths": changes["wiki"],
                "wiki_edit_observations": wiki_edit_observations,
                "review_case_ids": _bounded(semantic_review, limit),
                "settings_issues": settings["issues"][:20],
                "collection_changes": (
                    collection_projection.get("collection_changes", [])
                    if collection_projection
                    else []
                ),
                "limits": {
                    "max_files_per_run": limit,
                    "max_model_calls_per_run": policy["limits"][
                        "max_model_calls_per_run"
                    ],
                    "max_model_tokens_per_run": policy["limits"][
                        "max_model_tokens_per_run"
                    ],
                },
                "semantic": _bounded_semantic_contract(
                    root,
                    preflight_id=preflight_id,
                    input_fingerprint=fingerprint,
                    raw_changes=actionable_inputs,
                    review_cases=[
                        case
                        for case in list_cases(root)
                        if case["case_id"] in semantic_review
                    ],
                    limit=limit,
                    max_model_tokens=int(
                        policy["limits"]["max_model_tokens_per_run"]
                    ),
                ),
            }
            if work_required
            else None
        )
        if work_contract:
            semantic_contract = work_contract["semantic"]
            assignments = semantic_contract.get("assignments", [])
            if trigger == "scheduled":
                for assignment in list(assignments):
                    marker = semantic_runtime_path(root, f"{RUNTIME_DIR}/semantic-validation/{semantic_contract['contract_id']}-{assignment['assignment_id']}.json")
                    exhausted = False
                    if marker.is_file():
                        state = load_json(marker)
                        exhausted = state.get("semantic_validator_version") == SEMANTIC_VALIDATOR_VERSION and int(state.get("attempt_count", 0)) >= 2
                    if exhausted or _scheduled_zero_progress(assignment, receipts):
                        assignments.remove(assignment)
                        semantic_contract["blockers"].append({
                            "code": "SEMANTIC_CORRECTION_EXHAUSTED" if exhausted else "SEMANTIC_ZERO_PROGRESS",
                            "assignment_id": assignment["assignment_id"],
                            "reason": (
                                "The structural correction budget is exhausted. Retain the saved input and explicitly preview one audited semantic-recovery renewal after diagnosis."
                                if exhausted else "The unchanged frozen sources were all deferred on the previous run. Stop scheduled model retries; inspect the receipt and retry explicitly in a foreground run after diagnosis."
                            ),
                        })
            memory_mode = str(
                policy.get("memory", {}).get(
                    "preferred_mode",
                    policy.get("memory", {}).get(
                        "default_handling",
                        "off",
                    ),
                )
            )
            host_memory = {
                "provider-auto": "provider_auto",
                "native-retain": "native",
                "deferred-harvest": "deferred",
            }.get(memory_mode, "off")
            if not policy.get("memory", {}).get("enabled"):
                host_memory = "off"
            maximum_reads = max(
                (
                    len(assignment.get("read_paths", []))
                    for assignment in assignments
                ),
                default=0,
            )
            work_contract["host_profile"] = {
                "required": [
                    "librarian_contract",
                    "file_read",
                ],
                "recommended": (
                    ["programmatic_batch"]
                    if maximum_reads >= 3
                    else []
                ),
                "fallback": (
                    ["terminal"]
                    if semantic_contract.get("blockers")
                    else []
                ),
                "memory": host_memory,
                "maximum_assignment_reads": maximum_reads,
                "programmatic_batch_requires_shared_workspace": True,
            }
        payload = {
            "kit_version": KIT_VERSION,
            "schema_version": SCHEMA_VERSION,
            "protocol_version": PROTOCOL_VERSION,
            "preflight_id": preflight_id,
            "checked_at": checked_at,
            "automation_id": automation_id,
            "trigger": trigger,
            "backend": backend,
            "verdict": verdict,
            "reason_codes": sorted(set(reasons)),
            "input_fingerprint": fingerprint,
            "changes": changes,
            "collection_changes": (
                collection_projection.get("collection_changes", [])
                if collection_projection
                else []
            ),
            "interrupted_runs": [],
            "work_contract": work_contract,
            "model_calls": 0,
            "memory_calls": 0,
        }
        update_home_status(root)
        return payload
    except UnsafePathError as exc:
        return _blocked_payload(checked_at=checked_at, automation_id=automation_id, trigger=trigger, backend=backend, reasons=[], interrupted=[], diagnostics=[str(exc)])
    finally:
        lock.__exit__(None, None, None)
