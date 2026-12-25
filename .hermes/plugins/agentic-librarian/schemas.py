"""Compact Hermes transport schemas for the Agentic Librarian bridge.

The active preflight assignment is the task-specific semantic contract.  The
tool schema therefore validates only the transport envelope; the deterministic
core validates the full canonical proposal schema on submit.  Repeating the
entire canonical schema in every model request wasted context without adding
authority or safety.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Dict


ROOT = Path(__file__).resolve().parents[3]


def _inline_local_refs(value: Any, definitions: Dict[str, Any]) -> Any:
    if isinstance(value, list):
        return [_inline_local_refs(item, definitions) for item in value]
    if not isinstance(value, dict):
        return value
    reference = value.get("$ref")
    if isinstance(reference, str) and reference.startswith("#/$defs/"):
        name = reference.rsplit("/", 1)[-1]
        return _inline_local_refs(copy.deepcopy(definitions[name]), definitions)
    return {
        key: _inline_local_refs(item, definitions)
        for key, item in value.items()
    }
def _canonical_schema(filename: str) -> Dict[str, Any]:
    path = ROOT / "Schema" / filename
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload = _inline_local_refs(payload, payload.get("$defs", {}))
    for key in ("$schema", "$id", "$defs", "title"):
        payload.pop(key, None)
    return payload


SEMANTIC_ITEM = {
    "type": "object",
    "description": (
        "One bounded result filled from the active assignment's semantic_stub "
        "and compact response contract. The bridge binds opaque IDs; the core "
        "performs canonical schema, path, evidence, and hash validation."
    ),
    "properties": {
        "assignment_id": {"type": "string"},
    },
    "required": ["assignment_id"],
    "additionalProperties": True,
}
MEMORY_CONTEXT = _canonical_schema("librarian-memory-context.schema.json")
MEMORY_CONTEXT["description"] = (
    "Optional provider-neutral, body-free recall declaration for submit. "
    "Include only bounded references, digests, lesson hashes, and influence; "
    "never credentials or provider response bodies. Omit it when memory is off."
)


LLM_WIKI_LIBRARIAN = {
    "name": "llm_wiki_librarian",
    "description": (
        "Call the deterministic Agentic Librarian core. Run preflight before "
        "semantic work, read only assigned paths, then submit one bounded "
        "semantic result or batch. The core owns policy, Review, mutation, "
        "provenance, receipts, and recovery."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": [
                    "status",
                    "doctor",
                    "preflight",
                    "complete",
                    "submit",
                    "project_review",
                    "review_sync",
                    "memory_check",
                    "knowledge_status",
                    "knowledge_import",
                    "molecular_status",
                    "molecular_project",
                    "molecular_lint",
                ],
                "description": "The allowlisted deterministic operation.",
            },
            "vault_root": {
                "type": "string",
                "description": (
                    "Optional absolute vault path. Prefer LLM_WIKI_ROOT or "
                    "the active workspace."
                ),
            },
            "semantic_proposal": {
                "description": (
                    "For submit only. Use submissions for several assignments "
                    "from the same unchanged preflight."
                ),
                "oneOf": [
                    SEMANTIC_ITEM,
                    {
                        "type": "object",
                        "properties": {
                            "submissions": {
                                "type": "array",
                                "minItems": 1,
                                "items": SEMANTIC_ITEM,
                            }
                        },
                        "required": ["submissions"],
                        "additionalProperties": False,
                    },
                ],
            },
            "memory_context": MEMORY_CONTEXT,
            "knowledge_input": {
                "type": "string",
                "description": (
                    "For knowledge_import only: one vault-relative exported "
                    "JSON file. The bridge never fetches provider data."
                ),
            },
            "knowledge_adapter": {
                "type": "string",
                "enum": ["generic", "hindsight"],
                "default": "generic",
            },
        },
        "required": ["action"],
        "allOf": [
            {
                "if": {"properties": {"action": {"const": "submit"}}},
                "then": {"required": ["semantic_proposal"]},
            },
            {
                "if": {
                    "properties": {"action": {"const": "knowledge_import"}}
                },
                "then": {"required": ["knowledge_input"]},
            },
        ],
        "additionalProperties": False,
    },
}
