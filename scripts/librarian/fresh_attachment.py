"""Attach one verified fresh component; use organization transactions for writes.

This is not relocation of an installed wiki. No host note bodies are inspected.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import uuid4

from .contracts import content_sha256
from .locations import LOCATION_REL, Locations, contained, location_record, safe_relative, is_within, project_entry_links
from .settings import load_effective_policy, settings_report
from .storage import read_json
from .transactions import file_sha256, incomplete_transactions

DESCRIPTOR = ".wanderloots-llm-wiki/fresh-component.json"
MANIFEST = "Schema/kit-manifests/v2.json"


def describe_fresh_component(root: Path, *, source_commit: str, base_relative: str) -> dict:
    """Maintainer packaging step over an already initialized, isolated fresh stage."""
    safe_relative(base_relative)
    entries = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError("Fresh components cannot contain symlinks")
        if path.is_file():
            relative = path.relative_to(root).as_posix()
            if "__pycache__" in path.parts or path.suffix == ".pyc":
                raise ValueError("Fresh component packaging contains runtime bytecode")
            if relative != DESCRIPTOR:
                entries[relative] = content_sha256(path.read_bytes())
    descriptor = {"schema_version": 1, "kind": "fresh_llm_wiki_component",
                  "source_commit": source_commit, "base_relative": base_relative,
                  "initialization": "empty_managed_state", "entries": entries}
    path = root / DESCRIPTOR
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(descriptor, indent=2) + "\n")
    return {"path": DESCRIPTOR, "sha256": file_sha256(path), "files": len(entries)}


def _verified_payloads(source: Path, expected_sha256: str) -> tuple[dict, dict]:
    if not source.is_dir() or source.is_symlink():
        raise ValueError("Choose the separate trusted fresh component folder")
    from .organization import _require_hydrated
    descriptor_path = contained(source, DESCRIPTOR)
    _require_hydrated(descriptor_path)
    if not expected_sha256 or file_sha256(descriptor_path) != expected_sha256:
        raise ValueError("Fresh component descriptor hash changed; use the declared package hash")
    descriptor = read_json(descriptor_path)
    if (descriptor.get("schema_version") != 1 or descriptor.get("kind") != "fresh_llm_wiki_component"
            or descriptor.get("initialization") != "empty_managed_state"):
        raise ValueError("A declared fresh component is required; installed wikis cannot be copied")
    safe_relative(descriptor["base_relative"])
    entries = descriptor.get("entries")
    if not isinstance(entries, dict) or not entries or len(entries) > 2000:
        raise ValueError("Invalid bounded fresh component inventory")
    actual = set()
    for path in source.rglob("*"):
        if path.is_symlink():
            raise ValueError("Fresh component contains a symlink")
        if path.is_file():
            actual.add(path.relative_to(source).as_posix())
    if actual != set(entries) | {DESCRIPTOR}:
        raise ValueError("Fresh component inventory changed; runtime/user files are not transferable")
    payloads = {}; total = 0
    for relative, expected in entries.items():
        safe_relative(relative, portable=False)
        parts = Path(relative).parts
        if (relative == LOCATION_REL or any(p in {".obsidian", ".git", ".aws", ".ssh", ".flow-env", "node_modules"} or p.startswith(".env") for p in parts)
                or relative.startswith(".wanderloots-llm-wiki/runtime/")
                or relative.startswith(".wanderloots-llm-wiki/durable/receipts/")
                or Path(relative).suffix in {".db", ".sqlite", ".key", ".pem"}):
            raise ValueError("Fresh components cannot transfer host configuration, credentials or operational runs")
        path = contained(source, relative)
        _require_hydrated(path)
        if path.stat().st_size > 50_000_000:
            raise ValueError("Fresh component file exceeds the bounded size")
        data = path.read_bytes(); total += len(data)
        if content_sha256(data) != expected or total > 250_000_000:
            raise ValueError("Fresh component payload hash or bounded size changed")
        payloads[relative] = data
    manifest = json.loads(payloads[MANIFEST])
    if (manifest.get("kit_version") not in {"2.1.0", "2.1.1"}
            or manifest.get("finalized") is not True
            or manifest.get("source_commit") != descriptor["source_commit"]):
        raise ValueError("Fresh component needs its finalized source manifest")
    for entry in manifest["entries"]:
        if entry.get("classification") == "kit_owned" and entry["path"] != MANIFEST:
            if content_sha256(payloads[entry["path"]]) != entry.get("sha256"):
                raise ValueError("Fresh component ownership manifest does not match its payload")
    report = settings_report(source)
    values = report["values"]
    if not report["valid"] or values.get("wiki_system") != "on" or values.get("garden_system") != "off" or values.get("molecular_zettelkasten") != "off":
        raise ValueError("Fresh attachment requires Wiki on and Garden/Molecular off")
    policy = load_effective_policy(source, locations_override=Locations(source, source, ".", ".obsidian", {}))
    if any(c["knowledge_system"] != "wiki" for c in policy["knowledge_systems"]["collections"] if c.get("enabled", True)):
        raise ValueError("Fresh attachment cannot grant human collection discovery or processing")
    return descriptor, payloads


def attachment_service(vault: Path, destination: str, config: str):
    """Explicit host-side context, even before host discovery exists."""
    from .organization import OrganizationService
    safe_relative(destination); safe_relative(config)
    location_record(destination, config=config)
    vault = vault.expanduser()
    if vault.is_symlink() or not vault.is_dir():
        raise ValueError("Choose an existing local vault directory")
    vault = vault.resolve()
    service = OrganizationService.__new__(OrganizationService)
    service.vault = vault
    service.library = contained(vault, destination)
    service.locations = Locations(vault, service.library, destination, config, {})
    return service


def preview_attachment(service, source: Path, descriptor_sha256: str, *, quiesced: bool, identity: str | None = None) -> tuple[dict, dict]:
    from .organization import _collision, _key, CONTROL, remap_library_base
    vault = service.vault; destination = service.locations.library_relative
    config = service.locations.obsidian_config_relative
    if any(part.startswith('.') for part in Path(destination).parts):
        raise ValueError("Choose a visible new LLM Wiki destination")
    if is_within(source, vault) or is_within(vault, source):
        raise ValueError("Keep the trusted fresh component separate from the target vault")
    if (vault / "Schema/librarian-policy.json").exists() or (vault / "Library/Schema/librarian-policy.json").exists():
        raise ValueError("This vault already contains an LLM Wiki; use its in-place upgrade")
    pointer = contained(vault, CONTROL + "/current.json")
    pointer_sha = file_sha256(pointer)
    if pointer_sha is not None:
        canonical = (json.dumps({"plan_id": None}, indent=2, sort_keys=True) + "\n").encode()
        if pointer.read_bytes() != canonical:
            raise ValueError("Existing connection audit is not a compensated fresh attachment")
        journals = list(pointer.parent.glob("*.json"))
        if len(journals) > 2000:
            raise ValueError("Connection audit exceeds the bounded inventory")
        compensated = False
        for journal in journals:
            if journal == pointer: continue
            state = service._state(journal.stem)
            if state["plan"]["operation"] == "library_attach" and state.get("phase") in {"recovered", "rolled_back"}:
                compensated = True
        if not compensated:
            raise ValueError("Existing connection audit has no verified compensated attachment")
    for relative in (destination, LOCATION_REL):
        conflict = _collision(vault, relative)
        if conflict:
            raise ValueError(relative + ": " + conflict)
    if incomplete_transactions(vault):
        raise ValueError("Recover interrupted organization work before fresh attachment")
    ancestor = contained(vault, destination)
    while not ancestor.exists(): ancestor = ancestor.parent
    if not ancestor.is_dir() or not ancestor.stat().st_mode & 0o222 or not os.access(ancestor, os.W_OK):
        raise ValueError("Selected destination is read-only")
    descriptor, payloads = _verified_payloads(source, descriptor_sha256)
    identity = identity or content_sha256(uuid4().hex)
    # Component payload and paired discovery are exact creates. The separate
    # audit pointer is declared absent and guarded during recovery/rollback.
    records = {}
    for role, prefix in (("vault", ""), ("library", destination + "/")):
        record = location_record(destination, role=role, config=config, components={}, identity=identity)
        records[prefix + LOCATION_REL] = (json.dumps(record, indent=2) + "\n").encode()
    base = "LLM Wiki Library.base"
    payloads[base] = remap_library_base(payloads[base].decode(), descriptor["base_relative"], destination).encode()
    for relative, data in list(payloads.items()):
        payloads[relative] = project_entry_links(data, relative, descriptor["base_relative"], destination)
    manifest = json.loads(payloads[MANIFEST])
    for entry in manifest["entries"]:
        if entry.get("classification") == "kit_owned" and entry["path"] != MANIFEST:
            entry["sha256"] = content_sha256(payloads[entry["path"]])
        if entry["path"] == "LLM Wiki Home.md":
            from .upgrade import _without_home_status
            entry["outside_status_sha256"] = content_sha256(_without_home_status(payloads[entry["path"]].decode()))
    payloads[MANIFEST] = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode()
    for path, data in payloads.items():
        records[destination + "/" + path] = data
    keys = [_key(p) for p in records]
    if len(keys) != len(set(keys)):
        raise ValueError("Fresh component contains case/Unicode aliases")
    for relative in records:
        conflict = _collision(vault, relative)
        if conflict:
            raise ValueError(relative + ": " + conflict)
    required = sum(map(len, records.values())) * 4 + 10_000_000
    import shutil
    blocked = [] if quiesced else [{"path": destination, "reason": "Close writers, pause sync and confirm hydrated local files"}]
    if shutil.disk_usage(vault).free < required:
        blocked.append({"path": destination, "reason": "insufficient staging and recovery space"})
    plan = {"operation": "library_attach", "target_vault": str(vault), "source_vault": str(source.resolve()),
            "fresh_component_sha256": descriptor_sha256, "source_commit": descriptor["source_commit"],
            "destination": destination, "obsidian_config_dir": config, "library_id": identity,
            "library_root": str(service.library), "source_roots": [], "records": [],
            "configuration_records": [{"path": p, "base_sha256": None, "result_sha256": content_sha256(data), "kind": "fresh component or paired discovery"} for p, data in sorted(records.items())],
            "path_mappings": {}, "blocked": blocked, "source_preserved": True, "semantic_changes": False,
            "quiesced": quiesced, "safe_to_apply": not blocked, "required_free_bytes": required,
            "model_calls": 0, "memory_calls": 0, "host_note_bodies_read": 0,
            "host_configuration_unchanged": True, "human_permissions_granted": False,
            "host_writes": [LOCATION_REL],
            "connection_record_path": CONTROL + "/current.json",
            "connection_record_base_sha256": pointer_sha,
            "audit_prefixes": [CONTROL, ".wanderloots-llm-wiki/runtime", destination + "/.wanderloots-llm-wiki/runtime", destination + "/.wanderloots-llm-wiki/durable/receipts"],
            "rollback_audit": "Canonical journals, receipts, locks and empty directories remain for inspection. Later edits block compensation; no recursive deletion.",
            "external_profile_bindings": "none; optional Hermes setup is a later exact-preview action"}
    plan["plan_id"] = content_sha256(plan)
    return plan, records


def attachment_policy(plan: dict) -> dict:
    """Internal bootstrap policy from the same verified source, never caller JSON."""
    source = Path(plan["source_vault"])
    _verified_payloads(source, plan["fresh_component_sha256"])
    context = Locations(Path(plan["target_vault"]), Path(plan["library_root"]), plan["destination"], plan["obsidian_config_dir"], {}, False, plan["library_id"])
    return load_effective_policy(source, locations_override=context)
