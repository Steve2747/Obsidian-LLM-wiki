#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


def preflight(root: Path, automation_id: str) -> tuple[int, dict]:
    result = subprocess.run(
        [
            sys.executable,
            str(root / "scripts" / "librarian_tool.py"),
            "--root",
            str(root),
            "preflight",
            "--trigger",
            "scheduled",
            "--automation-id",
            automation_id,
            "--format",
            "json",
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise SystemExit(
            "librarian preflight did not return JSON:\n" + result.stderr
        ) from exc
    return result.returncode, payload


def sync_review(root: Path) -> tuple[int, dict]:
    """Import only already-chosen controls via the canonical Review path."""
    result = subprocess.run([sys.executable, str(root / "scripts/librarian_tool.py"), "--root", str(root), "review", "sync", "--actor", "obsidian", "--format", "json"], cwd=root, capture_output=True, text=True, check=False)
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        payload = {"error": "Review reconciliation returned invalid JSON"}
        return 4, payload
    return result.returncode, payload


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Run a host-selected agent command only when deterministic "
            "LLM Wiki preflight reports work."
        )
    )
    parser.add_argument("--root", default=".")
    parser.add_argument("--automation-id", default="generic-schedule")
    parser.add_argument("--quiet-no-work", action="store_true")
    parser.add_argument("--retry-no-progress", action="store_true", help="explicitly allow one new attempt after diagnosing an unchanged dispatch with no terminal progress")
    parser.add_argument("agent_command", nargs=argparse.REMAINDER)
    args = parser.parse_args()

    root = Path(args.root).resolve()
    sys.path.insert(0, str(root / "scripts"))
    from librarian.storage import file_lock, LockUnavailable
    try:
        with file_lock(root, "scheduled-dispatch", blocking=False):
            return run_scheduled(root, args)
    except LockUnavailable:
        print(json.dumps({"verdict": "blocked", "reason": "Another scheduled librarian dispatch is still running; no agent was started."}))
        return 4


def run_scheduled(root: Path, args: argparse.Namespace) -> int:
    command = list(args.agent_command)
    if command and command[0] == "--":
        command = command[1:]
    code, payload = preflight(root, args.automation_id)
    if (payload.get("work_contract") or {}).get("review_sync_required"):
        sync_code, reconciliation = sync_review(root)
        if sync_code != 0 or reconciliation.get("issues"):
            print(json.dumps({"verdict": "blocked", "required_action": "review_sync", "reconciliation": reconciliation}, ensure_ascii=False, sort_keys=True))
            return 4
        code, payload = preflight(root, args.automation_id)
    if payload["verdict"] == "no_work":
        if not args.quiet_no_work:
            print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        return 0
    if payload["verdict"] == "blocked":
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 4
    if code != 2:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return code or 1
    semantic = (payload.get("work_contract") or {}).get("semantic") or {}
    if not semantic.get("assignments"):
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        return 4
    if not command:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 2

    from librarian.contracts import content_sha256, load_json
    from librarian.paths import RUNTIME_DIR
    from librarian.storage import atomic_write_json
    diagnostic = root / RUNTIME_DIR / "automation" / f"no-progress-{content_sha256(args.automation_id)[:20]}.json"
    dispatch_key = content_sha256({"input_fingerprint": payload["input_fingerprint"], "command_sha256": content_sha256(command)})
    if diagnostic.is_file() and not args.retry_no_progress:
        try:
            previous = load_json(diagnostic)
        except (OSError, ValueError):
            print(json.dumps({"verdict": "blocked", "reason": "Preserve and inspect the unreadable scheduled no-progress diagnostic before retrying."}))
            return 4
        if previous.get("dispatch_key") == dispatch_key:
            print(json.dumps({"verdict": "blocked", "reason": "The previous unchanged dispatch made no terminal progress. Diagnose in a foreground run; --retry-no-progress explicitly permits one new attempt.", "diagnostic_path": diagnostic.relative_to(root).as_posix()}))
            return 4

    environment = dict(os.environ)
    environment.update(
        {
            "LLM_WIKI_AUTOMATION_ID": args.automation_id,
            "LLM_WIKI_TRIGGER": "scheduled",
            "LLM_WIKI_PREFLIGHT_ID": payload["preflight_id"],
            "LLM_WIKI_INPUT_FINGERPRINT": payload["input_fingerprint"],
            "LLM_WIKI_HOST_PROFILE": json.dumps(
                (payload.get("work_contract") or {}).get(
                    "host_profile",
                    {},
                ),
                ensure_ascii=False,
                sort_keys=True,
            ),
        }
    )
    result = subprocess.run(
        command,
        cwd=root,
        env=environment,
        check=False,
    )
    _, after = preflight(root, args.automation_id)
    if after.get("input_fingerprint") == payload["input_fingerprint"] and after.get("verdict") == "work_required":
        atomic_write_json(diagnostic, {"dispatch_key": dispatch_key, "input_fingerprint": payload["input_fingerprint"], "preflight_id": payload["preflight_id"], "agent_exit_code": result.returncode, "outcome": "no_terminal_progress", "retry_authorized": args.retry_no_progress})
        print(json.dumps({"verdict": "blocked", "reason": "Agent exited without terminal progress; unchanged scheduled retries are stopped.", "diagnostic_path": diagnostic.relative_to(root).as_posix()}))
        return result.returncode or 4
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
