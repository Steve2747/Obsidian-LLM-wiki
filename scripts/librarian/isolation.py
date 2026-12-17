"""Explicit per-run Docker boundary. A preference or environment flag is not proof."""
from __future__ import annotations
import json
import os
from pathlib import Path
import subprocess
from .contracts import content_sha256
from .locations import resolve_locations
from .frontmatter import parse_frontmatter

class IsolationError(ValueError):
    pass

def requested_mode(root: Path) -> str:
    path = root / "LLM Wiki Settings.md"
    if not path.is_file():
        return "standard"
    metadata, _ = parse_frontmatter(path.read_text())
    return metadata.get("agent_access_mode", "standard")

def isolation_status(root: Path) -> dict:
    requested = requested_mode(root)
    application = resolve_locations(root).library_only
    return {"requested": requested, "application_library_only": application, "runtime_protection_verified": False,
            "status": "unverified_runtime" if application else "setup_required" if requested == "library_only" else "standard",
            "message": "The setting and path restrictions do not prove isolation. Use the reviewed per-run managed runtime; broad host fallback is refused.",
            "scope": "Managed maintenance process only. Host agents and Obsidian plugins are outside this guarantee; existing material inside Library remains accessible."}

def require_runtime(root: Path) -> None:
    if requested_mode(root) == "library_only" and not resolve_locations(root).library_only:
        raise IsolationError("Library-only requested: setup required. Preview and launch the restricted runtime; broad host execution is refused.")

def _docker(*args: str) -> object:
    try:
        proc = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise IsolationError("Docker unavailable; setup required. Nothing was installed.") from exc
    if proc.returncode:
        raise IsolationError("Docker command failed; setup required. No broad host fallback.")
    return proc.stdout

def preview_runtime(root: Path, *, image: str = "python:3.11-slim", action: str = "preflight") -> dict:
    if action not in {"doctor", "preflight"}:
        raise IsolationError("Only qualified zero-model maintenance actions are supported")
    locations = resolve_locations(root, library_only=False)
    if locations.library_relative == ".":
        raise IsolationError("Whole-vault isolation is unsupported. Consolidate the Library first; a mixed root must never be mounted as Library-only.")
    if any(c in str(locations.library_root) for c in (",", "\n", "\r")):
        raise IsolationError("Docker mount path requires manual setup for this name")
    image_record = json.loads(_docker("image", "inspect", image))[0]
    plan = {"operation": "library_only_runtime", "image_id": image_record["Id"], "library_root": str(locations.library_root),
            "location_sha256": content_sha256((locations.library_root / ".wanderloots-llm-wiki/locations.json").read_bytes()) if (locations.library_root / ".wanderloots-llm-wiki/locations.json").is_file() else None,
            "action": action, "settings_sha256": content_sha256((locations.library_root / "LLM Wiki Settings.md").read_bytes()),
            "accessible": ["Library"], "unavailable": ["Human", "host filesystem", "Docker socket", "Obsidian/MCP bridges", "network", "host memory provider", "prior agent context"],
            "human_negative_paths": sorted({"/Human", "/library/Human", "/host", "/var/run/docker.sock", *["/library/" + p for p in locations.components.values()], *["/" + p for p in locations.components.values()]}),
            "read_only_inputs": [], "context": "fresh zero-model process", "protected": False, "status": "ready_for_explicit_launch"}
    plan["plan_id"] = content_sha256(plan)
    return plan

def verify_container(record: dict, plan: dict) -> bool:
    host = record.get("HostConfig", {})
    config = record.get("Config", {})
    mounts = record.get("Mounts", [])
    expected_env = {"LLM_WIKI_LIBRARY_ONLY=1", "LLM_WIKI_RUNTIME=docker", "LLM_WIKI_BACKEND=filesystem"}
    return (len(mounts) == 1 and mounts[0].get("Type") == "bind" and mounts[0].get("Source") == plan["library_root"]
            and mounts[0].get("Destination") == "/library" and mounts[0].get("RW") is True
            and host.get("NetworkMode") == "none" and host.get("Privileged") is False
            and host.get("ReadonlyRootfs") is True and "ALL" in host.get("CapDrop", [])
            and "no-new-privileges" in host.get("SecurityOpt", []) and not host.get("Devices")
            and not host.get("Binds") and expected_env.issubset(set(config.get("Env", [])))
            and config.get("Entrypoint") == ["python3"] and record.get("Image") == plan["image_id"])

def launch_runtime(root: Path, plan_id: str, *, image: str = "python:3.11-slim", action: str = "preflight") -> dict:
    plan = preview_runtime(root, image=image, action=action)
    if plan["plan_id"] != plan_id:
        raise IsolationError("Runtime plan changed; preview again")
    # No host env forwarding, network, plugins, socket, parent mount or inherited conversation.
    code = "import pathlib,runpy,sys; assert pathlib.Path('/library/Schema').is_dir(); assert all(not pathlib.Path(p).exists() for p in " + repr(plan["human_negative_paths"]) + "); sys.argv=['scripts/librarian_tool.py'," + repr(action) + ", '--format', 'json']; runpy.run_path('scripts/librarian_tool.py',run_name='__main__')"
    args = ["create", "--network", "none", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pids-limit", "64", "--memory", "512m", "--cpus", "1", "--user", str(os.getuid()) + ":" + str(os.getgid()), "--tmpfs", "/tmp:rw,nosuid,nodev,size=64m", "--mount", "type=bind,source=" + plan["library_root"] + ",target=/library", "--workdir", "/library", "--entrypoint", "python3"]
    for value in ("LLM_WIKI_LIBRARY_ONLY=1", "LLM_WIKI_RUNTIME=docker", "LLM_WIKI_BACKEND=filesystem"):
        args += ["--env", value]
    container = str(_docker(*args, plan["image_id"], "-B", "-c", code)).strip()
    try:
        record = json.loads(_docker("inspect", container))[0]
        if not verify_container(record, plan):
            raise IsolationError("Actual mount/capability configuration failed verification; runtime was not started")
        output = _docker("start", "--attach", container)
        record = json.loads(_docker("inspect", container))[0]
        if record["State"]["ExitCode"] != 0:
            raise IsolationError("Restricted maintenance failed; no host fallback")
        return {"plan_id": plan_id, "status": "completed", "runtime_protection_verified": True, "scope": "this fresh maintenance run", "library_positive_check": True, "human_negative_check": True, "mount_capability_checks": True, "output": output}
    finally:
        _docker("rm", "--force", container)
