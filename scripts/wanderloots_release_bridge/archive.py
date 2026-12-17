"""Fail-closed package verification and safe isolated extraction."""

from __future__ import annotations

import hashlib
import shutil
import stat
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

from .canonical import canonical_json_bytes, load_json_bytes
from .crypto import require_trusted_key, sha256_bytes, sha256_file, verify_signature
from .errors import ArchiveError, ContractError, TrustError
from .models import ReleaseOffer, UpgradeEdge, VerifiedStagedPackage
from .validation import (
    format_time,
    parse_time,
    require_exact_keys,
    require_id,
    require_int,
    require_list,
    require_mapping,
    require_safe_relative_path,
    require_sha256,
    require_text,
    require_unique,
    require_version,
)

MANIFEST_NAME = "release-manifest.json"
MANIFEST_SIGNATURE_NAME = "release-manifest.sig.json"


@dataclass(frozen=True)
class ArchiveLimits:
    max_package_bytes: int = 512 * 1024 * 1024
    max_files: int = 20_000
    max_expanded_bytes: int = 1024 * 1024 * 1024
    max_single_file_bytes: int = 256 * 1024 * 1024
    max_metadata_bytes: int = 1024 * 1024


DEFAULT_ARCHIVE_LIMITS = ArchiveLimits()


def _safe_archive_name(name: str) -> str:
    if name.endswith("/"):
        value = name[:-1]
        if not value:
            raise ArchiveError("archive contains an empty root directory entry")
        require_safe_relative_path(value, "archive directory")
        return value + "/"
    return require_safe_relative_path(name, "archive member")


def _require_regular(info: zipfile.ZipInfo) -> None:
    if info.flag_bits & 0x1:
        raise ArchiveError("encrypted archive members are forbidden")
    mode = info.external_attr >> 16
    if info.is_dir():
        return
    file_type = stat.S_IFMT(mode)
    if file_type not in (0, stat.S_IFREG):
        raise ArchiveError("archive contains a link or special file: %s" % info.filename)


def _read_member(
    archive: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    *,
    limit: int,
) -> bytes:
    if info.file_size > limit:
        raise ArchiveError("archive metadata member exceeds limit: %s" % info.filename)
    with archive.open(info, "r") as handle:
        value = handle.read(limit + 1)
    if len(value) > limit or len(value) != info.file_size:
        raise ArchiveError("archive member size is inconsistent: %s" % info.filename)
    return value


def _parse_manifest(
    manifest: Any,
    *,
    offer: ReleaseOffer,
    now: datetime,
) -> Tuple[Tuple[UpgradeEdge, ...], Dict[str, Dict[str, Any]]]:
    value = require_mapping(manifest, "release manifest")
    require_exact_keys(
        value,
        (
            "schema_version",
            "product_id",
            "channel_id",
            "version",
            "created_at",
            "payload_root",
            "upgrade_edges",
            "files",
        ),
    )
    if value["schema_version"] != 1 or value["payload_root"] != "payload":
        raise ContractError("unsupported release manifest schema or payload root")
    if require_id(value["product_id"], "manifest product_id") != offer.product_id:
        raise TrustError("manifest product does not match channel")
    if require_id(value["channel_id"], "manifest channel_id") != offer.channel_id:
        raise TrustError("manifest channel does not match channel metadata")
    if require_version(value["version"], "manifest version") != offer.version:
        raise TrustError("manifest version does not match channel")
    created_at = parse_time(value["created_at"], "manifest created_at")
    if created_at > now + timedelta(minutes=5):
        raise TrustError("manifest creation time is in the future")

    raw_edges = require_list(value["upgrade_edges"], "manifest upgrade_edges")
    edges = []
    edge_ids = []
    for index, raw_edge in enumerate(raw_edges):
        edge = require_mapping(raw_edge, "manifest edge %d" % index)
        require_exact_keys(edge, ("from_version", "to_version"))
        parsed = UpgradeEdge(
            require_version(edge["from_version"], "manifest from_version"),
            require_version(edge["to_version"], "manifest to_version"),
        )
        edge_ids.append("%s->%s" % (parsed.from_version, parsed.to_version))
        edges.append(parsed)
    require_unique(edge_ids, "manifest edge")
    if tuple(edges) != offer.upgrade_edges:
        raise TrustError("manifest upgrade edges do not exactly match the channel")

    raw_files = require_list(value["files"], "manifest files")
    if not raw_files:
        raise ContractError("manifest must declare at least one payload file")
    files: Dict[str, Dict[str, Any]] = {}
    portable_names = []
    previous_path = None
    for index, raw_file in enumerate(raw_files):
        item = require_mapping(raw_file, "manifest file %d" % index)
        require_exact_keys(item, ("path", "length", "sha256", "executable"))
        path = require_safe_relative_path(item["path"], "manifest file path")
        if previous_path is not None and path <= previous_path:
            raise ContractError("manifest file paths must be strictly sorted")
        previous_path = path
        portable_names.append(path.casefold())
        executable = item["executable"]
        if not isinstance(executable, bool):
            raise ContractError("manifest executable must be boolean")
        files[path] = {
            "length": require_int(item["length"], "manifest file length", minimum=0),
            "sha256": require_sha256(item["sha256"], "manifest file sha256"),
            "executable": executable,
        }
    require_unique(portable_names, "case-insensitive manifest path")
    return tuple(edges), files


def stage_verified_package(
    package_path: Path,
    offer: ReleaseOffer,
    *,
    trusted_keys: Mapping[str, str],
    stage_parent: Path,
    now: Optional[datetime] = None,
    limits: ArchiveLimits = DEFAULT_ARCHIVE_LIMITS,
) -> VerifiedStagedPackage:
    """Verify every trust boundary, then extract payload into a fresh stage."""

    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if not package_path.is_file():
        raise ArchiveError("package is not a regular file")
    package_length = package_path.stat().st_size
    if package_length != offer.package_length or package_length > limits.max_package_bytes:
        raise TrustError("package length does not match signed channel metadata")
    if sha256_file(package_path) != offer.package_sha256:
        raise TrustError("package digest does not match signed channel metadata")

    try:
        archive = zipfile.ZipFile(package_path, "r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise ArchiveError("package is not a readable ZIP archive") from exc
    with archive:
        infos = archive.infolist()
        if len(infos) > limits.max_files + 16:
            raise ArchiveError("archive contains too many members")
        names = []
        portable_names = []
        expanded = 0
        by_name = {}
        for info in infos:
            name = _safe_archive_name(info.filename)
            _require_regular(info)
            expanded += info.file_size
            if info.file_size > limits.max_single_file_bytes:
                raise ArchiveError("archive member exceeds the single-file limit: %s" % name)
            if expanded > limits.max_expanded_bytes:
                raise ArchiveError("archive exceeds the expanded-size limit")
            names.append(name)
            portable_names.append(name.casefold())
            by_name[name] = info
        require_unique(names, "archive member")
        require_unique(portable_names, "case-insensitive archive member")
        if MANIFEST_NAME not in by_name or MANIFEST_SIGNATURE_NAME not in by_name:
            raise ArchiveError("archive lacks required signed manifest metadata")

        manifest_bytes = _read_member(
            archive, by_name[MANIFEST_NAME], limit=limits.max_metadata_bytes
        )
        manifest = load_json_bytes(manifest_bytes, max_bytes=limits.max_metadata_bytes)
        if canonical_json_bytes(manifest) != manifest_bytes:
            raise TrustError("release manifest is not canonical JSON")
        manifest_sha256 = sha256_bytes(manifest_bytes)
        if manifest_sha256 != offer.manifest_sha256:
            raise TrustError("manifest digest does not match signed channel metadata")

        signature_bytes = _read_member(
            archive, by_name[MANIFEST_SIGNATURE_NAME], limit=limits.max_metadata_bytes
        )
        signature = require_mapping(
            load_json_bytes(signature_bytes, max_bytes=limits.max_metadata_bytes),
            "manifest signature",
        )
        require_exact_keys(
            signature,
            ("schema_version", "key_id", "algorithm", "signed_sha256", "value"),
        )
        if signature["schema_version"] != 1 or signature["algorithm"] != "ed25519":
            raise ContractError("unsupported manifest signature format")
        key_id = require_id(signature["key_id"], "manifest signature key_id")
        if key_id != offer.signing_key_id:
            raise TrustError("manifest and channel use different signing keys")
        if require_sha256(signature["signed_sha256"], "signed manifest sha256") != manifest_sha256:
            raise TrustError("manifest signature digest does not match the manifest")
        public_key = require_trusted_key(trusted_keys, key_id)
        verify_signature(
            public_key,
            require_text(signature["value"], "manifest signature value", maximum=128),
            manifest_bytes,
        )
        edges, expected_files = _parse_manifest(manifest, offer=offer, now=current)

        actual_payload = {
            name[len("payload/") :]
            for name in names
            if name.startswith("payload/") and not name.endswith("/")
        }
        metadata_names = {MANIFEST_NAME, MANIFEST_SIGNATURE_NAME}
        unexpected = {
            name
            for name in names
            if not name.endswith("/")
            and name not in metadata_names
            and not name.startswith("payload/")
        }
        if unexpected:
            raise ArchiveError("archive contains files outside the declared package layout")
        if actual_payload != set(expected_files):
            missing = sorted(set(expected_files) - actual_payload)
            extra = sorted(actual_payload - set(expected_files))
            raise ArchiveError(
                "archive payload differs from manifest; missing=%r extra=%r" % (missing, extra)
            )

        stage_parent.mkdir(parents=True, exist_ok=True)
        stage_root = Path(
            tempfile.mkdtemp(
                prefix="wrb-%s-%s-" % (offer.product_id, offer.version), dir=str(stage_parent)
            )
        )
        try:
            payload_root = stage_root / "payload"
            payload_root.mkdir()
            for relative, expected in expected_files.items():
                info = by_name["payload/" + relative]
                target = payload_root.joinpath(*relative.split("/"))
                target.parent.mkdir(parents=True, exist_ok=True)
                digest = hashlib.sha256()
                written = 0
                with archive.open(info, "r") as source, target.open("xb") as destination:
                    while True:
                        chunk = source.read(1024 * 1024)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > expected["length"]:
                            raise ArchiveError(
                                "payload file exceeds its declared length: %s" % relative
                            )
                        digest.update(chunk)
                        destination.write(chunk)
                if written != expected["length"] or digest.hexdigest() != expected["sha256"]:
                    raise TrustError("payload evidence mismatch: %s" % relative)
                target.chmod(0o755 if expected["executable"] else 0o644)

            verified_at = format_time(current)
            evidence_path = stage_root / "verified-staged-package.json"
            staged = VerifiedStagedPackage(
                product_id=offer.product_id,
                channel_id=offer.channel_id,
                version=offer.version,
                package_sha256=offer.package_sha256,
                manifest_sha256=manifest_sha256,
                signing_key_id=offer.signing_key_id,
                upgrade_edges=edges,
                staging_root=stage_root,
                payload_root=payload_root,
                evidence_path=evidence_path,
                verified_at=verified_at,
            )
            evidence_path.write_bytes(canonical_json_bytes(staged.evidence()) + b"\n")
            evidence_path.chmod(0o444)
            return staged
        except Exception:
            shutil.rmtree(stage_root, ignore_errors=True)
            raise
