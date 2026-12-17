from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .adapters import HermesProfileAdapter
from .api import ExpansionAPI


def _api(args: argparse.Namespace) -> ExpansionAPI:
    adapter = HermesProfileAdapter(args.hermes_home, args.recovery_dir, args.hermes_command)
    return ExpansionAPI(args.index, {adapter.name: adapter})


def _json(value: object) -> None:
    print(json.dumps(value, indent=2, sort_keys=True, default=str))


def _common(parser: argparse.ArgumentParser, *, evidence: bool = True) -> None:
    parser.add_argument("--index", type=Path, required=True, help="Installed-component index outside target data")
    parser.add_argument("--hermes-home", type=Path, required=True)
    parser.add_argument("--recovery-dir", type=Path, required=True)
    parser.add_argument("--hermes-command", default="hermes")
    if evidence:
        parser.add_argument("--verified-staged-package", type=Path, required=True)
        parser.add_argument("--offer", default="offer.json", help="Offer path relative to verified payload_root")


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="wanderloots-expansions")
    sub = root.add_subparsers(dest="command", required=True)
    resolve = sub.add_parser("resolve")
    _common(resolve)
    preview = sub.add_parser("preview")
    _common(preview)
    preview.add_argument("component_id")
    offer_preview = sub.add_parser("offer-preview")
    _common(offer_preview)
    manifest = sub.add_parser("manifest")
    _common(manifest, evidence=False)
    manifest.add_argument("--release", type=Path, required=True)
    status = sub.add_parser("status")
    _common(status, evidence=False)
    status.add_argument("--release", type=Path, action="append", default=[])
    rollback_preview = sub.add_parser("rollback-preview")
    _common(rollback_preview, evidence=False)
    rollback_preview.add_argument("component_id")
    rollback = sub.add_parser("rollback")
    _common(rollback, evidence=False)
    rollback.add_argument("component_id")
    rollback.add_argument("--consent-plan-id", required=True)
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        api = _api(args)
        if args.command == "resolve":
            offer, components = api.resolve(args.verified_staged_package, args.offer)
            _json({"offer_id": offer["offer_id"], "version": offer["version"], "components": [component.__dict__ for component in components]})
        elif args.command == "preview":
            _json(api.preview(args.verified_staged_package, args.component_id, args.offer).to_dict())
        elif args.command == "offer-preview":
            offer, components = api.resolve(args.verified_staged_package, args.offer)
            _json(api.coordinator.preview_offer(offer, components).to_dict())
        elif args.command == "manifest":
            _json(api.manifest(args.release))
        elif args.command == "status":
            _json(api.status(tuple(args.release)))
        elif args.command == "rollback-preview":
            _json(api.preview_rollback(args.component_id))
        else:
            _json(api.rollback(args.component_id, args.consent_plan_id).__dict__)
        return 0
    except Exception as exc:
        _json({"status": "error", "error": str(exc)})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
