"""Small explicit validators used at protocol trust boundaries."""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Any, Iterable, Mapping, Optional, Sequence, Set

from packaging.version import InvalidVersion, Version

from .errors import ContractError

ID_RE = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
VERSION_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-[0-9A-Za-z.-]+)?$")


def require_mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise ContractError("%s must be an object" % name)
    return value


def require_list(value: Any, name: str) -> Sequence[Any]:
    if not isinstance(value, list):
        raise ContractError("%s must be an array" % name)
    return value


def require_exact_keys(
    value: Mapping[str, Any], required: Iterable[str], optional: Iterable[str] = ()
) -> None:
    required_set = set(required)
    allowed = required_set | set(optional)
    missing = required_set - set(value)
    extra = set(value) - allowed
    if missing:
        raise ContractError("missing fields: %s" % ", ".join(sorted(missing)))
    if extra:
        raise ContractError("unexpected fields: %s" % ", ".join(sorted(extra)))


def require_text(value: Any, name: str, *, maximum: int = 1024) -> str:
    if not isinstance(value, str) or not value or len(value) > maximum:
        raise ContractError("%s must be non-empty text up to %d characters" % (name, maximum))
    return value


def require_id(value: Any, name: str) -> str:
    text = require_text(value, name, maximum=80)
    if not ID_RE.fullmatch(text):
        raise ContractError("%s is not a portable identifier" % name)
    return text


def require_version(value: Any, name: str) -> str:
    text = require_text(value, name, maximum=80)
    if not VERSION_RE.fullmatch(text):
        raise ContractError("%s is not a valid product version" % name)
    try:
        Version(text)
    except InvalidVersion as exc:
        raise ContractError("%s is not a valid product version" % name) from exc
    return text


def require_sha256(value: Any, name: str) -> str:
    text = require_text(value, name, maximum=64)
    if not SHA256_RE.fullmatch(text):
        raise ContractError("%s must be a lowercase SHA-256 digest" % name)
    return text


def require_int(value: Any, name: str, *, minimum: int = 0, maximum: Optional[int] = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ContractError("%s must be an integer of at least %d" % (name, minimum))
    if maximum is not None and value > maximum:
        raise ContractError("%s exceeds %d" % (name, maximum))
    return value


def parse_time(value: Any, name: str) -> datetime:
    text = require_text(value, name, maximum=40)
    if not text.endswith("Z"):
        raise ContractError("%s must be an RFC 3339 UTC timestamp ending in Z" % name)
    try:
        parsed = datetime.fromisoformat(text[:-1] + "+00:00")
    except ValueError as exc:
        raise ContractError("%s is not a valid RFC 3339 timestamp" % name) from exc
    if parsed.tzinfo is None:
        raise ContractError("%s must contain a timezone" % name)
    return parsed.astimezone(timezone.utc)


def format_time(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def require_safe_relative_path(value: Any, name: str = "path") -> str:
    text = require_text(value, name, maximum=1024)
    if "\\" in text or "\x00" in text or text.startswith("/"):
        raise ContractError("%s is not a safe portable relative path" % name)
    path = PurePosixPath(text)
    if any(part in ("", ".", "..") for part in path.parts) or str(path) != text:
        raise ContractError("%s is not a normalized relative path" % name)
    if unicodedata.normalize("NFC", text) != text:
        raise ContractError("%s must use NFC Unicode normalization" % name)
    reserved = {"CON", "PRN", "AUX", "NUL"}
    reserved.update("COM%d" % number for number in range(1, 10))
    reserved.update("LPT%d" % number for number in range(1, 10))
    for part in path.parts:
        if ":" in part or part.endswith((" ", ".")):
            raise ContractError("%s is not portable across supported systems" % name)
        stem = part.split(".", 1)[0].upper()
        if stem in reserved:
            raise ContractError("%s uses a reserved system name" % name)
    return text


def require_unique(values: Sequence[str], name: str) -> None:
    seen: Set[str] = set()
    for value in values:
        if value in seen:
            raise ContractError("duplicate %s: %s" % (name, value))
        seen.add(value)
