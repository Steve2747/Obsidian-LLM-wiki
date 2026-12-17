from __future__ import annotations

import base64
import difflib
import io
from zipfile import ZipFile, ZipInfo, ZIP_STORED
import json
import re
import subprocess
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import KIT_VERSION, PROTOCOL_VERSION, SCHEMA_VERSION
from .apply import apply_changes_with_checkpoint
from .adoption import AdoptionError, plan_adoption_profile_update
from .contracts import canonical_json, content_sha256, load_json, retired_kit_assets
from .collection_profiles import (
    CollectionProfileError,
    profile_reference_for_collection,
    resolve_collection_profile,
)
from .frontmatter import (
    FrontmatterPatchError,
    add_missing_frontmatter_scalars,
    parse_frontmatter,
)
from .knowledge_systems import KnowledgePolicyError, normalize_relative_path
from .knowledge_index import rebuild_collection_segment
from .logs import index_receipt, project_human_log
from .molecular import DEFAULT_ROOT, discover_molecular_roots
from .obsidian_surface import STATUS_END, STATUS_START
from .paths import (
    DURABLE_REVIEW_CASES_INDEX,
    DURABLE_UPGRADE_MANIFESTS_DIR,
    review_case_path as _review_case_path,
    review_case_rel,
    review_cases_root as _review_cases_root,
    upgrade_manifest_root as _upgrade_manifest_root,
)
from .review import issue_fingerprint, utc_now
from .runs import RunRecorder, load_receipts
from .storage import resolve_mutation_target as resolve_relative
from .transactions import file_sha256, finalize_transaction, recover_transaction


class UpgradeError(RuntimeError):
    pass


def review_case_path(root: Path, case_id: str, *parts: str) -> Path:
    path = _review_case_path(root, case_id, *parts)
    return resolve_relative(root, path.relative_to(root).as_posix())


def review_cases_root(root: Path) -> Path:
    return resolve_relative(root, _review_cases_root(root).relative_to(root).as_posix())


def upgrade_manifest_root(root: Path, upgrade_id: str) -> Path:
    return resolve_relative(root, _upgrade_manifest_root(root, upgrade_id).relative_to(root).as_posix())


OPERATIONAL_GITIGNORE = ".wanderloots-llm-wiki/.gitignore"
UPGRADE_EDGE_REGISTRY = "Schema/librarian-upgrade-edges.json"


def _without_home_status(value: str) -> Optional[str]:
    """Remove the managed Home status block while preserving other content."""

    start = value.find(STATUS_START)
    end = value.find(STATUS_END)
    if start < 0 and end < 0:
        return value
    if value.count(STATUS_START) != 1 or value.count(STATUS_END) != 1 or start < 0 or end < start:
        return None
    return value[:start] + value[end + len(STATUS_END) :]


def _same_managed_home_outside(left: str, right: str) -> bool:
    outside = _without_home_status(left)
    other = _without_home_status(right)
    return (outside is not None and other is not None and outside == other
        and left.count(STATUS_START) == right.count(STATUS_START) == 1
        and left.count(STATUS_END) == right.count(STATUS_END) == 1)


def _retain_home_status(selected: bytes, current: str) -> bytes:
    value = selected.decode("utf-8")
    if STATUS_START not in value and STATUS_END not in value:
        return selected
    if _without_home_status(value) is None or _without_home_status(current) is None:
        raise UpgradeError("Home status markers are malformed; preserve the draft and repair explicitly")
    start, end = value.index(STATUS_START), value.index(STATUS_END) + len(STATUS_END)
    status = current[current.index(STATUS_START):current.index(STATUS_END) + len(STATUS_END)]
    return (value[:start] + status + value[end:]).encode("utf-8")


def _manifest_entries(manifest: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {
        entry["path"]: entry
        for entry in manifest.get("entries", [])
        if isinstance(entry, dict) and isinstance(entry.get("path"), str)
    }


def _source_file(source: Path, rel: str) -> bytes:
    path = resolve_relative(source, rel)
    if not path.is_file():
        raise UpgradeError(f"update source is missing: {rel}")
    return path.read_bytes()


def _candidate_file(target: Path, source: Path, relative: str) -> bytes:
    """Project only declared Library view/config assets to the target location."""
    original=_source_file(source,relative)
    from .locations import resolve_locations
    destination=resolve_locations(target).library_relative
    if destination=='.' and relative!='Schema/kit-manifests/v2.json':return original
    source_relative=resolve_locations(source).library_relative
    from .organization import remap_library_base
    if relative=='LLM Wiki Library.base':
        return remap_library_base(original.decode('utf-8'),source_relative,destination).encode()
    if relative=='Schema/kit-manifests/v2.json':
        value=json.loads(original)
        if destination!='.':
            value['entries']=[entry for entry in value.get('entries',[]) if not entry['path'].startswith('.obsidian/')]
        if (target/'.gitignore').is_file():
            for entry in value.get('entries',[]):
                if entry['path']=='.gitignore':
                    entry.update(classification='user_owned',merge_policy='preserve',sha256=None)
        if destination=='.':
            return (json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode()
        base=resolve_relative(source,'LLM Wiki Library.base')
        if base.is_file():
            rendered=remap_library_base(base.read_text(),source_relative,destination).encode()
            for entry in value['entries']:
                if entry['path']=='LLM Wiki Library.base':entry['sha256']=content_sha256(rendered)
        from .locations import ENTRY_PAGES
        for entry in value['entries']:
            if entry['path'] in ENTRY_PAGES and entry.get('classification')=='kit_owned':
                rendered=_candidate_file(target,source,entry['path'])
                entry['sha256']=content_sha256(rendered)
                if entry['path']=='LLM Wiki Home.md':entry['outside_status_sha256']=content_sha256(_without_home_status(rendered.decode()))
        return (json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode()
    from .locations import project_entry_links
    return project_entry_links(original,relative,source_relative,destination)


def _upgrade_base_content(
    source: Path,
    manifest: Dict[str, Any],
    rel: str,
    *,
    base_dir: str = "upgrade/v1-base",
) -> Optional[bytes]:
    packaged = resolve_relative(source, f"{base_dir.rstrip('/')}/{rel}")
    if packaged.is_file():
        return packaged.read_bytes()
    revision = manifest.get("source_commit")
    if not isinstance(revision, str) or not revision:
        return None
    result = subprocess.run(
        ["git", "-C", str(source), "show", f"{revision}:{rel}"],
        capture_output=True,
        check=False,
    )
    return result.stdout if result.returncode == 0 else None


def _placed_base_file(rel: str, payload: bytes, baseline: Dict[str, Any]) -> bytes:
    layout = baseline.get("baseline_layout")
    if not layout or layout["from"] == layout["at"]:
        return payload
    if rel == "LLM Wiki Library.base":
        from .organization import remap_library_base
        return remap_library_base(payload.decode(), layout["from"], layout["at"]).encode()
    from .locations import project_entry_links
    return project_entry_links(payload, rel, layout["from"], layout["at"])


def _planned_base_content(
    source: Path, manifest: Dict[str, Any], rel: str, baseline: Dict[str, Any]
) -> Optional[bytes]:
    payload = _upgrade_base_content(source, manifest, rel, base_dir=baseline.get("base_dir", "upgrade/v1-base"))
    return None if payload is None else _placed_base_file(rel, payload, baseline)


def _line_edits(base: bytes, changed: bytes) -> Optional[List[Tuple[int, int, List[str]]]]:
    """Return conservative line edits, or None for non-text content."""

    try:
        base_text = base.decode("utf-8")
        changed_text = changed.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if "\x00" in base_text or "\x00" in changed_text:
        return None
    base_lines = base_text.splitlines(keepends=True)
    changed_lines = changed_text.splitlines(keepends=True)
    return [
        (start, end, changed_lines[other_start:other_end])
        for tag, start, end, other_start, other_end in difflib.SequenceMatcher(
            None,
            base_lines,
            changed_lines,
            autojunk=False,
        ).get_opcodes()
        if tag != "equal"
    ]


def _edits_overlap(
    left: Tuple[int, int, List[str]],
    right: Tuple[int, int, List[str]],
) -> bool:
    left_start, left_end, _ = left
    right_start, right_end, _ = right
    if left_start == left_end and right_start == right_end:
        return left_start == right_start
    if left_start == left_end:
        return right_start <= left_start <= right_end
    if right_start == right_end:
        return left_start <= right_start <= left_end
    return max(left_start, right_start) < min(left_end, right_end)


def _edit_subsumes(
    dominant: Tuple[int, int, List[str]],
    subordinate: Tuple[int, int, List[str]],
) -> bool:
    """Return true when one edit already contains the other's exact change."""

    dominant_start, dominant_end, dominant_replacement = dominant
    subordinate_start, subordinate_end, subordinate_replacement = subordinate
    if not subordinate_replacement:
        return False
    if not (
        dominant_start <= subordinate_start
        and dominant_end >= subordinate_end
    ):
        return False
    width = len(subordinate_replacement)
    return any(
        dominant_replacement[index : index + width] == subordinate_replacement
        for index in range(len(dominant_replacement) - width + 1)
    )


def _clean_three_way_merge(
    base: bytes,
    user: bytes,
    candidate: bytes,
) -> Optional[bytes]:
    """Merge only identical or provably disjoint UTF-8 line edits."""

    user_edits = _line_edits(base, user)
    candidate_edits = _line_edits(base, candidate)
    if user_edits is None or candidate_edits is None:
        return None
    combined = list(user_edits)
    for candidate_edit in candidate_edits:
        overlaps = [
            user_edit
            for user_edit in user_edits
            if _edits_overlap(user_edit, candidate_edit)
        ]
        if not overlaps:
            combined.append(candidate_edit)
            continue
        if any(candidate_edit == user_edit for user_edit in overlaps):
            if not all(candidate_edit == user_edit for user_edit in overlaps):
                return None
            continue
        if all(_edit_subsumes(candidate_edit, user_edit) for user_edit in overlaps):
            for user_edit in overlaps:
                combined.remove(user_edit)
            combined.append(candidate_edit)
            continue
        if len(overlaps) == 1 and _edit_subsumes(overlaps[0], candidate_edit):
            continue
        return None
    base_lines = base.decode("utf-8").splitlines(keepends=True)
    output: List[str] = []
    cursor = 0
    for start, end, replacement in sorted(combined, key=lambda item: (item[0], item[1])):
        if start < cursor:
            return None
        output.extend(base_lines[cursor:start])
        output.extend(replacement)
        cursor = end
    output.extend(base_lines[cursor:])
    return "".join(output).encode("utf-8")


def upgrade_id(
    target: Path,
    from_version: str,
    to_version: str,
    *,
    edge_id: str,
    from_manifest_sha256: str,
    to_manifest_sha256: str,
) -> str:
    digest = content_sha256(
        {
            "target_identity": content_sha256(target.resolve().as_posix()),
            "edge_id": edge_id,
            "from_version": from_version,
            "to_version": to_version,
            "from_manifest_sha256": from_manifest_sha256,
            "to_manifest_sha256": to_manifest_sha256,
        }
    )
    return f"upgrade_{digest[:24]}"


def _load_upgrade_registry(source: Path) -> Dict[str, Any]:
    path = resolve_relative(source, UPGRADE_EDGE_REGISTRY)
    if not path.is_file():
        raise UpgradeError(
            f"supported update registry is missing: {UPGRADE_EDGE_REGISTRY}"
        )
    registry = load_json(path)
    if registry.get("schema_version") != "1.0.0":
        raise UpgradeError("unsupported update registry schema version")
    if not isinstance(registry.get("product_id"), str):
        raise UpgradeError("update registry has no product_id")
    installed_manifest = registry.get("installed_manifest")
    if not isinstance(installed_manifest, str) or not installed_manifest:
        raise UpgradeError("update registry has no installed manifest path")
    resolve_relative(source, installed_manifest)
    edges = registry.get("edges")
    if not isinstance(edges, list) or not edges:
        raise UpgradeError("update registry has no supported edges")
    seen = set()
    for edge in edges:
        if not isinstance(edge, dict):
            raise UpgradeError("update registry edge must be an object")
        required = {
            "edge_id",
            "from_version",
            "to_version",
            "from_manifest",
            "to_manifest",
            "base_dir",
        }
        if any(not isinstance(edge.get(key), str) or not edge[key] for key in required):
            raise UpgradeError("update registry edge is incomplete")
        if edge["edge_id"] in seen:
            raise UpgradeError(f"duplicate update edge: {edge['edge_id']}")
        seen.add(edge["edge_id"])
        for key in ("from_manifest", "to_manifest", "base_dir"):
            resolve_relative(source, edge[key])
        contained = edge.get("contained_baseline")
        if contained is not None:
            from .locations import safe_relative
            if (not isinstance(contained, dict)
                    or set(contained) != {"from_manifest", "base_dir", "library_relative"}
                    or any(not isinstance(value, str) or not value for value in contained.values())):
                raise UpgradeError("contained update baseline is incomplete")
            for key in ("from_manifest", "base_dir"):
                resolve_relative(source, contained[key])
            safe_relative(contained["library_relative"])
    return registry


def _contained_upgrade_baseline(
    target: Path, source: Path, edge: Dict[str, Any]
) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    from .locations import ENTRY_PAGES, resolve_locations
    contained = edge.get("contained_baseline")
    if not contained:
        return None
    actual = resolve_locations(target).library_relative
    if actual == ".":
        return None
    baseline = {
        **edge, "from_manifest": contained["from_manifest"], "base_dir": contained["base_dir"],
        "baseline_layout": {"from": contained["library_relative"], "at": actual},
    }
    manifest = load_json(resolve_relative(source, baseline["from_manifest"]))
    if manifest.get("kit_version") != edge["from_version"] or manifest.get("finalized") is not True:
        raise UpgradeError("contained update baseline is not the finalized prior kit")
    if actual == contained["library_relative"]:
        return baseline, manifest
    # A fresh attachment projects these files to the selected Library path.
    # Derive its manifest from the shipped bytes, never from member file bytes.
    for entry in manifest["entries"]:
        path = entry["path"]
        if entry["classification"] != "kit_owned" or path not in ENTRY_PAGES | {"LLM Wiki Library.base"}:
            continue
        payload = resolve_relative(source, f"{baseline['base_dir']}/{path}").read_bytes()
        if content_sha256(payload) != entry["sha256"]:
            raise UpgradeError(f"{path}: contained packaged base hash is invalid")
        placed = _placed_base_file(path, payload, baseline)
        entry["sha256"] = content_sha256(placed)
        if path == "LLM Wiki Home.md":
            entry["outside_status_sha256"] = content_sha256(_without_home_status(placed.decode()))
    return baseline, manifest


def _installed_kit_version(
    target: Path,
    installed_manifest_rel: str,
) -> Optional[str]:
    path = resolve_relative(target, installed_manifest_rel)
    if not path.is_file():
        return None
    payload = load_json(path)
    version = payload.get("kit_version")
    if not isinstance(version, str) or not version:
        raise UpgradeError(
            f"installed kit manifest has no version: {installed_manifest_rel}"
        )
    return version


def _resolve_upgrade_edge(
    target: Path,
    source: Path,
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any], str, str]:
    registry = _load_upgrade_registry(source)
    installed_version = _installed_kit_version(
        target,
        registry["installed_manifest"],
    )
    resolved = []
    for edge in registry["edges"]:
        from_manifest = load_json(resolve_relative(source, edge["from_manifest"]))
        to_manifest = load_json(resolve_relative(source, edge["to_manifest"]))
        from_version = from_manifest.get("kit_version")
        to_version = to_manifest.get("kit_version")
        if (
            from_version != edge["from_version"]
            or to_version != edge["to_version"]
        ):
            raise UpgradeError(
                f"{edge['edge_id']}: declared versions do not match its manifests"
            )
        if installed_version is None:
            eligible = edge.get("legacy_without_installed_manifest") is True
        else:
            eligible = installed_version == edge["from_version"]
        if eligible:
            if edge.get("contained_baseline"):
                installed = load_json(resolve_relative(target, registry["installed_manifest"]))
                installed_sha = content_sha256(installed)
                if installed_sha != content_sha256(from_manifest):
                    contained = _contained_upgrade_baseline(target, source, edge)
                    if contained is None or installed_sha != content_sha256(contained[1]):
                        raise UpgradeError("installed manifest does not match a declared released baseline for this upgrade")
                    edge, from_manifest = contained
            resolved.append((edge, from_manifest, to_manifest))
    if len(resolved) > 1:
        raise UpgradeError("multiple supported update edges match this installation")
    if not resolved and installed_version is not None:
        # A repeated apply must resolve to the exact prior edge so its durable
        # receipt can make the operation idempotent after the installed
        # manifest has already advanced to the shipped version.
        for edge in registry["edges"]:
            if installed_version != edge["to_version"]:
                continue
            from_manifest = load_json(resolve_relative(source, edge["from_manifest"]))
            to_manifest = load_json(resolve_relative(source, edge["to_manifest"]))
            to_identity = content_sha256(to_manifest)
            contained = _contained_upgrade_baseline(target, source, edge)
            baselines = [(edge, from_manifest)]
            if contained:
                baselines.append(contained)
            for baseline, manifest in baselines:
                operation_id = upgrade_id(
                    target,
                    edge["from_version"],
                    edge["to_version"],
                    edge_id=edge["edge_id"],
                    from_manifest_sha256=content_sha256(manifest),
                    to_manifest_sha256=to_identity,
                )
                if applied_upgrade_receipt(target, operation_id):
                    resolved.append((baseline, manifest, to_manifest))
    if len(resolved) != 1:
        if installed_version is None:
            detail = "unrecognized legacy installation"
        else:
            detail = f"installed version {installed_version}"
        raise UpgradeError(f"no declared update edge supports {detail}")
    edge, from_manifest, to_manifest = resolved[0]
    return (
        edge,
        from_manifest,
        to_manifest,
        content_sha256(from_manifest),
        content_sha256(to_manifest),
    )


def _wiki_baseline(target: Path) -> List[Dict[str, Any]]:
    records = []
    wiki = resolve_relative(target, "Wiki")
    if not wiki.exists():
        return records
    for path in sorted(wiki.rglob("*")):
        path = resolve_relative(target, path.relative_to(target).as_posix())
        if path.is_file():
            records.append(
                {
                    "path": path.relative_to(target).as_posix(),
                    "sha256": file_sha256(path),
                    "size_bytes": path.stat().st_size,
                }
            )
    return records


def _retired_archive_plan(target: Path, manifest: Dict[str, Any], operation_id: str):
    """Plan only exact obsolete kit bytes; keep custom or protected files."""
    from .locations import resolve_locations
    from .organization import _denial
    locations = resolve_locations(target)
    archived, preserved, payloads = [], [], {}
    for rel, expected in sorted(retired_kit_assets(manifest).items()):
        path = resolve_relative(target, rel)
        if not path.is_file():
            continue
        scoped = rel if locations.library_relative == "." else locations.library_relative + "/" + rel
        denial = _denial(locations.vault_root, scoped, mutation=True)
        if denial:
            preserved.append({"path": rel, "reason": denial})
            continue
        payload = path.read_bytes()
        digest = content_sha256(payload)
        if digest != expected:
            preserved.append({"path": rel, "sha256": digest, "reason": "customized obsolete code; kept unchanged for manual compatibility review"})
            continue
        archived.append({"path": rel, "sha256": expected})
        payloads[rel] = payload
    if not archived and not preserved:
        return None, None
    record = {"archived": archived, "preserved": preserved,
        "reason": "These v1 tools are absent from the current product. Preserve exact originals in an inactive ZIP before retiring their original paths; upgrade rollback restores them."}
    if not archived:
        return record, None
    archive_rel = f"{DURABLE_UPGRADE_MANIFESTS_DIR}/{operation_id}/legacy-tools.zip"
    if resolve_relative(target, archive_rel).exists():
        raise UpgradeError("Legacy archive destination exists; recover or inspect the previous upgrade first")
    scoped = archive_rel if locations.library_relative == "." else locations.library_relative + "/" + archive_rel
    if _denial(locations.vault_root, scoped, mutation=True):
        raise UpgradeError("Legacy archive destination is protected")
    output = io.BytesIO()
    with ZipFile(output, "w", compression=ZIP_STORED) as archive:
        for entry in archived:
            info = ZipInfo(entry["path"], date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, payloads[entry["path"]])
    payload = output.getvalue()
    with ZipFile(io.BytesIO(payload)) as archive:
        if archive.namelist() != [e["path"] for e in archived] or archive.testzip() is not None:
            raise UpgradeError("Legacy archive verification failed")
        if any(content_sha256(archive.read(e["path"])) != e["sha256"] for e in archived):
            raise UpgradeError("Legacy archive member verification failed")
    record.update(archive_path=archive_rel, archive_sha256=content_sha256(payload), archive_bytes=len(payload))
    return record, payload


def plan_upgrade(
    target: Path,
    source: Path,
    *,
    dry_run: bool = True,
) -> Dict[str, Any]:
    from .locations import resolve_locations
    target = resolve_locations(target).library_root
    source = resolve_locations(source).library_root
    (
        edge,
        base_manifest,
        candidate_manifest,
        base_manifest_sha256,
        candidate_manifest_sha256,
    ) = _resolve_upgrade_edge(target, source)
    base_entries = _manifest_entries(base_manifest)
    candidate_entries = _manifest_entries(candidate_manifest)
    if resolve_locations(target).library_relative != ".":
        base_entries = {p: e for p, e in base_entries.items() if not p.startswith(".obsidian/")}
        candidate_entries = {p: e for p, e in candidate_entries.items() if not p.startswith(".obsidian/")}
    operation_id = upgrade_id(
        target,
        edge["from_version"],
        edge["to_version"],
        edge_id=edge["edge_id"],
        from_manifest_sha256=base_manifest_sha256,
        to_manifest_sha256=candidate_manifest_sha256,
    )
    operations = []
    collisions = []

    def register_collision(
        rel: str,
        current_sha: str,
        candidate_sha: str,
        v1_sha: Optional[str],
        reason: str,
    ) -> str:
        fingerprint = issue_fingerprint(
            "upgrade_collision",
            rel,
            "upgrade collision",
            f"{v1_sha or 'new'}:{candidate_sha}",
        )
        case_id = f"case_{fingerprint[:20]}"
        collisions.append(
            {
                "case_id": case_id,
                "issue_fingerprint": fingerprint,
                "path": rel,
                "v1_sha256": v1_sha,
                "user_sha256": current_sha,
                "candidate_sha256": candidate_sha,
                "reason": reason,
            }
        )
        return case_id

    for rel, entry in sorted(candidate_entries.items()):
        classification = entry.get("classification")
        merge_policy = entry.get("merge_policy")
        target_path = resolve_relative(target, rel)
        current_sha = file_sha256(target_path) if target_path.is_file() else None
        if rel=='.gitignore' and current_sha is not None:
            operations.append({'path':rel,'action':'preserve','classification':classification,'prior_sha256':current_sha,'result_sha256':current_sha,'case_id':None,'reason':'Existing user ignore rules are preserved; add private runtime exclusions explicitly if needed'})
            continue
        if classification in {"cache", "transient"} or merge_policy == "ignore":
            operations.append(
                {
                    "path": rel,
                    "action": "skip",
                    "classification": classification,
                    "prior_sha256": current_sha,
                    "result_sha256": current_sha,
                    "case_id": None,
                    "reason": "runtime-owned or disposable path",
                }
            )
            continue
        if classification == "generated_durable":
            operations.append(
                {
                    "path": rel,
                    "action": "preserve",
                    "classification": classification,
                    "prior_sha256": current_sha,
                    "result_sha256": current_sha,
                    "case_id": None,
                    "reason": "canonical generated ledger state",
                }
            )
            continue
        if classification == "user_owned":
            source_path = resolve_relative(source, rel)
            candidate = source_path.read_bytes() if source_path.is_file() else None
            candidate_sha = content_sha256(candidate) if candidate is not None else None
            base_entry = base_entries.get(rel)
            prior_kit_sha = (
                base_entry.get("sha256")
                if base_entry
                and base_entry.get("classification") == "kit_owned"
                and base_entry.get("merge_policy") == "replace_if_pristine"
                else None
            )
            if prior_kit_sha and current_sha is None:
                operations.append(
                    {
                        "path": rel,
                        "action": "preserve",
                        "classification": classification,
                        "prior_sha256": None,
                        "result_sha256": None,
                        "case_id": None,
                        "reason": (
                            "user-owned deletion preserved automatically"
                        ),
                    }
                )
            elif current_sha is None and candidate_sha is not None:
                operations.append(
                    {
                        "path": rel,
                        "action": "add",
                        "classification": classification,
                        "prior_sha256": None,
                        "result_sha256": candidate_sha,
                        "case_id": None,
                        "reason": "new user-owned default; future upgrades preserve it",
                    }
                )
            elif candidate_sha is not None and current_sha == candidate_sha:
                operations.append(
                    {
                        "path": rel,
                        "action": "skip",
                        "classification": classification,
                        "prior_sha256": current_sha,
                        "result_sha256": current_sha,
                        "case_id": None,
                        "reason": "already at the shipped user-owned default",
                    }
                )
            elif candidate_sha is not None and candidate_sha == prior_kit_sha:
                operations.append(
                    {
                        "path": rel,
                        "action": "preserve",
                        "classification": classification,
                        "prior_sha256": current_sha,
                        "result_sha256": current_sha,
                        "case_id": None,
                        "reason": (
                            "update did not change this user-owned file; "
                            "member version preserved automatically"
                        ),
                    }
                )
            elif (
                candidate_sha is not None
                and prior_kit_sha
                and current_sha == prior_kit_sha
            ):
                operations.append(
                    {
                        "path": rel,
                        "action": "replace",
                        "classification": classification,
                        "prior_sha256": current_sha,
                        "result_sha256": candidate_sha,
                        "case_id": None,
                        "reason": (
                            "byte-identical pristine prior kit path becomes "
                            "a user-owned v2 default"
                        ),
                    }
                )
            elif candidate is not None and prior_kit_sha:
                base = _planned_base_content(source, base_manifest, rel, edge)
                if base is not None and content_sha256(base) != prior_kit_sha:
                    raise UpgradeError(f"{rel}: packaged merge base hash is invalid")
                user = target_path.read_bytes() if target_path.is_file() else None
                merged = (
                    _clean_three_way_merge(base, user, candidate)
                    if base is not None and user is not None
                    else None
                )
                if merged is not None:
                    operations.append(
                        {
                            "path": rel,
                            "action": "merge",
                            "classification": classification,
                            "prior_sha256": current_sha,
                            "result_sha256": content_sha256(merged),
                            "case_id": None,
                            "reason": (
                                "disjoint member and update edits merged automatically"
                            ),
                            "merge_algorithm": "utf8-line-disjoint-v1",
                            "merge_base_sha256": content_sha256(base),
                            "merge_candidate_sha256": candidate_sha,
                        }
                    )
                else:
                    reason = "customized prior kit path becomes user-owned in v2"
                    case_id = register_collision(
                        rel,
                        current_sha or "missing",
                        candidate_sha,
                        prior_kit_sha,
                        reason,
                    )
                    operations.append(
                        {
                            "path": rel,
                            "action": "review",
                            "classification": classification,
                            "prior_sha256": current_sha,
                            "result_sha256": current_sha,
                            "case_id": case_id,
                            "reason": reason,
                        }
                    )
            else:
                operations.append(
                    {
                        "path": rel,
                        "action": "preserve",
                        "classification": classification,
                        "prior_sha256": current_sha,
                        "result_sha256": current_sha,
                        "case_id": None,
                        "reason": "existing user-owned path",
                    }
                )
            continue
        if merge_policy == "preserve":
            operations.append(
                {
                    "path": rel,
                    "action": "preserve",
                    "classification": classification,
                    "prior_sha256": current_sha,
                    "result_sha256": current_sha,
                    "case_id": None,
                    "reason": "preserved generated or operational path",
                }
            )
            continue
        if classification == "generated" or merge_policy == "regenerate":
            candidate_path = resolve_relative(source, rel)
            if not candidate_path.is_file():
                operations.append(
                    {
                        "path": rel,
                        "action": "preserve",
                        "classification": classification,
                        "prior_sha256": current_sha,
                        "result_sha256": current_sha,
                        "case_id": None,
                        "reason": "generated directory or absent projection",
                    }
                )
                continue
            candidate_sha = content_sha256(candidate_path.read_bytes())
            base = _planned_base_content(source, base_manifest, rel, edge)
            v1_sha = content_sha256(base) if base is not None else None
            if current_sha is None:
                action, case_id, reason = (
                    "add",
                    None,
                    "new generated surface in the shipped update",
                )
            elif current_sha == candidate_sha:
                action, case_id, reason = (
                    "skip",
                    None,
                    "already at the shipped generated surface",
                )
            elif v1_sha and candidate_sha == v1_sha:
                action, case_id, reason = (
                    "preserve",
                    None,
                    "update did not change this generated surface; member version preserved automatically",
                )
            elif v1_sha and current_sha == v1_sha:
                action, case_id, reason = (
                    "replace",
                    None,
                    "byte-identical pristine prior generated surface",
                )
            else:
                user = target_path.read_bytes()
                merged = (
                    _clean_three_way_merge(base, user, candidate_path.read_bytes())
                    if base is not None
                    else None
                )
                if merged is not None:
                    operations.append(
                        {
                            "path": rel,
                            "action": "merge",
                            "classification": classification,
                            "prior_sha256": current_sha,
                            "result_sha256": content_sha256(merged),
                            "case_id": None,
                            "reason": "disjoint member and update edits merged automatically",
                            "merge_algorithm": "utf8-line-disjoint-v1",
                            "merge_base_sha256": content_sha256(base),
                            "merge_candidate_sha256": candidate_sha,
                        }
                    )
                    continue
                action = "review"
                reason = "customized generated surface"
                case_id = register_collision(
                    rel,
                    current_sha,
                    candidate_sha,
                    v1_sha,
                    reason,
                )
            operations.append(
                {
                    "path": rel,
                    "action": action,
                    "classification": classification,
                    "prior_sha256": current_sha,
                    "result_sha256": (
                        candidate_sha
                        if action in {"add", "replace", "skip"}
                        else current_sha
                    ),
                    "case_id": case_id,
                    "reason": reason,
                }
            )
            continue
        if classification != "kit_owned" or merge_policy != "replace_if_pristine":
            raise UpgradeError(f"{rel}: unsafe or incomplete ownership policy")
        original_candidate = _source_file(source, rel)
        declared = entry.get("sha256")
        if declared is not None and declared != content_sha256(original_candidate):
            raise UpgradeError(
                f"{rel}: shipped candidate does not match its manifest hash"
            )
        candidate = _candidate_file(target,source,rel)
        candidate_sha = content_sha256(candidate)
        if current_sha is None:
            action = "add"
            case_id = None
            reason = "new path in the shipped update"
            result_sha = candidate_sha
            operation_extra: Dict[str, Any] = {}
        elif current_sha == candidate_sha:
            action = "skip"
            case_id = None
            reason = "already at the shipped candidate hash"
            result_sha = candidate_sha
            operation_extra = {}
        elif rel == edge["to_manifest"]:
            action = "replace"
            case_id = None
            reason = (
                "system-owned installed version marker advanced automatically"
            )
            result_sha = candidate_sha
            operation_extra = {}
        else:
            v1_entry = base_entries.get(rel)
            if rel == edge["to_manifest"]:
                # The installed manifest cannot contain its own byte hash.
                # A frozen prior-manifest file is therefore the exact base
                # artifact for advancing the installed version marker.
                v1_sha = content_sha256(
                    _source_file(source, edge["from_manifest"])
                )
            else:
                v1_sha = (
                    v1_entry.get("sha256")
                    if v1_entry
                    and v1_entry.get("classification") == "kit_owned"
                    and v1_entry.get("merge_policy") == "replace_if_pristine"
                    else None
                )
            if v1_sha and candidate_sha == v1_sha:
                action = "preserve"
                case_id = None
                reason = (
                    "update did not change this kit file; member version "
                    "preserved automatically"
                )
                result_sha = current_sha
                operation_extra = {}
            elif v1_sha and current_sha == v1_sha:
                action = "replace"
                case_id = None
                reason = "byte-identical pristine prior kit path"
                result_sha = candidate_sha
                operation_extra = {}
            else:
                if rel == edge["to_manifest"]:
                    base = _source_file(source, edge["from_manifest"])
                else:
                    base = _planned_base_content(source, base_manifest, rel, edge)
                if (
                    base is not None
                    and v1_sha
                    and content_sha256(base) != v1_sha
                ):
                    raise UpgradeError(f"{rel}: packaged merge base hash is invalid")
                merged = (
                    _clean_three_way_merge(
                        base,
                        target_path.read_bytes(),
                        candidate,
                    )
                    if base is not None
                    else None
                )
                if merged is not None:
                    action = "merge"
                    case_id = None
                    reason = "disjoint member and update edits merged automatically"
                    result_sha = content_sha256(merged)
                    operation_extra = {
                        "merge_algorithm": "utf8-line-disjoint-v1",
                        "merge_base_sha256": content_sha256(base),
                        "merge_candidate_sha256": candidate_sha,
                    }
                else:
                    action = "review"
                    reason = (
                        "customized prior kit path"
                        if v1_sha
                        else "new shipped path already exists"
                    )
                    case_id = register_collision(
                        rel,
                        current_sha,
                        candidate_sha,
                        v1_sha,
                        reason,
                    )
                    result_sha = current_sha
                    operation_extra = {}
        operations.append(
            {
                "path": rel,
                "action": action,
                "classification": classification,
                "prior_sha256": current_sha,
                "result_sha256": result_sha,
                "case_id": case_id,
                "reason": reason,
                **operation_extra,
            }
        )
    molecular_roots = discover_molecular_roots(target)
    plan = {
        "upgrade_id": operation_id,
        "edge_id": edge["edge_id"],
        "from_version": edge["from_version"],
        "to_version": edge["to_version"],
        "from_manifest": edge["from_manifest"],
        "to_manifest": edge["to_manifest"],
        "base_dir": edge["base_dir"],
        **({"baseline_layout": edge["baseline_layout"]} if "baseline_layout" in edge else {}),
        "from_manifest_sha256": base_manifest_sha256,
        "to_manifest_sha256": candidate_manifest_sha256,
        "created_at": utc_now(),
        "dry_run": dry_run,
        "phase": "planned",
        "operations": operations,
        "collisions": collisions,
        "legacy_review_material": [
            rel
            for rel in ["Drafts", "Ingest"]
            if resolve_relative(target, rel).exists()
        ],
        "molecular_zettelkasten": {
            "discovered_roots": molecular_roots,
            "recommended_root": (
                molecular_roots[0]
                if len(molecular_roots) == 1
                else DEFAULT_ROOT
            ),
            "activation_required": bool(molecular_roots),
            "enabled_after_upgrade": False,
            "root_resolution": (
                "review_required"
                if len(molecular_roots) > 1
                else (
                    "preserve_discovered"
                    if molecular_roots
                    else "new_install_default"
                )
            ),
            "notes_moved": False,
            "notes_rewritten": False,
        },
        "baseline": {
            "wiki": _wiki_baseline(target),
            "unknown_paths_preserved": True,
        },
        "receipt_id": None,
    }
    retired, _ = _retired_archive_plan(target, candidate_manifest, operation_id)
    if retired:
        plan["retired_assets"] = retired
    plan["content_sha256"] = content_sha256(plan)
    return plan


def _upgrade_operation_identity(item: Dict[str, Any]) -> Dict[str, Any]:
    return (
        deepcopy(item)
        if item.get("action") in {"add", "replace", "merge", "review"}
        else {
            key: deepcopy(item.get(key))
            for key in ("path", "action", "classification", "reason")
        }
    )


def upgrade_plan_sha256(plan: Dict[str, Any]) -> str:
    """Identity of the executable plan, excluding clocks and receipt state."""

    identity = {
        key: deepcopy(plan.get(key))
        for key in (
            "upgrade_id",
            "edge_id",
            "from_version",
            "to_version",
            "from_manifest",
            "to_manifest",
            "base_dir",
            "from_manifest_sha256",
            "to_manifest_sha256",
            "collisions",
            "legacy_review_material",
            "molecular_zettelkasten",
        )
    }
    if "retired_assets" in plan:
        identity["retired_assets"] = deepcopy(plan["retired_assets"])
    if "baseline_layout" in plan:
        identity["baseline_layout"] = deepcopy(plan["baseline_layout"])
    identity["operations"] = [
        _upgrade_operation_identity(item) for item in plan.get("operations", [])
    ]
    return content_sha256(identity)


def _automatic_resolution_records(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [
        {
            "path": item["path"],
            "action": item["action"],
            "reason": item["reason"],
            "prior_sha256": item.get("prior_sha256"),
            "result_sha256": item.get("result_sha256"),
        }
        for item in plan.get("operations", [])
        if item.get("action") == "merge"
        or "automatically" in str(item.get("reason", ""))
    ]


def _text_change(
    target: Path,
    rel: str,
    content: str,
) -> Dict[str, Any]:
    path = resolve_relative(target, rel)
    return {
        "operation": "replace" if path.is_file() else "create",
        "path": rel,
        "content": content,
        "base_sha256": file_sha256(path),
    }


def _binary_change(
    target: Path,
    rel: str,
    content: bytes,
) -> Dict[str, Any]:
    path = resolve_relative(target, rel)
    return {
        "operation": "replace" if path.is_file() else "create",
        "path": rel,
        "content_base64": base64.b64encode(content).decode("ascii"),
        "base_sha256": file_sha256(path),
    }


def _content_change(
    target: Path,
    rel: str,
    content: bytes,
) -> Dict[str, Any]:
    try:
        return _text_change(target, rel, content.decode("utf-8"))
    except UnicodeDecodeError:
        return _binary_change(target, rel, content)


def _automatic_merge_content(
    target: Path,
    source: Path,
    base_manifest: Dict[str, Any],
    plan: Dict[str, Any],
    operation: Dict[str, Any],
    *,
    candidate_content: Optional[Dict[str, bytes]] = None,
) -> bytes:
    rel = operation["path"]
    target_path = resolve_relative(target, rel)
    if file_sha256(target_path) != operation.get("prior_sha256"):
        raise UpgradeError(f"{rel}: member file changed after automatic merge preview")
    candidate = (
        candidate_content[rel]
        if candidate_content is not None and rel in candidate_content
        else _candidate_file(target,source,rel)
    )
    if content_sha256(candidate) != operation.get("merge_candidate_sha256"):
        raise UpgradeError(f"{rel}: update candidate changed after automatic merge preview")
    if rel == plan["to_manifest"]:
        base = _source_file(source, plan["from_manifest"])
    else:
        base = _planned_base_content(source, base_manifest, rel, plan)
    if base is None or content_sha256(base) != operation.get("merge_base_sha256"):
        raise UpgradeError(f"{rel}: merge base changed after automatic merge preview")
    merged = _clean_three_way_merge(base, target_path.read_bytes(), candidate)
    if merged is None or content_sha256(merged) != operation.get("result_sha256"):
        raise UpgradeError(f"{rel}: automatic merge is no longer deterministic")
    return merged


def _collision_artifact(
    target: Path,
    case_id: str,
    name: str,
    content: Optional[bytes],
    unavailable: str,
) -> Tuple[str, Dict[str, Any]]:
    if content is None:
        rel = review_case_rel(case_id, "merge", f"{name}.txt")
        return rel, _text_change(target, rel, unavailable)
    try:
        decoded = content.decode("utf-8")
    except UnicodeDecodeError:
        rel = review_case_rel(case_id, "merge", f"{name}.bin")
        return rel, _binary_change(target, rel, content)
    rel = review_case_rel(case_id, "merge", f"{name}.txt")
    return rel, _text_change(target, rel, decoded)


def _case_records(
    target: Path,
    pending: Iterable[Dict[str, Any]],
) -> str:
    by_id = {}
    review = review_cases_root(target)
    if review.exists():
        for path in sorted(review.glob("case_*/case.json")):
            path = resolve_relative(target, path.relative_to(target).as_posix())
            payload = json.loads(path.read_text(encoding="utf-8"))
            by_id[payload["case_id"]] = payload
    for case in pending:
        by_id[case["case_id"]] = case
    return "".join(
        canonical_json(by_id[case_id]) + "\n"
        for case_id in sorted(by_id)
    )


def _collision_changes(
    target: Path,
    source: Path,
    base_manifest: Dict[str, Any],
    plan: Dict[str, Any],
    run_id: str,
    *,
    candidate_content: Optional[Dict[str, bytes]] = None,
    base_content: Optional[Dict[str, Optional[bytes]]] = None,
    deferred_install: bool = False,
    frozen_plan_sha256: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    changes = []
    cases = []
    for collision in plan["collisions"]:
        rel = collision["path"]
        case_id = collision["case_id"]
        now = utc_now()
        base = (
            base_content[rel]
            if base_content is not None and rel in base_content
            else _planned_base_content(source, base_manifest, rel, plan)
        )
        if plan.get("baseline_layout") and collision["v1_sha256"] and (
            base is None or content_sha256(base) != collision["v1_sha256"]
        ):
            raise UpgradeError(f"{rel}: contained merge base changed after preview")
        user = resolve_relative(target, rel).read_bytes()
        candidate = (
            candidate_content[rel]
            if candidate_content is not None and rel in candidate_content
            else _candidate_file(target,source,rel)
        )
        if content_sha256(user) != collision["user_sha256"]:
            raise UpgradeError(f"{rel}: member file changed after upgrade Review preview")
        if content_sha256(candidate) != collision["candidate_sha256"]:
            raise UpgradeError(f"{rel}: update candidate changed after upgrade Review preview")
        base_ref, base_change = _collision_artifact(
            target,
            case_id,
            "base",
            base,
            (
                "Base content unavailable in this expansion bundle.\n"
                f"Expected prior SHA-256: {collision['v1_sha256']}\n"
            ),
        )
        user_ref, user_change = _collision_artifact(
            target,
            case_id,
            "user",
            user,
            "User content unavailable.\n",
        )
        candidate_ref, candidate_change = _collision_artifact(
            target,
            case_id,
            "candidate",
            candidate,
            "Candidate content unavailable.\n",
        )
        existing_path = review_case_path(target, case_id, "case.json")
        existing = (
            json.loads(existing_path.read_text(encoding="utf-8"))
            if existing_path.is_file()
            else None
        )
        if existing:
            case = deepcopy(existing)
        else:
            case = {
                "kit_version": KIT_VERSION,
                "schema_version": SCHEMA_VERSION,
                "protocol_version": PROTOCOL_VERSION,
                "case_id": case_id,
                "review_domain": "wiki",
                "case_type": "upgrade_collision",
                "target": rel,
                "issue_fingerprint": collision["issue_fingerprint"],
                "case_revision": 1,
                "status": "awaiting_review",
                "created_at": now,
                "updated_at": now,
                "target_base_hashes": {rel: collision["user_sha256"]},
                "proposal_revisions": [],
                "originating_runs": [run_id],
                "reason_codes": ["UPGRADE_COLLISION"],
                "dependencies": [],
                "evidence": [
                    {
                        "source": "upgrade:base",
                        "anchor": collision["v1_sha256"] or "not-a-v1-path",
                    },
                    {
                        "source": "upgrade:candidate",
                        "anchor": collision["candidate_sha256"],
                    },
                ],
                "priority": "normal",
                "decision": None,
                "payload": {
                    "upgrade_id": plan["upgrade_id"],
                    "edge_id": plan.get("edge_id"),
                    "reason": collision["reason"],
                    "base_ref": base_ref,
                    "user_ref": user_ref,
                    "candidate_ref": candidate_ref,
                    "base_sha256": collision["v1_sha256"],
                    "user_sha256": collision["user_sha256"],
                    "candidate_sha256": collision["candidate_sha256"],
                },
            }
        if deferred_install:
            case["payload"]["deferred_install"] = True
            case["payload"]["frozen_plan_sha256"] = frozen_plan_sha256
        case["payload"]["base_ref"] = base_ref
        case["payload"]["user_ref"] = user_ref
        case["payload"]["candidate_ref"] = candidate_ref
        case["etag"] = content_sha256(
            {key: value for key, value in case.items() if key != "etag"}
        )
        changes.extend(
            [
                _text_change(
                    target,
                    review_case_rel(case_id, "case.json"),
                    json.dumps(case, ensure_ascii=False, indent=2, sort_keys=True)
                    + "\n",
                ),
                base_change,
                user_change,
                candidate_change,
            ]
        )
        cases.append(case)
    molecular = plan.get("molecular_zettelkasten") or {}
    discovered = molecular.get("discovered_roots", [])
    if molecular.get("root_resolution") == "review_required":
        fingerprint = issue_fingerprint(
            "upgrade_collision",
            "LLM Wiki Settings.md",
            "multiple Molecular Zettelkasten roots",
            ":".join(sorted(discovered)),
        )
        case_id = f"case_{fingerprint[:20]}"
        existing_path = review_case_path(target, case_id, "case.json")
        existing = (
            json.loads(existing_path.read_text(encoding="utf-8"))
            if existing_path.is_file()
            else None
        )
        now = utc_now()
        case = existing or {
            "kit_version": KIT_VERSION,
            "schema_version": SCHEMA_VERSION,
            "protocol_version": PROTOCOL_VERSION,
            "case_id": case_id,
            "review_domain": "wiki",
            "case_type": "upgrade_collision",
            "target": "LLM Wiki Settings.md",
            "issue_fingerprint": fingerprint,
            "case_revision": 1,
            "status": "awaiting_review",
            "created_at": now,
            "updated_at": now,
            "target_base_hashes": {},
            "proposal_revisions": [],
            "originating_runs": [run_id],
            "reason_codes": ["UPGRADE_COLLISION"],
            "dependencies": [],
            "evidence": [
                {
                    "source": "upgrade:molecular-root-discovery",
                    "anchor": item,
                }
                for item in discovered
            ],
            "initial_evidence_count": len(discovered),
            "new_evidence_count": 0,
            "priority": "normal",
            "decision": None,
            "payload": {
                "upgrade_id": plan["upgrade_id"],
                "reason": (
                    "Multiple Molecular Zettelkasten roots were preserved. "
                    "Choose one explicitly in LLM Wiki Settings.md before "
                    "enabling the optional feature."
                ),
                "root_candidates": discovered,
                "automatic_moves": False,
            },
        }
        if deferred_install:
            case["payload"]["deferred_install"] = True
            case["payload"]["frozen_plan_sha256"] = frozen_plan_sha256
        case["etag"] = content_sha256(
            {key: value for key, value in case.items() if key != "etag"}
        )
        changes.append(
            _text_change(
                target,
                review_case_rel(case_id, "case.json"),
                json.dumps(
                    case,
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )
                + "\n",
            )
        )
        cases.append(case)
    if cases:
        changes.append(
            _text_change(
                target,
                DURABLE_REVIEW_CASES_INDEX,
                _case_records(target, cases),
            )
        )
    return changes, cases


def applied_upgrade_receipt(
    target: Path,
    operation_id: str,
) -> Optional[Dict[str, Any]]:
    receipts = list(load_receipts(target).values())
    applied = []
    rolled_back = set()
    for receipt in receipts:
        operation = receipt.get("operation") or {}
        if (
            receipt.get("verdict") == "pass"
            and operation.get("type") == "upgrade_rollback"
            and operation.get("upgrade_id") == operation_id
            and isinstance(operation.get("of_receipt"), str)
        ):
            rolled_back.add(operation["of_receipt"])
        if (
            receipt.get("verdict") == "pass"
            and operation.get("type") in {"upgrade", "molecular_profile_upgrade"}
            and operation.get("upgrade_id") == operation_id
        ):
            applied.append(receipt)
    active = [
        receipt
        for receipt in applied
        if receipt.get("receipt_id") not in rolled_back
    ]
    return (
        sorted(active, key=lambda item: item.get("finished_at", ""))[-1]
        if active
        else None
    )


def _prepared_upgrade_receipt(
    target: Path,
    operation_id: str,
    frozen_plan_sha256: str,
) -> Optional[Dict[str, Any]]:
    matches = []
    for receipt in load_receipts(target).values():
        operation = receipt.get("operation") or {}
        if (
            receipt.get("verdict") in {"pass", "held"}
            and operation.get("type") == "upgrade_preview"
            and operation.get("upgrade_id") == operation_id
            and operation.get("frozen_plan_sha256") == frozen_plan_sha256
        ):
            matches.append(receipt)
    return (
        sorted(matches, key=lambda item: item.get("finished_at", ""))[-1]
        if matches
        else None
    )


def prepare_upgrade_review(
    target: Path,
    source: Path,
    plan: Dict[str, Any],
    *,
    package_evidence: Optional[Dict[str, Any]] = None,
    fail_after_phase: Optional[str] = None,
) -> Dict[str, Any]:
    """Freeze one plan and prepare collision Review without applying it."""

    from .locations import resolve_locations
    target = resolve_locations(target).library_root
    source = resolve_locations(source).library_root
    frozen_plan_sha256 = upgrade_plan_sha256(plan)
    previous = _prepared_upgrade_receipt(
        target, plan["upgrade_id"], frozen_plan_sha256
    )
    manifest_path = resolve_relative(target, f"{DURABLE_UPGRADE_MANIFESTS_DIR}/{plan['upgrade_id']}/manifest.json")
    if previous and manifest_path.is_file():
        manifest = load_json(manifest_path)
        if manifest.get("frozen_plan_sha256") != frozen_plan_sha256:
            raise UpgradeError("saved frozen upgrade plan identity changed")
        cases = [
            load_json(review_case_path(target, item["case_id"], "case.json"))
            for item in plan["collisions"]
        ]
        return {
            "idempotent_replay": True,
            "plan": manifest,
            "receipt": previous,
            "checkpoint": None,
            "cases": [case for case in cases if case],
        }

    source_policy = load_json(resolve_relative(source, "Schema/librarian-policy.json"))
    recorder = RunRecorder.start(
        target,
        goal=(
            f"preview Agentic Librarian {plan['from_version']} to "
            f"{plan['to_version']} ({plan['upgrade_id']})"
        ),
        mode=source_policy["mode"],
        trigger="manual",
        backend="filesystem",
        invoker={
            "integration": "product-update-service",
            "agent": "deterministic-upgrader",
            "model": "none",
        },
        scope={
            "eligible_inputs": [
                UPGRADE_EDGE_REGISTRY,
                plan["from_manifest"],
                plan["to_manifest"],
            ],
            "explicit_exclusions": [
                "all candidate kit application before explicit Install",
                "unknown and user-owned paths",
                "paths outside the target vault",
            ],
            "targets": sorted(item["path"] for item in plan["collisions"]),
        },
        revisions={
            "policy": source_policy["policy_version"],
            "schema": source_policy["schema_version"],
            "source_index_sha256": None,
            "targets": {
                item["path"]: item["user_sha256"]
                for item in plan["collisions"]
            },
        },
        limits=dict(source_policy["limits"]),
        review_conditions=["upgrade collision"],
        failure_conditions=[
            "changed verified package",
            "changed frozen plan",
            "changed installed state",
        ],
        host_context={
            "upgrade_id": plan["upgrade_id"],
            "edge_id": plan["edge_id"],
            "frozen_plan_sha256": frozen_plan_sha256,
            "package_evidence": package_evidence or {},
        },
    )
    base_manifest = load_json(resolve_relative(source, plan["from_manifest"]))
    collision_changes, cases = _collision_changes(
        target,
        source,
        base_manifest,
        plan,
        recorder.run_id,
        deferred_install=True,
        frozen_plan_sha256=frozen_plan_sha256,
    )
    finished_at = utc_now()
    manifest = deepcopy(plan)
    manifest.update(
        {
            "dry_run": False,
            "phase": "review_pending" if cases else "ready_to_install",
            "deferred_install": True,
            "frozen_plan_sha256": frozen_plan_sha256,
            "package_evidence": deepcopy(package_evidence or {}),
            "receipt_id": recorder.run["receipt_id"],
        }
    )
    home_operation = next((item for item in plan["operations"] if item["path"] == "LLM Wiki Home.md"), None)
    home = resolve_relative(target, "LLM Wiki Home.md")
    home_changes = []
    if home_operation and home.is_file() and home_operation.get("action") in {"replace", "merge", "review", "preserve", "skip"}:
        before = home.read_bytes()
        if content_sha256(before) != home_operation.get("prior_sha256"):
            raise UpgradeError("Home changed before upgrade Review preparation; re-preview")
        before_ref = f"{DURABLE_UPGRADE_MANIFESTS_DIR}/{plan['upgrade_id']}/home-before.md"
        manifest["home_before_ref"] = before_ref
        home_changes.append(_content_change(target, before_ref, before))
        if home_operation["action"] == "merge":
            merged = _automatic_merge_content(target, source, base_manifest, plan, home_operation)
            merged_ref = f"{DURABLE_UPGRADE_MANIFESTS_DIR}/{plan['upgrade_id']}/home-merged.md"
            manifest["home_merged_ref"] = merged_ref
            home_changes.append(_content_change(target, merged_ref, merged))
    manifest.pop("content_sha256", None)
    manifest["content_sha256"] = content_sha256(manifest)
    changes = [*collision_changes, *home_changes]
    changes.append(
        _text_change(
            target,
            f"{DURABLE_UPGRADE_MANIFESTS_DIR}/{plan['upgrade_id']}/manifest.json",
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        )
    )
    review_session = {
        "upgrade_id": plan["upgrade_id"],
        "status": "review_pending" if cases else "ready_to_install",
        "prompt_status": "pending" if cases else "not_needed",
        "prompt_choice": None,
        "prompt_acknowledged_at": None,
        "created_at": finished_at,
        "collision_count": len(cases),
        "deferred_install": True,
        "frozen_plan_sha256": frozen_plan_sha256,
    }
    review_session["content_sha256"] = content_sha256(review_session)
    changes.append(
        _text_change(
            target,
            f"{DURABLE_UPGRADE_MANIFESTS_DIR}/{plan['upgrade_id']}/review-session.json",
            json.dumps(review_session, ensure_ascii=False, indent=2, sort_keys=True)
            + "\n",
        )
    )
    allowed = {change["path"] for change in changes}
    checkpoint, git_result = apply_changes_with_checkpoint(
        target,
        recorder,
        changes,
        "held" if cases else "pass",
        policy=source_policy,
        allowed_paths=allowed,
        fail_after_phase=fail_after_phase,
    )
    transaction = dict(checkpoint)
    transaction["phase"] = "finalized"
    reason_codes = ["REVIEW_REQUIRED"] if cases else ["VALIDATION_PASSED"]
    receipt = recorder.finalize(
        "held" if cases else "pass",
        reason_codes,
        affected_paths=allowed,
        transaction=transaction,
        finished_at=finished_at,
        git=git_result,
        operation={
            "type": "upgrade_preview",
            "upgrade_id": plan["upgrade_id"],
            "edge_id": plan["edge_id"],
            "from_version": plan["from_version"],
            "to_version": plan["to_version"],
            "frozen_plan_sha256": frozen_plan_sha256,
            "collision_count": len(cases),
            "automatic_resolutions": _automatic_resolution_records(plan),
            "retired_assets": plan.get("retired_assets"),
        },
    )
    index_receipt(target, receipt)
    finalized = finalize_transaction(target, recorder.run_id)
    return {
        "idempotent_replay": False,
        "plan": manifest,
        "receipt": receipt,
        "checkpoint": finalized,
        "cases": cases,
    }


def apply_upgrade(
    target: Path,
    source: Path,
    plan: Dict[str, Any],
    *,
    fail_after_phase: Optional[str] = None,
    candidate_content: Optional[Dict[str, bytes]] = None,
) -> Dict[str, Any]:
    from .locations import resolve_locations
    target = resolve_locations(target).library_root
    source = resolve_locations(source).library_root
    previous = applied_upgrade_receipt(target, plan["upgrade_id"])
    if previous:
        return {
            "idempotent_replay": True,
            "plan": plan,
            "receipt": previous,
            "checkpoint": None,
            "cases": [],
        }
    # Keep the direct CLI apply path tied to the preview's bytes, just like
    # explicit prepared Install. Do this before recording any new side effects.
    frozen_candidate_content = {}
    for operation in plan["operations"]:
        if operation.get("action") not in {"add", "replace", "merge", "review"}:
            continue
        rel = operation["path"]
        if file_sha256(resolve_relative(target, rel)) != operation.get("prior_sha256"):
            phase = "automatic merge preview" if operation.get("action") == "merge" else "upgrade preview"
            raise UpgradeError(f"{rel}: member file changed after {phase}")
        if operation.get("action") in {"add", "replace"}:
            content = (candidate_content[rel] if candidate_content is not None and rel in candidate_content
                       else _candidate_file(target,source,rel))
            if content_sha256(content) != operation.get("result_sha256"):
                raise UpgradeError(f"{rel}: update candidate changed after upgrade preview")
            frozen_candidate_content[rel] = content
    retired, archive_payload = _retired_archive_plan(target, load_json(resolve_relative(source, plan["to_manifest"])), plan["upgrade_id"])
    if retired != plan.get("retired_assets"):
        raise UpgradeError("Legacy tools changed after upgrade preview; preview again")
    source_policy = load_json(resolve_relative(source, "Schema/librarian-policy.json"))
    upgrade_targets = {
        item["path"]: item.get("prior_sha256")
        for item in plan["operations"]
        if item.get("action") in {"add", "replace", "merge", "review"}
    }
    if archive_payload is not None:
        upgrade_targets[retired["archive_path"]] = None
        upgrade_targets.update({e["path"]: e["sha256"] for e in retired["archived"]})
    for rel in (
        "Wiki/log.md",
        f"{DURABLE_UPGRADE_MANIFESTS_DIR}/{plan['upgrade_id']}/manifest.json",
    ):
        upgrade_targets.setdefault(
            rel,
            file_sha256(resolve_relative(target, rel)),
        )
    recorder = RunRecorder.start(
        target,
        goal=(
            f"update Agentic Librarian {plan['from_version']} to "
            f"{plan['to_version']} ({plan['upgrade_id']})"
        ),
        mode=source_policy["mode"],
        trigger="manual",
        backend="filesystem",
        invoker={
            "integration": "llm-wiki-expansion-installer",
            "agent": "deterministic-upgrader",
            "model": "none",
        },
        scope={
            "eligible_inputs": [
                UPGRADE_EDGE_REGISTRY,
                plan["from_manifest"],
                plan["to_manifest"],
                *sorted(upgrade_targets),
            ],
            "explicit_exclusions": [
                "unknown and user-owned paths",
                "paths outside the target vault",
                "pre-existing Raw and Wiki content except the append-only Wiki log",
            ],
            "targets": sorted(upgrade_targets),
        },
        revisions={
            "policy": source_policy["policy_version"],
            "schema": source_policy["schema_version"],
            "source_index_sha256": None,
            "targets": upgrade_targets,
        },
        limits=dict(source_policy["limits"]),
        review_conditions=[
            "customized prior kit path",
            "new shipped path collision",
            "unknown ownership or merge policy",
        ],
        failure_conditions=[
            "manifest hash mismatch",
            "unsafe replacement",
            "unrecoverable transaction conflict",
        ],
        host_context={
            "upgrade_id": plan["upgrade_id"],
            "edge_id": plan["edge_id"],
            "from_version": plan["from_version"],
            "to_version": plan["to_version"],
            "from_manifest_sha256": plan["from_manifest_sha256"],
            "to_manifest_sha256": plan["to_manifest_sha256"],
        },
    )
    changes = []
    if archive_payload is not None:
        change = _binary_change(target, retired["archive_path"], archive_payload)
        change["base_sha256"] = None
        changes.append(change)
    operations = {item["path"]: item for item in plan["operations"]}
    base_manifest = load_json(resolve_relative(source, plan["from_manifest"]))
    for rel, operation in sorted(operations.items()):
        if operation["action"] not in {"add", "replace", "merge"}:
            continue
        if operation["action"] == "merge":
            content = _automatic_merge_content(
                target,
                source,
                base_manifest,
                plan,
                operation,
                candidate_content=candidate_content,
            )
        else:
            content = frozen_candidate_content[rel]
        change = _content_change(target, rel, content)
        # Transaction preparation and application must enforce the same prior
        # bytes, even if a concurrent edit happened after the early precheck.
        change["base_sha256"] = operation.get("prior_sha256")
        changes.append(change)
    collision_changes, cases = _collision_changes(
        target,
        source,
        base_manifest,
        plan,
        recorder.run_id,
        candidate_content=candidate_content,
    )
    changes.extend(collision_changes)
    if archive_payload is not None:
        changes.extend({"operation": "delete", "path": e["path"], "base_sha256": e["sha256"]} for e in retired["archived"])

    finished_at = utc_now()
    manifest = deepcopy(plan)
    manifest["dry_run"] = False
    manifest["phase"] = "applied"
    manifest["receipt_id"] = recorder.run["receipt_id"]
    manifest.pop("content_sha256", None)
    manifest["content_sha256"] = content_sha256(manifest)
    manifest_rel = f"{DURABLE_UPGRADE_MANIFESTS_DIR}/{plan['upgrade_id']}/manifest.json"
    changes.append(
        _text_change(
            target,
            manifest_rel,
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True)
            + "\n",
        )
    )
    review_session = {
        "upgrade_id": plan["upgrade_id"],
        "status": "pending" if cases else "not_needed",
        "prompt_status": "pending" if cases else "not_needed",
        "prompt_choice": None,
        "prompt_acknowledged_at": None,
        "created_at": finished_at,
        "collision_count": len(cases),
    }
    review_session["content_sha256"] = content_sha256(review_session)
    changes.append(
        _text_change(
            target,
            (
                f"{DURABLE_UPGRADE_MANIFESTS_DIR}/"
                f"{plan['upgrade_id']}/review-session.json"
            ),
            json.dumps(
                review_session,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n",
        )
    )
    existing_log = (
        resolve_relative(target, "Wiki/log.md").read_text(encoding="utf-8")
        if resolve_relative(target, "Wiki/log.md").is_file()
        else ""
    )
    projection = project_human_log(
        source,
        existing_log,
        finished_at,
        (
            f"Applied Agentic Librarian {plan['to_version']} update "
            f"({len(cases)} merge case{'s' if len(cases) != 1 else ''})"
        ),
        "pass",
        ["UPGRADE_APPLIED"]
        + (["UPGRADE_COLLISION"] if cases else []),
        recorder.run["receipt_id"],
    )
    if projection["archive_path"]:
        changes.append(
            _text_change(
                target,
                str(projection["archive_path"]),
                str(projection["archive_content"]),
            )
        )
    changes.append(
        _text_change(target, "Wiki/log.md", str(projection["content"]))
    )

    allowed = {change["path"] for change in changes}
    checkpoint, git_result = apply_changes_with_checkpoint(
        target,
        recorder,
        changes,
        "pass",
        policy=source_policy,
        allowed_paths=allowed,
        # A planned update can touch a dirty kit path (notably a reviewed
        # collision). Every one of these paths has an exact base hash in the
        # transaction and is rechecked atomically before any write, so the
        # generic Git guard must not reject its already-reviewed state.
        allowed_dirty_paths=allowed,
        fail_after_phase=fail_after_phase,
    )
    receipt_transaction = dict(checkpoint)
    receipt_transaction["phase"] = "finalized"
    reason_codes = ["UPGRADE_APPLIED"]
    if cases:
        reason_codes.append("UPGRADE_COLLISION")
    receipt = recorder.finalize(
        "pass",
        reason_codes,
        affected_paths=allowed,
        transaction=receipt_transaction,
        finished_at=finished_at,
        git=git_result,
        operation={
            "type": "upgrade",
            "upgrade_id": plan["upgrade_id"],
            "edge_id": plan["edge_id"],
            "from_version": plan["from_version"],
            "to_version": plan["to_version"],
            "from_manifest_sha256": plan["from_manifest_sha256"],
            "to_manifest_sha256": plan["to_manifest_sha256"],
            "collision_count": len(cases),
            "automatic_resolutions": _automatic_resolution_records(plan),
            "retired_assets": plan.get("retired_assets"),
        },
    )
    index_receipt(target, receipt)
    finalized = finalize_transaction(target, recorder.run_id)
    return {
        "idempotent_replay": False,
        "plan": manifest,
        "receipt": receipt,
        "checkpoint": finalized,
        "cases": cases,
    }


def install_prepared_upgrade(
    target: Path,
    source: Path,
    frozen_plan: Dict[str, Any],
    *,
    fail_after_phase: Optional[str] = None,
) -> Dict[str, Any]:
    """Install the exact reviewed plan through the existing apply path."""

    from .locations import resolve_locations
    target = resolve_locations(target).library_root
    source = resolve_locations(source).library_root
    if frozen_plan.get("deferred_install") is not True:
        raise UpgradeError("upgrade plan was not prepared for explicit Install")
    frozen_identity = frozen_plan.get("frozen_plan_sha256")
    if not isinstance(frozen_identity, str) or not frozen_identity:
        raise UpgradeError("upgrade plan has no frozen identity")
    if frozen_plan.get("phase") not in {"review_pending", "ready_to_install"}:
        raise UpgradeError("upgrade plan is not waiting for Install")
    if upgrade_plan_sha256(frozen_plan) != frozen_identity:
        raise UpgradeError("frozen upgrade plan changed before Install")

    fresh = plan_upgrade(target, source)
    if fresh["upgrade_id"] != frozen_plan.get("upgrade_id"):
        raise UpgradeError("installed state no longer resolves to the frozen upgrade")
    case_ids = {
        item["case_id"] for item in frozen_plan.get("collisions", [])
    }
    review_hashes: Dict[str, str] = {}
    for receipt in load_receipts(target).values():
        if receipt.get("case_id") not in case_ids:
            continue
        for record in (receipt.get("transaction") or {}).get("changes", []):
            path = record.get("path")
            result_sha = record.get("result_sha256")
            if isinstance(path, str) and isinstance(result_sha, str):
                review_hashes[path] = result_sha
    allowed_review_paths = {
        path
        for path, expected in review_hashes.items()
        if file_sha256(resolve_relative(target, path)) == expected
    }
    home_rel = "LLM Wiki Home.md"
    home_target = resolve_relative(target, home_rel)
    home_candidate = resolve_relative(source, home_rel)
    refreshed_home_sha = None
    frozen_home = next((item for item in frozen_plan.get("operations", []) if item.get("path") == home_rel), {})
    if home_target.is_file() and home_candidate.is_file():
        current_home = home_target.read_bytes().decode("utf-8")
        candidate_home = _candidate_file(target, source, home_rel).decode("utf-8")

        frozen_before = None
        before_ref = frozen_plan.get("home_before_ref")
        expected_ref = f"{DURABLE_UPGRADE_MANIFESTS_DIR}/{frozen_plan['upgrade_id']}/home-before.md"
        if before_ref is None and resolve_relative(target, expected_ref).is_file():
            before_ref = expected_ref
        if before_ref is not None:
            if before_ref != expected_ref:
                raise UpgradeError("frozen Home snapshot escaped its upgrade manifest")
            frozen_before = resolve_relative(target, before_ref).read_bytes()
            if content_sha256(frozen_before) != frozen_home.get("prior_sha256"):
                raise UpgradeError("frozen Home snapshot changed before Install")
        base_manifest = load_json(
            resolve_relative(source, frozen_plan["from_manifest"])
        )
        base_home = _planned_base_content(source, base_manifest, home_rel, frozen_plan)
        reviewed_home = None
        if frozen_home.get("action") == "review":
            case_id = frozen_home.get("case_id")
            if isinstance(case_id, str):
                case = load_json(review_case_path(target, case_id, "case.json"))
                payload = case.get("payload") or {}
                base_ref = payload.get("base_ref")
                if isinstance(base_ref, str):
                    base_path = resolve_relative(target, base_ref)
                    if base_path.is_file():
                        if base_home is None:
                            base_home = base_path.read_bytes()
                user_ref = payload.get("user_ref")
                if isinstance(user_ref, str):
                    user_path = resolve_relative(target, user_ref)
                    if user_path.is_file():
                        reviewed_home = user_path.read_bytes()
        base_without_status = (
            _without_home_status(base_home.decode("utf-8"))
            if base_home is not None
            else None
        )
        # Review and decision receipts refresh only the managed Home status
        # marker. A frozen replacement may therefore see that marker drift
        # after Preview even though the member-authored Home content is still
        # its exact v2.0.2 baseline. The transaction rechecks the full current
        # hash before writing, so permit only that narrow, known drift.
        if (
            _same_managed_home_outside(current_home, frozen_before.decode("utf-8"))
            if frozen_before is not None else (
            (
                frozen_home.get("action") in {"replace", "preserve", "skip"}
                and base_without_status is not None
                and content_sha256(base_home) == frozen_home.get("prior_sha256")
                and _same_managed_home_outside(current_home, base_home.decode("utf-8"))
            )
            or (
                frozen_home.get("action") == "review"
                and reviewed_home is not None
                and content_sha256(reviewed_home) == frozen_home.get("prior_sha256")
                and _same_managed_home_outside(current_home, reviewed_home.decode("utf-8"))
            )
            )
        ):
            allowed_review_paths.add(home_rel)
            refreshed_home_sha = content_sha256(current_home.encode("utf-8"))
            expected_candidate = frozen_home.get("merge_candidate_sha256") if frozen_home.get("action") == "merge" else frozen_home.get("result_sha256")
            if frozen_home.get("action") == "review":
                expected_candidate = next((item.get("candidate_sha256") for item in frozen_plan.get("collisions", []) if item.get("path") == home_rel), None)
            if frozen_home.get("action") in {"replace", "merge", "review"} and content_sha256(candidate_home.encode("utf-8")) != expected_candidate:
                raise UpgradeError("Home update candidate changed after preview")
    frozen_operations = {
        item["path"]: item for item in frozen_plan.get("operations", [])
    }
    comparable_fresh = deepcopy(fresh)
    comparable_fresh["operations"] = [
        deepcopy(frozen_operations[item["path"]])
        if (
            item["path"] in allowed_review_paths
            and (
                frozen_operations.get(item["path"], {}).get("action")
                not in {"add", "replace", "review"}
                or item["path"] == home_rel
            )
        )
        else item
        for item in fresh.get("operations", [])
    ]
    comparable_fresh["collisions"] = [
        item
        for item in fresh.get("collisions", [])
        if item.get("path") not in allowed_review_paths
    ]
    comparable_frozen = deepcopy(frozen_plan)
    comparable_frozen["collisions"] = [
        item
        for item in frozen_plan.get("collisions", [])
        if item.get("path") not in allowed_review_paths
    ]
    if upgrade_plan_sha256(comparable_fresh) != upgrade_plan_sha256(comparable_frozen):
        before = {
            item["path"]: _upgrade_operation_identity(item)
            for item in frozen_plan.get("operations", [])
        }
        after = {
            item["path"]: _upgrade_operation_identity(item)
            for item in comparable_fresh.get("operations", [])
        }
        changed = sorted(
            path for path in set(before) | set(after) if before.get(path) != after.get(path)
        )
        detail = ", ".join(changed[:8]) or "manifest or edge identity"
        raise UpgradeError(
            "package, manifests, plan, or installed state changed after preview: "
            + detail
        )

    install_plan = deepcopy(frozen_plan)
    original_collisions = deepcopy(frozen_plan.get("collisions", []))
    operations = {
        item["path"]: deepcopy(item)
        for item in frozen_plan.get("operations", [])
    }
    candidate_content: Dict[str, bytes] = {}
    for collision in original_collisions:
        case_id = collision["case_id"]
        case_path = review_case_path(target, case_id, "case.json")
        if not case_path.is_file():
            raise UpgradeError(f"frozen Review case is missing: {case_id}")
        case = load_json(case_path)
        payload = case.get("payload") or {}
        if (
            case.get("status") != "resolved"
            or payload.get("deferred_install") is not True
            or payload.get("frozen_plan_sha256") != frozen_identity
        ):
            raise UpgradeError(f"upgrade Review is not complete for {collision['path']}")
        resolution = payload.get("resolution") or {}
        action = resolution.get("action")
        if action == "kept_mine":
            retained_sha = refreshed_home_sha if collision["path"] == home_rel and refreshed_home_sha else collision["user_sha256"]
            operations[collision["path"]].update(
                {
                    "action": "preserve",
                    "prior_sha256": retained_sha,
                    "result_sha256": retained_sha,
                    "reason": "reviewed member version retained",
                }
            )
            continue
        selected_ref = resolution.get("selected_ref")
        selected_sha = resolution.get("after_sha256")
        if action not in {"used_v2", "merged"} or not isinstance(selected_ref, str):
            raise UpgradeError(f"upgrade Review has no installable resolution: {case_id}")
        selected_path = resolve_relative(target, selected_ref).resolve()
        try:
            selected_path.relative_to(review_case_path(target, case_id).resolve())
        except ValueError as exc:
            raise UpgradeError("reviewed upgrade artifact escaped its case") from exc
        if not selected_path.is_file():
            raise UpgradeError("reviewed upgrade artifact is missing")
        selected = selected_path.read_bytes()
        if content_sha256(selected) != selected_sha:
            raise UpgradeError("reviewed upgrade artifact changed before Install")
        current = resolve_relative(target, collision["path"])
        if file_sha256(current) != collision["user_sha256"]:
            reviewed_user_ref = payload.get("user_ref")
            reviewed_user = (
                resolve_relative(target, reviewed_user_ref)
                if collision["path"] == "LLM Wiki Home.md"
                and isinstance(reviewed_user_ref, str)
                else None
            )
            if not (
                reviewed_user is not None
                and reviewed_user.is_file()
                and _same_managed_home_outside(current.read_bytes().decode("utf-8"), reviewed_user.read_bytes().decode("utf-8"))
            ):
                raise UpgradeError(
                    f"{collision['path']} changed after its upgrade Review was prepared"
                )
        candidate_content[collision["path"]] = selected
        operations[collision["path"]].update(
            {
                "action": "replace",
                "prior_sha256": refreshed_home_sha if collision["path"] == home_rel and refreshed_home_sha else collision["user_sha256"],
                "result_sha256": selected_sha,
                "case_id": case_id,
                "reason": "exact reviewed upgrade resolution",
            }
        )

    if refreshed_home_sha and operations.get(home_rel, {}).get("action") in {"preserve", "skip"}:
        operations[home_rel].update(prior_sha256=refreshed_home_sha, result_sha256=refreshed_home_sha)
    if refreshed_home_sha and operations.get(home_rel, {}).get("action") in {"replace", "merge"}:
        operation = operations[home_rel]
        if operation["action"] == "merge":
            expected_merged_ref = f"{DURABLE_UPGRADE_MANIFESTS_DIR}/{frozen_plan['upgrade_id']}/home-merged.md"
            if frozen_plan.get("home_merged_ref") != expected_merged_ref:
                raise UpgradeError("Home automatic merge requires its frozen prepared artifact")
            selected = resolve_relative(target, expected_merged_ref).read_bytes()
            if content_sha256(selected) != operation.get("result_sha256"):
                raise UpgradeError("frozen Home merge artifact changed before Install")
        else:
            selected = candidate_content.get(home_rel, _candidate_file(target, source, home_rel))
        refreshed = _retain_home_status(selected, current_home)
        candidate_content[home_rel] = refreshed
        operation.update(action="replace", prior_sha256=refreshed_home_sha,
            approved_result_sha256=operation.get("result_sha256"), result_sha256=content_sha256(refreshed),
            reason=operation["reason"] + "; validated managed Home status retained automatically")

    install_plan["operations"] = [operations[path] for path in sorted(operations)]
    install_plan["reviewed_collisions"] = original_collisions
    install_plan["reviewed_collision_count"] = len(original_collisions)
    install_plan["collisions"] = []
    install_plan["phase"] = "planned"
    install_plan["receipt_id"] = None
    install_plan.pop("content_sha256", None)
    install_plan["content_sha256"] = content_sha256(install_plan)
    return apply_upgrade(
        target,
        source,
        install_plan,
        fail_after_phase=fail_after_phase,
        candidate_content=candidate_content,
    )


# V3.4 deliberately has one small Molecular compatibility upgrade.  This is
# not a migration language: it may add the one v2 classification property to
# unambiguous v1 notes and overlay explicitly selected kit assets.  All other
# conventions remain readable aliases through the Collection Profile.
MOLECULAR_V1_PROFILE = "molecular-legacy-v1"
MOLECULAR_V2_PROFILE = "wanderloots-molecular-v2"
MOLECULAR_METADATA_PROPERTY = "Zettelkasten"
MOLECULAR_NOTE_FOLDERS = {
    "Atoms": "Atom",
    "Molecules": "Molecule",
    "Alloys": "Alloy",
    "Sources": "Source",
}


def _molecular_profile_registry_root(target: Path, source: Path) -> Path:
    """Find a trusted profile registry without requiring Librarian in v1.

    Public Molecular v1 was a standalone Obsidian kit, so a real upgrade
    target does not contain ``Schema/``. Prefer an installed target registry
    when present, then an integrated source, and finally the registry shipped
    beside this upgrader. The authored v2 kit remains only the asset source.
    """

    for candidate in (
        target,
        source,
        Path(__file__).resolve().parents[2],
    ):
        if (
            candidate
            / "Schema"
            / "librarian-knowledge-registry.json"
        ).is_file():
            return candidate
    raise UpgradeError(
        "Molecular profile registry is unavailable; run the upgrade from "
        "an Agentic Librarian installation"
    )


def _declared_molecular_v1_asset_hashes(
    registry_root: Path,
) -> Dict[str, List[str]]:
    """Read verified v1 baselines from the shared declarative catalog."""

    catalog_path = registry_root / "Schema" / "product-catalog.json"
    if not catalog_path.is_file():
        return {}
    catalog = load_json(catalog_path)
    products = catalog.get("products")
    if not isinstance(products, list):
        raise UpgradeError("product catalog products must be a list")
    product = next(
        (
            item
            for item in products
            if isinstance(item, dict)
            and item.get("product_id") == "molecular-zettelkasten-v2"
        ),
        None,
    )
    if not isinstance(product, dict):
        raise UpgradeError(
            "product catalog does not declare Molecular Zettelkasten v2"
        )
    upgrade = next(
        (
            item
            for item in product.get("upgrade_from", [])
            if isinstance(item, dict)
            and item.get("profile_id") == MOLECULAR_V1_PROFILE
        ),
        None,
    )
    if not isinstance(upgrade, dict):
        return {}
    declared = upgrade.get("pristine_asset_sha256", {})
    if not isinstance(declared, dict):
        raise UpgradeError("Molecular v1 asset baselines must be an object")
    normalized: Dict[str, List[str]] = {}
    for path, hashes in declared.items():
        rel = _profile_relative_path(path, "pristine asset path")
        if (
            not isinstance(hashes, list)
            or not hashes
            or any(
                not isinstance(value, str)
                or re.fullmatch(r"[a-f0-9]{64}", value) is None
                for value in hashes
            )
        ):
            raise UpgradeError(
                f"invalid pristine Molecular v1 asset hash: {rel}"
            )
        normalized[rel] = sorted(set(hashes))
    return normalized


def _profile_upgrade_id(
    target: Path,
    scope_root: str,
    assets: Iterable[str],
) -> str:
    digest = content_sha256(
        {
            "target_identity": content_sha256(target.resolve().as_posix()),
            "from_profile": MOLECULAR_V1_PROFILE,
            "to_profile": MOLECULAR_V2_PROFILE,
            "scope_root": scope_root,
            "assets": sorted(assets),
        }
    )
    return f"upgrade_{digest[:24]}"


def _profile_relative_path(value: Any, field: str) -> str:
    try:
        normalized = normalize_relative_path(value, allow_root=True)
    except KnowledgePolicyError as exc:
        raise UpgradeError(f"{field}: {exc}") from exc
    if normalized == ".wanderloots-llm-wiki" or normalized.startswith(
        ".wanderloots-llm-wiki/"
    ):
        raise UpgradeError(f"{field}: operational paths are not upgrade targets")
    if normalized in {"Raw", "Review"} or normalized.startswith(("Raw/", "Review/")):
        raise UpgradeError(f"{field}: governed system folders are not profile targets")
    return normalized


def _scope_child(scope_root: str, name: str) -> str:
    return name if scope_root == "." else f"{scope_root}/{name}"


def _molecular_v1_metadata_operations(
    target: Path,
    scope_root: str,
) -> List[Dict[str, Any]]:
    operations: List[Dict[str, Any]] = []
    for folder, note_type in MOLECULAR_NOTE_FOLDERS.items():
        folder_rel = _scope_child(scope_root, folder)
        directory = resolve_relative(target, folder_rel)
        if not directory.is_dir() or directory.is_symlink():
            continue
        for path in sorted(directory.rglob("*.md")):
            if path.is_symlink() or not path.is_file():
                continue
            rel = path.relative_to(target).as_posix()
            before = path.read_bytes()
            try:
                text = before.decode("utf-8")
                frontmatter, _ = parse_frontmatter(text)
            except UnicodeDecodeError:
                operations.append(
                    {
                        "path": rel,
                        "action": "preserve",
                        "classification": "profile_metadata",
                        "prior_sha256": content_sha256(before),
                        "result_sha256": content_sha256(before),
                        "case_id": None,
                        "family": "additive_frontmatter",
                        "reason": "note is not UTF-8",
                    }
                )
                continue
            if MOLECULAR_METADATA_PROPERTY in frontmatter:
                operations.append(
                    {
                        "path": rel,
                        "action": "skip",
                        "classification": "profile_metadata",
                        "prior_sha256": content_sha256(before),
                        "result_sha256": content_sha256(before),
                        "case_id": None,
                        "family": "additive_frontmatter",
                        "reason": "Molecular Zettelkasten type is already explicit",
                    }
                )
                continue
            try:
                after_text = add_missing_frontmatter_scalars(
                    text, {MOLECULAR_METADATA_PROPERTY: note_type}
                )
            except FrontmatterPatchError as exc:
                operations.append(
                    {
                        "path": rel,
                        "action": "preserve",
                        "classification": "profile_metadata",
                        "prior_sha256": content_sha256(before),
                        "result_sha256": content_sha256(before),
                        "case_id": None,
                        "family": "additive_frontmatter",
                        "reason": f"metadata patch not safe: {exc}",
                    }
                )
                continue
            after = after_text.encode("utf-8")
            operations.append(
                {
                    "path": rel,
                    "action": "replace",
                    "classification": "profile_metadata",
                    "prior_sha256": content_sha256(before),
                    "result_sha256": content_sha256(after),
                    "case_id": None,
                    "family": "additive_frontmatter",
                    "field_additions": [
                        {"field": MOLECULAR_METADATA_PROPERTY, "value": note_type}
                    ],
                    "reason": "add missing v2 Molecular classification",
                }
            )
    return operations


def _asset_operations(
    target: Path,
    source: Path,
    assets: Iterable[str],
    pristine_asset_hashes: Optional[Dict[str, Iterable[str]]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    operations: List[Dict[str, Any]] = []
    collisions: List[Dict[str, Any]] = []
    for rel in sorted(set(assets)):
        candidate = _source_file(source, rel)
        candidate_sha = content_sha256(candidate)
        path = resolve_relative(target, rel)
        current = file_sha256(path) if path.is_file() else None
        pristine = set((pristine_asset_hashes or {}).get(rel, []))
        if current is None:
            action, reason, case_id = "add", "missing selected v2 asset", None
        elif current == candidate_sha:
            action, reason, case_id = "skip", "selected v2 asset is current", None
        elif current in pristine:
            action, reason, case_id = "replace", "pristine prior v2 asset", None
        else:
            fingerprint = issue_fingerprint(
                "upgrade_collision",
                rel,
                "profile asset overlay collision",
                f"profile:{candidate_sha}",
            )
            case_id = f"case_{fingerprint[:20]}"
            action, reason = "review", "occupied or customized selected asset"
            collisions.append(
                {
                    "case_id": case_id,
                    "issue_fingerprint": fingerprint,
                    "path": rel,
                    "v1_sha256": None,
                    "user_sha256": current,
                    "candidate_sha256": candidate_sha,
                    "reason": reason,
                }
            )
        operations.append(
            {
                "path": rel,
                "action": action,
                "classification": "asset_overlay",
                "prior_sha256": current,
                "result_sha256": candidate_sha if action in {"add", "replace", "skip"} else current,
                "case_id": case_id,
                "family": "asset_overlay",
                "source_path": rel,
                "parent_existed": path.parent.is_dir(),
                "reason": reason,
            }
        )
    return operations, collisions


def _profile_plan_hash(plan: Dict[str, Any]) -> str:
    return content_sha256(
        {key: value for key, value in plan.items() if key not in {"plan_sha256", "content_sha256", "created_at", "dry_run"}}
    )


def plan_molecular_v1_upgrade(
    target: Path,
    source: Path,
    *,
    scope_root: str = ".",
    include_metadata: bool = True,
    asset_paths: Iterable[str] = (),
    pristine_asset_hashes: Optional[Dict[str, Iterable[str]]] = None,
    dry_run: bool = True,
) -> Dict[str, Any]:
    """Plan the only public v3.4 Molecular migration: v1 -> v2.

    The existing v1 collection remains usable without this plan.  ``source``
    is the trusted v2 kit root; only paths explicitly selected in
    ``asset_paths`` can be read from it.
    """

    from .locations import resolve_locations
    target = resolve_locations(target).library_root
    source = resolve_locations(source).library_root
    scope = _profile_relative_path(scope_root, "scope_root")
    assets = [_profile_relative_path(item, "asset path") for item in asset_paths]
    if len(assets) != len(set(assets)):
        raise UpgradeError("selected asset paths must be unique")
    profile_root = _molecular_profile_registry_root(target, source)
    declared_pristine = _declared_molecular_v1_asset_hashes(profile_root)
    effective_pristine = {
        key: sorted(
            set(declared_pristine.get(key, []))
            | set((pristine_asset_hashes or {}).get(key, []))
        )
        for key in set(declared_pristine) | set(pristine_asset_hashes or {})
    }
    try:
        source_profile = resolve_collection_profile(
            profile_root,
            profile_id=MOLECULAR_V1_PROFILE,
            knowledge_system="molecular",
        )
        target_profile = resolve_collection_profile(
            profile_root,
            profile_id=MOLECULAR_V2_PROFILE,
            knowledge_system="molecular",
            allow_planned=True,
        )
    except CollectionProfileError as exc:
        raise UpgradeError(str(exc)) from exc
    declared_assets = {
        item["path"]: item["kind"] for item in target_profile["assets"]
    }
    undeclared_assets = sorted(set(assets) - set(declared_assets))
    if undeclared_assets:
        raise UpgradeError(
            "selected asset is not declared by Molecular Zettelkasten v2: "
            + ", ".join(undeclared_assets)
        )
    if "additive_metadata" not in source_profile["upgrade_targets"]:
        raise UpgradeError("the selected v1 profile has no additive upgrade target")
    if "asset_overlay" not in source_profile["upgrade_targets"] and assets:
        raise UpgradeError("the selected v1 profile has no asset overlay target")
    operations = (
        _molecular_v1_metadata_operations(target, scope)
        if include_metadata
        else []
    )
    asset_operations, collisions = _asset_operations(
        target, source, assets, effective_pristine
    )
    operations.extend(asset_operations)
    try:
        registration_update = plan_adoption_profile_update(
            target,
            source_root=scope,
            from_profile_id=source_profile["profile_id"],
            to_profile_id=target_profile["profile_id"],
            to_profile_version=target_profile["profile_version"],
        )
    except AdoptionError as exc:
        raise UpgradeError(str(exc)) from exc
    if registration_update and registration_update["status"] == "update":
        operations.append(
            {
                "path": registration_update["path"],
                "action": "replace",
                "classification": "profile_registration",
                "prior_sha256": registration_update["prior_sha256"],
                "result_sha256": registration_update["result_sha256"],
                "case_id": None,
                "family": "profile_registration",
                "reason": "activate the confirmed Molecular Zettelkasten v2 profile",
            }
        )
    plan = {
        "upgrade_id": _profile_upgrade_id(target, scope, assets),
        "upgrade_kind": "molecular_v1_to_v2_profile",
        "from_version": source_profile["profile_version"],
        "to_version": target_profile["profile_version"],
        "profile": {
            "from": {
                "profile_id": source_profile["profile_id"],
                "profile_version": source_profile["profile_version"],
                "public_label": source_profile["public_label"],
            },
            "to": {
                "profile_id": target_profile["profile_id"],
                "profile_version": target_profile["profile_version"],
                "public_label": target_profile["public_label"],
            },
        },
        "scope_root": scope,
        "mode": {
            "additive_metadata": include_metadata,
            "asset_overlay": bool(assets),
        },
        "selected_assets": assets,
        "available_assets": [
            {"path": path, "kind": kind}
            for path, kind in sorted(declared_assets.items())
        ],
        "pristine_asset_hashes": {
            key: sorted(set(value))
            for key, value in sorted(effective_pristine.items())
            if key in assets
        },
        "registration_update": registration_update,
        "created_at": utc_now(),
        "dry_run": dry_run,
        "phase": "planned",
        "operations": operations,
        "collisions": collisions,
        "receipt_id": None,
    }
    plan["plan_sha256"] = _profile_plan_hash(plan)
    plan["content_sha256"] = content_sha256(plan)
    return plan


def _profile_upgrade_receipt(
    target: Path,
    operation_id: str,
) -> Optional[Dict[str, Any]]:
    for receipt in load_receipts(target).values():
        operation = receipt.get("operation") or {}
        if (
            receipt.get("verdict") == "pass"
            and operation.get("type") == "molecular_profile_upgrade"
            and operation.get("upgrade_id") == operation_id
        ):
            return receipt
    return None


def _upgrade_policy(target: Path) -> Dict[str, Any]:
    path = resolve_relative(target, "Schema/librarian-policy.json")
    if not path.is_file():
        path = Path(__file__).resolve().parents[2] / "Schema" / "librarian-policy.json"
    return load_json(path)


def _profile_upgrade_changes(
    target: Path,
    source: Path,
    plan: Dict[str, Any],
) -> Tuple[List[Dict[str, Any]], Dict[str, bytes]]:
    changes: List[Dict[str, Any]] = []
    candidates: Dict[str, bytes] = {}
    for operation in plan["operations"]:
        action = operation["action"]
        if action not in {"add", "replace"}:
            continue
        rel = operation["path"]
        if operation.get("family") == "additive_frontmatter":
            path = resolve_relative(target, rel)
            before = path.read_bytes()
            try:
                after = add_missing_frontmatter_scalars(
                    before.decode("utf-8"),
                    {
                        item["field"]: item["value"]
                        for item in operation.get("field_additions", [])
                    },
                ).encode("utf-8")
            except (UnicodeDecodeError, FrontmatterPatchError) as exc:
                raise UpgradeError(
                    f"{rel}: additive metadata plan is no longer applicable: {exc}"
                ) from exc
            if content_sha256(before) != operation.get("prior_sha256"):
                raise UpgradeError(f"{rel}: profile upgrade plan is stale")
            if content_sha256(after) != operation.get("result_sha256"):
                raise UpgradeError(f"{rel}: additive metadata result hash changed")
            changes.append(_content_change(target, rel, after))
        elif operation.get("family") == "asset_overlay":
            candidate = _source_file(source, operation["source_path"])
            if content_sha256(candidate) != operation.get("result_sha256"):
                raise UpgradeError(f"{rel}: selected asset changed after preview")
            candidates[rel] = candidate
            changes.append(_content_change(target, rel, candidate))
        elif operation.get("family") == "profile_registration":
            update = plan.get("registration_update")
            if not isinstance(update, dict) or update.get("path") != rel:
                raise UpgradeError("profile registration update is missing")
            path = resolve_relative(target, rel)
            if file_sha256(path) != operation.get("prior_sha256"):
                raise UpgradeError("profile registration upgrade plan is stale")
            content = update.get("content")
            if (
                not isinstance(content, str)
                or content_sha256(content.encode("utf-8"))
                != operation.get("result_sha256")
            ):
                raise UpgradeError("profile registration candidate changed")
            changes.append(_text_change(target, rel, content))
        else:
            raise UpgradeError(f"{rel}: unsupported profile upgrade operation")
    for operation in plan["operations"]:
        if operation.get("action") == "review" and operation.get("family") == "asset_overlay":
            candidate = _source_file(source, operation["source_path"])
            if content_sha256(candidate) != operation.get("result_sha256"):
                # Review actions preserve the target, so result_sha is its hash.
                collision = next(
                    item for item in plan["collisions"] if item["path"] == operation["path"]
                )
                if content_sha256(candidate) != collision["candidate_sha256"]:
                    raise UpgradeError(
                        f"{operation['path']}: selected asset changed after preview"
                    )
            candidates[operation["path"]] = candidate
    return changes, candidates


def _validate_molecular_upgrade_result(
    target: Path,
    plan: Dict[str, Any],
) -> Dict[str, Any]:
    checked = []
    for operation in plan["operations"]:
        if operation.get("action") not in {"add", "replace"}:
            continue
        path = resolve_relative(target, operation["path"])
        if file_sha256(path) != operation.get("result_sha256"):
            raise UpgradeError(
                f"{operation['path']}: applied profile result hash is invalid"
            )
        if operation.get("family") == "additive_frontmatter":
            frontmatter, _ = parse_frontmatter(path.read_text(encoding="utf-8"))
            for addition in operation.get("field_additions", []):
                if frontmatter.get(addition["field"]) != addition["value"]:
                    raise UpgradeError(
                        f"{operation['path']}: target profile metadata is missing"
                    )
        checked.append(operation["path"])
    update = plan.get("registration_update")
    rebuilt = None
    if isinstance(update, dict) and update.get("status") == "update":
        from .settings import load_effective_policy

        effective = load_effective_policy(target)
        collection_id = update["registration"]["collection"]["collection_id"]
        collection = next(
            item
            for item in effective["knowledge_systems"]["collections"]
            if item["collection_id"] == collection_id
        )
        profile = profile_reference_for_collection(target, collection)
        if profile["profile_id"] != MOLECULAR_V2_PROFILE:
            raise UpgradeError("target Molecular Zettelkasten v2 profile is not active")
        rebuilt = rebuild_collection_segment(
            target,
            effective["knowledge_systems"],
            collection_id,
        )
    return {
        "target_profile": plan["profile"]["to"],
        "checked_paths": sorted(checked),
        "registration_updated": bool(
            isinstance(update, dict) and update.get("status") == "update"
        ),
        "index_rebuilt": rebuilt is not None,
        "indexed_notes": len((rebuilt or {}).get("records", [])),
    }


def apply_molecular_v1_upgrade(
    target: Path,
    source: Path,
    plan: Dict[str, Any],
    *,
    fail_after_phase: Optional[str] = None,
) -> Dict[str, Any]:
    """Apply one previously previewed optional v1 -> public-v2 upgrade."""

    from .locations import resolve_locations
    target = resolve_locations(target).library_root
    source = resolve_locations(source).library_root
    if plan.get("upgrade_kind") != "molecular_v1_to_v2_profile":
        raise UpgradeError("not a Molecular v1 profile-upgrade plan")
    if plan.get("content_sha256") != content_sha256(
        {key: value for key, value in plan.items() if key != "content_sha256"}
    ):
        raise UpgradeError("profile upgrade plan hash is invalid")
    if plan.get("plan_sha256") != _profile_plan_hash(plan):
        raise UpgradeError("profile upgrade plan has changed")
    replay = _profile_upgrade_receipt(target, plan["upgrade_id"])
    if replay:
        return {
            "idempotent_replay": True,
            "plan": plan,
            "receipt": replay,
            "checkpoint": None,
            "cases": [],
        }
    refreshed = plan_molecular_v1_upgrade(
        target,
        source,
        scope_root=plan["scope_root"],
        include_metadata=bool(plan["mode"]["additive_metadata"]),
        asset_paths=plan["selected_assets"],
        pristine_asset_hashes=plan.get("pristine_asset_hashes"),
        dry_run=False,
    )
    if refreshed.get("plan_sha256") != plan.get("plan_sha256"):
        raise UpgradeError(
            "profile upgrade plan is stale; inspect a fresh preview before applying"
        )
    policy = _upgrade_policy(target)
    changes, candidates = _profile_upgrade_changes(target, source, plan)
    upgrade_targets = {
        operation["path"]: operation.get("prior_sha256")
        for operation in plan["operations"]
        if operation.get("action") in {"add", "replace", "review"}
    }
    manifest_rel = f"{DURABLE_UPGRADE_MANIFESTS_DIR}/{plan['upgrade_id']}/manifest.json"
    session_rel = f"{DURABLE_UPGRADE_MANIFESTS_DIR}/{plan['upgrade_id']}/review-session.json"
    for rel in (manifest_rel, session_rel):
        upgrade_targets.setdefault(rel, file_sha256(resolve_relative(target, rel)))
    recorder = RunRecorder.start(
        target,
        goal=(
            "optionally add Molecular Zettelkasten v2 compatibility "
            f"({plan['upgrade_id']})"
        ),
        mode=policy["mode"],
        trigger="manual",
        backend="filesystem",
        invoker={
            "integration": "molecular-profile-upgrade",
            "agent": "deterministic-profile-upgrader",
            "model": "none",
        },
        scope={
            "eligible_inputs": [plan["scope_root"], *plan["selected_assets"]],
            "explicit_exclusions": [
                "Raw, Review, prose, property renames, removals, and moves",
                "paths outside the selected vault",
            ],
            "targets": sorted(upgrade_targets),
        },
        revisions={
            "policy": policy["policy_version"],
            "schema": policy["schema_version"],
            "source_index_sha256": None,
            "targets": upgrade_targets,
        },
        limits=dict(policy["limits"]),
        review_conditions=["occupied or customized selected asset"],
        failure_conditions=[
            "stale profile upgrade plan",
            "unsafe metadata patch",
            "transaction conflict",
        ],
        host_context={
            "upgrade_id": plan["upgrade_id"],
            "from_profile": plan["profile"]["from"],
            "to_profile": plan["profile"]["to"],
            "plan_sha256": plan["plan_sha256"],
        },
    )
    collision_changes, cases = _collision_changes(
        target,
        source,
        {},
        plan,
        recorder.run_id,
        candidate_content=candidates,
        base_content={item["path"]: None for item in plan["collisions"]},
    )
    changes.extend(collision_changes)
    finished_at = utc_now()
    manifest = deepcopy(plan)
    manifest["dry_run"] = False
    manifest["phase"] = "applied"
    manifest["receipt_id"] = recorder.run["receipt_id"]
    manifest.pop("content_sha256", None)
    manifest["content_sha256"] = content_sha256(manifest)
    changes.append(
        _text_change(
            target,
            manifest_rel,
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        )
    )
    session = {
        "upgrade_id": plan["upgrade_id"],
        "status": "pending" if cases else "not_needed",
        "prompt_status": "pending" if cases else "not_needed",
        "prompt_choice": None,
        "prompt_acknowledged_at": None,
        "created_at": finished_at,
        "collision_count": len(cases),
    }
    session["content_sha256"] = content_sha256(session)
    changes.append(
        _text_change(
            target,
            session_rel,
            json.dumps(session, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        )
    )
    allowed = {change["path"] for change in changes}
    checkpoint, git_result = apply_changes_with_checkpoint(
        target,
        recorder,
        changes,
        "pass",
        policy=policy,
        allowed_paths=allowed,
        fail_after_phase=fail_after_phase,
    )
    try:
        validation = _validate_molecular_upgrade_result(target, plan)
    except Exception:
        recover_transaction(target, recorder.run_id)
        raise
    receipt_transaction = dict(checkpoint)
    receipt_transaction["phase"] = "finalized"
    reason_codes = ["MOLECULAR_PROFILE_UPGRADE_APPLIED"]
    if cases:
        reason_codes.append("UPGRADE_COLLISION")
    receipt = recorder.finalize(
        "pass",
        reason_codes,
        affected_paths=allowed,
        transaction=receipt_transaction,
        finished_at=finished_at,
        git=git_result,
        operation={
            "type": "molecular_profile_upgrade",
            "upgrade_id": plan["upgrade_id"],
            "profile": plan["profile"],
            "plan_sha256": plan["plan_sha256"],
            "scope_root": plan["scope_root"],
            "mode": plan["mode"],
            "collision_count": len(cases),
            "validation": validation,
        },
    )
    index_receipt(
        target,
        receipt,
        project_member_surfaces=(
            resolve_relative(target, "Schema/librarian-policy.json")
        ).is_file(),
    )
    finalized = finalize_transaction(target, recorder.run_id)
    return {
        "idempotent_replay": False,
        "plan": manifest,
        "receipt": receipt,
        "checkpoint": finalized,
        "cases": cases,
        "validation": validation,
    }


def rollback_upgrade_receipt(
    target: Path,
    operation_id: str,
    *,
    of_receipt: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    matches = []
    for receipt in load_receipts(target).values():
        operation = receipt.get("operation") or {}
        if (
            receipt.get("verdict") == "pass"
            and operation.get("type") == "upgrade_rollback"
            and operation.get("upgrade_id") == operation_id
            and (
                of_receipt is None
                or operation.get("of_receipt") == of_receipt
            )
        ):
            matches.append(receipt)
    return (
        sorted(matches, key=lambda item: item.get("finished_at", ""))[-1]
        if matches
        else None
    )


def rollback_upgrade(
    target: Path,
    source: Path,
    operation_id: str,
) -> Dict[str, Any]:
    from .locations import resolve_locations
    target = resolve_locations(target).library_root
    source = resolve_locations(source).library_root
    original = applied_upgrade_receipt(target, operation_id)
    if not original:
        replay = rollback_upgrade_receipt(target, operation_id)
        if replay:
            return {
                "idempotent_replay": True,
                "receipt": replay,
                "checkpoint": None,
                "upgrade_id": operation_id,
            }
        raise UpgradeError(f"applied upgrade receipt not found: {operation_id}")
    manifest_path = resolve_relative(target, f"{DURABLE_UPGRADE_MANIFESTS_DIR}/{operation_id}/manifest.json")
    if not manifest_path.is_file():
        raise UpgradeError(f"upgrade manifest not found: {operation_id}")
    upgrade_manifest = load_json(manifest_path)
    molecular_rollback = (
        upgrade_manifest.get("upgrade_kind")
        == "molecular_v1_to_v2_profile"
    )
    if molecular_rollback:
        rollback_label = (
            f"Molecular Zettelkasten v2 profile upgrade {operation_id}"
        )
        rollback_invoker = {
            "integration": "molecular-profile-upgrade",
            "agent": "deterministic-profile-upgrader",
            "model": "none",
        }
    else:
        rollback_label = f"LLM Wiki v2 expansion {operation_id}"
        rollback_invoker = {
            "integration": "llm-wiki-expansion-installer",
            "agent": "deterministic-upgrader",
            "model": "none",
        }
    review_session_rel = (
        f"{DURABLE_UPGRADE_MANIFESTS_DIR}/{operation_id}/"
        "review-session.json"
    )
    checkpoint = original.get("transaction") or {}
    records = checkpoint.get("changes", [])
    conflicts = []
    verified_backups = {}
    for record in records:
        rel = record.get("path")
        if rel in {
            "Wiki/log.md",
            manifest_path.relative_to(target).as_posix(),
            OPERATIONAL_GITIGNORE,
            review_session_rel,
        }:
            continue
        current = file_sha256(resolve_relative(target, rel))
        if current != record.get("result_sha256"):
            conflicts.append(rel)
        if record.get("existed"):
            backup_ref = record.get("backup_ref")
            backup = resolve_relative(target, backup_ref) if isinstance(backup_ref, str) else None
            payload = backup.read_bytes() if backup is not None and backup.is_file() else None
            if payload is None or content_sha256(payload) != record.get("base_sha256"):
                conflicts.append("backup:" + rel)
            else:
                verified_backups[rel] = payload
    if conflicts:
        raise UpgradeError(
            "rollback stopped because these upgrade paths changed: "
            + ", ".join(sorted(conflicts))
        )

    policy = _upgrade_policy(target)
    recorder = RunRecorder.start(
        target,
        goal=f"roll back {rollback_label}",
        mode=policy["mode"],
        trigger="manual",
        backend="filesystem",
        invoker=rollback_invoker,
    )
    changes = []
    manifest_rel = manifest_path.relative_to(target).as_posix()
    for record in reversed(records):
        rel = record["path"]
        if rel == review_session_rel:
            session = resolve_relative(target, rel)
            if session.is_file():
                changes.append(
                    {
                        "operation": "delete",
                        "path": rel,
                        "base_sha256": file_sha256(session),
                    }
                )
            continue
        if rel in {
            "Wiki/log.md",
            manifest_rel,
            OPERATIONAL_GITIGNORE,
        }:
            continue
        current = record.get("result_sha256")
        if record.get("existed"):
            backup_ref = record.get("backup_ref")
            if not backup_ref:
                raise UpgradeError(f"{rel}: upgrade backup is unavailable")
            backup = resolve_relative(target, backup_ref)
            if not backup.is_file():
                raise UpgradeError(f"{rel}: upgrade backup expired")
            change = _content_change(target, rel, verified_backups[rel])
            change["base_sha256"] = record.get("result_sha256")
            changes.append(change)
        else:
            changes.append(
                {
                    "operation": "delete",
                    "path": rel,
                    "base_sha256": current,
                }
            )
    finished_at = utc_now()
    # A standalone Molecular collection need not have the managed Wiki log.
    # Keep its upgrade evidence in the receipt/manifest rather than creating a
    # second knowledge-system surface merely to project a human log entry.
    if resolve_relative(target, "Wiki/log.md").is_file():
        existing_log = resolve_relative(target, "Wiki/log.md").read_text(
            encoding="utf-8"
        )
        projection = project_human_log(
            target,
            existing_log,
            finished_at,
            f"Rolled back {rollback_label}",
            "pass",
            ["UPGRADE_ROLLED_BACK"],
            recorder.run["receipt_id"],
        )
        if projection["archive_path"]:
            changes.append(
                _text_change(
                    target,
                    str(projection["archive_path"]),
                    str(projection["archive_content"]),
                )
            )
        changes.append(
            _text_change(target, "Wiki/log.md", str(projection["content"]))
        )
    rollback_record = {
        "upgrade_id": operation_id,
        "rolled_back_at": finished_at,
        "source_receipt_id": original["receipt_id"],
        "rollback_receipt_id": recorder.run["receipt_id"],
        "status": "rolled_back",
    }
    rollback_record["content_sha256"] = content_sha256(rollback_record)
    changes.append(
        _text_change(
            target,
            f"{DURABLE_UPGRADE_MANIFESTS_DIR}/{operation_id}/rollback.json",
            json.dumps(
                rollback_record,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n",
        )
    )
    allowed = {change["path"] for change in changes}
    rollback_checkpoint, git_result = apply_changes_with_checkpoint(
        target,
        recorder,
        changes,
        "pass",
        policy=policy,
        allowed_paths=allowed,
    )
    receipt_transaction = dict(rollback_checkpoint)
    receipt_transaction["phase"] = "finalized"
    receipt = recorder.finalize(
        "pass",
        ["UPGRADE_ROLLED_BACK"],
        affected_paths=allowed,
        transaction=receipt_transaction,
        finished_at=finished_at,
        git=git_result,
        operation={
            "type": "upgrade_rollback",
            "upgrade_id": operation_id,
            "upgrade_kind": upgrade_manifest.get("upgrade_kind", "llm_wiki_v2"),
            "of_receipt": original["receipt_id"],
        },
    )
    project_member_surfaces = (
        resolve_relative(target, "Schema/librarian-policy.json")
    ).is_file()
    index_receipt(
        target,
        receipt,
        project_member_surfaces=project_member_surfaces,
    )
    finalized = finalize_transaction(target, recorder.run_id)
    removed_empty_directories = []
    if not project_member_surfaces:
        for operation in upgrade_manifest.get("operations", []):
            if (
                operation.get("family") != "asset_overlay"
                or operation.get("action") != "add"
                or operation.get("parent_existed") is not False
            ):
                continue
            parent = resolve_relative(
                target,
                operation["path"],
            ).parent
            if parent != target and parent.is_dir() and not any(parent.iterdir()):
                parent.rmdir()
                removed_empty_directories.append(
                    parent.relative_to(target).as_posix()
                )
    return {
        "idempotent_replay": False,
        "receipt": receipt,
        "checkpoint": finalized,
        "upgrade_id": operation_id,
        "removed_empty_directories": sorted(removed_empty_directories),
    }
