"""Small, optional first-run guidance for the three knowledge practices.

The guide is intentionally not a tour engine. It persists only the next step
and visibility in the hidden runtime directory, never in note frontmatter.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

from .paths import journey_state_path
from .runs import utc_now
from .storage import atomic_write_json, file_lock, read_json


JOURNEY_STATE_VERSION = "1.0.0"
JOURNEYS: Dict[str, Dict[str, Any]] = {
    "wiki": {
        "label": "Library",
        "invitation": "See how one source becomes dependable knowledge without learning the machinery first.",
        "steps": [
            {
                "title": "Bring in one source",
                "body": "Capture it in Raw. The Librarian keeps the source unchanged and prepares a proposal.",
            },
            {
                "title": "Review before you trust",
                "body": "Compare the exact proposal with its evidence, then approve, revise, defer, or reject it.",
            },
            {
                "title": "Use the Wiki as your library",
                "body": "Return to approved notes when you need dependable knowledge, without rereading every source.",
            },
        ],
    },
    "garden": {
        "label": "Garden",
        "invitation": "See how one Home and one path make cultivation feel small enough to begin.",
        "steps": [
            {
                "title": "Begin at one Home",
                "body": "Open your Garden Home and choose one path that deserves attention today.",
            },
            {
                "title": "Follow one connection",
                "body": "Open a linked note or one advisor suggestion. You decide whether the relationship matters.",
            },
            {
                "title": "Leave one human trace",
                "body": "Add a link, question, or seed in your own words, then return Home when you want another path.",
            },
        ],
    },
    "molecular_zettelkasten": {
        "label": "Molecular Workbench",
        "invitation": "See how a small question becomes an insight you write in your own words.",
        "steps": [
            {
                "title": "Bring one small question",
                "body": "Choose only the source or garden notes needed for the idea you want to understand.",
            },
            {
                "title": "Distill one Atom",
                "body": "State one useful detail in your own words and preserve its link back to the material.",
            },
            {
                "title": "Combine meaning yourself",
                "body": "Use Atoms to form a Molecule or Alloy. The Librarian may ask; you author the synthesis.",
            },
        ],
    },
}


class JourneyStateError(ValueError):
    """Journey state or an update request is invalid."""


def _default_entry() -> Dict[str, Any]:
    return {
        "started": False,
        "next_step": 0,
        "dismissed": False,
        "completed": False,
        "updated_at": None,
    }


def _load_state(root: Path) -> Dict[str, Any]:
    payload = read_json(journey_state_path(root), default={})
    if not payload:
        return {
            "version": JOURNEY_STATE_VERSION,
            "journeys": {},
        }
    if (
        payload.get("version") != JOURNEY_STATE_VERSION
        or not isinstance(payload.get("journeys"), dict)
    ):
        raise JourneyStateError("first-run guide state is malformed")
    normalized: Dict[str, Any] = {
        "version": JOURNEY_STATE_VERSION,
        "journeys": {},
    }
    for journey, value in payload["journeys"].items():
        if journey not in JOURNEYS or not isinstance(value, dict):
            raise JourneyStateError("first-run guide state is malformed")
        entry = _default_entry()
        entry.update(value)
        step = entry.get("next_step")
        if (
            not isinstance(step, int)
            or isinstance(step, bool)
            or step < 0
            or step > len(JOURNEYS[journey]["steps"])
            or not isinstance(entry.get("started"), bool)
            or not isinstance(entry.get("dismissed"), bool)
            or not isinstance(entry.get("completed"), bool)
            or (
                entry.get("updated_at") is not None
                and not isinstance(entry.get("updated_at"), str)
            )
        ):
            raise JourneyStateError("first-run guide state is malformed")
        normalized["journeys"][journey] = entry
    return normalized


def journey_snapshot(
    root: Path,
    *,
    available: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Project body-free, per-practice guide state for Rail."""
    state = _load_state(root)
    allowed = set(available) if available is not None else set(JOURNEYS)
    projected = []
    for journey, definition in JOURNEYS.items():
        if journey not in allowed:
            continue
        entry = copy.deepcopy(
            state["journeys"].get(journey, _default_entry())
        )
        total = len(definition["steps"])
        entry["completed"] = bool(
            entry["completed"] or entry["next_step"] >= total
        )
        current = None
        if entry["started"] and not entry["completed"]:
            current = copy.deepcopy(definition["steps"][entry["next_step"]])
        projected.append(
            {
                "journey": journey,
                "label": definition["label"],
                "next_step": min(entry["next_step"], total),
                "step_number": (
                    min(entry["next_step"] + 1, total)
                    if current is not None
                    else total
                ),
                "step_count": total,
                "started": entry["started"],
                "dismissed": entry["dismissed"],
                "completed": entry["completed"],
                "visible": not entry["dismissed"] and not entry["completed"],
                "invitation": definition["invitation"],
                "current_step": current,
                "updated_at": entry["updated_at"],
            }
        )
    return {"version": JOURNEY_STATE_VERSION, "journeys": projected}


def update_journey_state(root: Path, *, journey: str, action: str) -> Dict[str, Any]:
    """Advance, dismiss, resume, or restart one optional practice guide."""
    if journey not in JOURNEYS:
        raise JourneyStateError("unknown knowledge journey")
    if action not in {"start", "advance", "dismiss", "resume", "restart"}:
        raise JourneyStateError("unknown first-run guide action")
    with file_lock(root, "journey-state"):
        state = _load_state(root)
        entry = copy.deepcopy(
            state["journeys"].get(journey, _default_entry())
        )
        total = len(JOURNEYS[journey]["steps"])
        if action == "start":
            entry["started"] = True
            entry["dismissed"] = False
        elif action == "advance":
            if not entry["started"]:
                raise JourneyStateError("start the guide before advancing it")
            entry["next_step"] = min(total, entry["next_step"] + 1)
            entry["completed"] = entry["next_step"] >= total
            entry["dismissed"] = False
        elif action == "dismiss":
            entry["dismissed"] = True
        elif action == "resume":
            entry["dismissed"] = False
            entry["started"] = True
        else:
            entry = _default_entry()
            entry["started"] = True
        entry["updated_at"] = utc_now()
        state["journeys"][journey] = entry
        atomic_write_json(journey_state_path(root), state)
    return journey_snapshot(root)
