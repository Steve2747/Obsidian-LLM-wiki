"""Signed channel verification and compatible-offer selection."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Optional, Tuple
from urllib.parse import urlparse

from packaging.version import Version

from .canonical import canonical_json_bytes
from .crypto import require_trusted_key, verify_signature
from .errors import ContractError, TrustError
from .models import ReleaseOffer, UpgradeEdge
from .validation import (
    parse_time,
    require_exact_keys,
    require_id,
    require_int,
    require_list,
    require_mapping,
    require_sha256,
    require_text,
    require_unique,
    require_version,
)


@dataclass(frozen=True)
class ChannelPolicy:
    max_package_bytes: int = 512 * 1024 * 1024
    max_metadata_lifetime: timedelta = timedelta(days=31)
    clock_skew: timedelta = timedelta(minutes=5)


DEFAULT_CHANNEL_POLICY = ChannelPolicy()


def _require_https_url(value: Any, name: str) -> str:
    text = require_text(value, name, maximum=2048)
    parsed = urlparse(text)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise ContractError("%s must be an HTTPS URL without embedded credentials" % name)
    return text


def _parse_edges(value: Any, release_version: str) -> Tuple[UpgradeEdge, ...]:
    raw_edges = require_list(value, "upgrade_edges")
    if not raw_edges:
        raise ContractError("upgrade_edges must not be empty")
    edges = []
    identities = []
    for index, raw_edge in enumerate(raw_edges):
        edge = require_mapping(raw_edge, "upgrade_edges[%d]" % index)
        require_exact_keys(edge, ("from_version", "to_version"))
        from_version = require_version(edge["from_version"], "from_version")
        to_version = require_version(edge["to_version"], "to_version")
        if to_version != release_version:
            raise TrustError("upgrade edge does not target the offered release")
        identity = "%s->%s" % (from_version, to_version)
        identities.append(identity)
        edges.append(UpgradeEdge(from_version, to_version))
    require_unique(identities, "upgrade edge")
    return tuple(edges)


def verify_channel(
    envelope: Any,
    *,
    trusted_keys: Mapping[str, str],
    expected_product_id: str,
    expected_channel_id: str,
    installed_version: str,
    bootstrap_version: str,
    minimum_sequence: int = 0,
    now: Optional[datetime] = None,
    policy: ChannelPolicy = DEFAULT_CHANNEL_POLICY,
) -> ReleaseOffer:
    """Verify a signed channel and return its exact compatible release offer."""

    channel = require_mapping(envelope, "channel")
    require_exact_keys(channel, ("signed", "signatures"))
    signed = require_mapping(channel["signed"], "signed")
    require_exact_keys(
        signed,
        (
            "schema_version",
            "product_id",
            "channel_id",
            "sequence",
            "generated_at",
            "expires_at",
            "signing_key_id",
            "release",
        ),
    )
    if signed["schema_version"] != 1:
        raise ContractError("unsupported channel schema version")
    product_id = require_id(signed["product_id"], "product_id")
    channel_id = require_id(signed["channel_id"], "channel_id")
    if product_id != expected_product_id or channel_id != expected_channel_id:
        raise TrustError("channel product or channel identity does not match the request")
    sequence = require_int(signed["sequence"], "sequence", minimum=1)
    if sequence < minimum_sequence:
        raise TrustError("channel metadata sequence is stale")

    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    generated_at = parse_time(signed["generated_at"], "generated_at")
    expires_at = parse_time(signed["expires_at"], "expires_at")
    if generated_at > current + policy.clock_skew:
        raise TrustError("channel metadata was generated in the future")
    if expires_at <= current - policy.clock_skew:
        raise TrustError("channel metadata has expired")
    if expires_at <= generated_at:
        raise TrustError("channel metadata expiry does not follow generation")
    if expires_at - generated_at > policy.max_metadata_lifetime:
        raise TrustError("channel metadata lifetime exceeds policy")

    key_id = require_id(signed["signing_key_id"], "signing_key_id")
    signatures = require_list(channel["signatures"], "signatures")
    if not signatures:
        raise TrustError("channel has no signatures")
    matching_signature = None
    signature_ids = []
    for index, raw_signature in enumerate(signatures):
        signature = require_mapping(raw_signature, "signatures[%d]" % index)
        require_exact_keys(signature, ("key_id", "algorithm", "value"))
        signature_key_id = require_id(signature["key_id"], "signature key_id")
        signature_ids.append(signature_key_id)
        if signature["algorithm"] != "ed25519":
            raise ContractError("unsupported signature algorithm")
        require_text(signature["value"], "signature value", maximum=128)
        if signature_key_id == key_id:
            matching_signature = signature["value"]
    require_unique(signature_ids, "signature key")
    if matching_signature is None:
        raise TrustError("channel lacks its declared signing-key signature")
    public_key = require_trusted_key(trusted_keys, key_id)
    verify_signature(public_key, matching_signature, canonical_json_bytes(dict(signed)))

    release = require_mapping(signed["release"], "release")
    require_exact_keys(
        release,
        ("version", "minimum_bootstrap_version", "upgrade_edges", "package", "authorization"),
    )
    version = require_version(release["version"], "release version")
    installed = require_version(installed_version, "installed_version")
    minimum_bootstrap = require_version(
        release["minimum_bootstrap_version"], "minimum_bootstrap_version"
    )
    bootstrap = require_version(bootstrap_version, "bootstrap_version")
    if Version(bootstrap) < Version(minimum_bootstrap):
        raise TrustError("installed bootstrap is older than the release minimum")
    edges = _parse_edges(release["upgrade_edges"], version)
    if not any(edge.from_version == installed and edge.to_version == version for edge in edges):
        raise TrustError("no declared upgrade edge exists for the installed version")

    package = require_mapping(release["package"], "package")
    require_exact_keys(package, ("length", "sha256", "manifest_sha256"))
    package_length = require_int(
        package["length"], "package length", minimum=1, maximum=policy.max_package_bytes
    )
    package_sha256 = require_sha256(package["sha256"], "package sha256")
    manifest_sha256 = require_sha256(package["manifest_sha256"], "manifest sha256")
    authorization = require_mapping(release["authorization"], "authorization")
    require_exact_keys(authorization, ("start_url",))
    authorization_url = _require_https_url(authorization["start_url"], "authorization start_url")

    return ReleaseOffer(
        product_id=product_id,
        channel_id=channel_id,
        sequence=sequence,
        version=version,
        minimum_bootstrap_version=minimum_bootstrap,
        upgrade_edges=edges,
        package_length=package_length,
        package_sha256=package_sha256,
        manifest_sha256=manifest_sha256,
        authorization_start_url=authorization_url,
        signing_key_id=key_id,
        channel=dict(channel),
    )
