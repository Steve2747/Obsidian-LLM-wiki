"""WRB Canonical JSON v1 and strict JSON parsing."""

from __future__ import annotations

import json
from typing import Any, Iterable, Tuple

from .errors import ContractError


def _reject_float(_: str) -> None:
    raise ContractError("floating-point JSON values are forbidden")


def _reject_constant(value: str) -> None:
    raise ContractError("non-finite JSON value is forbidden: %s" % value)


def _unique_object(pairs: Iterable[Tuple[str, Any]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ContractError("duplicate JSON object key: %s" % key)
        result[key] = value
    return result


def _validate_value(value: Any, path: str = "$") -> None:
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        raise ContractError("floating-point value is forbidden at %s" % path)
    if isinstance(value, list):
        for index, child in enumerate(value):
            _validate_value(child, "%s[%d]" % (path, index))
        return
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str):
                raise ContractError("object key is not a string at %s" % path)
            _validate_value(child, "%s.%s" % (path, key))
        return
    raise ContractError("unsupported JSON value at %s: %s" % (path, type(value).__name__))


def canonical_json_bytes(value: Any) -> bytes:
    """Serialize a value using the portable WRB Canonical JSON v1 profile."""

    _validate_value(value)
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def load_json_bytes(data: bytes, *, max_bytes: int = 1024 * 1024) -> Any:
    """Parse strict UTF-8 JSON while rejecting duplicates and numeric ambiguity."""

    if len(data) > max_bytes:
        raise ContractError("JSON exceeds the %d-byte limit" % max_bytes)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ContractError("JSON is not valid UTF-8") from exc
    try:
        value = json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_float=_reject_float,
            parse_constant=_reject_constant,
        )
    except ContractError:
        raise
    except (ValueError, TypeError) as exc:
        raise ContractError("invalid JSON: %s" % exc) from exc
    _validate_value(value)
    return value
