#!/usr/bin/env python3

"""Dedicated v2 launcher that cannot collide with a customized v1 wiki tool."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


sys.dont_write_bytecode = True
SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from librarian.cli import add_librarian_actions, run_librarian  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run the vault-local v2 Agentic Librarian."
    )
    parser.add_argument("--root", help="override the LLM Wiki vault root")
    add_librarian_actions(parser)
    args = parser.parse_args()
    root = (
        Path(args.root).expanduser().resolve()
        if args.root
        else SCRIPT_DIR.parent
    )
    return run_librarian(args, root)


if __name__ == "__main__":
    raise SystemExit(main())
