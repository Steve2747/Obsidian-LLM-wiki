#!/usr/bin/env python3

"""Dependency-free checker and recovery tool for the v2 vault layout.

This file deliberately lives outside ``scripts/`` and ``Schema/`` so it can
still diagnose and restore those directories when a person has reorganized
them in Obsidian or Finder/File Explorer.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Sequence


BOOTSTRAP_VERSION = "1.0.0"
CONTROL_DIR = ".wanderloots-llm-wiki"
RUNTIME_DIR = f"{CONTROL_DIR}/runtime/layout-repair"
DURABLE_DIR = f"{CONTROL_DIR}/durable/layout-repairs"

# Only kit-owned infrastructure is eligible for automatic restoration. The
# knowledge layers and member-editable templates are diagnosed but never moved.
COMPONENTS: Dict[str, Dict[str, Any]] = {
    "scripts": {
        "repairable": True,
        "required": True,
        "markers": [
            "librarian_tool.py",
            "librarian/cli.py",
            "librarian/contracts.py",
        ],
    },
    "Schema": {
        "repairable": True,
        "required": True,
        "markers": [
            "librarian-policy.json",
            "librarian-settings.schema.json",
            "kit-manifests/v2.json",
        ],
    },
    "rail": {
        "repairable": True,
        "required": False,
        "markers": ["index.html", "rail.js", "rail.css"],
    },
    "automation": {
        "repairable": True,
        "required": False,
        "markers": ["run_if_needed.py", "hermes_cron.py"],
    },
    "docs": {
        "repairable": True,
        "required": False,
        "markers": ["v2/new-install.md", "v2/support.md"],
    },
    "Raw": {
        "repairable": False,
        "required": True,
        "markers": ["index.md"],
    },
    "Review": {
        "repairable": False,
        "required": True,
        "markers": ["index.md"],
    },
    "Wiki": {
        "repairable": False,
        "required": True,
        "markers": ["index.md", "catalog.jsonl"],
    },
    "_templates": {
        "repairable": False,
        "required": True,
        "markers": ["concept-note.md", "entity-note.md", "topic-note.md"],
    },
}

SKIP_DIRS = {
    ".git",
    ".obsidian",
    CONTROL_DIR,
    ".trash",
    ".Trashes",
    "__pycache__",
    "node_modules",
}
SKIP_FILES = {".DS_Store", "Thumbs.db"}
MAX_DEPTH = 5
MAX_FILES = 20_000
MAX_BYTES = 1_000_000_000


class LayoutError(RuntimeError):
    """Raised when a layout operation cannot be proved safe."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _inside(root: Path, path: Path) -> bool:
    try:
        path.resolve(strict=False).relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False
    ) as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def _json_hash(payload: Any) -> str:
    canonical = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _marker_match(candidate: Path, markers: Sequence[str]) -> bool:
    return candidate.is_dir() and not candidate.is_symlink() and all(
        (candidate / marker).is_file() for marker in markers
    )


def _walk_directories(root: Path) -> Iterable[Path]:
    root = root.resolve()
    for current, directories, _files in os.walk(root, followlinks=False):
        current_path = Path(current)
        depth = len(current_path.relative_to(root).parts)
        directories[:] = [
            name
            for name in directories
            if name not in SKIP_DIRS
            and not (current_path / name).is_symlink()
            and depth < MAX_DEPTH
        ]
        for name in directories:
            yield current_path / name


def _tree_digest(path: Path) -> Dict[str, Any]:
    if not path.is_dir() or path.is_symlink():
        raise LayoutError(f"unsafe or missing directory: {path}")
    digest = hashlib.sha256()
    files = 0
    total_bytes = 0
    for item in sorted(path.rglob("*"), key=lambda value: value.as_posix()):
        if item.is_symlink():
            raise LayoutError(f"symbolic links are not eligible for repair: {item}")
        relative = item.relative_to(path).as_posix()
        if any(part in SKIP_DIRS for part in item.relative_to(path).parts):
            continue
        if item.is_dir() or item.name in SKIP_FILES:
            continue
        if not item.is_file():
            raise LayoutError(f"unsupported filesystem entry: {item}")
        files += 1
        total_bytes += item.stat().st_size
        if files > MAX_FILES or total_bytes > MAX_BYTES:
            raise LayoutError(f"directory exceeds bounded repair limits: {path}")
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        with item.open("rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
        digest.update(b"\0")
    return {
        "sha256": digest.hexdigest(),
        "file_count": files,
        "byte_count": total_bytes,
    }


def _candidate_map(root: Path) -> Dict[str, List[Path]]:
    candidates: Dict[str, List[Path]] = {name: [] for name in COMPONENTS}
    for directory in _walk_directories(root):
        for name, definition in COMPONENTS.items():
            if not definition["repairable"]:
                continue
            expected = root / name
            if directory == expected:
                continue
            if _marker_match(directory, definition["markers"]):
                candidates[name].append(directory)
    return candidates


def check_layout(root: Path) -> Dict[str, Any]:
    root = root.expanduser().resolve()
    if not root.is_dir():
        raise LayoutError(f"vault root is not a directory: {root}")
    candidate_map = _candidate_map(root)
    components: List[Dict[str, Any]] = []
    for name, definition in COMPONENTS.items():
        expected = root / name
        expected_matches = _marker_match(expected, definition["markers"])
        alternatives = sorted(
            (_relative(root, item) for item in candidate_map[name]),
            key=str.casefold,
        )
        if expected_matches:
            status = "healthy"
        elif expected.exists():
            status = "conflict"
        elif len(alternatives) == 1:
            status = "misplaced"
        elif len(alternatives) > 1:
            status = "ambiguous"
        else:
            status = "missing"
        components.append(
            {
                "component": name,
                "expected_path": name,
                "status": status,
                "required": bool(definition["required"]),
                "repairable": bool(definition["repairable"]),
                "candidates": alternatives,
            }
        )

    required_issues = [
        item
        for item in components
        if item["required"] and item["status"] != "healthy"
    ]
    warnings = [
        item
        for item in components
        if not item["required"] and item["status"] != "healthy"
    ]
    return {
        "schema_version": "1.0.0",
        "bootstrap_version": BOOTSTRAP_VERSION,
        "checked_at": _utc_now(),
        "root": str(root),
        "ok": not required_issues,
        "core_ready": not required_issues,
        "components": components,
        "required_issue_count": len(required_issues),
        "warning_count": len(warnings),
        "recovery_command": (
            "python3 .wanderloots-llm-wiki/bootstrap/layout.py repair --root ."
        ),
    }


def plan_repair(
    root: Path, component_names: Sequence[str] | None = None
) -> Dict[str, Any]:
    root = root.expanduser().resolve()
    report = check_layout(root)
    selected = set(component_names or COMPONENTS)
    unknown = selected.difference(COMPONENTS)
    if unknown:
        raise LayoutError("unknown component(s): " + ", ".join(sorted(unknown)))
    moves: List[Dict[str, Any]] = []
    blocked: List[Dict[str, Any]] = []
    for item in report["components"]:
        if item["component"] not in selected or item["status"] == "healthy":
            continue
        if (
            item["repairable"]
            and item["status"] == "misplaced"
            and len(item["candidates"]) == 1
        ):
            source = root / item["candidates"][0]
            target = root / item["expected_path"]
            if not _inside(root, source) or not _inside(root, target):
                raise LayoutError("repair path escaped the selected vault root")
            moves.append(
                {
                    "component": item["component"],
                    "source": item["candidates"][0],
                    "target": item["expected_path"],
                    "before": _tree_digest(source),
                }
            )
        else:
            blocked.append(
                {
                    "component": item["component"],
                    "status": item["status"],
                    "reason": (
                        "member knowledge and templates require manual placement"
                        if not item["repairable"]
                        else "repair requires one unique source and an empty target"
                    ),
                    "candidates": item["candidates"],
                }
            )
    plan_identity = {
        "bootstrap_version": BOOTSTRAP_VERSION,
        "root_name": root.name,
        "moves": moves,
        "blocked": blocked,
    }
    plan_id = "layout_" + _json_hash(plan_identity)[:20]
    component_flags = "".join(
        " --component " + name for name in (component_names or [])
    )
    return {
        "schema_version": "1.0.0",
        "bootstrap_version": BOOTSTRAP_VERSION,
        "created_at": _utc_now(),
        "root": str(root),
        "plan_id": plan_id,
        "safe_to_apply": bool(moves) and not any(
            item["component"] in selected
            and COMPONENTS[item["component"]]["required"]
            for item in blocked
        ),
        "moves": moves,
        "blocked": blocked,
        "model_calls": 0,
        "writes": 0,
        "apply_command": (
            "python3 .wanderloots-llm-wiki/bootstrap/layout.py repair "
            f"--root .{component_flags} --apply --plan-id {plan_id}"
        ),
    }


def _checkpoint_path(root: Path) -> Path:
    return root / RUNTIME_DIR / "checkpoint.json"


def _receipt_path(root: Path, receipt_id: str) -> Path:
    return root / DURABLE_DIR / f"{receipt_id}.json"


def _write_receipt(root: Path, checkpoint: Dict[str, Any]) -> Dict[str, Any]:
    receipt_id = checkpoint["receipt_id"]
    target = _receipt_path(root, receipt_id)
    if target.is_file():
        return json.loads(target.read_text(encoding="utf-8"))
    receipt = {
        "schema_version": "1.0.0",
        "bootstrap_version": BOOTSTRAP_VERSION,
        "receipt_id": receipt_id,
        "operation": "restore_canonical_layout",
        "actor": "human_confirmed_bootstrap",
        "completed_at": _utc_now(),
        "plan_id": checkpoint["plan_id"],
        "moves": checkpoint["moves"],
        "model_calls": 0,
    }
    _atomic_json(target, receipt)
    index_path = root / DURABLE_DIR / "index.jsonl"
    index_path.parent.mkdir(parents=True, exist_ok=True)
    with index_path.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {
                    "receipt_id": receipt_id,
                    "plan_id": checkpoint["plan_id"],
                    "completed_at": receipt["completed_at"],
                    "path": _relative(root, target),
                },
                ensure_ascii=False,
                sort_keys=True,
            )
            + "\n"
        )
    return receipt


def _finish_checkpoint(root: Path, checkpoint: Dict[str, Any]) -> Dict[str, Any]:
    for move in checkpoint["moves"]:
        source = root / move["source"]
        target = root / move["target"]
        before = move["before"]
        if target.is_dir() and not source.exists():
            after = _tree_digest(target)
            if after != before:
                raise LayoutError(
                    f"{move['component']}: restored directory no longer matches preview"
                )
            move["after"] = after
            move["status"] = "restored"
            _atomic_json(_checkpoint_path(root), checkpoint)
            continue
        if source.is_dir() and not target.exists():
            if _tree_digest(source) != before:
                raise LayoutError(
                    f"{move['component']}: source changed after the approved preview"
                )
            source.rename(target)
            after = _tree_digest(target)
            if after != before:
                raise LayoutError(
                    f"{move['component']}: post-move verification failed"
                )
            move["after"] = after
            move["status"] = "restored"
            _atomic_json(_checkpoint_path(root), checkpoint)
            continue
        raise LayoutError(
            f"{move['component']}: source/target state is ambiguous; no overwrite was attempted"
        )
    checkpoint["status"] = "completed"
    receipt = _write_receipt(root, checkpoint)
    checkpoint["receipt_path"] = _relative(
        root, _receipt_path(root, checkpoint["receipt_id"])
    )
    checkpoint["completed_at"] = receipt["completed_at"]
    _atomic_json(_checkpoint_path(root), checkpoint)
    return {
        "ok": True,
        "idempotent_replay": False,
        "plan_id": checkpoint["plan_id"],
        "receipt": receipt,
        "layout": check_layout(root),
    }


def apply_repair(
    root: Path,
    plan_id: str,
    component_names: Sequence[str] | None = None,
) -> Dict[str, Any]:
    root = root.expanduser().resolve()
    checkpoint_path = _checkpoint_path(root)
    if checkpoint_path.is_file():
        checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        if checkpoint.get("status") != "completed":
            raise LayoutError(
                "an interrupted layout repair exists; run the recover command"
            )
        if checkpoint.get("plan_id") == plan_id:
            receipt = json.loads(
                _receipt_path(root, checkpoint["receipt_id"]).read_text(
                    encoding="utf-8"
                )
            )
            return {
                "ok": True,
                "idempotent_replay": True,
                "plan_id": plan_id,
                "receipt": receipt,
                "layout": check_layout(root),
            }
    plan = plan_repair(root, component_names)
    if plan["plan_id"] != plan_id:
        raise LayoutError(
            "repair preview is stale; generate a new preview and confirm its exact plan_id"
        )
    if not plan["safe_to_apply"]:
        raise LayoutError("repair plan is blocked or contains no safe moves")
    receipt_id = "layout_" + datetime.now(timezone.utc).strftime(
        "%Y%m%dT%H%M%SZ"
    ) + "_" + plan_id[-8:]
    checkpoint = {
        "schema_version": "1.0.0",
        "bootstrap_version": BOOTSTRAP_VERSION,
        "status": "prepared",
        "created_at": _utc_now(),
        "plan_id": plan_id,
        "receipt_id": receipt_id,
        "moves": plan["moves"],
    }
    _atomic_json(checkpoint_path, checkpoint)
    return _finish_checkpoint(root, checkpoint)


def recover_repair(root: Path) -> Dict[str, Any]:
    root = root.expanduser().resolve()
    checkpoint_path = _checkpoint_path(root)
    if not checkpoint_path.is_file():
        return {"ok": True, "recovery": "not_needed", "layout": check_layout(root)}
    checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    if checkpoint.get("status") == "completed":
        return {
            "ok": True,
            "recovery": "already_completed",
            "layout": check_layout(root),
        }
    result = _finish_checkpoint(root, checkpoint)
    result["recovery"] = "completed"
    return result


def _print_text(payload: Mapping[str, Any]) -> None:
    if "layout" in payload and isinstance(payload["layout"], dict):
        report = payload["layout"]
    else:
        report = payload
    print("layout=" + ("healthy" if report.get("ok") else "needs_attention"))
    for item in report.get("components", []):
        if item["status"] != "healthy":
            print(
                f"{item['component']}={item['status']}"
                + (
                    " candidates=" + ",".join(item["candidates"])
                    if item.get("candidates")
                    else ""
                )
            )
    if payload.get("plan_id"):
        print("plan_id=" + str(payload["plan_id"]))
    if payload.get("apply_command"):
        print("apply_command=" + str(payload["apply_command"]))
    if payload.get("receipt"):
        print("receipt_id=" + str(payload["receipt"]["receipt_id"]))
    if not report.get("ok") and report.get("recovery_command"):
        print("recovery_command=" + str(report["recovery_command"]))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check or safely restore the Agentic Librarian vault layout."
    )
    parser.add_argument(
        "action", choices=["check", "repair", "recover"], help="bounded action"
    )
    parser.add_argument("--root", default=None, help="vault root (defaults to this kit)")
    parser.add_argument(
        "--component",
        action="append",
        choices=sorted(COMPONENTS),
        help="limit a repair preview to one or more named components",
    )
    parser.add_argument("--apply", action="store_true", help="apply an exact repair plan")
    parser.add_argument("--plan-id", help="exact plan identifier from the preview")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    args = parser.parse_args(argv)
    root = (
        Path(args.root).expanduser().resolve()
        if args.root
        else Path(__file__).resolve().parents[2]
    )
    try:
        marker = root / ".wanderloots-llm-wiki/locations.json"
        if marker.is_file():
            record = json.loads(marker.read_text())
            if record.get("role") == "vault" and record.get("library_root") != ".":
                rel = Path(record["library_root"])
                if rel.is_absolute() or ".." in rel.parts or "\\" in str(rel):
                    raise LayoutError("Unsafe Library discovery location")
                selected = root / rel
                if selected.is_symlink() or os.path.commonpath([str(root.resolve()), str(selected.resolve())]) != str(root.resolve()):
                    raise LayoutError("Unsafe Library discovery location")
                root = selected
        if args.action == "check":
            payload = check_layout(root)
        elif args.action == "recover":
            payload = recover_repair(root)
        elif args.apply:
            if not args.plan_id:
                raise LayoutError("--apply requires the exact --plan-id from preview")
            payload = apply_repair(root, args.plan_id, args.component)
        else:
            payload = plan_repair(root, args.component)
    except (LayoutError, OSError, ValueError, json.JSONDecodeError) as exc:
        payload = {"ok": False, "error": str(exc), "writes": 0}
        if args.format == "json":
            print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print("error=" + str(exc))
        return 1
    if args.format == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        _print_text(payload)
    if args.action == "check":
        return 0 if payload.get("ok") else 2
    if args.action == "repair" and not args.apply:
        return 0 if payload.get("safe_to_apply") or not payload.get("moves") else 2
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
