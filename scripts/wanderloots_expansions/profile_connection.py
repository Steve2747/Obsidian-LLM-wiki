"""Narrow, reviewed Library bindings in one Hermes profile; no secret export."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import stat

KEYS = ("LLM_WIKI_ROOT", "LLM_WIKI_VAULT_PATH", "OBSIDIAN_VAULT_PATH")
SKILL = ".agents/skills/llm-wiki-librarian"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_saved_binding(data: dict) -> None:
    """Validate digest-bound connection evidence without reopening a moved root."""
    required={"root","vault","old_root","old_vault","skill_directory","replace","location_proof","before_env_sha256","after_env_sha256","values"}
    if not isinstance(data,dict) or set(data)!=required or type(data['replace']) is not bool:
        raise ValueError('Recovery connection proof has an unsupported shape')
    if any(not isinstance(data[k],str) or not Path(data[k]).is_absolute() for k in ('root','vault','skill_directory')):
        raise ValueError('Recovery connection paths must be literal absolute locations')
    expected={"LLM_WIKI_ROOT":data['root'],"LLM_WIKI_VAULT_PATH":data['vault'],"OBSIDIAN_VAULT_PATH":data['vault']}
    if data['values']!=expected or data['skill_directory']!=str(Path(data['root'])/SKILL):
        raise ValueError('Recovery connection proof exceeds declared binding keys')
    if not isinstance(data['location_proof'],dict) or len(json.dumps(data))>12000:
        raise ValueError('Recovery location proof is invalid')
    for key in ('before_env_sha256','after_env_sha256'):
        if (key=='before_env_sha256' and data[key] is None):continue
        if not isinstance(data[key],str) or not re.fullmatch('[a-f0-9]{64}',data[key]):
            raise ValueError('Recovery environment hash is invalid')


def environment(path: Path) -> tuple[bytes, dict[str, str]]:
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("Profile environment must be a regular file")
    if path.exists() and path.stat().st_size>1024*1024:
        raise ValueError("Profile environment exceeds the bounded connection preview")
    raw = path.read_bytes() if path.exists() else b""
    if len(raw) > 1024 * 1024:
        raise ValueError("Profile environment exceeds the bounded connection preview")
    values = {}
    for line in raw.splitlines():
        match = re.match(rb"[ \t]*(?:export[ \t]+)?([A-Z_]+)[ \t]*=(.*)", line)
        if not match or match[1].decode("ascii") not in KEYS:
            continue
        key = match[1].decode("ascii")
        if key in values:
            raise ValueError(f"Duplicate profile binding {key}; resolve it before connecting")
        value = match[2].decode("utf-8").strip()
        if value.startswith('"'):
            try:
                original = value
                value, end = json.JSONDecoder().raw_decode(original)
                if not isinstance(value, str) or (original[end:].strip() and not original[end:].lstrip().startswith("#")):
                    raise ValueError()
            except (ValueError, json.JSONDecodeError):
                raise ValueError(f"Unsupported profile binding format for {key}") from None
        elif value.startswith("'"):
            if len(value) < 2 or not value.endswith("'"):
                raise ValueError(f"Unsupported profile binding format for {key}")
            value = re.sub(r"\\([\\'])", r"\1", value[1:-1])
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].rstrip()
        if any(c in value for c in ("\x00", "\r", "\n", "${")):
            raise ValueError(f"Unsupported profile binding expansion for {key}")
        values[key] = value
    return raw, values


def updated_environment(raw: bytes, values: dict[str, str]) -> bytes:
    if set(values) != set(KEYS):
        raise ValueError("Only the three declared Library binding keys may change")
    if any(not isinstance(v, str) or not Path(v).is_absolute() or any(c in v for c in ("\x00", "\r", "\n", "${")) for v in values.values()):
        raise ValueError("Library bindings require literal absolute paths")
    eol = b"\r\n" if b"\r\n" in raw else b"\n"
    remaining = dict(values)
    lines = []
    for line in raw.splitlines(keepends=True):
        match = re.match(rb"[ \t]*(?:export[ \t]+)?([A-Z_]+)[ \t]*=", line)
        key = match[1].decode("ascii") if match else None
        if key in values:
            if key not in remaining:
                raise ValueError(f"Duplicate profile binding {key}")
            ending = b"\r\n" if line.endswith(b"\r\n") else b"\n" if line.endswith(b"\n") else eol
            lines.append(key.encode() + b"=" + json.dumps(remaining.pop(key), ensure_ascii=False).encode() + ending)
        else:
            lines.append(line)
    result = b"".join(lines)
    if remaining and result and not result.endswith((b"\n", b"\r")):
        result += eol
    return result + b"".join(k.encode() + b"=" + json.dumps(v, ensure_ascii=False).encode() + eol for k, v in remaining.items())


def proof(root: Path, vault: Path) -> dict:
    root, vault = Path(root), Path(vault)
    if not root.is_absolute() or not vault.is_absolute():
        raise ValueError("Confirm absolute Library and LLM Wiki locations")
    for path in (vault, root):
        if path.is_symlink() or not path.is_dir() or path.resolve() != path:
            raise ValueError("Confirmed locations must be existing ordinary directories")
    try:
        parts = root.relative_to(vault).parts
    except ValueError:
        raise ValueError("The LLM Wiki must remain in its confirmed outer Library") from None
    cursor = vault
    for part in parts:
        cursor /= part
        if cursor.is_symlink():
            raise ValueError("Symlink Library locations are not supported")
    result = {}
    for label, path in (("outer", vault), ("inner", root)):
        info = path.stat()
        if hasattr(os, "geteuid") and info.st_uid != os.geteuid():
            raise ValueError("Confirmed Library location is not owned by this user")
        result[label] = [info.st_dev, info.st_ino, info.st_uid]
    for relative in ("LLM Wiki Settings.md", "scripts/librarian_tool.py", SKILL + "/SKILL.md"):
        path = root
        for part in Path(relative).parts:
            path = path / part
            if path.is_symlink():
                raise ValueError("Confirmed LLM Wiki assets must not use symlinks")
        if path.is_symlink() or not path.is_file():
            raise ValueError("Confirmed LLM Wiki is missing its canonical settings, engine or Librarian skill")
        result[relative] = digest(path.read_bytes())
    for label, path in (("outer_location", vault / ".wanderloots-llm-wiki/locations.json"), ("inner_location", root / ".wanderloots-llm-wiki/locations.json")):
        if path.is_symlink():
            raise ValueError("Library discovery must not be a symlink")
        result[label] = digest(path.read_bytes()) if path.is_file() else None
    return result


def preview(root: Path, vault: Path, target: Path, *, replace: bool = False) -> dict:
    raw, current = environment(target / ".env")
    old = current.get("LLM_WIKI_ROOT", "")
    if old and old != str(root) and not replace:
        raise ValueError("This profile is connected to another LLM Wiki. Review an explicit replacement; repair does not silently rebind it.")
    values = {"LLM_WIKI_ROOT": str(root), "LLM_WIKI_VAULT_PATH": str(vault), "OBSIDIAN_VAULT_PATH": str(vault)}
    return {"root": str(root), "vault": str(vault), "old_root": old or None, "old_vault": current.get("LLM_WIKI_VAULT_PATH") or current.get("OBSIDIAN_VAULT_PATH"),
            "skill_directory": str(root / SKILL), "replace": replace,
            "location_proof": proof(root, vault),
            "before_env_sha256": digest(raw) if (target / ".env").exists() else None,
            "after_env_sha256": digest(updated_environment(raw, values)), "values": values}


def validate(data: dict, target: Path, changes: tuple | list) -> None:
    if {"action": "connect_library", **data} not in changes:
        raise ValueError("Library connection is not bound to the reviewed plan")
    current = preview(Path(data["root"]), Path(data["vault"]), target, replace=data["replace"])
    if current != data:
        raise ValueError("Library location or profile environment changed after preview; preview again")


def apply(data: dict, target: Path) -> None:
    raw, _ = environment(target / ".env")
    current = digest(raw) if (target / ".env").exists() else None
    empty_native_environment = data["before_env_sha256"] is None and raw == b""
    if (current != data["before_env_sha256"] and not empty_native_environment) or proof(Path(data["root"]), Path(data["vault"])) != data["location_proof"]:
        raise ValueError("Connection inputs changed before environment replacement")
    payload = updated_environment(raw, data["values"])
    if digest(payload) != data["after_env_sha256"]:
        raise ValueError("Connection environment does not match consent")
    # Caller already holds the Expansion operation lock and has a verified snapshot.
    import tempfile
    descriptor, name = tempfile.mkstemp(prefix=".library-env-", dir=target)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
        if (target / ".env").exists():
            temporary.chmod(stat.S_IMODE((target / ".env").stat().st_mode))
        os.replace(temporary, target / ".env")
    finally:
        temporary.unlink(missing_ok=True)


def remap_current_paths(values: dict, binding: dict) -> dict:
    """Update only the supported literal cwd when it names a former managed root."""
    values = dict(values)
    cwd = values.get("terminal.cwd")
    if isinstance(cwd, str) and cwd:
        for old, new in ((binding.get("old_root"), binding["root"]), (binding.get("old_vault"), binding["vault"])):
            if not old or old == new:
                continue
            try:
                relative = Path(cwd).relative_to(Path(old))
            except ValueError:
                continue
            if ".." in relative.parts:
                raise ValueError("Configured cwd has an ambiguous parent traversal")
            if values.get("terminal.backend") == "docker":
                raise ValueError("Docker cwd still names the previous Library; review the existing runtime mapping before reconnecting")
            values["terminal.cwd"] = str(Path(new) / relative)
            break
    return values
