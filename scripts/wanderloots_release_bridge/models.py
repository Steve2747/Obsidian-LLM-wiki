"""Immutable handoff models for release discovery and verified staging."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional, Tuple


@dataclass(frozen=True)
class UpgradeEdge:
    from_version: str
    to_version: str

    def as_dict(self) -> Dict[str, str]:
        return {"from_version": self.from_version, "to_version": self.to_version}


@dataclass(frozen=True)
class ReleaseOffer:
    product_id: str
    channel_id: str
    sequence: int
    version: str
    minimum_bootstrap_version: str
    upgrade_edges: Tuple[UpgradeEdge, ...]
    package_length: int
    package_sha256: str
    manifest_sha256: str
    authorization_start_url: str
    signing_key_id: str
    channel: Dict[str, Any]


@dataclass(frozen=True)
class AuthorizationSession:
    authorization_id: str
    browser_url: str
    poll_url: str
    poll_token: str
    expires_at: str
    poll_interval_seconds: int


@dataclass(frozen=True)
class DownloadGrant:
    token: str
    download_url: str
    expires_at: str


@dataclass(frozen=True)
class DownloadedRelease:
    path: Path
    download_id: str
    acknowledgement_token: str
    acknowledgement_url: str


@dataclass(frozen=True)
class VerifiedStagedPackage:
    product_id: str
    channel_id: str
    version: str
    package_sha256: str
    manifest_sha256: str
    signing_key_id: str
    upgrade_edges: Tuple[UpgradeEdge, ...]
    staging_root: Path
    payload_root: Path
    evidence_path: Path
    verified_at: str

    def evidence(self) -> Dict[str, Any]:
        return {
            "schema_version": 1,
            "product_id": self.product_id,
            "channel_id": self.channel_id,
            "version": self.version,
            "package_sha256": self.package_sha256,
            "manifest_sha256": self.manifest_sha256,
            "signing_key_id": self.signing_key_id,
            "upgrade_edges": [edge.as_dict() for edge in self.upgrade_edges],
            "payload_root": "payload",
            "verified_at": self.verified_at,
        }


@dataclass(frozen=True)
class VerifiedDelivery:
    package: VerifiedStagedPackage
    download_id: str
    acknowledged: bool
    acknowledgement_error: Optional[str] = None
