from __future__ import annotations

from collections import OrderedDict
import re
from typing import Any, Mapping, Optional, Tuple


def _strip_quotes(value: str) -> Any:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    if value == "[]":
        return []
    if value.isdigit():
        return int(value)
    return value


def parse_frontmatter(text: str) -> Tuple[OrderedDict, str]:
    """Parse the small YAML subset used by shipped Markdown contracts.

    The deterministic core intentionally avoids a YAML dependency. Nested
    mappings are ignored here; schemas and dedicated JSON contracts remain the
    authority for machine-controlled state.
    """

    if not text.startswith(("---\n", "---\r\n")):
        return OrderedDict(), text
    lines = text.splitlines()
    try:
        end = lines[1:].index("---") + 1
    except ValueError:
        return OrderedDict(), text
    data = OrderedDict()
    key: Optional[str] = None
    for line in lines[1:end]:
        if not line.strip():
            continue
        if line.startswith("  - ") and key:
            data.setdefault(key, []).append(_strip_quotes(line[4:]))
            continue
        if line.startswith("  ") and key:
            continue
        if ":" not in line:
            key = None
            continue
        key, raw = line.split(":", 1)
        key = key.strip()
        raw = raw.strip()
        data[key] = [] if raw == "" else _strip_quotes(raw)
    body = "\n".join(lines[end + 1 :]).lstrip("\n")
    return data, body


def frontmatter_structure_issues(text: str) -> list[str]:
    """Detect ambiguous constructs outside the supported YAML subset."""
    if not text.startswith(("---\n", "---\r\n")):
        return ["frontmatter is missing"]
    lines = text.splitlines()
    try:
        end = lines[1:].index("---") + 1
    except ValueError:
        return ["frontmatter is not closed"]
    issues = []
    for index in range(1, end):
        line = lines[index]
        if line.startswith((" ", "\t")) or ":" not in line:
            continue
        key, raw = line.split(":", 1)
        if raw.strip() != "[]":
            continue
        child = index + 1
        while child < end and (
            not lines[child].strip()
            or lines[child].startswith((" ", "\t"))
        ):
            if lines[child].lstrip().startswith("- "):
                issues.append(
                    f"{key.strip()} cannot declare [] and nested list items"
                )
                break
            child += 1
    return issues


def replace_frontmatter_scalar(text: str, key: str, value: str) -> str:
    """Replace one top-level scalar without reformatting the note."""

    if not text.startswith(("---\n", "---\r\n")):
        return text
    newline = "\r\n" if text.startswith("---\r\n") else "\n"
    marker = newline + "---" + newline
    closing = text.find(marker, 4)
    if closing < 0:
        return text
    frontmatter = text[: closing + len(newline)]
    pattern = re.compile(
        rf"^{re.escape(key)}:\s*[^\r\n]*(?P<carriage>\r?)$",
        re.MULTILINE,
    )
    if not pattern.search(frontmatter):
        return text
    replaced = pattern.sub(
        lambda match: f"{key}: {value}{match.group('carriage')}",
        frontmatter,
        count=1,
    )
    return replaced + text[closing + len(newline) :]


class FrontmatterPatchError(ValueError):
    pass


def add_missing_frontmatter_scalars(
    text: str,
    additions: Mapping[str, str],
) -> str:
    """Append explicitly named missing scalar properties without reformatting.

    This intentionally is *not* a general YAML editor.  It accepts only a
    closed, unambiguous top-level frontmatter block and appends scalar values
    immediately before its closing marker.  Existing fields, nested lists,
    property order, line endings, and all Markdown body bytes are preserved.
    """

    if not isinstance(additions, Mapping) or not additions:
        raise FrontmatterPatchError("frontmatter additions must be non-empty")
    if any(
        not isinstance(key, str)
        or not key.strip()
        or ":" in key
        or "\n" in key
        or "\r" in key
        or not isinstance(value, str)
        or "\n" in value
        or "\r" in value
        for key, value in additions.items()
    ):
        raise FrontmatterPatchError(
            "frontmatter additions must be single-line scalar fields"
        )
    issues = frontmatter_structure_issues(text)
    if issues:
        raise FrontmatterPatchError("; ".join(issues))
    newline = "\r\n" if text.startswith("---\r\n") else "\n"
    marker = newline + "---" + newline
    closing = text.find(marker, 4)
    if closing < 0:
        raise FrontmatterPatchError("frontmatter is not closed")
    frontmatter = text[: closing + len(newline)]
    existing, _ = parse_frontmatter(text)
    requested = {key.strip(): value for key, value in additions.items()}
    present = sorted(set(requested) & set(existing))
    if present:
        raise FrontmatterPatchError(
            "frontmatter property is already present: " + ", ".join(present)
        )
    appended = "".join(
        f"{key}: {requested[key]}{newline}" for key in sorted(requested)
    )
    return frontmatter + appended + text[closing + len(newline) :]
