#!/usr/bin/env python3

"""Beginner-facing launcher for the canonical Agentic Librarian upgrader.

This file deliberately contains no migration rules. It selects a target,
previews the declared upgrade edge, and delegates every mutation to the same
``librarian upgrade`` command used by agents and advanced users.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
KIT_ROOT = SCRIPT_DIR.parent
ENGINE = SCRIPT_DIR / "librarian_tool.py"


class LauncherError(RuntimeError):
    pass


def _path_from_input(value: str) -> Path:
    value = value.strip()
    if not value:
        raise LauncherError("No LLM Wiki folder was selected.")
    if os.name != "nt":
        try:
            parts = shlex.split(value)
        except ValueError as exc:
            raise LauncherError(f"The folder path could not be read: {exc}") from exc
        if len(parts) == 1:
            value = parts[0]
    else:
        value = value.strip('"')
    target = Path(value).expanduser().resolve()
    if not target.is_dir():
        raise LauncherError(f"The selected folder does not exist: {target}")
    return target


def _select_target(explicit: str | None) -> Path:
    if explicit:
        return _path_from_input(explicit)
    print("\nUpgrade an existing LLM Wiki to Library 2.1")
    print("Your existing folder stays in place. Nothing changes during preview.")
    print("Drag or paste the existing LLM Wiki folder here, then press Enter:")
    try:
        return _path_from_input(input("> "))
    except EOFError as exc:
        raise LauncherError(
            "No folder was provided. Re-run with --target /path/to/your/wiki."
        ) from exc


def _engine(target: Path, action: list[str]) -> dict[str, Any]:
    command = [
        sys.executable,
        "-B",
        str(ENGINE),
        "--root",
        str(target),
        "upgrade",
        "--source",
        str(KIT_ROOT),
        *action,
        "--format",
        "json",
    ]
    return _run_engine(command)


def _run_engine(command: list[str], plan: dict[str, Any] | None = None) -> dict[str, Any]:
    result = subprocess.run(command, cwd=KIT_ROOT, capture_output=True, text=True,
                            input=json.dumps(plan) if plan is not None else None, check=False)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise LauncherError("The canonical tool stopped. Inspect its result before retrying or recovering."
                            + (f"\n\n{detail}" if detail else ""))
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise LauncherError("The canonical tool returned an unreadable result.") from exc


def _organization(target: Path, action: str, extra: list[str], plan: dict[str, Any] | None = None) -> dict[str, Any]:
    return _run_engine([sys.executable, "-B", str(ENGINE), "--root", str(target),
                        "organization", action, *extra], plan)


def _layout_choice(args: argparse.Namespace) -> str:
    if args.layout:
        return args.layout
    if args.yes or args.format == "json" or args.preview:
        return "keep"
    print("\nAfter the software upgrade:")
    print("1. Keep my current folders (default)")
    print("2. Move a root-layout Wiki into LLM Wiki/ (reviewed separately in this journey)")
    answer = input("Folder choice [1]: ").strip().lower()
    if answer in {"", "1", "keep"}:
        return "keep"
    if answer in {"2", "move", "consolidate"}:
        return "consolidate"
    raise LauncherError("Choose 1 to keep folders or 2 to consolidate.")


def _consolidate(target: Path, args: argparse.Namespace) -> dict[str, Any]:
    quiesced = args.quiesced
    if not quiesced and args.format == "text" and not args.yes:
        quiesced = input("Writers closed, sync paused on all devices, local files hydrated? [y/N] ").strip().lower() in {"y", "yes"}
    extra = ["--operation", "library_consolidation", "--destination", args.destination or "LLM Wiki"]
    if quiesced:
        extra.append("--quiesced")
    plan = _organization(target, "preview", extra)
    if args.format == "text":
        print("\nFolder migration preview — the software upgrade is already applied.")
        print(f"Destination: {plan['destination']} — {len(plan['records'])} files")
        if plan.get("legacy_archive"):
            archive = plan["legacy_archive"]
            print(f"Preserve {len(archive['entries'])} obsolete tool files in {archive['path']} before retiring their original paths.")
        print(f"Exact plan: {plan['plan_id']}")
        for item in plan.get("blocked", []):
            print(f"Blocked: {item['path']}: {item['reason']}")
        print("External profiles, mounts, schedulers and custom links require separate review. No credentials or external bindings are moved.")
    if not plan["safe_to_apply"]:
        return {"status": "blocked", "plan": plan}
    if not _confirmed(args.yes):
        return {"status": "not_applied", "plan": plan}
    applied = _organization(target, "apply", ["--plan-file", "-", "--plan-id", plan["plan_id"]], plan)
    if args.format == "text":
        print(f"\nFolder migration applied. Open {plan['destination']}/LLM Wiki Home.md.")
        print(f"Folder recovery/rollback plan: {plan['plan_id']}")
        print("Undo the folder migration before undoing the software upgrade; later edits remain protected.")
    return {"status": "applied", "plan_id": plan["plan_id"], "applied": applied}


def _attach(args: argparse.Namespace) -> int:
    """Thin guided handoff to the existing fresh-component transaction path."""
    if not args.target:
        print("\nAdd a fresh LLM Wiki to an existing vault")
        print("Keep this update package separate. Paste or drag the host vault folder:")
    target = _path_from_input(args.target or input("> "))
    destination = args.destination
    config = args.obsidian_config_dir
    if not destination:
        destination = input("New folder inside that vault [LLM Wiki]: ").strip() or "LLM Wiki"
    if not config:
        config = input("Actual Obsidian configuration folder [.obsidian]: ").strip() or ".obsidian"
    digest = args.component_sha256
    if not digest:
        declaration = KIT_ROOT.parent / "fresh-attachment.json"
        if not declaration.is_file():
            raise LauncherError("Keep the extracted package together, or provide its declared --component-sha256.")
        declared = json.loads(declaration.read_text())
        if declared.get("component_directory") != KIT_ROOT.name:
            raise LauncherError("Package hash declaration does not identify this fresh component.")
        digest = declared["descriptor_sha256"]
    quiesced = args.quiesced
    if not quiesced and args.format == "text":
        quiesced = input("Writers closed, sync paused on all devices, local files hydrated? [y/N] ").strip().lower() in {"y", "yes"}
    common = ["--target-vault", str(target), "--destination", destination,
              "--obsidian-config-dir", config, "--component-sha256", digest]
    if quiesced:
        common.append("--quiesced")
    def run(action: str, extra: list[str] | None = None, plan: dict[str, Any] | None = None):
        return _run_engine([sys.executable, "-B", str(ENGINE), "--root", str(KIT_ROOT),
                            "attach", action, *common, *(extra or [])], plan)
    if args.rollback:
        if not _confirmed(args.yes):
            result = {"status": "rollback_cancelled"}
        else:
            result = run("rollback", ["--plan-id", args.rollback])
    else:
        plan = run("preview")
        if args.format == "text":
            print("\nPreview complete — no files changed.")
            print(f"Host vault: {target}\nNew LLM Wiki: {destination}\nObsidian configuration: {config}")
            print(f"Plan: {plan['plan_id']} — {len(plan['configuration_records'])} exact creates")
            print("Existing host notes, templates, plugins, bookmarks and settings stay untouched.")
            for item in plan.get("blocked", []):
                print("Blocked: " + item["reason"])
        result = {"status": "previewed", "plan": plan}
        if not args.preview and plan["safe_to_apply"] and _confirmed(args.yes):
            result = run("apply", ["--plan-file", "-", "--plan-id", plan["plan_id"]], plan)
            if args.format == "text":
                print(f"\nFresh LLM Wiki attached. Open {destination}/LLM Wiki Home.md in your vault.")
                print(f"Run tools and Launch Decision Studio inside {destination}.")
                print(f"Recovery/rollback plan ID: {plan['plan_id']}")
        elif args.format == "text":
            print("No files changed. Run this launcher again when ready.")
    if args.format == "json":
        print(json.dumps(result, indent=2, sort_keys=True))
    elif args.rollback:
        print(json.dumps(result, indent=2))
    return 0


def _preview(target: Path) -> tuple[dict[str, Any], dict[str, int]]:
    payload = _engine(target, ["--dry-run"])
    plan = payload["plan"]
    counts = Counter(
        operation.get("action", "unknown")
        for operation in plan.get("operations", [])
    )
    return payload, dict(sorted(counts.items()))


def _print_preview(target: Path, payload: dict[str, Any], counts: dict[str, int]) -> None:
    plan = payload["plan"]
    print("\nPreview complete — no files changed.")
    print(f"Existing Wiki: {target}")
    print(f"Upgrade: {plan['from_version']} → {plan['to_version']}")
    print(
        "Plan: "
        + ", ".join(f"{name} {count}" for name, count in counts.items())
    )
    collisions = len(plan.get("collisions", []))
    if collisions:
        print(
            f"Review later: {collisions} customized or occupied "
            f"path{'s' if collisions != 1 else ''}; your copies stay unchanged."
        )
    else:
        print("Review later: none. No customization conflict was found.")
    retired = plan.get("retired_assets", {})
    if retired.get("archived"):
        print(f"Archive {len(retired['archived'])} unchanged obsolete v1 tool files: {retired['archive_path']}")
        print("Their old runnable paths are retired in the same transaction. Upgrade rollback restores the originals.")
    if retired.get("preserved"):
        print(f"Keep {len(retired['preserved'])} customized/protected old tool files unchanged; these require separate compatibility review before a folder move.")
    print("Raw, Wiki, and unknown member files are outside replacement scope.")


def _confirmed(assume_yes: bool) -> bool:
    if assume_yes:
        return True
    try:
        answer = input("\nApply this exact preview now? [y/N] ").strip().lower()
    except EOFError:
        return False
    return answer in {"y", "yes"}


def _json_result(
    *,
    status: str,
    target: Path,
    preview: dict[str, Any] | None = None,
    counts: dict[str, int] | None = None,
    applied: dict[str, Any] | None = None,
    rollback: dict[str, Any] | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "status": status,
        "target": str(target),
        "source": str(KIT_ROOT),
    }
    result["location_confirmation"] = _location_handoff(target)
    if preview is not None:
        plan = preview["plan"]
        result.update(
            {
                "upgrade_id": plan["upgrade_id"],
                "from_version": plan["from_version"],
                "to_version": plan["to_version"],
                "action_counts": counts or {},
                "collision_count": len(plan.get("collisions", [])),
                "raw_wiki_preserved": plan.get("baseline", {}).get(
                    "unknown_paths_preserved"
                )
                is True,
            }
        )
    if preview is not None and preview["plan"].get("retired_assets"):
        result["retired_assets"] = preview["plan"]["retired_assets"]
    if applied is not None:
        result.update(
            {
                "receipt_id": applied["receipt"]["receipt_id"],
                "review_case_count": len(applied.get("cases", [])),
                "idempotent_replay": applied.get("idempotent_replay", False),
            }
        )
    if rollback is not None:
        result.update(
            {
                "receipt_id": rollback["receipt"]["receipt_id"],
                "idempotent_replay": rollback.get("idempotent_replay", False),
            }
        )
    return result


def _location_handoff(target: Path) -> dict[str, Any]:
    from librarian.locations import resolve_locations
    locations = resolve_locations(target)
    return {"outer_library": str(locations.vault_root),
            "llm_wiki_root": str(locations.library_root),
            "profile": "librarian", "profile_connection_checked": False,
            "next_step": "Open Decision Studio → Settings → Components. Keep these detected locations and confirm the Librarian connection, or review a move/name change first and reopen Studio there. Cancel is always available. Software upgrade preserves the existing layout and profile settings."}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Preview, apply, or roll back the declared Agentic Librarian update."
        )
    )
    parser.add_argument("--route", choices=["upgrade", "attach"], help="defaults to the packaged component type")
    parser.add_argument("--layout", choices=["keep", "consolidate"], help="keep folders (default), or preview/apply same-vault consolidation after upgrading")
    parser.add_argument("--consolidation-plan-id", help="roll back this exact folder migration before --rollback UPGRADE_ID")
    parser.add_argument("--destination", help="new vault-relative folder for attachment or consolidation; defaults to LLM Wiki")
    parser.add_argument("--obsidian-config-dir", help="actual host configuration folder for fresh attachment")
    parser.add_argument("--component-sha256", help="declared descriptor hash; defaults to the package declaration")
    parser.add_argument("--quiesced", action="store_true", help="writers closed, sync paused on all devices, local files hydrated")
    parser.add_argument(
        "--target",
        help="existing LLM Wiki folder; omit to paste or drag it interactively",
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--preview",
        action="store_true",
        help="preview only; never write to the existing Wiki",
    )
    action.add_argument(
        "--apply",
        action="store_true",
        help="preview, then apply after confirmation",
    )
    action.add_argument(
        "--rollback",
        metavar="UPGRADE_ID",
        help="safely compensate a previously applied upgrade",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="accept the apply or rollback confirmation (for an agent or test)",
    )
    parser.add_argument("--format", choices=["text", "json"], default="text")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        route = args.route or ("attach" if (KIT_ROOT / ".wanderloots-llm-wiki/fresh-component.json").is_file() else "upgrade")
        if route == "attach":
            return _attach(args)
        target = _select_target(args.target)
        if args.consolidation_plan_id and not args.rollback:
            raise LauncherError("--consolidation-plan-id is only used with --rollback.")
        if args.rollback:
            if not _confirmed(args.yes):
                result = _json_result(status="rollback_cancelled", target=target)
            else:
                if args.consolidation_plan_id:
                    _organization(target, "rollback", ["--plan-id", args.consolidation_plan_id])
                rolled_back = _engine(target, ["--rollback", args.rollback])
                result = _json_result(
                    status="rolled_back",
                    target=target,
                    rollback=rolled_back,
                )
                if args.format == "text":
                    print("\nUpgrade rolled back safely.")
                    print(f"Receipt: {result['receipt_id']}")
            if args.format == "json":
                print(json.dumps(result, indent=2, sort_keys=True))
            return 0

        layout = _layout_choice(args)
        preview, counts = _preview(target)
        guided_apply = not args.preview
        if args.format == "text":
            _print_preview(target, preview, counts)
            if layout == "consolidate":
                print("Folder choice: consolidate after the software upgrade. Its exact folder/file preview and confirmation follow that upgrade; this preview covers software changes only.")
        if not guided_apply:
            result = _json_result(
                status="previewed",
                target=target,
                preview=preview,
                counts=counts,
            )
        elif not _confirmed(args.yes):
            result = _json_result(
                status="previewed_not_applied",
                target=target,
                preview=preview,
                counts=counts,
            )
            if args.format == "text":
                print("No files changed. You can run this launcher again anytime.")
        else:
            applied = _engine(target, ["--apply", "--plan-sha256", preview["plan_sha256"]])
            result = _json_result(
                status="applied",
                target=target,
                preview=preview,
                counts=counts,
                applied=applied,
            )
            if layout == "consolidate":
                try:
                    result["folder_migration"] = _consolidate(target, args)
                except LauncherError as exc:
                    result["folder_migration"] = {"status": "stopped", "error": str(exc)}
                if result["folder_migration"]["status"] != "applied":
                    result["status"] = "applied_layout_pending"
            result["location_confirmation"] = _location_handoff(target)
            if args.format == "text":
                print("\nSoftware upgrade applied safely.")
                print("Outer Library / Obsidian vault: " + result["location_confirmation"]["outer_library"])
                print("Inner LLM Wiki / LLM_WIKI_ROOT: " + result["location_confirmation"]["llm_wiki_root"])
                print(result["location_confirmation"]["next_step"])
                print(f"Receipt: {result['receipt_id']}")
                if result["review_case_count"]:
                    print(
                        f"Next: review {result['review_case_count']} protected "
                        "customization choice(s) in Decision Studio or Review/index.md."
                    )
                else:
                    home = (args.destination or "LLM Wiki") + "/LLM Wiki Home.md" if result.get("folder_migration", {}).get("status") == "applied" else "LLM Wiki Home.md"
                    print(f"Next: open the upgraded vault at {home}.")
                if result.get("folder_migration", {}).get("status") == "blocked":
                    print("Your software is upgraded and the current folders are preserved. Resolve the listed migration blockers before using Decision Studio's Reorganize Library files action.")
                elif result.get("folder_migration", {}).get("status") == "not_applied":
                    print("Your software is upgraded. The folder move was not applied; your current layout remains.")
                elif result.get("folder_migration", {}).get("status") == "stopped":
                    print("The folder migration stopped; the software upgrade is applied. Inspect this result before retrying or recovering:")
                    print(result["folder_migration"]["error"])
                elif layout == "keep":
                    print("Current folders kept. Optional consolidation is also available later in Decision Studio → Settings → Components → Reorganize Library files. Git/worktrees and mixed content are excluded.")
                print(
                    "Rollback remains available by exact upgrade ID: "
                    f"{result['upgrade_id']}"
                )
        result["layout_choice"] = layout
        if args.format == "json":
            print(json.dumps(result, indent=2, sort_keys=True))
        return 2 if result["status"] == "applied_layout_pending" else 0
    except (LauncherError, OSError, ValueError, KeyError, EOFError) as exc:
        if args.format == "json":
            print(json.dumps({"status": "stopped", "error": str(exc)}, indent=2))
        else:
            print(f"\nStopped safely: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
