"""Thin adapter over the dependency-free hidden vault-layout bootstrap."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any, Dict, Sequence


def layout_bootstrap_available(root: Path) -> bool:
    return (
        root / ".wanderloots-llm-wiki" / "bootstrap" / "layout.py"
    ).is_file()


def _bootstrap(root: Path) -> ModuleType:
    path = root / ".wanderloots-llm-wiki" / "bootstrap" / "layout.py"
    if not path.is_file():
        raise RuntimeError(
            "vault layout bootstrap is missing: "
            ".wanderloots-llm-wiki/bootstrap/layout.py"
        )
    spec = importlib.util.spec_from_file_location("llm_wiki_layout_bootstrap", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("could not load the vault layout bootstrap")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def layout_report(root: Path) -> Dict[str, Any]:
    return _bootstrap(root).check_layout(root)


def layout_plan(
    root: Path, component_names: Sequence[str] | None = None
) -> Dict[str, Any]:
    return _bootstrap(root).plan_repair(root, component_names)


def layout_apply(
    root: Path,
    plan_id: str,
    component_names: Sequence[str] | None = None,
) -> Dict[str, Any]:
    return _bootstrap(root).apply_repair(root, plan_id, component_names)


def layout_recover(root: Path) -> Dict[str, Any]:
    return _bootstrap(root).recover_repair(root)
