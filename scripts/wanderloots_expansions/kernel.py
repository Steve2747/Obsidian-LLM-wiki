from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from .digests import sha256_file, sha256_tree
from .index import InstalledIndex
from .models import AdapterResult, InstallPlan, OfferPlan, OfferResult, ResolvedComponent, TargetAdapter, VerifiedStagedPackageLike


class ResolutionError(ValueError):
    pass


class DispatchError(RuntimeError):
    def __init__(self, message: str, result: AdapterResult | None = None, *,
                 failure_result: AdapterResult | None = None, failure_receipt_ref: str | None = None):
        super().__init__(message)
        self.result = result
        self.failure_result = failure_result
        self.failure_receipt_ref = failure_receipt_ref


def _safe_error(value: str) -> str:
    """Keep bounded native diagnostics, never credential-looking values."""
    value = str(value)[:8192]
    # Scrub explicit environment secrets too, without reading profile secrets.
    for key, secret in os.environ.items():
        if re.search(r"token|secret|password|api.?key|credential|authorization|cookie", key, re.I) and len(secret) >= 4:
            value = value.replace(secret, "[redacted]")
    value = re.sub(r'(?i)((?:[\w.-]*(?:token|secret|password|api[_-]?key|credential|authorization|cookie)[\w.-]*)[\"\x27]?\s*[:=]\s*)(?:[\"\x27][^\"\x27\r\n]*[\"\x27]|[^\s,;]+)', r'\1[redacted]', value)
    value = re.sub(r"(?i)\bbearer\s+[^\s,;]+", "Bearer [redacted]", value)
    value = re.sub(r"(?i)(https?://)[^/\s:@]+:[^/\s@]+@", r"\1[redacted]@", value)
    value = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "[redacted-email]", value)
    return value[:2048]


def _safe_result(result: AdapterResult) -> AdapterResult:
    def bounded(value: Any, depth: int = 0) -> Any:
        if depth > 4:
            return "[truncated]"
        if isinstance(value, str):
            return _safe_error(value)[:512]
        if isinstance(value, dict):
            return {str(key)[:64]: bounded(item, depth + 1) for key, item in list(value.items())[:8]}
        if isinstance(value, (list, tuple)):
            return [bounded(item, depth + 1) for item in value[:32]]
        return value if value is None or isinstance(value, (bool, int, float)) else "[unsupported diagnostic]"
    checks = tuple(bounded(check) for check in result.checks[:24])
    if len(json.dumps(checks)) > 8192:
        checks = ({"diagnostic_checks_truncated": True},)
    return replace(result, checks=checks, errors=tuple(_safe_error(error) for error in result.errors[:4] if error))


def _inside(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve(strict=True)
    if candidate != root and root not in candidate.parents:
        raise ResolutionError(f"path escapes verified payload_root: {relative}")
    return candidate


def _version(value: str) -> tuple[int, int, int]:
    try:
        parts = tuple(int(part) for part in value.split("."))
    except ValueError as exc:
        raise ResolutionError(f"invalid semantic version: {value}") from exc
    if len(parts) != 3:
        raise ResolutionError(f"invalid semantic version: {value}")
    return parts  # type: ignore[return-value]


def _plan_id(component: ResolvedComponent, action: str, target_reference: str, previous: dict[str, Any] | None, changes: list[dict[str, Any]]) -> str:
    freshness_digests = {
        key: value
        for key, value in component.freshness.items()
        if key.endswith("_sha256")
    }
    value = {
        "component_id": component.component_id,
        "version": component.version,
        "sha256": component.sha256,
        "action": action,
        "target_reference": target_reference,
        "release_bridge_evidence": component.release_bridge_evidence,
        "freshness_digests": freshness_digests,
        "previous": previous,
        "changes": changes,
    }
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


class Coordinator:
    """Coordinates trusted local payloads; it is not a downloader or installer."""

    def __init__(self, index: InstalledIndex, adapters: Mapping[str, TargetAdapter]):
        self.index = index
        self.adapters = dict(adapters)

    def _record_pending(self, plan: InstallPlan, phase: str, **details: Any) -> None:
        prior = self.index.read()["pending_operations"].get(plan.plan_id, {})
        retained = {key: prior[key] for key in ("recovery_ref", "failure_receipt_ref") if key in prior}
        self.index.record_pending(
            plan.plan_id,
            {
                "schema_version": "1.0.0",
                "operation": plan.action,
                "phase": phase,
                "component_id": plan.component.component_id,
                "component_version": plan.component.version,
                "component_sha256": plan.component.sha256,
                "target_reference": plan.target_reference,
                "affected_owned_paths": next((change["replace_paths"] for change in plan.changes if "replace_paths" in change), []),
                "target_created_by_operation": not plan.adapter_context.get("existing", True) or bool(plan.adapter_context.get("retry_existing")),
                "previous": plan.previous,
                "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                **retained,
                **details,
            },
        )

    @staticmethod
    def _assert_component_fresh(component: ResolvedComponent) -> None:
        freshness = component.freshness
        checks = (
            ("evidence_path", "evidence_sha256", sha256_file),
            ("delivery_payload_root", "delivery_payload_sha256", sha256_tree),
            ("release_path", "release_sha256", sha256_file),
            ("component_payload_root", "component_payload_sha256", sha256_tree),
        )
        for path_key, digest_key, digest_function in checks:
            path_text = freshness.get(path_key)
            expected = freshness.get(digest_key)
            if not path_text and not expected:
                continue
            if not path_text or not expected:
                raise ResolutionError(f"component freshness proof is incomplete: {path_key}/{digest_key}")
            try:
                actual = digest_function(Path(path_text))
            except (OSError, ValueError) as exc:
                raise ResolutionError(f"component freshness path is unavailable: {path_key}") from exc
            if actual != expected:
                raise ResolutionError(f"verified staged bytes drifted after resolution: {path_key}")

    def resolve(self, verified: VerifiedStagedPackageLike, offer_relative: str = "offer.json") -> tuple[dict[str, Any], list[ResolvedComponent]]:
        root = Path(verified.payload_root).resolve(strict=True)
        offer_path = _inside(root, offer_relative)
        offer = json.loads(offer_path.read_text(encoding="utf-8"))
        if not isinstance(offer, dict) or offer.get("schema_version") != "1.0.0":
            raise ResolutionError("offer manifest is invalid")
        if getattr(verified, "product_id", None) != offer.get("release_product_id"):
            raise ResolutionError("Release Bridge product_id does not match offer release_product_id")
        if getattr(verified, "channel_id", None) != offer.get("release_channel_id"):
            raise ResolutionError("Release Bridge channel_id does not match offer release_channel_id")
        if getattr(verified, "version", None) != offer.get("version"):
            raise ResolutionError("Release Bridge version does not match offer version")
        resolved: list[ResolvedComponent] = []
        for pin in offer.get("components", []):
            release_path = _inside(root, pin["release"])
            release = json.loads(release_path.read_text(encoding="utf-8"))
            if release.get("component_id") != pin.get("component_id") or release.get("version") != pin.get("version"):
                raise ResolutionError("offer pin does not match component release")
            artifact = release.get("artifact", {})
            payload = _inside(root, artifact.get("payload_path", ""))
            if artifact.get("format") == "directory":
                actual_digest = sha256_tree(payload)
            else:
                artifact_file = _inside(root, artifact.get("filename", ""))
                actual_digest = sha256_file(artifact_file)
            if actual_digest != artifact.get("sha256"):
                raise ResolutionError(f"component digest mismatch: {release.get('component_id')}")
            resolved.append(
                self.resolve_component_release(
                    release,
                    release_path,
                    payload,
                    self._digest_reference(Path(verified.evidence_path)),
                    evidence_path=Path(verified.evidence_path),
                    delivery_payload_root=root,
                )
            )
        for requirement in offer.get("requires", []):
            installed = self.index.get(requirement["component_id"])
            if installed is None:
                raise ResolutionError(f"required component is not installed: {requirement['component_id']}")
            installed_version = _version(installed["version"])
            minimum = _version(requirement["minimum"])
            maximum_exclusive = _version(requirement["maximum_exclusive"])
            if installed_version < minimum or installed_version >= maximum_exclusive:
                raise ResolutionError(f"installed component is outside offer compatibility: {requirement['component_id']}")
        return offer, resolved

    @staticmethod
    def _digest_reference(path: Path) -> str:
        path = path.resolve(strict=True)
        return f"{path}#sha256={sha256_file(path)}"

    def resolve_component_release(
        self,
        release: dict[str, Any],
        release_path: Path,
        payload_path: Path,
        trust_evidence_ref: str,
        *,
        evidence_path: Path | None = None,
        delivery_payload_root: Path | None = None,
    ) -> ResolvedComponent:
        """Normalize one already verified/materialized component into the shared path."""

        target = release.get("target", {})
        catalog = release.get("catalog")
        required_catalog = {
            "display_name", "icon_ref", "role", "capabilities", "key_uses",
            "authority_summary", "required_permissions", "allowed_actions",
        }
        if not isinstance(catalog, dict) or set(catalog) != required_catalog:
            raise ResolutionError(f"component catalog metadata is invalid: {release.get('component_id')}")
        adapter_name = target.get("adapter")
        if adapter_name not in self.adapters:
            raise ResolutionError(f"unsupported target adapter: {adapter_name}")
        freshness = {
            "release_path": str(release_path.resolve(strict=True)),
            "release_sha256": sha256_file(release_path),
            "component_payload_root": str(payload_path.resolve(strict=True)),
            "component_payload_sha256": sha256_tree(payload_path),
        }
        if evidence_path is not None:
            freshness.update(
                {
                    "evidence_path": str(evidence_path.resolve(strict=True)),
                    "evidence_sha256": sha256_file(evidence_path),
                }
            )
        if delivery_payload_root is not None:
            freshness.update(
                {
                    "delivery_payload_root": str(delivery_payload_root.resolve(strict=True)),
                    "delivery_payload_sha256": sha256_tree(delivery_payload_root),
                }
            )
        return ResolvedComponent(
            component_id=release["component_id"],
            version=release["version"],
            sha256=release["artifact"]["sha256"],
            kind=release["kind"],
            adapter=adapter_name,
            target_name=target["name"],
            payload_path=payload_path,
            release_path=release_path,
            release_bridge_evidence=trust_evidence_ref,
            catalog=catalog,
            compatibility=release.get("compatibility", {}),
            freshness=freshness,
        )

    def preview(self, component: ResolvedComponent) -> InstallPlan:
        self._assert_component_fresh(component)
        if any(item.get("component_id") == component.component_id
               for item in self.index.read()["pending_operations"].values()):
            raise ResolutionError("an incomplete component operation requires recovery before another preview")
        previous = self.index.get(component.component_id)
        if previous:
            old_version = _version(previous["version"])
            new_version = _version(component.version)
            if new_version < old_version:
                raise ResolutionError("downgrade requires an explicit recovery workflow")
            if new_version == old_version and previous["sha256"] != component.sha256:
                raise ResolutionError("same component ID/version has a conflicting digest")
        adapter = self.adapters[component.adapter]
        failure = self.index.get_failure(component.component_id)
        retry_planner = getattr(adapter, "plan_retry", None)
        native = retry_planner(component, previous, failure) if failure and callable(retry_planner) else adapter.plan(component, previous)
        if native.action == "no_change":
            return native
        permission_delta = {
            "action": "permission_review",
            "declared_capabilities": component.catalog["capabilities"],
            "required_host_permissions": component.catalog["required_permissions"],
            "authority_summary": component.catalog["authority_summary"],
        }
        return make_plan(
            component,
            native.action,
            native.target_reference,
            native.previous,
            [permission_delta, *native.changes],
            native.adapter_context,
        )

    def preview_adoption(self, component: ResolvedComponent) -> InstallPlan:
        self._assert_component_fresh(component)
        if any(item.get("component_id") == component.component_id
               for item in self.index.read()["pending_operations"].values()):
            raise ResolutionError("an incomplete component operation requires recovery before adoption")
        if self.index.get(component.component_id) is not None:
            raise ResolutionError("installed components use the normal update workflow")
        adapter = self.adapters[component.adapter]
        planner = getattr(adapter, "plan_adoption", None)
        if not callable(planner):
            raise ResolutionError(f"target adapter does not support explicit adoption: {component.adapter}")
        native = planner(component, None)
        permission_delta = {
            "action": "permission_review",
            "declared_capabilities": component.catalog["capabilities"],
            "required_host_permissions": component.catalog["required_permissions"],
            "authority_summary": component.catalog["authority_summary"],
        }
        return make_plan(
            component,
            native.action,
            native.target_reference,
            native.previous,
            [permission_delta, *native.changes],
            native.adapter_context,
        )

    def preview_offer(self, offer: dict[str, Any], components: list[ResolvedComponent]) -> OfferPlan:
        offer_id = offer["offer_id"]
        hold = self.index.get_hold(offer_id)
        if hold:
            raise ResolutionError(f"offer is held for human repair/review: {offer_id} ({hold['status']})")
        plans = tuple(self.preview(component) for component in components)
        evidence = components[0].release_bridge_evidence if components else ""
        encoded = json.dumps(
            {
                "offer_id": offer_id,
                "version": offer["version"],
                "component_plan_ids": [plan.plan_id for plan in plans],
                "release_bridge_evidence": evidence,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        return OfferPlan(
            hashlib.sha256(encoded).hexdigest(),
            offer_id,
            offer["version"],
            plans,
            evidence,
        )

    def dispatch(self, plan: InstallPlan, *, consent_token: str | None) -> AdapterResult:
        with self.index.operation_lock():
            return self._dispatch_unlocked(plan, consent_token=consent_token)

    def _failed_dispatch(self, message: str, plan: InstallPlan, failure: AdapterResult,
                         applied: AdapterResult, adapter: TargetAdapter, *,
                         compensation_result: AdapterResult | None = None) -> DispatchError:
        """Record failure and compensation separately before releasing recovery state."""
        failure = _safe_result(failure)
        try:
            compensation = _safe_result(compensation_result or adapter.rollback(plan, applied))
        except Exception as exc:
            compensation = AdapterResult("rollback", "partial_repair_required", plan.plan_id,
                errors=(_safe_error(str(exc)),), recovery_ref=applied.recovery_ref)
        if failure.operation == "index" and compensation.succeeded():
            try:
                indexed = self.index.get(plan.component.component_id)
                if indexed != plan.previous and (not indexed or indexed.get("plan_id") != plan.plan_id):
                    raise ValueError("installed index changed outside this operation; preserve it for recovery")
                if plan.previous is None:
                    self.index.remove(plan.component.component_id)
                elif indexed != plan.previous:
                    self.index.record(plan.component.component_id, plan.previous)
            except Exception as exc:
                compensation = replace(compensation, status="partial_repair_required",
                    errors=(*compensation.errors, _safe_error(str(exc))))
        value = {
            "schema_version": "1.0.0", "component_id": plan.component.component_id,
            "version": plan.component.version, "sha256": plan.component.sha256,
            "plan_id": plan.plan_id, "operation": plan.action, "target_reference": plan.target_reference,
            "affected_owned_paths": next((change["replace_paths"] for change in plan.changes if "replace_paths" in change), []),
            "target_created_by_operation": not plan.adapter_context.get("existing", True) or bool(plan.adapter_context.get("retry_existing")),
            "failure_result": asdict(failure), "applied_result": asdict(_safe_result(applied)),
            "compensation_result": asdict(compensation),
            "recorded_at": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
        }
        receipt_ref = None
        try:
            if len(value["affected_owned_paths"]) > 128 or len(json.dumps(value["affected_owned_paths"])) > 4096:
                value["affected_owned_paths"] = []
                value["target_created_by_operation"] = False
                value["ownership_diagnostic_truncated"] = True
            if len(json.dumps(value, indent=2)) > 30000:
                for key in ("failure_result", "compensation_result", "applied_result"):
                    value[key]["checks"] = [{"diagnostic_checks_truncated": True}]
                    value[key]["errors"] = value[key]["errors"][:1]
            if len(json.dumps(value, indent=2).encode("utf-8")) > 32000:
                raise ValueError("failure receipt metadata exceeds its durable bound")
            directory = self.index.path.parent / "recovery" / "failures"
            directory.mkdir(parents=True, exist_ok=True)
            descriptor, name = tempfile.mkstemp(prefix=f"{plan.plan_id[:16]}-", suffix=".json", dir=directory)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(value, handle, indent=2, sort_keys=True)
                handle.write("\n"); handle.flush(); os.fsync(handle.fileno())
            receipt_ref = self._digest_reference(Path(name))
            self.index.record_failure(plan.component.component_id, {"failure_receipt_ref": receipt_ref})
            if compensation.succeeded():
                self.index.clear_pending(plan.plan_id)
            else:
                self._record_pending(plan, "compensation_incomplete", failure_receipt_ref=receipt_ref,
                    rollback_status=compensation.status, errors=list(compensation.errors))
        except (OSError, ValueError) as exc:
            # A compensated target without a durable receipt is still unresolved.
            self._record_pending(plan, "failure_receipt_incomplete", error=_safe_error(str(exc)))
        return DispatchError(message, compensation, failure_result=failure, failure_receipt_ref=receipt_ref)

    def _dispatch_unlocked(self, plan: InstallPlan, *, consent_token: str | None) -> AdapterResult:
        if consent_token != plan.plan_id:
            raise DispatchError("This preview is stale or does not match your confirmation. Preview again, review the new plan, then confirm.")
        current = self.preview_adoption(plan.component) if plan.action == "adopt" else self.preview(plan.component)
        if current.plan_id != plan.plan_id:
            raise DispatchError("This preview is stale or does not match your confirmation. Preview again, review the new plan, then confirm.")
        # Never execute unbound adapter_context supplied by a caller. The fresh
        # canonical reconstruction owns context as well as consent-bound changes.
        plan = current
        if plan.action == "no_change":
            return AdapterResult(operation="apply", status="no_change", plan_id=plan.plan_id)
        adapter = self.adapters[plan.component.adapter]
        self._record_pending(plan, "before_target_mutation")
        try:
            apply_with_progress = getattr(adapter, "apply_with_progress", None)
            if callable(apply_with_progress):
                applied = apply_with_progress(plan, lambda reference: self._record_pending(
                    plan, "before_native_mutation", recovery_ref=reference))
            else:
                applied = adapter.apply(plan)
        except Exception as exc:
            saved = self.index.read()["pending_operations"].get(plan.plan_id, {}).get("recovery_ref")
            if saved:
                try:
                    adapter._verified_snapshot(saved, Path(plan.target_reference))
                except (OSError, ValueError, KeyError, json.JSONDecodeError):
                    saved = None
            failure = AdapterResult("apply", "failed", plan.plan_id,
                checks=({"mutation_completion_unknown": True},), errors=(str(exc),), recovery_ref=saved)
            # Unknown mutation has no trustworthy recovery snapshot: retain the hold.
            compensation = AdapterResult("rollback", "partial_repair_required", plan.plan_id,
                checks=({"mutation_outcome_unknown": True},),
                recovery_ref=saved,
                errors=("Native apply raised without a trustworthy recovery result; preserve the profile and inspect recovery evidence.",))
            raise self._failed_dispatch("target apply raised after mutation may have started", plan, failure,
                failure, adapter, compensation_result=compensation) from exc
        self._record_pending(
            plan,
            "target_apply_returned",
            apply_status=applied.status,
            recovery_ref=applied.recovery_ref,
            checks=list(applied.checks),
        )
        if not applied.succeeded():
            raise self._failed_dispatch("target apply failed", plan, applied, applied, adapter)
        try:
            health = adapter.health(plan, applied)
        except Exception as exc:
            failure = AdapterResult("health", "failed", plan.plan_id, errors=(str(exc),), recovery_ref=applied.recovery_ref)
            raise self._failed_dispatch("target health check raised", plan, failure, applied, adapter) from exc
        if not health.succeeded():
            raise self._failed_dispatch("target health check failed", plan, health, applied, adapter)
        if not health.receipt_ref:
            failure = replace(health, status="failed", errors=("healthy target did not return a target-native receipt reference",))
            raise self._failed_dispatch(failure.errors[0], plan, failure, applied, adapter)
        try:
            self.index.record(
                plan.component.component_id,
                {
                    "component_id": plan.component.component_id,
                    "version": plan.component.version,
                    "sha256": plan.component.sha256,
                    "target": {"adapter": plan.component.adapter, "name": plan.component.target_name, "reference": plan.target_reference},
                    "release_bridge_evidence": plan.component.release_bridge_evidence,
                    "target_receipt_ref": health.receipt_ref,
                    "plan_id": plan.plan_id,
                    "apply_action": plan.action,
                    "recovery_ref": health.recovery_ref,
                    "previous_record": plan.previous,
                    "catalog": plan.component.catalog,
                    "health_status": "healthy",
                    "installed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                },
            )
        except Exception as exc:
            failure = AdapterResult("index", "failed", plan.plan_id, errors=(str(exc),), recovery_ref=health.recovery_ref)
            raise self._failed_dispatch("target succeeded but installed index commit failed", plan, failure, health, adapter) from exc
        self.index.clear_failure(plan.component.component_id)
        self.index.clear_pending(plan.plan_id)
        return health

    def dispatch_offer(self, plan: OfferPlan, *, consent_token: str | None) -> OfferResult:
        with self.index.operation_lock():
            return self._dispatch_offer_unlocked(plan, consent_token=consent_token)

    def _dispatch_offer_unlocked(self, plan: OfferPlan, *, consent_token: str | None) -> OfferResult:
        if consent_token != plan.plan_id:
            raise DispatchError("explicit consent token must equal the offer preview plan_id")
        completed: list[InstallPlan] = []
        results: list[dict[str, Any]] = []
        try:
            for component_plan in plan.component_plans:
                result = self._dispatch_unlocked(component_plan, consent_token=component_plan.plan_id)
                results.append(
                    result.to_dict(
                        component_plan.component,
                        component_plan.target_reference,
                        component_plan.changes,
                    )
                )
                if component_plan.action != "no_change":
                    completed.append(component_plan)
        except DispatchError as exc:
            errors = [str(exc)]
            compensation_complete = exc.result is not None and exc.result.succeeded()
            if exc.result is not None:
                results.append({"failed_component_compensation": exc.result.__dict__})
            for completed_plan in reversed(completed):
                try:
                    preview = self.preview_rollback(completed_plan.component.component_id)
                    rollback = self._rollback_unlocked(completed_plan.component.component_id, consent_token=preview["plan_id"])
                    results.append({"component_id": completed_plan.component.component_id, "compensation": rollback.__dict__})
                    compensation_complete = compensation_complete and rollback.succeeded()
                except Exception as rollback_exc:
                    compensation_complete = False
                    errors.append(f"rollback {completed_plan.component.component_id}: {rollback_exc}")
            status = "failed_compensated" if compensation_complete else "partial_repair_required"
            self.index.record_hold(
                plan.offer_id,
                {
                    "status": status,
                    "plan_id": plan.plan_id,
                    "version": plan.version,
                    "release_bridge_evidence": plan.release_bridge_evidence,
                    "errors": errors,
                    "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                },
            )
            return OfferResult(plan.plan_id, plan.offer_id, plan.version, status, tuple(results), tuple(errors))
        return OfferResult(plan.plan_id, plan.offer_id, plan.version, "succeeded", tuple(results))

    def preview_recovery(self, component: ResolvedComponent) -> InstallPlan:
        self._assert_component_fresh(component)
        pending = {key: item for key, item in self.index.read()["pending_operations"].items()
            if item.get("component_id") == component.component_id}
        if len(pending) != 1:
            raise ResolutionError("recovery requires exactly one pending component operation")
        failure = self.index.get_failure(component.component_id)
        if failure and failure.get("recovery_plan_id"):
            completed = self._completed_recovery(component, failure["recovery_plan_id"], pending)
            if completed is not None:
                return InstallPlan(completed.plan_id, component, "recover", target_reference=str(
                    self.adapters[component.adapter].profiles_root / component.target_name),
                    changes=({"action": "settle_completed_recovery_metadata", "receipt_ref": completed.receipt_ref},))
        if failure is None:
            pending_id, interrupted = next(iter(pending.items()))
            adapter = self.adapters[component.adapter]
            ownership = getattr(adapter, "recovery_owned_paths", None)
            owned = ownership(component) if callable(ownership) else []
            if (interrupted.get("phase") not in {"before_native_mutation", "target_apply_returned"}
                    or interrupted.get("component_version") != component.version
                    or interrupted.get("component_sha256") != component.sha256
                    or interrupted.get("affected_owned_paths") != owned
                    or interrupted.get("target_reference") != str(getattr(adapter, "profiles_root", Path()) / component.target_name)
                    or not owned):
                raise ResolutionError("pending operation lacks verified pre-native recovery evidence; preserve it for inspection")
            original = InstallPlan(pending_id, component, interrupted["operation"],
                changes=({"replace_paths": owned},), target_reference=interrupted["target_reference"],
                previous=interrupted.get("previous"),
                adapter_context={"existing": interrupted.get("target_created_by_operation") is not True})
            recovered_reference = interrupted.get("recovery_ref")
            if original.adapter_context["existing"] and not recovered_reference:
                raise ResolutionError("interrupted existing target lacks its original recovery snapshot")
            applied = AdapterResult("apply", "failed", pending_id,
                checks=tuple(interrupted.get("checks", [])), recovery_ref=recovered_reference,
                errors=("Process interrupted before its terminal native result; inspect and explicitly recover the reviewed bytes.",))
            self._failed_dispatch("interrupted component operation", original, applied, applied, adapter,
                compensation_result=AdapterResult("rollback", "partial_repair_required", pending_id,
                    recovery_ref=recovered_reference))
            failure = self.index.get_failure(component.component_id)
            if failure is None:
                raise ResolutionError("interrupted operation failure receipt could not be recorded")
            pending = {key: item for key, item in self.index.read()["pending_operations"].items()
                if item.get("component_id") == component.component_id}
        planner = getattr(self.adapters[component.adapter], "plan_recovery", None)
        if not callable(planner):
            raise ResolutionError("target adapter does not support explicit recovery")
        return planner(component, failure, pending, self.index.get(component.component_id))

    def _completed_recovery(self, component: ResolvedComponent, consent_token: str | None,
                            pending: dict[str, Any]) -> AdapterResult | None:
        completed = self.index.get_failure(component.component_id)
        if not completed or not consent_token or completed.get("recovery_plan_id") != consent_token:
            return None
        adapter = self.adapters[component.adapter]
        path = adapter._verified_reference(completed["failure_receipt_ref"])
        value = json.loads(path.read_text(encoding="utf-8"))
        target = adapter.profiles_root / component.target_name
        if (value.get("plan_id") != consent_token or value.get("status") != "succeeded"
                or value.get("component_id") != component.component_id
                or value.get("component_sha256") != component.sha256
                or value.get("version") != component.version or value.get("target") != str(target)
                or not set(pending).issubset(set(value.get("pending_plan_ids", [])))
                or adapter._owned_state_sha256(target, value.get("affected_owned_paths", [])) != value.get("post_recovery_owned_sha256")):
            raise ResolutionError("completed recovery receipt no longer matches the exact target and pending metadata")
        return AdapterResult("recover", "succeeded", consent_token,
            checks=({"replayed_completed_recovery": True},), receipt_ref=completed["failure_receipt_ref"],
            recovery_ref=value.get("recovery_ref"))

    def recover(self, component: ResolvedComponent, *, consent_token: str | None) -> AdapterResult:
        with self.index.operation_lock():
            pending = {key: item for key, item in self.index.read()["pending_operations"].items()
                if item.get("component_id") == component.component_id}
            completed = self._completed_recovery(component, consent_token, pending)
            if completed is not None:
                for key in pending:
                    self.index.clear_pending(key)
                return completed
            plan = self.preview_recovery(component)
            if consent_token != plan.plan_id:
                raise DispatchError("recovery preview is stale; consent must equal its exact current plan_id")
            adapter = self.adapters[component.adapter]
            value = plan.adapter_context["recovery_applied_result"]
            applied = AdapterResult(value["operation"], value["status"], value["plan_id"],
                checks=tuple(value.get("checks", [])), errors=tuple(value.get("errors", [])),
                receipt_ref=value.get("receipt_ref"), recovery_ref=value.get("recovery_ref"))
            result = _safe_result(adapter.rollback(plan, applied))
            if result.succeeded():
                if not result.receipt_ref:
                    raise DispatchError("recovery requires a durable outcome receipt", result)
                previous = plan.adapter_context["original_previous"]
                if previous is None:
                    self.index.remove(component.component_id)
                else:
                    self.index.record(component.component_id, previous)
                self.index.record_failure(component.component_id, {"operation": "rollback",
                    "failure_receipt_ref": result.receipt_ref, "recovery_plan_id": plan.plan_id})
                for key in pending:
                    self.index.clear_pending(key)
            return replace(result, operation="recover")

    def preview_rollback(self, component_id: str) -> dict[str, Any]:
        record = self.index.get(component_id)
        if record is None:
            raise ResolutionError(f"component is not indexed: {component_id}")
        encoded = json.dumps(
            {
                "operation": "rollback",
                "component_id": component_id,
                "version": record["version"],
                "sha256": record["sha256"],
                "target": record["target"],
                "target_receipt_ref": record["target_receipt_ref"],
                "recovery_ref": record.get("recovery_ref"),
                "previous_record": record.get("previous_record"),
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        return {
            "schema_version": "1.0.0",
            "operation": "rollback",
            "plan_id": hashlib.sha256(encoded).hexdigest(),
            "component_id": component_id,
            "version": record["version"],
            "sha256": record["sha256"],
            "target": record["target"],
            "target_receipt_ref": record["target_receipt_ref"],
            "recovery_ref": record.get("recovery_ref"),
            "previous_record": record.get("previous_record"),
        }

    def rollback(self, component_id: str, *, consent_token: str | None,
                 component: ResolvedComponent | None = None) -> AdapterResult:
        with self.index.operation_lock():
            return self._rollback_unlocked(component_id, consent_token=consent_token, component=component)

    def _rollback_unlocked(self, component_id: str, *, consent_token: str | None,
                           component: ResolvedComponent | None = None) -> AdapterResult:
        pending = {key: item for key, item in self.index.read()["pending_operations"].items()
            if item.get("component_id") == component_id}
        if component is not None:
            completed = self._completed_recovery(component, consent_token, pending)
            if completed is not None:
                for key in pending:
                    self.index.clear_pending(key)
                return replace(completed, operation="rollback")
        preview = self.preview_rollback(component_id)
        if consent_token != preview["plan_id"]:
            raise DispatchError("explicit consent token must equal the rollback preview plan_id")
        record = self.index.get(component_id)
        assert record is not None
        adapter_name = record["target"]["adapter"]
        if adapter_name not in self.adapters:
            raise ResolutionError(f"unsupported target adapter: {adapter_name}")
        target_reference = record["target"]["reference"]
        if component is not None:
            self._assert_component_fresh(component)
            if (component.component_id, component.version, component.sha256, component.adapter) != (component_id, record["version"], record["sha256"], adapter_name):
                raise ResolutionError("reviewed rollback payload does not match the installed component")
        component = component or ResolvedComponent(
            component_id=component_id,
            version=record["version"],
            sha256=record["sha256"],
            kind="installed_projection",
            adapter=adapter_name,
            target_name=record["target"].get("name") or Path(target_reference).name,
            payload_path=Path(target_reference),
            release_path=Path(record["release_bridge_evidence"]),
            release_bridge_evidence=record["release_bridge_evidence"],
        )
        original = InstallPlan(
            plan_id=record.get("plan_id", preview["plan_id"]),
            component=component,
            action=record.get("apply_action", "install"),
            changes=(),
            target_reference=target_reference,
            previous=record.get("previous_record"),
            adapter_context={"completion_plan_id": preview["plan_id"], "pending_plan_ids": [preview["plan_id"]]},
        )
        applied = AdapterResult(
            "apply",
            "succeeded",
            original.plan_id,
            receipt_ref=record["target_receipt_ref"],
            recovery_ref=record.get("recovery_ref"),
        )
        self.index.record_pending(
            preview["plan_id"],
            {
                "schema_version": "1.0.0",
                "operation": "rollback",
                "phase": "before_distribution_recovery",
                "component_id": component_id,
                "target_reference": target_reference,
                "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            },
        )
        native = self.adapters[adapter_name].rollback(original, applied)
        result = AdapterResult(
            "rollback",
            native.status,
            preview["plan_id"],
            checks=native.checks,
            errors=native.errors,
            receipt_ref=native.receipt_ref,
            recovery_ref=native.recovery_ref,
        )
        if result.succeeded():
            if original.action in {"upgrade", "repair"} and original.previous:
                self.index.record(component_id, original.previous)
            else:
                self.index.record_failure(component_id, {"operation": "rollback", "failure_receipt_ref": result.receipt_ref or record["target_receipt_ref"], "recovery_plan_id": preview["plan_id"]})
                self.index.remove(component_id)
            self.index.clear_pending(preview["plan_id"])
        else:
            pending = self.index.read()["pending_operations"][preview["plan_id"]]
            pending["phase"] = "rollback_incomplete"
            pending["status"] = result.status
            pending["errors"] = list(result.errors)
            pending["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self.index.record_pending(preview["plan_id"], pending)
        return result


def make_plan(component: ResolvedComponent, action: str, target_reference: str, previous: dict[str, Any] | None, changes: list[dict[str, Any]], adapter_context: dict[str, Any] | None = None) -> InstallPlan:
    return InstallPlan(
        plan_id=_plan_id(component, action, target_reference, previous, changes),
        component=component,
        action=action,
        changes=tuple(changes),
        target_reference=target_reference,
        previous=previous,
        adapter_context=adapter_context or {},
    )
