from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path
from typing import Any, Dict, Mapping, Optional
from .locations import resolve_locations


BACKENDS = {"auto", "filesystem", "obsidian-cli"}
RUNTIMES = {"desktop", "docker", "headless", "unknown"}


def _is_executable(path: Optional[Path]) -> bool:
    return bool(path and path.is_file() and os.access(str(path), os.X_OK))


def _filesystem_available(root: Path) -> bool:
    if not root.is_dir():
        return False
    mode = root.stat().st_mode
    readable = bool(mode & (stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH))
    writable = bool(mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
    return readable and writable


def _runtime(environ: Mapping[str, str]) -> str:
    declared = environ.get("LLM_WIKI_RUNTIME", "").strip().lower()
    if declared in RUNTIMES:
        return declared
    if Path("/.dockerenv").exists() or environ.get("container"):
        return "docker"
    return "unknown"


def _wrapper_candidate(
    root: Path,
    environ: Mapping[str, str],
    explicit: Optional[str] = None,
) -> Optional[Path]:
    candidates = [
        explicit,
        environ.get("LLM_WIKI_OBSIDIAN_SAFE"),
        str(root / "tools" / "obsidian-safe"),
        str(root / "bonus" / "obsidian-safe" / "tools" / "obsidian-safe"),
    ]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate).expanduser()
        if _is_executable(path):
            return path.resolve()
    return None


def _obsidian_binary(environ: Mapping[str, str]) -> Optional[Path]:
    configured = environ.get(
        "OBSIDIAN_BIN",
        "/Applications/Obsidian.app/Contents/MacOS/obsidian",
    )
    path = Path(configured).expanduser()
    return path.resolve() if _is_executable(path) else None


def _obsidian_target_reachable(
    root: Path,
    wrapper: Path,
    environ: Mapping[str, str],
) -> bool:
    """Ask the safe wrapper to verify read-only access to this exact vault."""

    probe_env = dict(environ)
    probe_env["LLM_WIKI_VAULT_PATH"] = str(resolve_locations(root).vault_root)
    try:
        result = subprocess.run(
            [str(wrapper), "vault", "info=path"],
            cwd=root,
            env=probe_env,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def capability_profile(
    root: Path,
    requested: str = "auto",
    safe_wrapper: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> Dict[str, Any]:
    """Resolve vault-access capabilities.

    All durable mutations still pass through the product-owned filesystem
    transaction engine. The optional Obsidian backend is an access capability
    and is valid only when the safe wrapper proves read-only access to the
    exact vault. Auto/filesystem mode does not invoke an external program.
    """

    env = dict(os.environ if environ is None else environ)
    requested = env.get("LLM_WIKI_BACKEND", requested).strip().lower()
    if requested not in BACKENDS:
        raise ValueError(f"unsupported librarian backend: {requested}")

    isolated = resolve_locations(root, library_only=env.get("LLM_WIKI_LIBRARY_ONLY") == "1").library_only
    wrapper = None if isolated else _wrapper_candidate(root, env, safe_wrapper)
    obsidian = None if isolated else _obsidian_binary(env)
    obsidian_available = bool(wrapper and obsidian)

    configured_vault = env.get("LLM_WIKI_VAULT_PATH")
    vault_path_matches = None
    if configured_vault:
        try:
            vault_path_matches = Path(configured_vault).expanduser().resolve() == resolve_locations(root).vault_root
        except OSError:
            vault_path_matches = False

    # Use declared filesystem permissions rather than a probe write so doctor
    # remains read-only and works under sandboxes that virtualize os.access().
    filesystem_available = _filesystem_available(root)
    target_reachable = None
    if requested == "obsidian-cli":
        target_reachable = bool(
            wrapper
            and obsidian
            and vault_path_matches is not False
            and _obsidian_target_reachable(root, wrapper, env)
        )
        active = "obsidian-cli"
        selection_ok = obsidian_available and target_reachable
    else:
        # Auto deliberately stays on the contained filesystem backend. This
        # prevents merely installing Obsidian from changing product behavior.
        active = "filesystem"
        selection_ok = filesystem_available

    return {
        "requested_backend": requested,
        "active_backend": active,
        "runtime": _runtime(env),
        "selection_ok": selection_ok,
        "mutation_backend": "filesystem-transaction",
        "filesystem": {
            "available": filesystem_available,
            "atomic_replace": True,
            "locks": True,
        },
        "obsidian_cli": {
            "available": obsidian_available,
            "required": requested == "obsidian-cli",
            "safe_wrapper": wrapper is not None,
            "binary": obsidian is not None,
            "vault_path_configured": configured_vault is not None,
            "vault_path_matches_root": vault_path_matches,
            "target_reachable": target_reachable,
            "raw_cli_allowed": False,
        },
        "invocation": {
            "integration": env.get("LLM_WIKI_INTEGRATION", "generic"),
            "agent": env.get("LLM_WIKI_AGENT", "unknown"),
            "model": env.get("LLM_WIKI_MODEL", "unknown"),
            "provider": env.get("LLM_WIKI_MODEL_PROVIDER", "unknown"),
        },
        "status_events": {
            "contract": "librarian-event",
            "durable": True,
        },
    }
