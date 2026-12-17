"""One provenance-aware, non-prose handoff from the Rail to Obsidian."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, Mapping, Optional
from urllib.parse import urlencode

from .collection_profiles import (
    CollectionProfileError,
    profile_reference_for_collection,
)
from .knowledge_activity import (
    KnowledgeActivityError,
    record_creation_handoff,
)
from .knowledge_systems import evaluate_note_access
from .knowledge_index import opportunity_status
from .storage import resolve_relative, UnsafePathError


class CreationHandoffError(ValueError):
    """The requested handoff is stale, unsafe, or lacks explicit authority."""


_SHAPE_SYSTEM = {
    "garden": "garden",
    "atom": "molecular",
    "molecule": "molecular",
    "alloy": "molecular",
}
_ACTION_LABEL = {
    "garden": "Plant in Garden",
    "atom": "Distill to Atom",
    "molecule": "Relate as Molecule",
    "alloy": "Develop as Alloy",
}


def _slug(value: str) -> str:
    folded = "".join(
        character
        for character in unicodedata.normalize("NFKD", value)
        if not unicodedata.combining(character)
    )
    slug = re.sub(r"[^A-Za-z0-9]+", "-", folded).strip("-").lower()[:72]
    return slug or "linked-insight"


def _subject_link(subject: Mapping[str, Any]) -> Optional[str]:
    path = subject.get("path")
    if not isinstance(path, str) or not path:
        return None
    return f"[[{path[:-3] if path.lower().endswith('.md') else path}]]"


def _scaffold(
    *,
    title: str,
    shape: str,
    subjects: Iterable[Mapping[str, Any]],
    guiding_question: Optional[str],
) -> str:
    links = [link for item in subjects for link in [_subject_link(item)] if link]
    frontmatter = []
    if shape in {"atom", "molecule", "alloy"}:
        frontmatter = ["---", f"Zettelkasten: {shape.title()}", "---", ""]
    if shape == "garden":
        sections = [
            f"# {title}",
            "",
            "## Paths I am following",
            *(f"- {link}" for link in links),
            "",
            "## What I am cultivating",
            "",
        ]
    else:
        prompt = guiding_question or {
            "atom": "What is the smallest idea here that I can state in my own words?",
            "molecule": "What becomes clearer when I relate this material?",
            "alloy": "What can I now express, teach, or publish?",
        }[shape]
        sections = [
            *frontmatter,
            f"# {title}",
            "",
            "## Starting material",
            *(f"- {link}" for link in links),
            "",
            f"> [!question] {prompt}",
            "",
            "## In my own words",
            "",
        ]
    return "\n".join(sections).rstrip() + "\n"


def _destination_root(
    authority_root: str,
    profile: Mapping[str, Any],
    shape: str,
) -> str:
    relative = profile.get("creation_destinations", {}).get(shape)
    if not isinstance(relative, str):
        raise CreationHandoffError(
            "collection profile has no safe destination for that shape"
        )
    return (
        authority_root
        if relative == "."
        else (PurePosixPath(authority_root) / relative).as_posix()
    )


def prepare_creation_handoff(
    root: Path,
    policy: Dict[str, Any],
    *,
    subjects: Iterable[Mapping[str, Any]],
    destination_collection_id: str,
    destination_shape: str,
    title: str,
    client_idempotency_key: str,
    opportunity: Optional[Mapping[str, Any]] = None,
    guiding_question: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate one user-initiated handoff, record it, and return an Obsidian URI.

    The function creates no Markdown itself.  The URI contains a non-prose
    scaffold so Obsidian remains the authoring environment.
    """

    if destination_shape not in _SHAPE_SYSTEM:
        raise CreationHandoffError("unsupported destination shape")
    if (
        not isinstance(title, str)
        or not title.strip()
        or len(title.strip()) > 200
        or "/" in title
        or "\\" in title
    ):
        raise CreationHandoffError("title must be safe, non-empty text")
    collection = next(
        (
            item
            for item in policy.get("collections", [])
            if item.get("collection_id") == destination_collection_id
            and item.get("enabled", True)
        ),
        None,
    )
    if not collection:
        raise CreationHandoffError("destination collection is unavailable")
    expected_system = _SHAPE_SYSTEM[destination_shape]
    if collection.get("knowledge_system") != expected_system:
        raise CreationHandoffError("destination shape does not match its collection")
    if collection.get("authority_mode") != "human":
        raise CreationHandoffError("human knowledge creation needs human authority")
    creation_root = collection.get("creation_root")
    authorship_root = collection.get("authorship_root")
    if (
        authorship_root is None
        and collection.get("knowledge_system") == "garden"
    ):
        authorship_root = creation_root
    if (
        authorship_root is None
        and collection.get("source_profile") == "public-root-molecular"
    ):
        # A pre-v3.4 adopted root could only receive ``creation_root`` through
        # the same explicit --enable-creation choice. Preserve that grant.
        authorship_root = creation_root
    if not isinstance(authorship_root, str) or not authorship_root:
        raise CreationHandoffError(
            "destination collection has no user-confirmed creation folder"
        )
    if not isinstance(creation_root, str) or not creation_root:
        raise CreationHandoffError(
            "destination collection cannot authorize the requested path"
        )
    try:
        profile = profile_reference_for_collection(root, collection)
    except CollectionProfileError as exc:
        raise CreationHandoffError(str(exc)) from exc
    if destination_shape not in profile["capabilities"]["creation_shapes"]:
        raise CreationHandoffError("collection profile does not support that shape")
    destination_root = _destination_root(
        authorship_root, profile, destination_shape
    )
    source_subjects = [dict(item) for item in subjects]
    if not source_subjects:
        raise CreationHandoffError("choose at least one starting note")
    for subject in source_subjects:
        path = subject.get("path")
        collection_id = subject.get("collection_id")
        if not isinstance(path, str) or not isinstance(collection_id, str):
            raise CreationHandoffError("starting note identity is incomplete")
        access = evaluate_note_access(root, policy, path, "advice")
        if not access.get("allow") or collection_id not in access.get(
            "collection_ids", []
        ):
            raise CreationHandoffError("a starting note is no longer advice-eligible")
    if opportunity:
        status = opportunity_status(root, policy, opportunity)
        if status["status"] != "current":
            raise CreationHandoffError(
                "the selected guidance is stale: "
                + ", ".join(status["reason_codes"])
            )
        selected_revisions = {
            (
                item.get("collection_id"),
                item.get("path"),
                item.get("content_sha256"),
            )
            for item in source_subjects
        }
        advised_revisions = {
            (
                item.get("collection_id"),
                item.get("path"),
                item.get("content_sha256"),
            )
            for item in opportunity.get("subjects", [])
            if isinstance(item, Mapping)
        }
        if not advised_revisions.issubset(selected_revisions):
            raise CreationHandoffError(
                "the selected notes no longer match the guidance"
            )
    suffix = str((opportunity or {}).get("opportunity_id") or "selection")
    suffix = re.sub(r"^opportunity_", "", suffix)[:8]
    filename = f"{_slug(title)}--{suffix or 'selection'}.md"
    candidate = (PurePosixPath(destination_root) / filename).as_posix()
    context = {
        "human_request": {
            "request_id": client_idempotency_key,
            "requested_targets": [candidate],
            "requested_intents": ["create"],
        },
        "operation": "create",
        "approved_targets": [candidate],
        "current_revision_matches": True,
    }
    access = evaluate_note_access(root, policy, candidate, "create", context=context)
    if not access.get("allow") or destination_collection_id not in access.get(
        "collection_ids", []
    ):
        raise CreationHandoffError(
            "creation is outside the confirmed folder or current AI boundary"
        )
    try:
        from .locations import knowledge_path
        target = knowledge_path(root, candidate)
    except UnsafePathError as exc:
        raise CreationHandoffError(str(exc)) from exc
    if target.exists():
        raise CreationHandoffError("the destination note already exists")
    try:
        activity = record_creation_handoff(
            root,
            subjects=source_subjects,
            destination_collection_id=destination_collection_id,
            destination_shape=destination_shape,
            creation_root=destination_root,
            destination_path=candidate,
            title=title.strip(),
            client_idempotency_key=client_idempotency_key,
            opportunity=opportunity,
        )
    except KnowledgeActivityError as exc:
        raise CreationHandoffError(str(exc)) from exc
    content = _scaffold(
        title=title.strip(),
        shape=destination_shape,
        subjects=source_subjects,
        guiding_question=guiding_question,
    )
    from .locations import resolve_locations
    locations = resolve_locations(root)
    uri = "obsidian://new?" + urlencode(
        {
            "vault": locations.vault_root.name,
            "file": locations.note_relative(candidate),
            "content": content,
        }
    )
    return {
        "label": _ACTION_LABEL[destination_shape],
        "destination": {
            "collection_id": destination_collection_id,
            "shape": destination_shape,
            "path": candidate,
        },
        "obsidian_uri": uri,
        "activity_chain_id": activity["chain_id"],
        "activity_ids": [
            item["activity_id"] for item in activity["activities"]
        ],
        "idempotent_replay": activity["idempotent_replay"],
        "authorship_state": "handoff_started_not_authorship_attested",
    }
