from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from .review import list_cases
from .runs import load_receipts
from .verification import verification_snapshot


def status_snapshot(root: Path) -> Dict[str, Any]:
    raw_count = (
        len(
            [
                path
                for path in (root / "Raw").rglob("*.md")
                if path.name != "index.md"
            ]
        )
        if (root / "Raw").exists()
        else 0
    )
    wiki_count = 0
    if (root / "Wiki").exists():
        wiki_count = len(
            [
                path
                for path in (root / "Wiki").rglob("*.md")
                if path.name not in {"index.md", "log.md"} and not path.name.startswith("log-")
            ]
        )
    cases = list_cases(root)
    active_cases = [case for case in cases if case["status"] != "resolved"]
    by_status: Dict[str, int] = {}
    by_type: Dict[str, int] = {}
    for case in cases:
        by_status[case["status"]] = by_status.get(case["status"], 0) + 1
        by_type[case["case_type"]] = by_type.get(case["case_type"], 0) + 1
    receipts = load_receipts(root)
    return {
        "layers": {
            "raw": {"label": "Raw", "medallion": "bronze", "count": raw_count},
            "review": {"label": "Review", "medallion": "silver", "count": len(active_cases)},
            "wiki": {"label": "Wiki", "medallion": "gold", "count": wiki_count},
        },
        "review": {
            "by_status": by_status,
            "by_type": by_type,
            "total_cases": len(cases),
            "active_cases": len(active_cases),
        },
        "receipts": {"count": len(receipts)},
        "verification": verification_snapshot(root),
    }
