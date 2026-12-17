"""Bounded, read-only Knowledge Adviser context in the existing CLI advice surface.

No provider call, memory write, note mutation, relationship or Review operation.
Supplied paths remain subject to the shared action-time access evaluator.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
from typing import Any

from .frontmatter import parse_frontmatter
from .knowledge_systems import evaluate_note_access
from .settings import load_effective_policy
from .locations import knowledge_path

REQUESTS = {"sources": "Find relevant sources", "claim": "Help me examine this claim"}


def prepare_advice(root: Path, *, request: str, question: str, paths: list[str],
                   processing: str = "model", memory_egress: bool = False,
                   effective_policy: dict | None = None) -> dict[str, Any]:
    if request not in REQUESTS or processing not in {"local", "model"}:
        raise ValueError("Choose a supported adviser request and processing boundary")
    if not isinstance(question, str) or not question.strip() or len(question) > 2000:
        raise ValueError("Supply a question or claim of 1–2000 characters")
    if not isinstance(paths, list) or len(paths) > 8:
        raise ValueError("Select at most eight explicit source/context paths")
    effective = effective_policy or load_effective_policy(root)
    if not effective.get("knowledge_systems_configuration", {}).get("valid", True):
        raise ValueError("Resolve the Library access configuration before advice")
    policy = effective["knowledge_systems"]
    privacy = effective.get("privacy", {})
    used, unavailable = [], []
    words = set(re.findall(r"[A-Za-z]{3,}", question.casefold())) - {"the", "and", "for", "this", "that", "with", "does", "what"}
    for path in dict.fromkeys(paths):
        # Check every boundary before reading the body. No backlink following.
        intents = ["local_read", "advice"] + (["model"] if processing == "model" else [])
        denied = None
        for intent in intents:
            decision = evaluate_note_access(root, policy, path, intent,
                context={"external_model_processing": privacy.get("external_model_processing", "forbid")})
            if not decision["allow"]:
                denied = decision
                break
        if denied:
            unavailable.append({"path": path, "reason_codes": denied["reason_codes"]})
            continue
        target = knowledge_path(root, path)
        if target.suffix.lower() != ".md" or target.stat().st_size > 200_000:
            unavailable.append({"path": path, "reason_codes": ["ADVISER_SOURCE_UNSUPPORTED_OR_TOO_LARGE"]})
            continue
        raw = target.read_bytes()
        text = raw.decode("utf-8")
        metadata, _ = parse_frontmatter(text)
        lines = text.splitlines()
        body_start = next((i + 1 for i, line in enumerate(lines[1:], 1) if line == "---"), 0) if lines and lines[0] == "---" else 0
        matches = [(len(words & set(re.findall(r"[A-Za-z]{3,}", line.casefold()))), i, line)
                   for i, line in enumerate(lines[body_start:], body_start + 1)
                   if line.strip() and not line.startswith(("#", "```", "<!--"))]
        matches = sorted(matches, key=lambda v: (-v[0], v[1]))[:3]
        relevant = [v for v in matches if v[0] > 0]
        if not relevant:
            unavailable.append({"path": path, "reason_codes": ["ADVISER_NO_MATCHING_PASSAGE"]})
            continue
        used.append({"path": path, "sha256": hashlib.sha256(raw).hexdigest(),
                     "kind": "Wiki summary" if path.startswith("Wiki/") else "Selected note; provenance not independently verified",
                     "reference": metadata.get("Reference"),
                     "passages": [{"line": i, "text": line[:600], "truncated": len(line) > 600} for _, i, line in sorted(relevant, key=lambda v:v[1])],
                     "original_source_checked": False})
    # Memory is an independent, explicit boundary. Nothing is sent or retained.
    memory_permission = (effective.get("memory", {}).get("enabled") is True
                         and privacy.get("memory_text_egress") == "allow")
    result = {"role": "Knowledge Adviser", "request": REQUESTS[request], "question": question.strip(),
              "status": "context_available" if used else "insufficient_evidence", "processing": processing,
              "consulted": used, "unavailable": unavailable,
              "questions": (["Which original source supports this, and where?", "What does it establish, and what remains an inference?"]
                            if request == "sources" else
                            ["Which passage supports or challenges the claim?", "What counterexample or missing evidence could change your view?"]),
              "limits": "These are selected passages, not a verified personal conclusion. Original references were not fetched; the human writes the interpretation.",
              "model_calls": 0, "memory": {"requested": memory_egress, "configured_text_permission": memory_permission,
                  "allowed": False, "sent": False, "reason": "Adviser note text has no qualified memory-export contract; use the existing reviewed operational memory workflow"},
              "mutations": []}
    return result
