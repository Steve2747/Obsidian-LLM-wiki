from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol


class VerifiedStagedPackageLike(Protocol):
    """Structural boundary supplied by Wanderloots Release Bridge."""

    product_id: str
    channel_id: str
    version: str
    package_sha256: str
    manifest_sha256: str
    signing_key_id: str
    upgrade_edges: tuple[Any, ...]
    staging_root: str | Path
    payload_root: str | Path
    evidence_path: str | Path
    verified_at: str


@dataclass(frozen=True)
class ResolvedComponent:
    component_id: str
    version: str
    sha256: str
    kind: str
    adapter: str
    target_name: str
    payload_path: Path
    release_path: Path
    release_bridge_evidence: str
    catalog: dict[str, Any] = field(default_factory=dict)
    compatibility: dict[str, Any] = field(default_factory=dict)
    freshness: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class InstallPlan:
    plan_id: str
    component: ResolvedComponent
    action: str
    changes: tuple[dict[str, Any], ...]
    target_reference: str
    previous: dict[str, Any] | None = None
    adapter_context: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["component"]["payload_path"] = str(self.component.payload_path)
        value["component"]["release_path"] = str(self.component.release_path)
        value["changes"] = list(self.changes)
        return value


@dataclass(frozen=True)
class AdapterResult:
    operation: str
    status: str
    plan_id: str
    checks: tuple[dict[str, Any], ...] = ()
    errors: tuple[str, ...] = ()
    receipt_ref: str | None = None
    recovery_ref: str | None = None

    def succeeded(self) -> bool:
        return self.status in {"succeeded", "no_change"}

    def to_dict(self, component: ResolvedComponent, target_reference: str, changes: tuple[dict[str, Any], ...] = ()) -> dict[str, Any]:
        return {
            "schema_version": "1.0.0",
            "operation": self.operation,
            "status": self.status,
            "component": {
                "component_id": component.component_id,
                "version": component.version,
                "sha256": component.sha256,
            },
            "target": {"adapter": component.adapter, "reference": target_reference},
            "plan_id": self.plan_id,
            "changes": list(changes),
            "checks": list(self.checks),
            "receipt_ref": self.receipt_ref,
            "recovery_ref": self.recovery_ref,
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class OfferPlan:
    plan_id: str
    offer_id: str
    version: str
    component_plans: tuple[InstallPlan, ...]
    release_bridge_evidence: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0.0",
            "plan_id": self.plan_id,
            "offer_id": self.offer_id,
            "version": self.version,
            "release_bridge_evidence": self.release_bridge_evidence,
            "component_plans": [plan.to_dict() for plan in self.component_plans],
        }


@dataclass(frozen=True)
class OfferResult:
    plan_id: str
    offer_id: str
    version: str
    status: str
    component_results: tuple[dict[str, Any], ...] = ()
    errors: tuple[str, ...] = ()

    def succeeded(self) -> bool:
        return self.status == "succeeded"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class TargetAdapter(Protocol):
    name: str

    def plan(self, component: ResolvedComponent, previous: dict[str, Any] | None) -> InstallPlan: ...

    def apply(self, plan: InstallPlan) -> AdapterResult: ...

    def health(self, plan: InstallPlan, applied: AdapterResult) -> AdapterResult: ...

    def rollback(self, plan: InstallPlan, applied: AdapterResult) -> AdapterResult: ...
