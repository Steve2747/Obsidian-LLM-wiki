"""Strict, dependency-free YAML subset for Review comparison.

Unlike the legacy metadata reader, this reader retains every mapping/list value,
including nested provenance. It never executes YAML tags, resolves aliases or
accepts duplicate keys. Unsupported YAML stays an explicit local Review error;
it is never considered formatting-equivalent or silently discarded.
"""
from __future__ import annotations

import json
import re
from typing import Any


class ReviewFrontmatterError(ValueError):
    pass


def _comment_free(value: str) -> str:
    quote = None
    escaped = False
    for index, char in enumerate(value):
        if escaped:
            escaped = False
        elif quote == '"' and char == '\\':
            escaped = True
        elif quote:
            if char == quote:
                quote = None
        elif char in "\"'":
            quote = char
        elif char == '#' and (index == 0 or value[index - 1].isspace()):
            return value[:index].rstrip()
    return value.rstrip()


def _flow_parts(value: str) -> list[str]:
    parts, start, stack, quote, escaped = [], 0, [], None, False
    for index, char in enumerate(value):
        if escaped:
            escaped = False
        elif quote == '"' and char == '\\':
            escaped = True
        elif quote:
            if char == quote:
                quote = None
        elif char in "\"'":
            quote = char
        elif char in '[{':
            stack.append(char)
        elif char in ']}':
            if not stack or stack.pop() != {']': '[', '}': '{'}[char]:
                raise ReviewFrontmatterError('mismatched flow delimiter')
        elif char == ',' and not stack:
            parts.append(value[start:index].strip())
            start = index + 1
    if stack or quote:
        raise ReviewFrontmatterError('unclosed flow value')
    parts.append(value[start:].strip())
    if not value.strip():
        return []
    if any(not part for part in parts):
        raise ReviewFrontmatterError('empty flow item is ambiguous')
    return parts


def _mapping_item(value: str) -> tuple[str, str]:
    # Contract/property names are simple strings; quoted names are supported.
    match = re.match(r'''^("(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[A-Za-z_][A-Za-z0-9_.-]*)\s*:(?:\s+|$)(.*)$''', value)
    if not match:
        raise ReviewFrontmatterError('unsupported or ambiguous YAML mapping')
    key = _scalar(match.group(1))
    if not isinstance(key, str):
        raise ReviewFrontmatterError('YAML keys must be strings')
    return key, match.group(2).strip()


def _scalar(value: str) -> Any:
    value = _comment_free(value).strip()
    if not value or value in {'null', 'Null', 'NULL', '~'}:
        return None
    if value.startswith('"'):
        try:
            return json.loads(value)
        except ValueError as exc:
            raise ReviewFrontmatterError('invalid quoted YAML value') from exc
    if value.startswith("'"):
        if not re.fullmatch(r"'(?:[^']|'')*'", value):
            raise ReviewFrontmatterError('unclosed quoted YAML value')
        return value[1:-1].replace("''", "'")
    if value.startswith('['):
        if not value.endswith(']'):
            raise ReviewFrontmatterError('unclosed YAML sequence')
        return [_scalar(part) for part in _flow_parts(value[1:-1])]
    if value.startswith('{'):
        if not value.endswith('}'):
            raise ReviewFrontmatterError('unclosed YAML mapping')
        result = {}
        for part in _flow_parts(value[1:-1]):
            key, raw = _mapping_item(part)
            if key in result:
                raise ReviewFrontmatterError(f'duplicate YAML key: {key}')
            result[key] = _scalar(raw)
        return result
    if value.lower() in {'true', 'false'}:
        return value.lower() == 'true'
    if re.fullmatch(r'-?(?:0|[1-9][0-9]*)', value):
        return int(value)
    if re.fullmatch(r'-?(?:0|[1-9][0-9]*)\.[0-9]+', value):
        return float(value)
    if value.lower() in {'yes', 'no', 'on', 'off'} or re.fullmatch(r'[-+]?(?:[0-9][0-9_]*(?:\.[0-9_]*)?|\.[0-9_]+)(?:[eE][-+]?[0-9_]+)?', value) or re.fullmatch(r'[-+]?(?:0[xXoObB][0-9a-fA-F]+|\.[iI][nN][fF]|\.[nN][aA][nN]|[0-9]+(?::[0-9]+)+)', value):
        raise ReviewFrontmatterError('unsupported numeric YAML form; quote string values')
    if any(char in value for char in '[]{},'):
        raise ReviewFrontmatterError('unquoted flow delimiters are unsupported; quote string values')
    if value[0] in '&*!|>%' or re.search(r':\s|\s[&*!]', value):
        raise ReviewFrontmatterError('unsupported YAML feature; preserve the note and use source mode')
    return value


def frontmatter_parts(text: str) -> tuple[list[str], str]:
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip('\r\n') != '---':
        raise ReviewFrontmatterError('frontmatter is missing')
    end = next((i for i in range(1, len(lines)) if lines[i].rstrip('\r\n') == '---'), None)
    if end is None:
        raise ReviewFrontmatterError('frontmatter is not closed')
    return lines[1:end], ''.join(lines[end + 1:])


def parse_review_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    lines, body = frontmatter_parts(text)
    tokens = []
    for line in lines:
        if '\t' in line[:len(line) - len(line.lstrip())]:
            raise ReviewFrontmatterError('tabs are not allowed in YAML indentation')
        value = _comment_free(line.rstrip('\r\n'))
        if value.strip():
            tokens.append((len(value) - len(value.lstrip()), value.lstrip()))

    def block(start, indent):
        sequence = tokens[start][1] == '-' or tokens[start][1].startswith('- ')
        if not sequence:
            try:
                _mapping_item(tokens[start][1])
            except ReviewFrontmatterError:
                return _scalar(tokens[start][1]), start + 1
        result = [] if sequence else {}
        pos = start
        while pos < len(tokens) and tokens[pos][0] == indent:
            value = tokens[pos][1]
            is_item = value == '-' or value.startswith('- ')
            if is_item != sequence:
                break
            if sequence:
                raw = value[1:].strip()
                if raw and re.match(r'''^(?:[A-Za-z_][A-Za-z0-9_.-]*|"[^"\n]+"|'[^'\n]+')\s*:(?:\s|$)''', raw):
                    child_indent = tokens[pos + 1][0] if pos + 1 < len(tokens) and tokens[pos + 1][0] > indent else indent + 2
                    tokens[pos] = (child_indent, raw)
                    item, pos = block(pos, child_indent)
                elif raw:
                    item, pos = _scalar(raw), pos + 1
                elif pos + 1 < len(tokens) and tokens[pos + 1][0] > indent:
                    item, pos = block(pos + 1, tokens[pos + 1][0])
                else:
                    item, pos = None, pos + 1
                result.append(item)
            else:
                key, raw = _mapping_item(value)
                if key in result:
                    raise ReviewFrontmatterError(f'duplicate YAML key: {key}')
                pos += 1
                if raw:
                    item = _scalar(raw)
                elif pos < len(tokens) and (tokens[pos][0] > indent or (tokens[pos][0] == indent and tokens[pos][1].startswith('-'))):
                    item, pos = block(pos, tokens[pos][0])
                else:
                    item = None
                result[key] = item
        return result, pos

    if not tokens:
        return {}, body
    if tokens[0][0] != 0:
        raise ReviewFrontmatterError('top-level properties must not be indented')
    data, consumed = block(0, 0)
    if not isinstance(data, dict) or consumed != len(tokens):
        raise ReviewFrontmatterError('ambiguous YAML indentation or trailing input')
    return data, body


def formatting_equivalent(first: str, second: str) -> bool:
    try:
        before, before_body = parse_review_frontmatter(first)
        after, after_body = parse_review_frontmatter(second)
    except ReviewFrontmatterError:
        return False
    # Type-aware JSON prevents Python's True == 1 from weakening metadata checks.
    return (json.dumps(before, sort_keys=True, ensure_ascii=False) == json.dumps(after, sort_keys=True, ensure_ascii=False) and before_body == after_body)


def strip_review_properties(text: str, reserved: set[str]) -> str:
    parse_review_frontmatter(text)  # Validate every nested property before stripping.
    lines, body = frontmatter_parts(text)
    kept, drop = [], False
    for line in lines:
        clean = _comment_free(line.rstrip('\r\n'))
        if clean and not clean[0].isspace() and not clean.startswith('-'):
            key, _ = _mapping_item(clean)
            drop = key in reserved
        if not drop and not line.lstrip().startswith('# llm-wiki:review-properties:'):
            kept.append(line)
    newline = '\r\n' if text.startswith('---\r\n') else '\n'
    return '---' + newline + ''.join(kept) + '---' + newline + body
