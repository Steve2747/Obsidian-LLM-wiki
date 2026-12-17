from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, Optional

from .paths import memory_readiness_path
from .runs import utc_now
from .settings import load_effective_policy
from .storage import atomic_write_json, read_json


READINESS_STATUSES = {
    "off",
    "configured",
    "connected",
    "degraded",
    "unavailable",
    "not_live_testable",
}
READ_ONLY_CAPABILITIES = {
    "none",
    "http_get",
    "native_status",
    "local_open",
}
DECLARATION_KEYS = {
    "provider",
    "configured",
    "available",
    "live",
    "live_supported",
    "checked_at",
    "check_scope",
    "capability",
    "latency_ms",
    "declared_capabilities",
    "message",
}
FORBIDDEN_WORDS = {
    "token",
    "secret",
    "credential",
    "password",
    "command",
    "endpoint",
    "url",
    "response",
    "body",
    "memory",
    "bank",
    "recall",
    "retain",
}


class MemoryReadinessError(ValueError):
    pass


def _short_text(value: Any, limit: int) -> str:
    return " ".join(str(value).split())[:limit]


def _validate_declaration(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise MemoryReadinessError(
            "memory readiness declaration must be an object"
        )
    unknown = sorted(set(payload) - DECLARATION_KEYS)
    if unknown:
        raise MemoryReadinessError(
            "unsupported readiness fields: " + ", ".join(unknown)
        )
    for key in payload:
        lowered = key.lower()
        if any(word in lowered for word in FORBIDDEN_WORDS):
            raise MemoryReadinessError(
                f"readiness declarations cannot contain {key}"
            )
    provider = payload.get("provider")
    if not isinstance(provider, str) or not provider.strip():
        raise MemoryReadinessError("provider is required")
    for key in (
        "configured",
        "available",
        "live_supported",
    ):
        if not isinstance(payload.get(key), bool):
            raise MemoryReadinessError(f"{key} must be boolean")
    if payload.get("live") not in {True, False, None}:
        raise MemoryReadinessError("live must be true, false, or null")
    capability = payload.get("capability", "none")
    if capability not in READ_ONLY_CAPABILITIES:
        raise MemoryReadinessError(
            "capability must be a declared read-only check"
        )
    latency = payload.get("latency_ms")
    if (
        latency is not None
        and (
            not isinstance(latency, int)
            or isinstance(latency, bool)
            or latency < 0
            or latency > 600_000
        )
    ):
        raise MemoryReadinessError(
            "latency_ms must be between 0 and 600000"
        )
    capabilities = payload.get("declared_capabilities", [])
    if (
        not isinstance(capabilities, list)
        or not all(isinstance(item, str) for item in capabilities)
        or len(capabilities) > 20
    ):
        raise MemoryReadinessError(
            "declared_capabilities must be a short string array"
        )
    return {
        "provider": _short_text(provider, 128),
        "configured": payload["configured"],
        "available": payload["available"],
        "live": payload.get("live"),
        "live_supported": payload["live_supported"],
        "checked_at": _short_text(
            payload.get("checked_at") or utc_now(),
            64,
        ),
        "check_scope": _short_text(
            payload.get("check_scope") or "host declaration",
            160,
        ),
        "capability": capability,
        "latency_ms": latency,
        "declared_capabilities": [
            _short_text(item, 64) for item in capabilities
        ],
        "message": _short_text(
            payload.get("message") or "",
            300,
        ),
    }


def _evaluate(declaration: Dict[str, Any]) -> Dict[str, Any]:
    if not declaration["configured"] or not declaration["available"]:
        status = "unavailable"
    elif declaration["live_supported"]:
        status = (
            "connected"
            if declaration["live"] is True
            else "degraded"
            if declaration["live"] is False
            else "not_live_testable"
        )
    elif declaration["capability"] == "none":
        status = "not_live_testable"
    else:
        status = "configured"
    message = declaration["message"]
    if not message:
        message = {
            "connected": "The declared read-only live check succeeded.",
            "degraded": "The declared read-only live check failed.",
            "configured": (
                "The provider is configured; no live network check "
                "was claimed."
            ),
            "unavailable": (
                "The provider configuration or local dependency is "
                "unavailable."
            ),
            "not_live_testable": (
                "The provider is usable, but no safe live check was "
                "declared."
            ),
        }[status]
    return {
        "provider": declaration["provider"],
        "status": status,
        "checked_at": declaration["checked_at"],
        "check_scope": declaration["check_scope"],
        "capability": declaration["capability"],
        "latency_ms": declaration["latency_ms"],
        "declared_capabilities": declaration[
            "declared_capabilities"
        ],
        "message": message,
        "cached": False,
    }


def record_memory_readiness(
    root: Path,
    declaration: Dict[str, Any],
) -> Dict[str, Any]:
    policy = load_effective_policy(root)
    if not policy.get("memory", {}).get("enabled"):
        return off_memory_readiness()
    result = _evaluate(_validate_declaration(declaration))
    atomic_write_json(memory_readiness_path(root), result)
    return result


def off_memory_readiness() -> Dict[str, Any]:
    return {
        "provider": None,
        "status": "off",
        "checked_at": utc_now(),
        "check_scope": "settings only",
        "capability": "none",
        "latency_ms": None,
        "declared_capabilities": [],
        "message": (
            "Optional librarian memory is off; no provider check ran."
        ),
        "cached": False,
    }


def memory_readiness(root: Path) -> Dict[str, Any]:
    policy = load_effective_policy(root)
    if not policy.get("memory", {}).get("enabled"):
        return off_memory_readiness()
    cached = read_json(memory_readiness_path(root))
    if cached:
        result = deepcopy(cached)
        result["cached"] = True
        return result
    return {
        "provider": None,
        "status": "not_live_testable",
        "checked_at": utc_now(),
        "check_scope": "librarian settings only",
        "capability": "none",
        "latency_ms": None,
        "declared_capabilities": [],
        "message": (
            "Memory participation is enabled, but the active host has "
            "not supplied a safe readiness result."
        ),
        "cached": False,
    }
