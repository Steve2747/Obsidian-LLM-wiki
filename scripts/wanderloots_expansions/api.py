from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from .index import InstalledIndex
from .kernel import Coordinator
from .models import AdapterResult, InstallPlan, OfferPlan, OfferResult, ResolvedComponent, TargetAdapter
from .models import VerifiedStagedPackageLike
from .materialize import materialize_trusted_tar_gz


@dataclass(frozen=True)
class VerifiedStagedEvidence:
    """Exact Release Bridge v1 evidence projected back to its staged paths."""

    product_id: str
    channel_id: str
    version: str
    package_sha256: str
    manifest_sha256: str
    signing_key_id: str
    upgrade_edges: tuple[dict[str, str], ...]
    staging_root: Path
    payload_root: Path
    evidence_path: Path
    verified_at: str

    @classmethod
    def from_file(cls, evidence_path: Path) -> "VerifiedStagedEvidence":
        evidence_path = evidence_path.resolve(strict=True)
        value = json.loads(evidence_path.read_text(encoding="utf-8"))
        required = {
            "schema_version",
            "product_id",
            "channel_id",
            "version",
            "package_sha256",
            "manifest_sha256",
            "signing_key_id",
            "upgrade_edges",
            "payload_root",
            "verified_at",
        }
        if not isinstance(value, dict) or set(value) != required or value.get("schema_version") != 1:
            raise ValueError("verified staged package evidence does not match Release Bridge v1")
        for field in ("product_id", "channel_id", "version", "signing_key_id", "verified_at"):
            if not isinstance(value.get(field), str) or not value[field]:
                raise ValueError(f"Release Bridge {field} is invalid")
        for field in ("package_sha256", "manifest_sha256"):
            if not isinstance(value.get(field), str) or re.fullmatch(r"[a-f0-9]{64}", value[field]) is None:
                raise ValueError(f"Release Bridge {field} is invalid")
        staging_root = evidence_path.parent
        declared_payload = value["payload_root"]
        if not isinstance(declared_payload, str) or not declared_payload or Path(declared_payload).is_absolute():
            raise ValueError("Release Bridge payload_root must be a relative staged path")
        payload_root = (staging_root / declared_payload).resolve(strict=True)
        if staging_root != payload_root and staging_root not in payload_root.parents:
            raise ValueError("Release Bridge payload_root escapes staging_root")
        edges = value["upgrade_edges"]
        if not isinstance(edges, list) or not edges or any(not isinstance(edge, dict) or set(edge) != {"from_version", "to_version"} for edge in edges):
            raise ValueError("Release Bridge upgrade_edges are invalid")
        return cls(
            product_id=value["product_id"],
            channel_id=value["channel_id"],
            version=value["version"],
            package_sha256=value["package_sha256"],
            manifest_sha256=value["manifest_sha256"],
            signing_key_id=value["signing_key_id"],
            upgrade_edges=tuple(edges),
            staging_root=staging_root,
            payload_root=payload_root,
            evidence_path=evidence_path,
            verified_at=value["verified_at"],
        )


class ExpansionAPI:
    """Reusable headless API; callers supply target-native adapters."""

    def __init__(self, index_path: Path, adapters: Mapping[str, TargetAdapter]):
        self.index = InstalledIndex(index_path)
        self.coordinator = Coordinator(self.index, adapters)

    @staticmethod
    def _edge_value(edge: Any) -> dict[str, str]:
        if isinstance(edge, dict):
            from_version = edge.get("from_version")
            to_version = edge.get("to_version")
        else:
            from_version = getattr(edge, "from_version", None)
            to_version = getattr(edge, "to_version", None)
        if not isinstance(from_version, str) or not isinstance(to_version, str):
            raise ValueError("Release Bridge upgrade edge is invalid")
        return {"from_version": from_version, "to_version": to_version}

    @classmethod
    def _revalidate_verified_package(cls, package: VerifiedStagedPackageLike) -> VerifiedStagedEvidence:
        """Match the live Release Bridge object to a fresh evidence-file read."""

        fresh = VerifiedStagedEvidence.from_file(Path(package.evidence_path))
        live = {
            "product_id": package.product_id,
            "channel_id": package.channel_id,
            "version": package.version,
            "package_sha256": package.package_sha256,
            "manifest_sha256": package.manifest_sha256,
            "signing_key_id": package.signing_key_id,
            "upgrade_edges": [cls._edge_value(edge) for edge in package.upgrade_edges],
            "staging_root": str(Path(package.staging_root).resolve(strict=True)),
            "payload_root": str(Path(package.payload_root).resolve(strict=True)),
            "evidence_path": str(Path(package.evidence_path).resolve(strict=True)),
            "verified_at": package.verified_at,
        }
        reread = {
            "product_id": fresh.product_id,
            "channel_id": fresh.channel_id,
            "version": fresh.version,
            "package_sha256": fresh.package_sha256,
            "manifest_sha256": fresh.manifest_sha256,
            "signing_key_id": fresh.signing_key_id,
            "upgrade_edges": [cls._edge_value(edge) for edge in fresh.upgrade_edges],
            "staging_root": str(fresh.staging_root.resolve(strict=True)),
            "payload_root": str(fresh.payload_root.resolve(strict=True)),
            "evidence_path": str(fresh.evidence_path.resolve(strict=True)),
            "verified_at": fresh.verified_at,
        }
        if live != reread:
            raise ValueError("live Release Bridge package does not match fresh staged evidence")
        return fresh

    def resolve_package(self, package: VerifiedStagedPackageLike, offer_relative: str = "offer.json") -> tuple[dict[str, Any], list[ResolvedComponent]]:
        """Preferred in-process seam: pass Release Bridge's verified object."""
        self._revalidate_verified_package(package)
        return self.coordinator.resolve(package, offer_relative)

    def resolve(self, evidence_path: Path, offer_relative: str = "offer.json") -> tuple[dict[str, Any], list[ResolvedComponent]]:
        """CLI projection for a trusted Release Bridge evidence file."""
        return self.resolve_package(VerifiedStagedEvidence.from_file(evidence_path), offer_relative)

    def preview(self, evidence_path: Path, component_id: str, offer_relative: str = "offer.json") -> InstallPlan:
        _, components = self.resolve(evidence_path, offer_relative)
        match = next((component for component in components if component.component_id == component_id), None)
        if match is None:
            raise ValueError(f"component is not pinned by the offer: {component_id}")
        return self.coordinator.preview(match)

    def preview_package(self, package: VerifiedStagedPackageLike, component_id: str, offer_relative: str = "offer.json") -> InstallPlan:
        _, components = self.resolve_package(package, offer_relative)
        match = next((component for component in components if component.component_id == component_id), None)
        if match is None:
            raise ValueError(f"component is not pinned by the offer: {component_id}")
        return self.coordinator.preview(match)

    def preview_adoption_package(self, package: VerifiedStagedPackageLike, component_id: str, offer_relative: str = "offer.json") -> InstallPlan:
        _, components = self.resolve_package(package, offer_relative)
        match = next((component for component in components if component.component_id == component_id), None)
        if match is None:
            raise ValueError(f"component is not pinned by the offer: {component_id}")
        return self.coordinator.preview_adoption(match)

    def dispatch_adoption_package(self, package: VerifiedStagedPackageLike, component_id: str, consent_plan_id: str, offer_relative: str = "offer.json") -> AdapterResult:
        """Adopt an unmanaged same-name profile after an exact consent preview."""
        plan = self.preview_adoption_package(package, component_id, offer_relative)
        return self.coordinator.dispatch(plan, consent_token=consent_plan_id)

    def dispatch_package(self, package: VerifiedStagedPackageLike, component_id: str, consent_plan_id: str, offer_relative: str = "offer.json") -> AdapterResult:
        """Mutating seam: accepts only the live Release Bridge value object."""
        plan = self.preview_package(package, component_id, offer_relative)
        return self.coordinator.dispatch(plan, consent_token=consent_plan_id)

    def preview_offer_package(self, package: VerifiedStagedPackageLike, offer_relative: str = "offer.json") -> OfferPlan:
        offer, components = self.resolve_package(package, offer_relative)
        return self.coordinator.preview_offer(offer, components)

    def dispatch_offer_package(self, package: VerifiedStagedPackageLike, consent_plan_id: str, offer_relative: str = "offer.json") -> OfferResult:
        """Apply a frozen offer plan and compensate in reverse on failure."""
        plan = self.preview_offer_package(package, offer_relative)
        return self.coordinator.dispatch_offer(plan, consent_token=consent_plan_id)

    def resolve_bundled_archive(
        self,
        release_path: Path,
        archive_path: Path,
        materialization_root: Path,
        *,
        trust_evidence_ref: str,
    ) -> ResolvedComponent:
        """Bridge a verified enclosing bundle into the normal component path.

        The caller must supply the enclosing bundle's immutable verification/receipt
        reference. The pinned archive digest and safe extraction are re-established
        here before a ResolvedComponent is returned.
        """

        if not trust_evidence_ref:
            raise ValueError("bundled archive resolution requires a trust evidence reference")
        release_path = release_path.resolve(strict=True)
        release = json.loads(release_path.read_text(encoding="utf-8"))
        payload = materialize_trusted_tar_gz(release, archive_path, materialization_root)
        return self.coordinator.resolve_component_release(
            release,
            release_path,
            payload,
            trust_evidence_ref,
        )

    def preview_bundled_archive(
        self,
        release_path: Path,
        archive_path: Path,
        materialization_root: Path,
        *,
        trust_evidence_ref: str,
    ) -> InstallPlan:
        component = self.resolve_bundled_archive(
            release_path,
            archive_path,
            materialization_root,
            trust_evidence_ref=trust_evidence_ref,
        )
        return self.coordinator.preview(component)

    def manifest(self, release_path: Path) -> dict[str, Any]:
        release = json.loads(release_path.read_text(encoding="utf-8"))
        catalog = release["catalog"]
        component_id = release["component_id"]
        installed = self.index.get(component_id)
        if installed is None:
            lifecycle = "available"
            installed_version = None
            actions = [item for item in catalog["allowed_actions"] if item in {"inspect", "preview_install"}]
            references = {"last_consent_plan_id": None, "receipt_ref": None, "recovery_ref": None, "rollback_plan_id": None}
            health = "not_installed"
            adapter = self.coordinator.adapters.get(release.get("target", {}).get("adapter"))
            adoption_available = getattr(adapter, "adoption_available", None)
            if callable(adoption_available) and adoption_available(release["target"]["name"]):
                lifecycle = "unmanaged_collision"
                actions = ["inspect", "preview_adopt"]
                references["adoption_preview_action"] = "ExpansionAPI.preview_adoption_package"
        else:
            installed_version = installed["version"]
            if installed_version == release["version"] and installed["sha256"] == release["artifact"]["sha256"]:
                lifecycle = "installed"
            elif installed_version == release["version"]:
                lifecycle = "digest_conflict"
            elif tuple(map(int, installed_version.split("."))) < tuple(map(int, release["version"].split("."))):
                lifecycle = "update_available"
            else:
                lifecycle = "newer_installed"
            actions = ["inspect", "preview_rollback"]
            if lifecycle == "update_available":
                actions.insert(1, "preview_update")
            rollback = self.coordinator.preview_rollback(component_id)
            references = {
                "last_consent_plan_id": installed.get("plan_id"),
                "receipt_ref": installed["target_receipt_ref"],
                "recovery_ref": installed.get("recovery_ref"),
                "rollback_plan_id": rollback["plan_id"],
            }
            health = installed.get("health_status", "unknown")
            live_health = getattr(self.coordinator.adapters.get(installed["target"]["adapter"]), "health_for_record", None)
            if callable(live_health):
                inspected = live_health(installed)
                health = inspected["status"]
                if health != "healthy" and "preview_repair" not in actions:
                    actions.insert(1, "preview_repair")
        compatibility = {"status": "declared", "detail": release["compatibility"]}
        adapter = self.coordinator.adapters.get(release.get("target", {}).get("adapter"))
        failed = self.index.get_failure(component_id)
        retry_status = getattr(adapter, "retry_status", None)
        if failed and installed is None and callable(retry_status):
            recovery = retry_status(release, failed)
            health = recovery["status"]
            references["failure_receipt_ref"] = recovery.get("failure_receipt_ref")
            lifecycle = "available" if health == "retry_available" else "recovery_required"
            actions = ["inspect", "preview_install"] if health == "retry_available" else ["inspect"]
        pending = [item for item in self.index.read()["pending_operations"].values() if item.get("component_id") == component_id]
        if pending:
            lifecycle = health = "recovery_required"
            actions = ["inspect"]
            if callable(getattr(adapter, "plan_recovery", None)) and (failed or any(item.get("phase") in {"before_native_mutation", "target_apply_returned"} for item in pending)):
                actions.append("preview_recovery")
                references["recovery_preview_action"] = "LibrarianComponentService.preview_recovery"
            references["pending_operations"] = pending
        compatibility_check = getattr(adapter, "compatibility_for_release", None)
        if callable(compatibility_check):
            compatibility = compatibility_check(release)
        return {
            "schema_version": "1.0.0",
            "component_id": component_id,
            "kind": release["kind"],
            "installed_version": installed_version,
            "available_version": release["version"],
            "status": lifecycle,
            "compatibility": compatibility,
            "catalog": {
                "name": catalog["display_name"],
                "role": catalog["role"],
                "avatar": catalog["icon_ref"],
                "icon_ref": catalog["icon_ref"],
                "capabilities": catalog["capabilities"],
                "key_uses": catalog["key_uses"],
                "authority": catalog["authority_summary"],
                "required_permissions": catalog["required_permissions"],
            },
            "lifecycle_status": lifecycle,
            "health_status": health,
            "allowed_actions": actions,
            "references": {
                "preview_action": "ExpansionAPI.preview_package",
                "consent_binding": "plan_id",
                "rollback_preview_action": "ExpansionAPI.preview_rollback",
                **references,
            },
        }

    def status(self, release_paths: tuple[Path, ...] = ()) -> dict[str, Any]:
        index = self.index.read()
        return {
            "schema_version": "1.0.0",
            "roster": [self.manifest(path) for path in release_paths],
            "components": index["components"],
            "holds": index["holds"],
            "pending_operations": index["pending_operations"],
        }

    def preview_rollback(self, component_id: str) -> dict[str, Any]:
        return self.coordinator.preview_rollback(component_id)

    def rollback(self, component_id: str, consent_plan_id: str) -> AdapterResult:
        return self.coordinator.rollback(component_id, consent_token=consent_plan_id)
