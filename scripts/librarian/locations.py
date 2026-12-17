"""Portable vault/Library locations; discovery never grants note access."""
from __future__ import annotations
from dataclasses import dataclass
import json
import os
import re
import stat
from pathlib import Path, PurePosixPath

LOCATION_REL = ".wanderloots-llm-wiki/locations.json"
MANAGED = {"Raw", "Review", "Wiki", "Schema", "scripts", "rail", "automation", "_templates", ".wanderloots-llm-wiki", "docs", "bonus", "Canvases", ".agents", ".wanderloots-products", "bundled-components"}

ROOT_FILES = {"LLM Wiki Home.md", "LLM Wiki Help.md", "LLM Wiki Settings.md", "Librarian Profile.md", "LLM Wiki Library.base", "Start Here.md", "AGENTS.md", "README.md"}

ENTRY_PAGES = {"LLM Wiki Home.md", "LLM Wiki Help.md", "Start Here.md", "README.md",
               "docs/v2/new-install.md", "docs/v2/library-garden-connection.md"}


def project_entry_links(data: bytes, relative: str, old: str, new: str) -> bytes:
    """Bind only shipped entry-page links; logical knowledge/provenance stays intact."""
    if relative not in ENTRY_PAGES:
        return data
    root_names = ROOT_FILES | {p[:-3] for p in ROOT_FILES if p.endswith(".md")}
    def link(match):
        value = match[1]
        if old != "." and value.startswith(old + "/"):
            value = value[len(old) + 1:]
        if value.split("/", 1)[0] in MANAGED or value in root_names:
            value = value if new == "." else new + "/" + value
            return "[[" + value + match[2] + "]]"
        return match[0]
    text = re.sub(r"\[\[([^\]|#]+)((?:#[^\]|]+)?(?:\|[^\]]+)?)\]\]", link, data.decode("utf-8"))
    return text.encode("utf-8")

class LocationError(ValueError):
    pass

def safe_relative(value: str, *, allow_root: bool = False, portable: bool = True) -> str:
    if not isinstance(value, str) or not value or "\\" in value or ":" in value:
        raise LocationError("Use a portable relative location")
    if value == "." and allow_root:
        return value
    parts = value.split("/")
    if portable and any(re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?", part) for part in parts):
        raise LocationError("Choose a portable name; Windows device names are reserved")
    if any(p in {"", ".", ".."} or p.rstrip(". ") != p or any(ord(c) < 32 or (portable and c in '<>"|?*') for c in p) for p in parts):
        raise LocationError("Location must remain inside its root")
    if PurePosixPath(value).is_absolute():
        raise LocationError("Absolute locations are not supported")
    return value

def is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False

def contained(root: Path, value: str) -> Path:
    value = safe_relative(value, allow_root=True, portable=False)
    cursor = root.resolve()
    for part in PurePosixPath(value).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise LocationError("Symlink locations are not supported")
    if not is_within(cursor, root):
        raise LocationError("Location escapes its root")
    return cursor

def location_record(library: str = "Library", *, role: str = "vault", config: str = ".obsidian", components: dict | None = None, identity: str | None = None) -> dict:
    safe_relative(library, allow_root=True); safe_relative(config)
    if role not in {"vault", "library"}:
        raise LocationError("Unknown discovery role")
    if library != "." and (config == library or config.startswith(library + "/") or library.startswith(config + "/")):
        raise LocationError("Library and Obsidian configuration locations must be separate")
    if components is not None and not isinstance(components, dict):
        raise LocationError("Component locations must be an object")
    selected = components or {}
    if set(selected) - {"garden", "molecular", "journal", "flowcast"}:
        raise LocationError("Unknown component location")
    for value in selected.values():
        safe_relative(value)
        if library != "." and (value == library or value.startswith(library + "/")):
            raise LocationError("Human components must be outside the contained Library")
    if identity is not None and not re.fullmatch(r'[a-f0-9]{64}',identity):raise LocationError('Invalid registered Library identity')
    result = {"schema_version": 1, "role": role, "library_root": library, "obsidian_config_dir": config, "components": selected}
    if identity is not None:result["library_id"]=identity
    return result

@dataclass(frozen=True)
class Locations:
    vault_root: Path
    library_root: Path
    library_relative: str
    obsidian_config_relative: str
    components: dict
    library_only: bool = False
    library_id: str | None = None

    def note_relative(self, value: str) -> str:
        value = safe_relative(value, portable=False)
        if self.library_relative != "." and (value.split("/", 1)[0] in MANAGED or value in ROOT_FILES):
            return self.library_relative + "/" + value
        return value

    def note_path(self, value: str) -> Path:
        canonical = self.note_relative(value)
        from .isolation import requested_mode
        requested = requested_mode(self.library_root) == "library_only"
        if self.library_only or requested:
            prefix = "" if self.library_relative == "." else self.library_relative + "/"
            if prefix and canonical.startswith(prefix):
                return contained(self.library_root, canonical[len(prefix):])
            if not prefix and (value.split("/", 1)[0] in MANAGED or value in ROOT_FILES):
                return contained(self.library_root, value)
            raise LocationError("Human locations are unavailable in Library-only mode")
        return contained(self.vault_root, canonical)

    def component_path(self, component: str) -> Path:
        from .isolation import requested_mode
        if self.library_only or requested_mode(self.library_root) == "library_only":
            raise LocationError("Components are unavailable in Library-only mode")
        if component not in self.components:
            raise LocationError("Select a component location first")
        return contained(self.vault_root, self.components[component])

    @property
    def obsidian_config(self) -> Path:
        if self.library_only:
            raise LocationError("Host Obsidian configuration is unavailable in Library-only mode")
        return contained(self.vault_root, self.obsidian_config_relative)

    def report(self) -> dict:
        return {"vault_root": None if self.library_only else str(self.vault_root), "library_root": str(self.library_root), "library_relative": self.library_relative, "obsidian_config_dir": None if self.library_only else str(self.obsidian_config), "components": self.components, "library_only": self.library_only, "library_id": self.library_id}

def _available_location_file(path: Path) -> bool:
    """Never read a known offline discovery record or turn an I/O error into absence."""
    try:info=path.lstat()
    except FileNotFoundError:return False
    if not stat.S_ISREG(info.st_mode):raise LocationError('Discovery record must be an ordinary regular file')
    if (getattr(info,'st_flags',0)&getattr(stat,'UF_DATALESS',0x40000000)
            or getattr(info,'st_file_attributes',0)&(0x1000|0x40000|0x400000)):
        raise LocationError('Offline/cloud discovery record; make the selected Library available locally before checking; no hydration was requested')
    if not info.st_mode&0o444 or not os.access(path,os.R_OK):raise LocationError('Discovery record is unreadable; check local availability and permissions')
    return True


def resolve_locations(root: Path, *, library_only: bool | None = None) -> Locations:
    supplied = root.expanduser().resolve()
    isolated = os.environ.get("LLM_WIKI_LIBRARY_ONLY") == "1" if library_only is None else library_only
    marker = contained(supplied, LOCATION_REL)
    if marker.is_symlink():
        raise LocationError("Discovery record must be a regular file")
    if _available_location_file(marker):
        raw = json.loads(marker.read_text())
        if not isinstance(raw, dict) or raw.get("schema_version") != 1 or set(raw)-{"library_id"} != {"schema_version", "role", "library_root", "obsidian_config_dir", "components"}:
            raise LocationError("Unsupported location record")
        record = location_record(raw["library_root"], role=raw["role"], config=raw["obsidian_config_dir"], components=raw["components"], identity=raw.get("library_id"))
        rel = record["library_root"]
        if isolated and rel == ".":
            raise LocationError("Library-only mode requires a contained Library; consolidate or complete setup first")
        if record["role"] == "vault":
            if isolated and rel != ".":
                raise LocationError("Library-only mode requires the Library directory")
            vault = supplied
            library = contained(vault, rel)
        else:
            library = supplied
            vault = supplied if rel == "." else supplied.parents[len(PurePosixPath(rel).parts)-1]
            if not isolated and contained(vault, rel) != library:
                raise LocationError("Library discovery does not match its vault")
            peer = vault / LOCATION_REL
            if not isolated and peer != marker and _available_location_file(peer):
                peer_record = json.loads(peer.read_text())
                if peer_record != {**record, "role": "vault"}:
                    raise LocationError("Vault and Library discovery records disagree")
        return Locations(vault, library, rel, record["obsidian_config_dir"], record["components"], isolated, record.get("library_id"))
    if not (supplied / "Schema").is_dir() and (supplied / "Library/Schema").is_dir():
        if isolated:
            raise LocationError("Library-only mode requires the Library directory")
        return Locations(supplied, contained(supplied, "Library"), "Library", ".obsidian", {}, False)
    if isolated:
        raise LocationError("Library-only mode requires contained Library discovery; setup is required")
    return Locations(supplied, supplied, ".", ".obsidian", {}, isolated)

def knowledge_path(root: Path, value: str, *, allow_root: bool = False) -> Path:
    locations = resolve_locations(root)
    if value == "." and allow_root:
        from .isolation import requested_mode
        requested = requested_mode(locations.library_root) == "library_only"
        if requested and locations.library_relative == ".":
            raise LocationError("Root discovery is unavailable until Library-only setup/consolidation")
        return locations.library_root if locations.library_only or requested else locations.vault_root
    return locations.note_path(value)

def knowledge_locator(root: Path, path: Path) -> str:
    locations = resolve_locations(root)
    if locations.library_only:
        relative = path.relative_to(locations.library_root).as_posix()
        return locations.note_relative(relative)
    return path.relative_to(locations.vault_root).as_posix()


def vault_launcher(tool: str) -> str:
    if tool not in {'librarian_tool.py','wiki_tool.py','librarian_rail.py'}:
        raise LocationError('Unknown vault launcher')
    return """#!/usr/bin/env python3
import json, pathlib, runpy, sys
root = pathlib.Path(__file__).resolve().parents[1]
record = json.loads((root / '.wanderloots-llm-wiki/locations.json').read_text())
value = record['library_root']
parts = value.split('/')
if not value or pathlib.PurePosixPath(value).is_absolute() or any(p in {'', '.', '..'} or ':' in p or '\\\\' in p for p in parts):
    raise SystemExit('Unsafe Library location')
selected = root
for part in parts:
    selected = selected / part
    if selected.is_symlink(): raise SystemExit('Unsafe Library location')
if not (selected / 'scripts').is_dir(): raise SystemExit('Library location needs reconnecting. Use the trusted update kit: organization preview --operation library_reconnect --destination <selected folder>; apply the exact reviewed plan. No folder is guessed.')
sys.path.insert(0, str(selected / 'scripts'))
runpy.run_path(str(selected / 'scripts' / """ + repr(tool) + """), run_name='__main__')
"""
