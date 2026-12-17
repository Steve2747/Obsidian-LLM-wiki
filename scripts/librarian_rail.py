#!/usr/bin/env python3

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from librarian.rail_server import RailApplication, RailSecurityError  # noqa: E402
from librarian.settings import load_effective_policy  # noqa: E402


FOREGROUND_TRIGGERS = {"interactive", "manual"}


def should_auto_open(
    trigger: str,
    runtime: str,
    no_open: bool,
) -> bool:
    return (
        not no_open
        and trigger in FOREGROUND_TRIGGERS
        and runtime not in {"docker", "headless"}
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="run the local LLM Wiki browser rail")
    parser.add_argument("--root", default=str(ROOT), help="LLM Wiki root")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--allow-remote", action="store_true")
    parser.add_argument("--no-open", action="store_true")
    parser.add_argument(
        "--trigger",
        choices=[
            "interactive",
            "manual",
            "scheduled",
            "background",
            "script",
        ],
        default="interactive",
        help="only foreground interactive/manual triggers may open a browser",
    )
    args = parser.parse_args()

    from librarian.locations import resolve_locations
    locations = resolve_locations(Path(args.root))
    root = locations.library_root
    policy = load_effective_policy(root)
    host = args.host if args.host is not None else policy["rail"]["host"]
    port = args.port if args.port is not None else policy["rail"]["port"]
    try:
        rail = RailApplication(
            root,
            host=host,
            port=port,
            allow_remote=args.allow_remote,
            restart_on_move=ROOT == root,
        )
    except (OSError, RailSecurityError) as exc:
        print(f"rail: {exc}", file=sys.stderr)
        if isinstance(exc, OSError) and port:
            print(
                f"rail: requested vault {locations.vault_root}; LLM Wiki {root}. "
                f"Port {port} is unavailable, so this launch did not open that vault. "
                "An existing server may belong to another vault or active work. "
                "Keep other vaults and unknown work running; choose an explicit stable alternative with --port.",
                file=sys.stderr,
            )
        return 2
    runtime = os.environ.get("LLM_WIKI_RUNTIME", "").lower()
    should_open = should_auto_open(
        args.trigger,
        runtime,
        args.no_open,
    )
    print(rail.url, flush=True)
    print(f"Current Studio link above: Obsidian vault {locations.vault_root}; LLM Wiki {root}", flush=True)
    if args.trigger in FOREGROUND_TRIGGERS:
        print(
            "Obsidian Web Viewer: " + rail.obsidian_url,
            flush=True,
        )
    try:
        rail.serve_forever(open_browser=should_open)
    except KeyboardInterrupt:
        pass
    finally:
        rail.server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
