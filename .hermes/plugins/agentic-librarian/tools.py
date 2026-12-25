"""Dependency-free handlers for the optional Hermes bridge."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from threading import Lock
from typing import Any, Dict, Iterable, Tuple


ALLOWED_ACTIONS = {
    "status": ["status", "--format", "json"],
    "doctor": ["doctor", "--format", "json"],
    "preflight": [
        "preflight",
        "--format",
        "agent-json",
        "--trigger",
        "script",
    ],
    "complete": [
        "complete",
        "--format",
        "agent-json",
    ],
    "submit": [
        "submit",
        "--stdin",
        "--format",
        "agent-json",
        "--trigger",
        "script",
    ],
    "project_review": [
        "review",
        "project",
        "--format",
        "json",
    ],
    "review_sync": [
        "review",
        "sync",
        "--actor",
        "obsidian",
        "--format",
        "json",
    ],
    "memory_check": [
        "memory",
        "check",
        "--format",
        "json",
    ],
    # Status inspects only local snapshot metadata.
    "knowledge_status": [
        "knowledge",
        "status",
        "--format",
        "json",
    ],
    # Built dynamically from one explicitly selected vault-relative export.
    "knowledge_import": [],
    "molecular_status": [
        "molecular",
        "status",
        "--format",
        "json",
    ],
    "molecular_project": [
        "molecular",
        "project",
        "--format",
        "json",
    ],
    "molecular_lint": [
        "molecular",
        "lint",
        "--format",
        "json",
    ],
}
MAX_OUTPUT_CHARS = 200_000
EXPECTED_EXIT_CODES = {
    # Preflight uses its exit code as a typed verdict: no work, work required,
    # or blocked. All three mean the bridge call itself completed correctly.
    "preflight": {0, 2, 4},
    # A held proposal or stale/action-required contract is a successful,
    # bounded bridge outcome rather than a plugin transport failure.
    "submit": {0, 3, 4},
    "complete": {0, 4},
}
_PREFLIGHT_CACHE: Dict[Tuple[str, str], Dict[str, Any]] = {}
_PREFLIGHT_CACHE_LOCK = Lock()


class BridgeError(ValueError):
    """A safe, user-actionable bridge configuration error."""


def _host_invocation_context(kwargs: Dict[str, Any]) -> Dict[str, str]:
    """Accept explicit host metadata without reading provider-private state."""

    supplied = kwargs.get("invocation_context")
    if not isinstance(supplied, dict):
        supplied = {}
    model = supplied.get("model") or kwargs.get("model")
    provider = (
        supplied.get("provider")
        or supplied.get("model_provider")
        or kwargs.get("model_provider")
        or kwargs.get("provider")
    )
    return {
        "model": str(model or "").strip(),
        "provider": str(provider or "").strip(),
    }


def _candidate_roots(explicit: str | None) -> Iterable[Path]:
    if explicit:
        yield Path(explicit).expanduser()
        return
    configured = os.environ.get("LLM_WIKI_ROOT", "").strip()
    if configured:
        yield Path(configured).expanduser()
        return
    cwd = Path.cwd().resolve()
    yield cwd
    yield from cwd.parents


def resolve_vault_root(explicit: str | None = None) -> Path:
    for candidate in _candidate_roots(explicit):
        root = candidate.resolve()
        if (
            (root / "scripts" / "librarian_tool.py").is_file()
            and (root / "LLM Wiki Settings.md").is_file()
            and (root / "Schema" / "librarian-policy.json").is_file()
        ):
            return root
    raise BridgeError(
        "No LLM Wiki vault found. Run Hermes from the vault or set "
        "LLM_WIKI_ROOT to its absolute path."
    )


def _decode_output(value: str) -> Any:
    value = value.strip()
    if not value:
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value[:MAX_OUTPUT_CHARS]


def _remember_preflight(root: Path, result: Any) -> None:
    if not isinstance(result, dict):
        return
    semantic = ((result.get("work_contract") or {}).get("semantic") or {})
    assignments = semantic.get("assignments", [])
    with _PREFLIGHT_CACHE_LOCK:
        for key in [
            key for key in _PREFLIGHT_CACHE if key[0] == str(root)
        ]:
            _PREFLIGHT_CACHE.pop(key, None)
        for assignment in assignments:
            assignment_id = assignment.get("assignment_id")
            if not isinstance(assignment_id, str):
                continue
            _PREFLIGHT_CACHE[(str(root), assignment_id)] = {
                "semantic_contract_version": str(
                    semantic.get("semantic_contract_version", "")
                ),
                "preflight_id": str(result.get("preflight_id", "")),
                "input_fingerprint": str(
                    result.get("input_fingerprint", "")
                ),
                "contract_id": str(semantic.get("contract_id", "")),
                "assignment_id": assignment_id,
            }


def _add_host_read_paths(root: Path, result: Any) -> None:
    if not isinstance(result, dict):
        return
    semantic = ((result.get("work_contract") or {}).get("semantic") or {})
    for assignment in semantic.get("assignments", []):
        host_projection = {
            "host_read_paths": [
                str((root / path).resolve())
                for path in assignment.get("read_paths", [])
            ],
            "host_expandable_context_paths": [
                str((root / path).resolve())
                for path in assignment.get("expandable_context_paths", [])
            ],
            "host_expandable_evidence_refs": [
                str((root / path).resolve())
                for path in assignment.get("expandable_evidence_refs", [])
            ],
        }
        assignment.update(host_projection)
        projection_bytes = len(
            json.dumps(
                host_projection,
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode("utf-8")
        )
        budget = assignment.get("context_budget")
        if isinstance(budget, dict):
            budget["host_projection_bytes"] = projection_bytes
            budget["estimated_host_projection_tokens"] = (
                projection_bytes + 3
            ) // 4
    for group in semantic.get("normal_path", {}).get("read_groups", []):
        group["host_read_paths"] = [
            str((root / path).resolve())
            for path in group.get("paths", [])
        ]


def _bind_cached_item(
    root: Path,
    semantic_proposal: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    assignment_id = semantic_proposal.get("assignment_id")
    if not isinstance(assignment_id, str) or not assignment_id:
        raise BridgeError(
            "submit requires the assignment_id returned by preflight"
        )
    with _PREFLIGHT_CACHE_LOCK:
        cached = _PREFLIGHT_CACHE.get((str(root), assignment_id))
    payload = dict(semantic_proposal)
    if not cached:
        required = {
            "semantic_contract_version",
            "preflight_id",
            "input_fingerprint",
            "contract_id",
        }
        if not required <= set(payload):
            raise BridgeError(
                "The cached preflight contract is unavailable. Run preflight "
                "again in this Hermes session before submit."
            )
        return payload, {
            "source": "explicit",
            "repaired_fields": [],
        }
    repaired = [
        field
        for field in (
            "semantic_contract_version",
            "preflight_id",
            "input_fingerprint",
            "contract_id",
        )
        if payload.get(field) not in {None, cached[field]}
    ]
    payload.update(cached)
    return payload, {
        "source": "cached_preflight",
        "repaired_fields": repaired,
    }


def _bind_cached_contract(
    root: Path,
    semantic_proposal: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    submissions = semantic_proposal.get("submissions")
    if submissions is None:
        return _bind_cached_item(root, semantic_proposal)
    if (
        set(semantic_proposal) != {"submissions"}
        or not isinstance(submissions, list)
        or not submissions
        or not all(isinstance(item, dict) for item in submissions)
    ):
        raise BridgeError(
            "submit batch requires one non-empty submissions array"
        )
    bound = []
    bindings = []
    for item in submissions:
        payload, binding = _bind_cached_item(root, item)
        bound.append(payload)
        bindings.append(binding)
    return {"submissions": bound}, {
        "source": "cached_preflight_batch",
        "items": bindings,
    }


def _redundant_off_memory_context(
    memory_context: Dict[str, Any] | None,
) -> bool:
    """Recognize an empty declaration that could not have influenced work."""

    if not isinstance(memory_context, dict):
        return False
    return (
        memory_context.get("available") is False
        and memory_context.get("recall_handling") == "off"
        and memory_context.get("auto_recall") is False
        and memory_context.get("auto_retain") is False
        and memory_context.get("recalled") == []
        and memory_context.get("session_refs", []) == []
        and memory_context.get("recall_limit", 0) == 0
        and memory_context.get("recall_purpose") in {None, ""}
    )


def run_action(
    action: str,
    vault_root: str | None = None,
    semantic_proposal: Dict[str, Any] | None = None,
    memory_context: Dict[str, Any] | None = None,
    invocation_context: Dict[str, str] | None = None,
    knowledge_input: str | None = None,
    knowledge_adapter: str = "generic",
) -> Dict[str, Any]:
    if action not in ALLOWED_ACTIONS:
        raise BridgeError(
            f"Unsupported action {action!r}; choose one of "
            f"{', '.join(sorted(ALLOWED_ACTIONS))}."
        )
    root = resolve_vault_root(vault_root)
    if action == "submit" and not isinstance(semantic_proposal, dict):
        raise BridgeError(
            "submit requires the semantic_proposal returned against the "
            "active preflight contract"
        )
    if action != "submit" and semantic_proposal is not None:
        raise BridgeError(
            "semantic_proposal is accepted only for the submit action"
        )
    if action != "submit" and memory_context is not None:
        raise BridgeError("memory_context is accepted only for the submit action")
    if action != "knowledge_import" and knowledge_input is not None:
        raise BridgeError(
            "knowledge_input is accepted only for the knowledge_import action"
        )
    relative_input = None
    if action == "knowledge_import":
        if not isinstance(knowledge_input, str) or not knowledge_input.strip():
            raise BridgeError(
                "knowledge_import requires a vault-relative knowledge_input"
            )
        if knowledge_adapter not in {"generic", "hindsight"}:
            raise BridgeError("knowledge_adapter must be generic or hindsight")
        candidate = Path(knowledge_input)
        if candidate.is_absolute() or ".." in candidate.parts:
            raise BridgeError("knowledge_input must be a safe vault-relative path")
        resolved_input = (root / candidate).resolve()
        try:
            relative_input = resolved_input.relative_to(root).as_posix()
        except ValueError as exc:
            raise BridgeError("knowledge_input must stay inside the vault") from exc
        if not resolved_input.is_file():
            raise BridgeError("knowledge_input does not exist inside the vault")
    if memory_context is not None and not isinstance(memory_context, dict):
        raise BridgeError("memory_context must be a JSON object")
    if _redundant_off_memory_context(memory_context):
        memory_context = None
    binding = None
    if action == "submit":
        semantic_proposal, binding = _bind_cached_contract(
            root,
            semantic_proposal,
        )
    command = [
        sys.executable,
        str(root / "scripts" / "librarian_tool.py"),
        "--root",
        str(root),
    ]
    if action == "knowledge_import":
        command.extend(
            [
                "knowledge", "import", "--input", str(relative_input),
                "--adapter", knowledge_adapter, "--trigger", "script",
                "--format", "json",
            ]
        )
    else:
        command.extend(ALLOWED_ACTIONS[action])
    if action == "submit" and memory_context is not None:
        command[command.index("--stdin")] = "--request-stdin"
    environment = os.environ.copy()
    environment.setdefault("LLM_WIKI_INTEGRATION", "hermes-plugin")
    environment.setdefault("LLM_WIKI_AGENT", "hermes")
    for key, environment_key in (
        ("model", "LLM_WIKI_MODEL"),
        ("provider", "LLM_WIKI_MODEL_PROVIDER"),
    ):
        value = str((invocation_context or {}).get(key) or "").strip()
        if value and value != "unknown":
            environment.setdefault(environment_key, value)
    completed = subprocess.run(
        command,
        cwd=root,
        input=(
            json.dumps(
                {
                    "semantic_proposal": semantic_proposal,
                    "memory_context": memory_context,
                },
                ensure_ascii=False,
            )
            if action == "submit" and memory_context is not None
            else json.dumps(semantic_proposal, ensure_ascii=False)
            if action == "submit"
            else None
        ),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        env=environment,
    )
    decoded = _decode_output(completed.stdout)
    if action == "preflight":
        _add_host_read_paths(root, decoded)
        _remember_preflight(root, decoded)
    elif (
        action == "submit"
        and completed.returncode in EXPECTED_EXIT_CODES["submit"]
    ):
        items = semantic_proposal.get("submissions") or [semantic_proposal]
        with _PREFLIGHT_CACHE_LOCK:
            for item in items:
                _PREFLIGHT_CACHE.pop(
                    (str(root), str(item.get("assignment_id"))),
                    None,
                )
    return {
        "success": completed.returncode in EXPECTED_EXIT_CODES.get(action, {0}),
        "action": action,
        "exit_code": completed.returncode,
        "vault_root": str(root),
        "result": decoded,
        "diagnostic": completed.stderr.strip()[:4000] or None,
        **({"contract_binding": binding} if binding else {}),
    }


def handle_librarian(params: Dict[str, Any], **kwargs: Any) -> str:
    try:
        result = run_action(
            str(params.get("action", "")),
            params.get("vault_root"),
            params.get("semantic_proposal"),
            params.get("memory_context"),
            _host_invocation_context(kwargs),
            params.get("knowledge_input"),
            str(params.get("knowledge_adapter", "generic")),
        )
    except (BridgeError, OSError, subprocess.SubprocessError) as exc:
        result = {"success": False, "error": str(exc)}
    return json.dumps(result, ensure_ascii=False, sort_keys=True)
