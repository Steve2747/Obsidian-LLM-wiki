from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Optional
from uuid import uuid4

from . import KIT_VERSION, POLICY_VERSION, PROTOCOL_VERSION, SCHEMA_VERSION
from .contracts import content_sha256, protocol_fields
from .paths import receipt_path, receipts_root, run_root, source_index_path
from .storage import append_jsonl, atomic_write_json, file_lock, read_json
from .settings import load_effective_policy


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


class RunRecorder:
    def __init__(self, root: Path, run: Dict[str, Any]):
        self.root = root
        self.run = run
        self.run_id = run["run_id"]
        self.run_dir = run_root(root, self.run_id)

    @classmethod
    def start(
        cls,
        root: Path,
        goal: str,
        mode: Optional[str] = None,
        trigger: str = "manual",
        backend: str = "filesystem",
        invoker: Optional[Dict[str, str]] = None,
        memory_context: Optional[Dict[str, Any]] = None,
        scope: Optional[Dict[str, Any]] = None,
        limits: Optional[Dict[str, Any]] = None,
        revisions: Optional[Dict[str, Any]] = None,
        review_conditions: Optional[Iterable[str]] = None,
        failure_conditions: Optional[Iterable[str]] = None,
        host_context: Optional[Dict[str, Any]] = None,
        automation_id: Optional[str] = None,
        policy_override: Optional[Dict[str, Any]] = None,
    ) -> "RunRecorder":
        run_id = new_id("run")
        policy_path = root / "Schema" / "librarian-policy.json"
        settings_schema = root / "Schema" / "librarian-settings.schema.json"
        policy = policy_override or (
            load_effective_policy(root)
            if policy_path.is_file() and settings_schema.is_file()
            else read_json(policy_path)
        )
        mode = mode or policy.get("mode", "automatic")
        source_index = source_index_path(root)
        source_revision = (
            content_sha256(source_index.read_bytes())
            if source_index.is_file()
            else None
        )
        environment_trigger = os.environ.get("LLM_WIKI_TRIGGER")
        if environment_trigger in {
            "interactive",
            "rail",
            "scheduled",
            "background",
            "manual",
            "script",
        }:
            trigger = environment_trigger
        automation_id = automation_id or os.environ.get(
            "LLM_WIKI_AUTOMATION_ID"
        )
        run = {
            **protocol_fields(),
            "run_id": run_id,
            "receipt_id": new_id("receipt"),
            "goal": goal,
            "mode": mode,
            "trigger": trigger,
            "automation_id": automation_id,
            "started_at": utc_now(),
            "backend": backend,
            "invoker": invoker
            or {
                "integration": "generic",
                "agent": "unknown",
                "model": "unknown",
            },
            "scope": scope
            or {
                "eligible_inputs": [
                    "Raw/**",
                    "Review/**",
                    "Wiki/**",
                    "Schema/**",
                ],
                "explicit_exclusions": [
                    "Raw bodies in receipts, events, support bundles, or memory episodes",
                    "paths outside the vault root",
                    "policy-restricted paths and sources",
                ],
                "targets": [],
            },
            "revisions": revisions
            or {
                "policy": POLICY_VERSION,
                "schema": SCHEMA_VERSION,
                "source_index_sha256": source_revision,
                "targets": {},
            },
            "limits": limits or dict(policy.get("limits", {})),
            "review_conditions": sorted(
                set(
                    review_conditions
                    or [
                        "conflict or contradiction",
                        "destructive or stale change",
                        "restricted source or path",
                        "invalid metadata or exceeded policy scope",
                    ]
                )
            ),
            "failure_conditions": sorted(
                set(
                    failure_conditions
                    or [
                        "invalid contract",
                        "unrecoverable transaction conflict",
                        "unsafe backend or repository state",
                    ]
                )
            ),
            "host_context": host_context or {},
            "model_egress": (host_context or {}).get("model_egress"),
            "memory_context": memory_context,
            "expected_git_parent": None,
            "idempotency_key": content_sha256({"run_id": run_id, "goal": goal, "trigger": trigger}),
        }
        recorder = cls(root, run)
        recorder.run_dir.mkdir(parents=True, exist_ok=False)
        atomic_write_json(recorder.run_dir / "run.json", run)
        recorder.event("discovered", ["NOTHING_NEW"] if goal == "status" else [], f"Started {goal}")
        return recorder

    def _events(self):
        path = self.run_dir / "events.jsonl"
        if not path.exists():
            return []
        import json

        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def set_expected_git_parent(self, parent: str) -> None:
        self.run["expected_git_parent"] = parent
        atomic_write_json(self.run_dir / "run.json", self.run)

    def event(
        self,
        state: str,
        reason_codes: Iterable[str],
        message: str,
        payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        codes = sorted(set(reason_codes))
        registry = read_json(
            self.root / "Schema" / "librarian-reason-codes.json"
        ).get("codes", {})
        with file_lock(self.root, f"run-{self.run_id}"):
            events = self._events()
            event = {
                "event_id": new_id("event"),
                "run_id": self.run_id,
                "sequence": len(events) + 1,
                "state": state,
                "at": utc_now(),
                "reason_codes": codes,
                "reason_details": [
                    {
                        "code": code,
                        "severity": registry.get(code, {}).get(
                            "severity",
                            "info",
                        ),
                        "message": registry.get(code, {}).get(
                            "message",
                            code,
                        ),
                    }
                    for code in codes
                ],
                "message": message,
                "payload": payload or {},
                "previous_event_sha256": events[-1]["content_sha256"] if events else None,
            }
            event["content_sha256"] = content_sha256(event)
            append_jsonl(self.run_dir / "events.jsonl", event)
        return event

    def finalize(
        self,
        verdict: str,
        reason_codes: Iterable[str],
        affected_paths: Optional[Iterable[str]] = None,
        transaction: Optional[Dict[str, Any]] = None,
        memory_eligibility: Optional[Dict[str, Any]] = None,
        proposal_id: Optional[str] = None,
        case_id: Optional[str] = None,
        finished_at: Optional[str] = None,
        terminal_state: Optional[str] = None,
        git: Optional[Dict[str, Any]] = None,
        operation: Optional[Dict[str, Any]] = None,
        human_edit: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        terminal_state = terminal_state or {
            "pass": "applied",
            "continue": "proposed",
            "held": "held",
            "failed": "failed",
        }[verdict]
        codes = sorted(set(reason_codes))
        registry = read_json(
            self.root / "Schema" / "librarian-reason-codes.json"
        ).get("codes", {})
        reason_details = [
            {
                "code": code,
                "severity": registry.get(code, {}).get(
                    "severity",
                    "info",
                ),
                "message": registry.get(code, {}).get(
                    "message",
                    code,
                ),
            }
            for code in codes
        ]
        self.event(terminal_state, codes, f"Run finished with verdict {verdict}")
        receipt = {
            "kit_version": KIT_VERSION,
            "schema_version": SCHEMA_VERSION,
            "protocol_version": PROTOCOL_VERSION,
            "policy_version": POLICY_VERSION,
            "receipt_id": self.run["receipt_id"],
            "run_id": self.run_id,
            "started_at": self.run["started_at"],
            "finished_at": finished_at or utc_now(),
            "trigger": self.run["trigger"],
            "automation_id": self.run.get("automation_id"),
            "backend": self.run["backend"],
            "invoker": self.run["invoker"],
            "verdict": verdict,
            "reason_codes": codes,
            "reason_details": reason_details,
            "affected_paths": sorted(set(affected_paths or [])),
            "proposal_id": proposal_id,
            "case_id": case_id,
            "transaction": transaction
            or {
                "transaction_id": new_id("txn"),
                "phase": "finalized",
                "allowlisted_paths": [],
                "base_hashes": {},
                "completed_side_effects": [],
            },
            "memory_context": self.run.get("memory_context"),
            "memory_eligibility": memory_eligibility
            or {
                "state": "ineligible",
                "reason": "routine_operation",
                "episode_ref": None,
                "session_refs": [],
                "novelty": "unknown",
                "source_receipts": [],
                "scope_hint": {"system": "librarian"},
                "handling": "off",
                "provider_status": "unknown",
            },
            "git": git,
            "operation": operation,
            "human_edit": human_edit,
            "usage": (self.run.get("host_context") or {}).get("usage"),
            "usage_context": {
                "measurement": (self.run.get("host_context") or {}).get(
                    "usage_measurement"
                )
                or {
                    "source": "not_reported",
                    "assignment_estimate_is_total_provider_usage": False,
                },
                "assignment_budget": (self.run.get("host_context") or {}).get(
                    "context_budget"
                ),
            },
            "model_egress": self.run.get("model_egress"),
        }
        receipt["content_sha256"] = content_sha256(receipt)
        atomic_write_json(receipt_path(self.root, receipt["receipt_id"]), receipt)
        return receipt


def load_receipts(root: Path) -> Dict[str, Dict[str, Any]]:
    receipts: Dict[str, Dict[str, Any]] = {}
    durable_receipts = receipts_root(root)
    if not durable_receipts.exists():
        return receipts
    for path in sorted(durable_receipts.glob("receipt_*.json")):
        receipt = read_json(path)
        receipts[receipt["receipt_id"]] = receipt
    return receipts
