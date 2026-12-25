"""Optional Hermes bridge for the vault-local Agentic Librarian."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .schemas import LLM_WIKI_LIBRARIAN
from .tools import handle_librarian, run_action


def _slash_command(raw_args: str) -> str:
    action = raw_args.strip() or "status"
    if action == "help":
        return (
            "Usage: /librarian "
            "[status|doctor|preflight|complete|project_review|review_sync|memory_check|"
            "knowledge_status|molecular_status|molecular_project|molecular_lint]"
        )
    try:
        return json.dumps(run_action(action), ensure_ascii=False, sort_keys=True)
    except Exception as exc:
        return json.dumps({"success": False, "error": str(exc)})


def _cli_handler(args: argparse.Namespace) -> None:
    result = run_action(
        getattr(args, "librarian_action", "status"),
        getattr(args, "vault_root", None),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))


def _setup_cli(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "librarian_action",
        nargs="?",
        default="status",
        choices=[
            "status",
            "doctor",
            "preflight",
            "complete",
            "project_review",
            "review_sync",
            "memory_check",
            "knowledge_status",
            "molecular_status",
            "molecular_project",
            "molecular_lint",
        ],
    )
    parser.add_argument("--vault-root")
    parser.set_defaults(func=_cli_handler)


def register(ctx) -> None:
    ctx.register_tool(
        name="llm_wiki_librarian",
        toolset="agentic_librarian",
        schema=LLM_WIKI_LIBRARIAN,
        handler=handle_librarian,
        description="Call the vault-local deterministic LLM Wiki librarian.",
    )
    ctx.register_command(
        "librarian",
        handler=_slash_command,
        description="Inspect or sync the current LLM Wiki",
        args_hint=(
            "[status|doctor|preflight|complete|project_review|review_sync|memory_check|"
            "knowledge_status|molecular_status|molecular_project|molecular_lint]"
        ),
    )
    ctx.register_cli_command(
        name="librarian",
        help="Call the vault-local LLM Wiki librarian",
        setup_fn=_setup_cli,
        handler_fn=_cli_handler,
    )
    ctx.register_skill(
        "agentic-librarian",
        Path(__file__).parent / "skills" / "agentic-librarian" / "SKILL.md",
    )
