#!/usr/bin/env python3

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


PROMPT = """Use the preloaded agentic-librarian skill; do not use Hermes' bundled llm-wiki mutation skill. The deterministic launcher already found work. Call llm_wiki_librarian preflight once. Obey builder_mode exactly. Follow its one bounded assignment and compact stubs; read only required or specifically justified expandable paths. Send the semantic_proposal through llm_wiki_librarian submit once. Do not search schemas, scripts, tests, examples, or help. Stop on no_work, blocked, Review hold, stale, failure, or action_required. Never invent human approval or continue past Review."""


def selected_toolsets(profile: dict) -> str:
    toolsets = ["agentic_librarian", "file"]
    if "programmatic_batch" in profile.get("recommended", []):
        toolsets.insert(1, "code_execution")
    if "terminal" in profile.get("fallback", []):
        toolsets.append("terminal")
    if profile.get("memory", "off") == "native":
        toolsets.append("memory")
    return ",".join(toolsets)


def launch_agent(hermes: str) -> int:
    try:
        profile = json.loads(
            os.environ.get("LLM_WIKI_HOST_PROFILE", "{}")
        )
    except json.JSONDecodeError:
        profile = {}
    if not isinstance(profile, dict):
        profile = {}
    environment = os.environ.copy()
    environment.setdefault("LLM_WIKI_INTEGRATION", "hermes-cron")
    environment.setdefault("LLM_WIKI_AGENT", "hermes")
    routing = []
    model = environment.get("LLM_WIKI_HERMES_MODEL", "").strip()
    provider = environment.get("LLM_WIKI_HERMES_PROVIDER", "").strip()
    if bool(model) != bool(provider):
        print("Select both LLM_WIKI_HERMES_MODEL and LLM_WIKI_HERMES_PROVIDER; no agent was started.")
        return 4
    if model:
        routing = ["--model", model, "--provider", provider]
        environment["LLM_WIKI_MODEL"] = model
        environment["LLM_WIKI_MODEL_PROVIDER"] = provider
    else:
        # The active Hermes profile owns its default route. This adapter cannot
        # assert what that default resolves to, including inherited parent data.
        environment["LLM_WIKI_MODEL"] = "unknown"
        environment["LLM_WIKI_MODEL_PROVIDER"] = "unknown"
    environment["HERMES_MAX_ITERATIONS"] = "8"
    return subprocess.run(
        [
            hermes,
            *routing,
            "--skills",
            "agentic-librarian:agentic-librarian",
            "--toolsets",
            selected_toolsets(profile),
            "--oneshot",
            PROMPT,
        ],
        cwd=Path.cwd().resolve(),
        check=False,
        env=environment,
    ).returncode


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[1] == "--launch-agent":
        return launch_agent(sys.argv[2])
    root = Path.cwd().resolve()
    runner = root / "automation" / "run_if_needed.py"
    if not runner.is_file():
        print("LLM Wiki automation runner not found in the Hermes cron workdir.")
        return 1
    hermes = os.environ.get("HERMES_BIN") or shutil.which("hermes")
    if not hermes:
        print("Hermes executable not found; no librarian agent was started.")
        return 1
    return subprocess.run(
        [
            sys.executable,
            str(runner),
            "--root",
            str(root),
            "--automation-id",
            "hermes-cron",
            "--quiet-no-work",
            "--",
            sys.executable,
            str(Path(__file__).resolve()),
            "--launch-agent",
            hermes,
        ],
        cwd=root,
        check=False,
        env=os.environ.copy(),
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
