"""One product-update service shared by the CLI and Rail.

Release Bridge owns delivery trust through ``VerifiedStagedPackage``. This
module owns only the Agentic Librarian side of that handoff: frozen preview,
existing Review, explicit Install, existing rollback, and a rejected-release
hold. It deliberately has no second updater or transaction engine.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, Mapping, Optional

if TYPE_CHECKING:
    from wanderloots_release_bridge.client import ReleaseBridgeClient
    from wanderloots_release_bridge.models import ReleaseOffer, VerifiedStagedPackage

from . import KIT_VERSION
from .contracts import content_sha256, load_json
from .git_backend import GitCheckpointError
from .paths import (
    DURABLE_PRODUCT_UPDATE_DIR,
    RUNTIME_PRODUCT_UPDATE_DIR,
    upgrade_manifest_root,
)
from .review import utc_now
from .storage import atomic_write_json, file_lock, read_json, resolve_relative
from .transactions import InjectedCrash, TransactionError, file_sha256
from .update_runtime import UpdateRuntimeError, ensure_update_runtime
from .upgrade import (
    UpgradeError,
    install_prepared_upgrade,
    plan_upgrade,
    prepare_upgrade_review,
    rollback_upgrade,
)
from .upgrade_resolution import migration_status
from .vault_snapshot import (
    VaultSnapshotError,
    create_vault_snapshot,
    default_snapshot_directory,
    restore_vault_snapshot,
)


PRODUCT_UPDATE_CONFIG = "Schema/product-update.json"
STATE_FILE = f"{DURABLE_PRODUCT_UPDATE_DIR}/state.json"
OFFER_FILE = f"{RUNTIME_PRODUCT_UPDATE_DIR}/offer.json"
SESSION_FILE = f"{RUNTIME_PRODUCT_UPDATE_DIR}/session.json"
STAGED_FILE = f"{RUNTIME_PRODUCT_UPDATE_DIR}/staged.json"
def _verified_delivery_unavailable() -> str:
    return "the bundled verified-delivery runtime is unavailable"


def _require_verified_delivery_python() -> None:
    if sys.version_info < (3, 9, 2):
        raise ProductUpdateError(
            "verified software updates require Python 3.9.2 or newer; "
            "the core Librarian may continue using its current Python"
        )


def _prepare_verified_delivery_runtime(root: Path) -> Path:
    _require_verified_delivery_python()
    try:
        return ensure_update_runtime(root)
    except UpdateRuntimeError as exc:
        raise ProductUpdateError(str(exc)) from exc


class ProductUpdateError(RuntimeError):
    pass


@dataclass(frozen=True)
class UpToDateRelease:
    """A verified signed channel that already matches the installed release."""

    version: str
    sequence: int


@dataclass(frozen=True)
class ProductUpdateConfig:
    product_id: str
    channel_id: str
    bootstrap_version: str
    channel_url: Optional[str]
    trusted_keys: Mapping[str, str]
    production_ready: bool
    release_bridge_commit: str

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "ProductUpdateConfig":
        if value.get("schema_version") != 1:
            raise ProductUpdateError("unsupported product-update configuration")
        product_id = value.get("product_id")
        channel_id = value.get("channel_id")
        bootstrap_version = value.get("bootstrap_version")
        trusted_keys = value.get("trusted_keys")
        if not all(
            isinstance(item, str) and item
            for item in (product_id, channel_id, bootstrap_version)
        ):
            raise ProductUpdateError("product-update identity is incomplete")
        if not isinstance(trusted_keys, dict) or any(
            not isinstance(key, str) or not isinstance(public_key, str)
            for key, public_key in trusted_keys.items()
        ):
            raise ProductUpdateError("trusted_keys must map key IDs to public keys")
        channel_url = value.get("channel_url")
        if channel_url is not None and not isinstance(channel_url, str):
            raise ProductUpdateError("channel_url must be a string or null")
        return cls(
            product_id=product_id,
            channel_id=channel_id,
            bootstrap_version=bootstrap_version,
            channel_url=channel_url,
            trusted_keys=dict(trusted_keys),
            production_ready=value.get("production_ready") is True,
            release_bridge_commit=str(value.get("release_bridge_commit") or ""),
        )

    @classmethod
    def load(cls, root: Path) -> "ProductUpdateConfig":
        injected = os.environ.get("LLM_WIKI_PRODUCT_UPDATE_CONFIG")
        path = Path(injected).expanduser() if injected else root / PRODUCT_UPDATE_CONFIG
        if not path.is_file():
            raise ProductUpdateError(f"product-update configuration is missing: {path}")
        return cls.from_mapping(load_json(path))


def _offer_document(offer: "ReleaseOffer") -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "product_id": offer.product_id,
        "channel_id": offer.channel_id,
        "sequence": offer.sequence,
        "version": offer.version,
        "minimum_bootstrap_version": offer.minimum_bootstrap_version,
        "upgrade_edges": [edge.as_dict() for edge in offer.upgrade_edges],
        "package_length": offer.package_length,
        "package_sha256": offer.package_sha256,
        "manifest_sha256": offer.manifest_sha256,
        "authorization_start_url": offer.authorization_start_url,
        "signing_key_id": offer.signing_key_id,
        "channel": offer.channel,
    }


def _offer_from_document(value: Mapping[str, Any]) -> "ReleaseOffer":
    _require_verified_delivery_python()
    try:
        from wanderloots_release_bridge.models import ReleaseOffer, UpgradeEdge
    except ModuleNotFoundError as exc:
        raise ProductUpdateError(_verified_delivery_unavailable()) from exc
    try:
        edges = tuple(
            UpgradeEdge(item["from_version"], item["to_version"])
            for item in value["upgrade_edges"]
        )
        return ReleaseOffer(
            product_id=value["product_id"],
            channel_id=value["channel_id"],
            sequence=int(value["sequence"]),
            version=value["version"],
            minimum_bootstrap_version=value["minimum_bootstrap_version"],
            upgrade_edges=edges,
            package_length=int(value["package_length"]),
            package_sha256=value["package_sha256"],
            manifest_sha256=value["manifest_sha256"],
            authorization_start_url=value["authorization_start_url"],
            signing_key_id=value["signing_key_id"],
            channel=dict(value["channel"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ProductUpdateError("saved release offer is invalid") from exc


def _package_summary(package: "VerifiedStagedPackage", sequence: int) -> Dict[str, Any]:
    return {
        **package.evidence(),
        "sequence": sequence,
        "staging_root": str(package.staging_root),
        "payload_tree_sha256": _payload_tree_sha256(package.payload_root),
    }


def _payload_tree_sha256(root: Path) -> str:
    if not root.is_dir():
        raise ProductUpdateError("verified staged payload is unavailable")
    records = []
    for path in sorted(root.rglob("*")):
        if path.is_file():
            records.append(
                {
                    "path": path.relative_to(root).as_posix(),
                    "size_bytes": path.stat().st_size,
                    "sha256": file_sha256(path),
                }
            )
    return content_sha256(records)


class ProductUpdateService:
    """Restart-aware coordinator; adapters add no product-update behavior."""

    def __init__(
        self,
        root: Path,
        *,
        config: Optional[ProductUpdateConfig] = None,
        client: Optional["ReleaseBridgeClient"] = None,
    ) -> None:
        self.root = root.resolve()
        self.config = config or ProductUpdateConfig.load(self.root)
        self.client = client
        self._authorization: Optional[tuple[Any, str, Any]] = None
        self._lock = threading.RLock()

    def _release_client(self):
        if self.client is not None:
            return self.client
        _prepare_verified_delivery_runtime(self.root)
        try:
            from wanderloots_release_bridge.client import ReleaseBridgeClient
            from wanderloots_release_bridge.canonical import load_json_bytes
            from wanderloots_release_bridge.channel import verify_channel
            from wanderloots_release_bridge.errors import TrustError
        except ModuleNotFoundError as exc:
            raise ProductUpdateError(_verified_delivery_unavailable()) from exc
        class LibrarianReleaseBridgeClient(ReleaseBridgeClient):
            """Add only a verified same-version status to the qualified client."""

            def check(self, channel_url: str, **values: Any):
                response = self.transport.request_bytes(
                    "GET", channel_url, max_bytes=256 * 1024
                )
                channel = load_json_bytes(response.body, max_bytes=256 * 1024)
                verification = {
                    "trusted_keys": self.trusted_keys,
                    "expected_product_id": values["product_id"],
                    "expected_channel_id": values["channel_id"],
                    "installed_version": values["installed_version"],
                    "bootstrap_version": values["bootstrap_version"],
                    "minimum_sequence": values.get("minimum_sequence", 0),
                    "now": values.get("now"),
                }
                if values.get("policy") is not None:
                    verification["policy"] = values["policy"]
                try:
                    return verify_channel(channel, **verification)
                except TrustError as exc:
                    # verify_channel reaches this exact failure only after the
                    # envelope identity, freshness, signature, bootstrap, and
                    # declared edges have all been validated. The same signed
                    # release version may therefore be reported as current;
                    # every other missing-edge case still fails closed.
                    signed = channel.get("signed") if isinstance(channel, dict) else None
                    release = signed.get("release") if isinstance(signed, dict) else None
                    version = release.get("version") if isinstance(release, dict) else None
                    if (
                        str(exc) == "no declared upgrade edge exists for the installed version"
                        and version == values["installed_version"]
                    ):
                        return UpToDateRelease(
                            version=version,
                            sequence=int(signed["sequence"]),
                        )
                    raise

        self.client = LibrarianReleaseBridgeClient(
            trusted_keys=self.config.trusted_keys
        )
        return self.client

    def _state(self) -> Dict[str, Any]:
        value = read_json(resolve_relative(self.root, STATE_FILE))
        if value:
            value.setdefault("vault_snapshots", [])
            return value
        return {
            "schema_version": 1,
            "product_id": self.config.product_id,
            "channel_id": self.config.channel_id,
            "accepted_sequence": 0,
            "hold": None,
            "last_install": None,
            "last_rollback": None,
            "vault_snapshots": [],
            "updated_at": None,
        }

    def _write_state(self, state: Dict[str, Any]) -> None:
        state["updated_at"] = utc_now()
        atomic_write_json(resolve_relative(self.root, STATE_FILE), state)

    def _write_session(self, **values: Any) -> Dict[str, Any]:
        current = read_json(resolve_relative(self.root, SESSION_FILE))
        current.update(values)
        current.update({"schema_version": 1, "updated_at": utc_now()})
        atomic_write_json(resolve_relative(self.root, SESSION_FILE), current)
        return current

    def _installed_version(self) -> str:
        registry = load_json(self.root / "Schema" / "librarian-upgrade-edges.json")
        manifest = load_json(resolve_relative(self.root, registry["installed_manifest"]))
        version = manifest.get("kit_version")
        if not isinstance(version, str) or not version:
            raise ProductUpdateError("installed kit manifest has no version")
        return version

    @staticmethod
    def _snapshot_records(state: Mapping[str, Any]) -> list[Dict[str, Any]]:
        records = state.get("vault_snapshots")
        if not isinstance(records, list):
            return []
        result = []
        for value in records:
            if not isinstance(value, dict):
                continue
            path = value.get("path")
            snapshot_id = value.get("snapshot_id")
            if not isinstance(path, str) or not isinstance(snapshot_id, str):
                continue
            candidate = Path(path).expanduser()
            result.append(
                {
                    **value,
                    "available": candidate.is_file() and not candidate.is_symlink(),
                }
            )
        return result

    def _record_snapshot(self, snapshot: Mapping[str, Any]) -> None:
        state = self._state()
        records = [
            item
            for item in self._snapshot_records(state)
            if item.get("snapshot_id") != snapshot.get("snapshot_id")
        ]
        stored = dict(snapshot)
        stored.pop("available", None)
        persisted = []
        for record in records:
            clean = dict(record)
            clean.pop("available", None)
            persisted.append(clean)
        state["vault_snapshots"] = [stored, *persisted][:20]
        self._write_state(state)

    def _saved_offer(self) -> "ReleaseOffer":
        value = read_json(resolve_relative(self.root, OFFER_FILE))
        if not value:
            raise ProductUpdateError("check for updates before authorizing")
        if self.client is None:
            _prepare_verified_delivery_runtime(self.root)
        return _offer_from_document(value)

    def _hold_matches(self, offer: "ReleaseOffer") -> bool:
        hold = self._state().get("hold") or {}
        return bool(
            hold.get("package_sha256") == offer.package_sha256
            and hold.get("version") == offer.version
        )

    def status(self) -> Dict[str, Any]:
        state = self._state()
        session = read_json(resolve_relative(self.root, SESSION_FILE))
        offer = read_json(resolve_relative(self.root, OFFER_FILE))
        staged = read_json(resolve_relative(self.root, STAGED_FILE))
        if session.get("phase") in {
            "authorization_pending", "authorizing", "downloading_and_verifying"
        } and self._authorization is None:
            session = {
                **session,
                "phase": "reauthorization_required",
                "message": "Authorization was interrupted; start it again. No grant was stored.",
            }
        upgrade_id = session.get("upgrade_id")
        if session.get("phase") == "review_pending" and isinstance(upgrade_id, str):
            migration = migration_status(self.root, upgrade_id)
            if migration.get("status") == "ready_to_install":
                session = {**session, "phase": "ready_to_install"}
        installed_version = self._installed_version()
        return {
            "schema_version": 1,
            "product_id": self.config.product_id,
            "channel_id": self.config.channel_id,
            "installed_version": installed_version,
            "runtime_restart_needed": installed_version != KIT_VERSION,
            "accepted_sequence": int(state.get("accepted_sequence") or 0),
            "hold": state.get("hold"),
            "offer": (
                {
                    key: offer.get(key)
                    for key in (
                        "version",
                        "sequence",
                        "package_sha256",
                        "signing_key_id",
                    )
                }
                if offer
                else None
            ),
            "staged": (
                {
                    key: staged.get(key)
                    for key in (
                        "version",
                        "sequence",
                        "package_sha256",
                        "manifest_sha256",
                        "verified_at",
                        "delivery_source",
                    )
                }
                if staged
                else None
            ),
            "session": session or {"phase": "idle"},
            "last_install": state.get("last_install"),
            "last_rollback": state.get("last_rollback"),
            "vault_snapshots": self._snapshot_records(state),
            "default_snapshot_directory": str(
                default_snapshot_directory(self.root)
            ),
            "configuration": {
                "channel_configured": bool(self.config.channel_url),
                "trusted_key_count": len(self.config.trusted_keys),
                "production_ready": self.config.production_ready,
                "release_bridge_commit": self.config.release_bridge_commit,
            },
        }

    def check(self, *, now: Optional[datetime] = None) -> Dict[str, Any]:
        if not self.config.channel_url:
            raise ProductUpdateError(
                "production channel URL is not configured; inject the approved release config"
            )
        if not self.config.trusted_keys:
            raise ProductUpdateError(
                "production signing key is not configured; no key was invented"
            )
        with self._lock, file_lock(self.root, "product-update"):
            state = self._state()
            client = self._release_client()
            from wanderloots_release_bridge.errors import ReleaseBridgeError
            try:
                offer = client.check(
                    self.config.channel_url,
                    product_id=self.config.product_id,
                    channel_id=self.config.channel_id,
                    installed_version=self._installed_version(),
                    bootstrap_version=self.config.bootstrap_version,
                    minimum_sequence=int(state.get("accepted_sequence") or 0),
                    now=now,
                )
            except ReleaseBridgeError as exc:
                self._write_session(phase="error", error=str(exc))
                raise ProductUpdateError(str(exc)) from exc
            if isinstance(offer, UpToDateRelease):
                sequence = offer.sequence
                state["accepted_sequence"] = max(
                    int(state.get("accepted_sequence") or 0), sequence
                )
                self._write_state(state)
                resolve_relative(self.root, OFFER_FILE).unlink(missing_ok=True)
                self._write_session(
                    phase="up_to_date",
                    target_version=self._installed_version(),
                    package_sha256=None,
                    error=None,
                )
                return {"held": False, "offer": None, "up_to_date": True}
            if offer.product_id != self.config.product_id or offer.channel_id != self.config.channel_id:
                raise ProductUpdateError("verified offer crossed the configured product boundary")
            atomic_write_json(resolve_relative(self.root, OFFER_FILE), _offer_document(offer))
            state["accepted_sequence"] = max(
                int(state.get("accepted_sequence") or 0), offer.sequence
            )
            self._write_state(state)
            held = self._hold_matches(offer)
            self._write_session(
                phase="held" if held else "update_available",
                target_version=offer.version,
                package_sha256=offer.package_sha256,
                error=None,
            )
            return {"held": held, "offer": self.status()["offer"]}

    def begin_authorization(self) -> Dict[str, Any]:
        with self._lock:
            offer = self._saved_offer()
            if self._hold_matches(offer):
                raise ProductUpdateError(
                    "this release is on hold after rollback; resume updates explicitly first"
                )
            client = self._release_client()
            from wanderloots_release_bridge.errors import ReleaseBridgeError
            verifier = client.new_verifier()
            try:
                session = client.start_authorization(offer, verifier)
            except ReleaseBridgeError as exc:
                self._write_session(phase="error", error=str(exc))
                raise ProductUpdateError(str(exc)) from exc
            self._authorization = (offer, verifier, session)
            # Public browser metadata is safe to persist. Poll token and verifier
            # remain process-local and disappear on restart.
            self._write_session(
                phase="authorization_pending",
                authorization_id=session.authorization_id,
                browser_url=session.browser_url,
                expires_at=session.expires_at,
                error=None,
            )
            return {
                "authorization_id": session.authorization_id,
                "browser_url": session.browser_url,
                "expires_at": session.expires_at,
            }

    def finish_authorization_and_stage(
        self,
        *,
        open_browser: bool = False,
        now: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            if self._authorization is None:
                raise ProductUpdateError(
                    "authorization is not active; start it again because no grant is stored"
                )
            offer, verifier, session = self._authorization
            client = self._release_client()
            from wanderloots_release_bridge.errors import ReleaseBridgeError
            self._write_session(phase="authorizing", error=None)
            try:
                grant = client.wait_for_grant(
                    session,
                    verifier,
                    open_browser=open_browser,
                )
                self._write_session(phase="downloading_and_verifying")
                delivery = client.deliver(
                    offer,
                    grant,
                    stage_parent=resolve_relative(
                        self.root, f"{RUNTIME_PRODUCT_UPDATE_DIR}/stages"
                    ),
                    now=now,
                )
            except ReleaseBridgeError as exc:
                self._authorization = None
                self._write_session(phase="error", error=str(exc))
                raise ProductUpdateError(str(exc)) from exc
            self._authorization = None
            package = delivery.package
            return self._record_staged_package(
                package,
                offer,
                delivery_source="patreon",
                acknowledged=delivery.acknowledged,
                acknowledgement_error=delivery.acknowledgement_error,
            )

    def _record_staged_package(
        self,
        package: "VerifiedStagedPackage",
        offer: "ReleaseOffer",
        *,
        delivery_source: str,
        acknowledged: Optional[bool],
        acknowledgement_error: Optional[str],
    ) -> Dict[str, Any]:
        if (
            package.product_id != self.config.product_id
            or package.channel_id != self.config.channel_id
        ):
            raise ProductUpdateError(
                "staged package crossed the configured product boundary"
            )
        if (
            package.version != offer.version
            or package.package_sha256 != offer.package_sha256
        ):
            raise ProductUpdateError("staged package does not match the checked offer")
        staged = _package_summary(package, offer.sequence)
        staged.update(
            {
                "delivery_source": delivery_source,
                "acknowledged": acknowledged,
                "acknowledgement_error": acknowledgement_error,
            }
        )
        atomic_write_json(resolve_relative(self.root, STAGED_FILE), staged)
        self._write_session(
            phase="verified_staged",
            target_version=package.version,
            package_sha256=package.package_sha256,
            authorization_id=None,
            browser_url=None,
            expires_at=None,
            error=None,
        )
        return {
            "package": self.status()["staged"],
            "acknowledged": acknowledged,
            "delivery_source": delivery_source,
        }

    def stage_local_package(
        self,
        package_path: Path,
        *,
        now: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Verify a member-selected ZIP against the checked signed channel."""

        with self._lock:
            offer = self._saved_offer()
            if self._hold_matches(offer):
                raise ProductUpdateError(
                    "this release is on hold after rollback; resume updates explicitly first"
                )
            _prepare_verified_delivery_runtime(self.root)
            try:
                from wanderloots_release_bridge.archive import stage_verified_package
                from wanderloots_release_bridge.errors import ReleaseBridgeError

                self._write_session(phase="verifying_selected_package", error=None)
                package = stage_verified_package(
                    Path(package_path),
                    offer,
                    trusted_keys=self.config.trusted_keys,
                    stage_parent=resolve_relative(
                        self.root, f"{RUNTIME_PRODUCT_UPDATE_DIR}/stages"
                    ),
                    now=now,
                )
            except ReleaseBridgeError as exc:
                self._write_session(phase="error", error=str(exc))
                raise ProductUpdateError(str(exc)) from exc
            return self._record_staged_package(
                package,
                offer,
                delivery_source="selected_file",
                acknowledged=None,
                acknowledgement_error=None,
            )

    def cancel_authorization(self) -> Dict[str, Any]:
        """Forget the process-local authorization without retaining a grant."""
        with self._lock:
            was_active = self._authorization is not None
            self._authorization = None
            self._write_session(
                phase="authorization_cancelled",
                authorization_id=None,
                browser_url=None,
                expires_at=None,
                error=None,
            )
            return {"cancelled": was_active}

    def authorize_and_stage(self, *, now: Optional[datetime] = None) -> Dict[str, Any]:
        authorization = self.begin_authorization()
        staged = self.finish_authorization_and_stage(open_browser=True, now=now)
        return {"authorization": authorization, **staged}

    def _staged_package(self) -> tuple["VerifiedStagedPackage", Dict[str, Any]]:
        if self.client is None:
            _prepare_verified_delivery_runtime(self.root)
        try:
            from wanderloots_release_bridge.models import (
                UpgradeEdge,
                VerifiedStagedPackage,
            )
        except ModuleNotFoundError as exc:
            raise ProductUpdateError(_verified_delivery_unavailable()) from exc
        value = read_json(resolve_relative(self.root, STAGED_FILE))
        if not value:
            raise ProductUpdateError("no verified staged package is available")
        try:
            stage_root = Path(value["staging_root"]).resolve()
            runtime_root = resolve_relative(self.root, RUNTIME_PRODUCT_UPDATE_DIR).resolve()
            stage_root.relative_to(runtime_root)
            payload_root = stage_root / "payload"
            evidence_path = stage_root / "verified-staged-package.json"
            package = VerifiedStagedPackage(
                product_id=value["product_id"],
                channel_id=value["channel_id"],
                version=value["version"],
                package_sha256=value["package_sha256"],
                manifest_sha256=value["manifest_sha256"],
                signing_key_id=value["signing_key_id"],
                upgrade_edges=tuple(
                    UpgradeEdge(item["from_version"], item["to_version"])
                    for item in value["upgrade_edges"]
                ),
                staging_root=stage_root,
                payload_root=payload_root,
                evidence_path=evidence_path,
                verified_at=value["verified_at"],
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ProductUpdateError("saved staged-package evidence is invalid") from exc
        if not evidence_path.is_file():
            raise ProductUpdateError("verified staged-package evidence is missing")
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        if evidence != package.evidence():
            raise ProductUpdateError("verified staged-package evidence changed")
        if _payload_tree_sha256(payload_root) != value.get("payload_tree_sha256"):
            raise ProductUpdateError("verified staged payload changed after verification")
        return package, value

    def _validate_handoff(
        self,
        package: "VerifiedStagedPackage",
        plan: Dict[str, Any],
    ) -> None:
        if package.product_id != self.config.product_id:
            raise ProductUpdateError("verified package product is not Agentic Librarian")
        if package.channel_id != self.config.channel_id:
            raise ProductUpdateError("verified package is not from the stable channel")
        installed = self._installed_version()
        if plan["from_version"] != installed or plan["to_version"] != package.version:
            raise ProductUpdateError("verified package and updater versions do not match")
        if not any(
            edge.from_version == installed and edge.to_version == package.version
            for edge in package.upgrade_edges
        ):
            raise ProductUpdateError("verified package lacks the exact installed upgrade edge")
        source_manifest = load_json(resolve_relative(package.payload_root, plan["from_manifest"]))
        installed_registry = load_json(self.root / "Schema" / "librarian-upgrade-edges.json")
        installed_manifest = load_json(
            resolve_relative(self.root, installed_registry["installed_manifest"])
        )
        if content_sha256(source_manifest) != content_sha256(installed_manifest):
            raise ProductUpdateError(
                "installed manifest does not match the verified package baseline"
            )
        unsafe = [
            item["path"]
            for item in plan["operations"]
            if item.get("action") in {"add", "replace", "review"}
            and item.get("classification") != "kit_owned"
        ]
        if unsafe:
            raise ProductUpdateError(
                "remote update attempted to plan non-kit-owned paths: "
                + ", ".join(sorted(unsafe))
            )

    def preview(self) -> Dict[str, Any]:
        with self._lock, file_lock(self.root, "product-update"):
            package, staged = self._staged_package()
            try:
                plan = plan_upgrade(self.root, package.payload_root)
                self._validate_handoff(package, plan)
                prepared = prepare_upgrade_review(
                    self.root,
                    package.payload_root,
                    plan,
                    package_evidence={
                        key: staged.get(key)
                        for key in (
                            "product_id",
                            "channel_id",
                            "version",
                            "sequence",
                            "package_sha256",
                            "manifest_sha256",
                            "signing_key_id",
                            "verified_at",
                            "payload_tree_sha256",
                        )
                    },
                )
            except (
                UpgradeError,
                TransactionError,
                GitCheckpointError,
                OSError,
                ValueError,
            ) as exc:
                self._write_session(phase="error", error=str(exc))
                raise ProductUpdateError(str(exc)) from exc
            phase = "review_pending" if prepared["cases"] else "ready_to_install"
            self._write_session(
                phase=phase,
                upgrade_id=plan["upgrade_id"],
                frozen_plan_sha256=prepared["plan"]["frozen_plan_sha256"],
                collision_count=len(prepared["cases"]),
                retired_assets=plan.get("retired_assets"),
                error=None,
            )
            return prepared

    def install(
        self,
        *,
        create_snapshot: bool = True,
        snapshot_directory: Optional[Path] = None,
        fail_after_phase: Optional[str] = None,
    ) -> Dict[str, Any]:
        with self._lock, file_lock(self.root, "product-update"):
            package, staged = self._staged_package()
            session = read_json(resolve_relative(self.root, SESSION_FILE))
            upgrade_id = session.get("upgrade_id")
            if not isinstance(upgrade_id, str) or not upgrade_id:
                raise ProductUpdateError("preview the verified package before installing")
            frozen = read_json(upgrade_manifest_root(self.root, upgrade_id) / "manifest.json")
            if not frozen:
                raise ProductUpdateError("frozen upgrade plan is missing")
            snapshot = None
            if create_snapshot:
                self._write_session(phase="creating_vault_snapshot", error=None)
                try:
                    snapshot = create_vault_snapshot(
                        self.root,
                        source_version=frozen["from_version"],
                        target_version=frozen["to_version"],
                        snapshot_directory=snapshot_directory,
                    )
                except (KeyError, VaultSnapshotError) as exc:
                    self._write_session(
                        phase="ready_to_install",
                        error="vault snapshot failed before install: " + str(exc),
                    )
                    raise ProductUpdateError(
                        "vault snapshot failed before install: " + str(exc)
                    ) from exc
                self._record_snapshot(snapshot)
            self._write_session(phase="installing", error=None)
            try:
                result = install_prepared_upgrade(
                    self.root,
                    package.payload_root,
                    frozen,
                    fail_after_phase=fail_after_phase,
                )
            except InjectedCrash:
                # Test-only crash injection models process loss; leave the
                # transaction recoverable instead of recording a normal error.
                raise
            except (
                UpgradeError,
                TransactionError,
                GitCheckpointError,
                OSError,
                ValueError,
            ) as exc:
                self._write_session(phase="error", error=str(exc))
                raise ProductUpdateError(str(exc)) from exc
            receipt = result["receipt"]
            state = self._state()
            state["last_install"] = {
                "upgrade_id": upgrade_id,
                "receipt_id": receipt["receipt_id"],
                "from_version": frozen["from_version"],
                "to_version": frozen["to_version"],
                "version": staged["version"],
                "sequence": staged["sequence"],
                "package_sha256": staged["package_sha256"],
                "staging_root": staged["staging_root"],
                "installed_at": utc_now(),
                "vault_snapshot": (
                    {
                        key: snapshot[key]
                        for key in ("snapshot_id", "path", "archive_sha256")
                    }
                    if snapshot
                    else None
                ),
            }
            state["hold"] = None
            self._write_state(state)
            self._write_session(phase="installed", error=None)
            return {
                **result,
                "vault_snapshot": snapshot
                or {
                    "created": False,
                    "reason": "explicitly skipped",
                },
            }

    def restore_snapshot(
        self,
        *,
        snapshot_id: Optional[str] = None,
        snapshot_path: Optional[Path] = None,
        destination: Optional[Path] = None,
    ) -> Dict[str, Any]:
        if bool(snapshot_id) == bool(snapshot_path):
            raise ProductUpdateError(
                "choose exactly one recorded snapshot ID or explicit snapshot path"
            )
        with self._lock, file_lock(self.root, "product-update"):
            expected = None
            selected_path = snapshot_path
            if snapshot_id:
                record = next(
                    (
                        item
                        for item in self._snapshot_records(self._state())
                        if item.get("snapshot_id") == snapshot_id
                    ),
                    None,
                )
                if record is None:
                    raise ProductUpdateError("recorded vault snapshot was not found")
                if not record.get("available"):
                    raise ProductUpdateError(
                        "recorded vault snapshot is no longer available"
                    )
                selected_path = Path(record["path"])
                expected = record.get("archive_sha256")
            if selected_path is None:
                raise ProductUpdateError("vault snapshot path is missing")
            try:
                return restore_vault_snapshot(
                    self.root,
                    selected_path,
                    destination=destination,
                    expected_archive_sha256=expected,
                )
            except VaultSnapshotError as exc:
                raise ProductUpdateError(str(exc)) from exc

    def snapshots(self) -> Dict[str, Any]:
        status = self.status()
        return {
            "default_snapshot_directory": status["default_snapshot_directory"],
            "vault_snapshots": status["vault_snapshots"],
        }

    def rollback(self) -> Dict[str, Any]:
        with self._lock, file_lock(self.root, "product-update"):
            state = self._state()
            installed = state.get("last_install") or {}
            upgrade_id = installed.get("upgrade_id")
            stage_root = installed.get("staging_root")
            if not isinstance(upgrade_id, str) or not isinstance(stage_root, str):
                raise ProductUpdateError("no receipt-backed product update is available to roll back")
            payload_root = Path(stage_root).resolve() / "payload"
            runtime_root = resolve_relative(self.root, RUNTIME_PRODUCT_UPDATE_DIR).resolve()
            try:
                payload_root.relative_to(runtime_root)
            except ValueError as exc:
                raise ProductUpdateError("rollback package escaped product-update runtime") from exc
            try:
                result = rollback_upgrade(self.root, payload_root, upgrade_id)
            except UpgradeError as exc:
                raise ProductUpdateError(str(exc)) from exc
            hold = {
                "version": installed["version"],
                "sequence": installed["sequence"],
                "package_sha256": installed["package_sha256"],
                "reason": "receipt-backed rollback",
                "held_at": utc_now(),
            }
            state["hold"] = hold
            state["last_rollback"] = {
                "upgrade_id": upgrade_id,
                "receipt_id": result["receipt"]["receipt_id"],
                "rolled_back_at": utc_now(),
            }
            self._write_state(state)
            self._write_session(phase="rolled_back_and_held", error=None)
            return {**result, "hold": hold}

    def resume(self) -> Dict[str, Any]:
        with self._lock, file_lock(self.root, "product-update"):
            state = self._state()
            previous = state.get("hold")
            state["hold"] = None
            self._write_state(state)
            self._write_session(phase="idle", error=None)
            return {"resumed": previous is not None, "previous_hold": previous}
