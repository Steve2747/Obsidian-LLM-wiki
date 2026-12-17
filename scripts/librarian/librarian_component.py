from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

from wanderloots_expansions import DispatchError, ExpansionAPI, HermesProfileAdapter
from wanderloots_expansions.models import VerifiedStagedPackageLike
from wanderloots_expansions.adapters import resolve_hermes_root
from wanderloots_expansions.kernel import _safe_error


COMPONENT_ID = "wanderloots.hermes.librarian"
COMPONENT_CONFIG = "Schema/librarian-component.json"
CURRENT_MANIFEST = "Schema/kit-manifests/v2.json"
SOURCE_RECORD = "bundled-components/librarian/1.0.0/SOURCE.json"


class LibrarianComponentError(RuntimeError):
    pass


class LibrarianComponentOperationError(LibrarianComponentError):
    """Preserve the coordinator's truthful compensation result for callers."""

    def __init__(self, message: str, result: Any = None, *, failure_result: Any = None,
                 failure_receipt_ref: Optional[str] = None) -> None:
        super().__init__(message)
        self.result = result
        self.failure_result = failure_result
        self.failure_receipt_ref = failure_receipt_ref

    def to_dict(self) -> dict[str, Any]:
        output: dict[str, Any] = {"error": str(self)}
        if self.result is not None:
            output["operation_result"] = {
                "operation": self.result.operation,
                "status": self.result.status,
                "plan_id": self.result.plan_id,
                "checks": list(self.result.checks),
                "receipt_ref": self.result.receipt_ref,
                "recovery_ref": self.result.recovery_ref,
                "errors": list(self.result.errors),
            }
            output["compensation_result"] = output["operation_result"]
        if self.failure_result is not None:
            output["failure_result"] = {
                "operation": self.failure_result.operation, "status": self.failure_result.status,
                "plan_id": self.failure_result.plan_id, "checks": list(self.failure_result.checks),
                "errors": list(self.failure_result.errors), "recovery_ref": self.failure_result.recovery_ref,
            }
            output["failure_receipt_ref"] = self.failure_receipt_ref
            output["next_step"] = (
                "Inspect the failed checks and diagnostic receipt, correct the native Hermes setup, then preview the same action again."
                if self.result is not None and self.result.succeeded() and self.failure_receipt_ref
                else "Keep the recovery evidence. This operation needs explicit recovery before another installation."
            )
        return output


def _json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LibrarianComponentError(f"cannot read component metadata: {path}") from exc
    if not isinstance(value, dict):
        raise LibrarianComponentError(f"component metadata must be an object: {path}")
    return value


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                digest.update(chunk)
    except OSError as exc:
        raise LibrarianComponentError(f"cannot read bundled component: {path}") from exc
    return digest.hexdigest()


def default_expansion_state_root() -> Path:
    override = os.environ.get("WANDERLOOTS_EXPANSION_STATE_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            return Path(base).resolve() / "Wanderloots" / "Agent Expansions"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Wanderloots" / "Agent Expansions"
    xdg_state = os.environ.get("XDG_STATE_HOME")
    base = Path(xdg_state).expanduser() if xdg_state else Path.home() / ".local" / "state"
    return base.resolve() / "wanderloots" / "agent-expansions"


def default_hermes_home() -> Path:
    return resolve_hermes_root()


class LibrarianComponentService:
    """Library-specific projection over the generic Expansion lifecycle."""

    def __init__(
        self,
        root: Path,
        *,
        hermes_home: Optional[Path] = None,
        hermes_command: Optional[str] = None,
        state_root: Optional[Path] = None,
    ) -> None:
        self.root = root.resolve()
        self.hermes_home = resolve_hermes_root(hermes_home)
        target_key = hashlib.sha256(str(self.hermes_home).encode("utf-8")).hexdigest()[:16]
        self.state_root = (state_root or default_expansion_state_root()).resolve() / "hermes" / target_key
        self.index_path = self.state_root / "installed-components.json"
        self.recovery_root = self.state_root / "recovery"
        self.materialization_parent = self.state_root / "materialized"
        self.hermes_command = hermes_command or os.environ.get("WANDERLOOTS_HERMES_COMMAND", "hermes")
        self.config_path = self.root / COMPONENT_CONFIG
        self.config = _json(self.config_path)
        if self.config.get("component_id") != COMPONENT_ID:
            raise LibrarianComponentError("Library component configuration has an unexpected identity")
        self.release_path = self._inside(self.config.get("bundled_release"), "bundled_release")
        self.release = _json(self.release_path)
        artifact_name = self.release.get("artifact", {}).get("filename")
        if not isinstance(artifact_name, str) or not artifact_name:
            raise LibrarianComponentError("Librarian release does not name its artifact")
        self.archive_path = self.release_path.parent / artifact_name
        self._verify_contract_and_bundle()
        adapter = HermesProfileAdapter(
            self.hermes_home,
            self.recovery_root,
            self.hermes_command,
        )
        self.api = ExpansionAPI(self.index_path, {adapter.name: adapter})

    def _inside(self, relative: Any, label: str) -> Path:
        if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
            raise LibrarianComponentError(f"{label} must be a safe Library-relative path")
        candidate = (self.root / relative).resolve(strict=True)
        if candidate != self.root and self.root not in candidate.parents:
            raise LibrarianComponentError(f"{label} escapes the Library root")
        return candidate

    def _verify_contract_and_bundle(self) -> None:
        policy = self.config.get("verified_package_policy")
        if (
            not isinstance(policy, dict)
            or set(policy) != {"product_id", "channel_id"}
            or any(not isinstance(value, str) or not value for value in policy.values())
        ):
            raise LibrarianComponentError("verified Librarian package policy is invalid")
        if self.config.get("update_channel") is not None:
            raise LibrarianComponentError(
                "Library 2.0.5 must not advertise an independent Librarian update channel"
            )
        self._verify_release_policy(self.release, expected_version=self.config.get("bundled_version"))
        actual = _sha256(self.archive_path)
        if self.release.get("artifact", {}).get("sha256") != actual:
            raise LibrarianComponentError("bundled Librarian archive does not match release metadata")

    def _verify_release_policy(
        self,
        release: dict[str, Any],
        *,
        expected_version: Optional[str] = None,
    ) -> None:
        if (
            release.get("component_id") != COMPONENT_ID
            or release.get("kind") != "hermes_profile"
            or (expected_version is not None and release.get("version") != expected_version)
            or release.get("target", {}).get("adapter") != "hermes_profile_v1"
            or release.get("target", {}).get("name") != "librarian"
        ):
            raise LibrarianComponentError("Librarian identity, kind, version, or target does not match Library policy")
        supported = self.config.get("supported_contracts", {})
        declared = release.get("compatibility", {}).get("contracts", {})
        if not isinstance(declared, dict) or set(declared) != set(supported):
            raise LibrarianComponentError("Librarian contract set does not match Library policy")
        for contract, version in declared.items():
            if version not in supported.get(contract, []):
                raise LibrarianComponentError(
                    f"unsupported Librarian {contract} contract: {version}"
                )

    @staticmethod
    def _manifest_entry(manifest: dict[str, Any], relative: str) -> Optional[dict[str, Any]]:
        entries = manifest.get("entries")
        if not isinstance(entries, list):
            raise LibrarianComponentError("installed kit manifest entries are invalid")
        matches = [
            item
            for item in entries
            if isinstance(item, dict) and item.get("path") == relative
        ]
        if len(matches) != 1:
            raise LibrarianComponentError(f"installed kit manifest does not pin exactly one {relative}")
        return matches[0]

    def _trust_evidence_ref(self) -> str:
        manifest_path = self.root / CURRENT_MANIFEST
        manifest = _json(manifest_path)
        required = {
            self.archive_path.relative_to(self.root).as_posix(): self.archive_path,
            self.release_path.relative_to(self.root).as_posix(): self.release_path,
            SOURCE_RECORD: self.root / SOURCE_RECORD,
            COMPONENT_CONFIG: self.config_path,
        }
        entries = {
            relative: self._manifest_entry(manifest, relative)
            for relative in required
        }
        finalized = manifest.get("finalized") is True
        source_commit = manifest.get("source_commit")
        if finalized:
            if (
                not isinstance(source_commit, str)
                or re.fullmatch(r"[a-f0-9]{7,64}", source_commit) is None
            ):
                raise LibrarianComponentError("finalized kit manifest lacks an immutable source commit")
            for relative, path in required.items():
                declared = entries[relative].get("sha256")
                if not isinstance(declared, str) or re.fullmatch(r"[a-f0-9]{64}", declared) is None:
                    raise LibrarianComponentError(f"finalized kit manifest lacks a digest for {relative}")
                if declared != _sha256(path):
                    raise LibrarianComponentError(f"finalized kit manifest evidence drifted: {relative}")
            return f"{manifest_path}#sha256={_sha256(manifest_path)}"

        if source_commit != "WORKTREE" or any(
            entry.get("sha256") is not None for entry in entries.values()
        ):
            raise LibrarianComponentError("unfinalized kit manifest has inconsistent trust metadata")
        source_path = self.root / SOURCE_RECORD
        source = _json(source_path)
        actual = _sha256(self.archive_path)
        if (
            source.get("component_id") == COMPONENT_ID
            and source.get("component_version") == self.release.get("version")
            and source.get("artifact_sha256") == actual
            and source.get("source_commit")
        ):
            return f"{source_path}#sha256={_sha256(source_path)}"
        raise LibrarianComponentError(
            "the bundled Librarian is not pinned by the installed kit manifest or source record"
        )

    @contextmanager
    def _bundled_component(self) -> Iterator[Any]:
        self.materialization_parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            prefix="librarian-",
            dir=self.materialization_parent,
        ) as temporary:
            component = self.api.resolve_bundled_archive(
                self.release_path,
                self.archive_path,
                Path(temporary),
                trust_evidence_ref=self._trust_evidence_ref(),
            )
            yield component

    def _connection_api(self, connection: dict | None) -> ExpansionAPI:
        if connection is None:
            return self.api
        if (not isinstance(connection, dict) or set(connection) != {"confirmed_root", "replace"}
                or type(connection["replace"]) is not bool or connection["confirmed_root"] != str(self.root)):
            raise LibrarianComponentError("Confirm this Studio's detected LLM Wiki root; arbitrary profile rebinding is not supported")
        from .locations import resolve_locations
        from .transactions import incomplete_transactions
        from .organization import pending_organization
        locations = resolve_locations(self.root)
        if locations.library_only:
            raise LibrarianComponentError("Profile connection requires the host-side Library view")
        if incomplete_transactions(self.root) or pending_organization(self.root):
            raise LibrarianComponentError("Recover interrupted Library work before connecting a profile")
        adapter = HermesProfileAdapter(self.hermes_home, self.recovery_root, self.hermes_command,
            library_connection_request={"root": str(self.root), "vault": str(locations.vault_root), "replace": connection["replace"]})
        return ExpansionAPI(self.index_path, {adapter.name: adapter})

    def relocation_context(self) -> dict[str, Any]:
        """Only the selected managed Librarian's declared path fields; never Default/auth."""
        from wanderloots_expansions.profile_connection import environment, digest
        target = self.hermes_home / "profiles/librarian"
        if not target.exists():
            return {"present": False}
        if target.is_symlink() or not target.is_dir():
            return {"present": True, "unverified": True}
        try:
            raw, values = environment(target / ".env")
            adapter = self.api.coordinator.adapters["hermes_profile_v1"]
            config = adapter._config_values(target, ("terminal.backend", "terminal.cwd", "terminal.docker_volumes", "skills.external_dirs"))
            if config.get('skills.external_dirs') is not None and (not isinstance(config['skills.external_dirs'],list) or not all(isinstance(v,str) for v in config['skills.external_dirs'])):
                return {'present':True,'unverified':True}
            return {"present": True, "root": values.get("LLM_WIKI_ROOT"), "bindings": values,
                    "vault": values.get("LLM_WIKI_VAULT_PATH") or values.get("OBSIDIAN_VAULT_PATH"),
                    "profile_environment_sha256": digest(raw), "profile_config_sha256": _sha256(target / "config.yaml"),
                    "backend": config.get("terminal.backend"), "cwd": config.get("terminal.cwd"),
                    "docker_mounts": bool(config.get("terminal.docker_volumes")),
                    "skill_paths": config.get("skills.external_dirs")}
        except (OSError, ValueError, RuntimeError):
            return {"present": True, "unverified": True}

    def connection_readiness(self, profile_healthy: bool = False) -> dict[str, Any]:
        from .locations import resolve_locations
        from wanderloots_expansions.profile_connection import environment, proof, SKILL
        locations = resolve_locations(self.root)
        output = {"outer_library": str(locations.vault_root), "llm_wiki_root": str(self.root),
                  "profile": "librarian", "profile_installed": profile_healthy,
                  "library_found": False, "root_resolved": False, "skill_available": False,
                  "model_configured": False, "model_configuration_state": "unknown", "model_access": "not_tested", "ready_for_walkthrough": False,
                  "message": "Confirm this Library location in the existing installation preview.",
                  "backend_access": "not_tested", "restart_required_after_connection": True}
        from .organization import OrganizationService
        output['readiness']=OrganizationService(self.root,profile_context=self.relocation_context).location_readiness()
        output['connection_state']=output['readiness']['status']
        target = self.hermes_home / "profiles/librarian"
        if not target.is_dir() or target.is_symlink():
            return output
        try:
            adapter = self.api.coordinator.adapters["hermes_profile_v1"]
            model = adapter._config_values(target, ("model.default", "model.provider"))
            output["model_configured"] = isinstance(model.get("model.default"), str) and bool(model["model.default"].strip())
            output['model_configuration_state']='configured' if output['model_configured'] else 'not_configured'
            _, values = environment(target / ".env")
            saved = values.get("LLM_WIKI_ROOT")
            output["connected_root"] = saved
            if not saved:
                output["message"] = "Profile files are installed; this LLM Wiki is not connected yet."
                return output
            if saved != str(self.root):
                output["message"] = "This profile is connected to a different or moved LLM Wiki. Keep that connection or explicitly review its replacement."
                return output
            proof(self.root, locations.vault_root)
            output["library_found"] = True
            adapter = self.api.coordinator.adapters["hermes_profile_v1"]
            # Ordinary native CLI only: no eval/inspect helper, provider request or backend execution.
            resolved = adapter._run_at_home(target, "config", "get", "LLM_WIKI_ROOT", "--json")
            output["root_resolved"] = resolved.returncode == 0 and json.loads(resolved.stdout) == str(self.root)
            listed = adapter._run_at_home(target, "skills", "list", "--enabled-only", "--source", "local")
            plain = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", listed.stdout)
            output["skill_available"] = listed.returncode == 0 and any(
                re.search(r"(?<![A-Za-z0-9_-])llm-wiki-librarian(?![A-Za-z0-9_-])",line) and re.search(r"\bexternal\b",line) and re.search(r"\benabled\b",line) for line in plain.splitlines())
            if output['connection_state'] not in {'blocked','needs_reconnect'} and (not output['root_resolved'] or not output['skill_available']):
                output['connection_state']='unknown' if resolved.returncode or listed.returncode else 'needs_reconnect'
            output["ready_for_walkthrough"] = bool(profile_healthy and output["root_resolved"] and output["skill_available"] and output["model_configured"] and output['connection_state']!='blocked')
            output["message"] = ("Library and Librarian skill resolve in the selected profile. Model is configured; provider/backend access has not been tested."
                if output["ready_for_walkthrough"] else "Profile installation, Library connection, skill discovery and model configuration are separate. "
                + ("Model is not configured. " if not output["model_configured"] else "")
                + ("Restart the selected profile and refresh; root/skill resolution still needs attention." if not output["root_resolved"] or not output["skill_available"] else "No model call was made."))
        except (OSError, ValueError, RuntimeError):
            # An additional unavailable readback cannot erase a known path
            # blocker or an already established reconnect requirement.
            if output['connection_state'] not in {'blocked','needs_reconnect'}:
                output['connection_state']='unknown'
            output['verification']={'status':'unavailable','scope':'selected profile readback'}
            if output['connection_state']=='blocked':
                blockers=[row for row in output['readiness']['checks'] if row['status']=='blocked']
                cwd=output['readiness'].get('profile',{}).get('cwd',{})
                if cwd.get('status')=='blocked':blockers.append({'consumer':'Selected profile cwd',**cwd})
                reasons='; '.join(str(row.get('path') or row.get('relative_path') or row.get('configured') or row['consumer'])+': '+row.get('reason','blocked') for row in blockers)
                output['message']=('Blocked: '+reasons+'. ' if reasons else 'Known path checks remain blocked. ')+"Additional profile verification is unavailable. Resolve the listed blockers and refresh."
            elif output['connection_state']=='needs_reconnect':
                output['message']="The selected profile still needs an explicitly reviewed reconnect. Additional profile verification is unavailable; reopen the confirmed Library and preview its connection again."
            else:
                output["message"] = "Connection verification is unavailable. Reopen the confirmed Library and preview its connection again."
        return output

    def status(self) -> dict[str, Any]:
        payload = self.api.status((self.release_path,))
        roster = payload.get("roster", [])
        lifecycle = roster[0].get("status") if roster else None
        healthy = bool(lifecycle == "installed" and roster[0].get("health_status") == "healthy")
        connection = self.connection_readiness(healthy)
        if healthy and roster:
            roster[0]["allowed_actions"] = list(dict.fromkeys([*roster[0].get("allowed_actions", []), "connect"]))
        return {
            "schema_version": "1.0.0",
            "summary": (
                "Librarian is installed and healthy."
                if lifecycle == "installed" and roster[0].get("health_status") == "healthy"
                else (
                    "An existing Librarian can be adopted after an exact review."
                    if lifecycle == "unmanaged_collision"
                    else "One Librarian profile is available for this Library."
                )
            ),
            "components": roster,
            "connection": connection,
            "hermes_runtime": {
                "command": _safe_error(self.hermes_command),
                "data_root": _safe_error(str(self.hermes_home)),
            },
            "installed": payload.get("components", {}),
            "holds": payload.get("holds", {}),
            "pending_operations": payload.get("pending_operations", {}),
            "failed_operations": payload.get("failed_operations", {}),
            "state_root": str(self.state_root),
        }

    def preview(self, component_id: str, requested_action: str, *, connection: dict | None = None) -> dict[str, Any]:
        self._require_component(component_id)
        if requested_action not in {"install", "update", "repair", "adopt", "connect"}:
            raise LibrarianComponentError(f"unsupported Librarian action: {requested_action}")
        api = self._connection_api(connection)
        if requested_action == "connect" and connection is None:
            raise LibrarianComponentError("Connecting requires an explicitly confirmed Library location")
        if requested_action == "adopt" and connection is not None:
            raise LibrarianComponentError("Adopt the existing profile first, then review its Library connection")
        with self._bundled_component() as component:
            plan = (api.coordinator.preview_adoption(component) if requested_action == "adopt" else api.coordinator.preview(component))
            expected = "update" if plan.action == "upgrade" else plan.action
            if requested_action != expected and not (
                requested_action in {"repair", "connect"} and plan.action in ({"repair", "no_change"} if requested_action == "connect" else {"no_change"})
            ):
                raise LibrarianComponentError(
                    f"requested {requested_action} but the current exact plan is {expected}"
                )
            output = plan.to_dict()
        if plan.action == "install":
            output["recovery_summary"] = (
                "Hermes will install one managed Librarian profile. Rollback removes only distribution-owned files; user files remain. "
                "The Default profile is outside this plan."
            )
        elif plan.action in {"upgrade", "repair"}:
            output["recovery_summary"] = (
                f"Hermes will {plan.action} the managed Librarian and snapshot the replaced files first. "
                "Supported personal model, provider, Docker and display preferences are preserved in the reviewed configuration. "
                "Credentials, memories and user-owned local state remain outside the replacement set."
            )
        elif plan.action == "adopt":
            output["recovery_summary"] = (
                "Hermes will snapshot the existing Librarian files that become distribution-owned, "
                "preserve approved personal configuration and all user-owned state, then verify the adopted profile. "
                "Rollback restores the exact former unmanaged files; the Default profile is outside this plan."
            )
        else:
            output["recovery_summary"] = (
                "The exact Librarian artifact is already installed; this plan changes nothing."
            )
        if connection is not None:
            from .locations import resolve_locations
            locations = resolve_locations(self.root)
            output["location_confirmation"] = {"outer_library": str(locations.vault_root), "llm_wiki_root": str(self.root),
                "profile": "librarian", "replace": connection["replace"], "restart_required": True,
                "message": "Confirm the outer Library and inner LLM Wiki. Move/rename first or cancel without installing; reopen Studio after a move and review a fresh plan."}
            output["connection_request"] = connection
            current=self.relocation_context()
            binding=output['adapter_context']['library_connection']
            config=output['adapter_context']['connection_config_values']
            output['connection_effects']=[{'field':key,'before':(current.get('bindings') or {}).get(key),'after':value}
                for key,value in binding['values'].items()]
            output['connection_effects'] += [{'field':key,'before':current.get(old),'after':config.get(key)}
                for key,old in [('skills.external_dirs','skill_paths'),('terminal.cwd','cwd')]]
            output['connection_recheck']='After explicit apply, refresh the read-only connection check. Restart the selected profile before its next job; no model request is made.'
        return output

    def apply(
        self,
        component_id: str,
        consent_plan_id: str,
        *,
        requested_action: Optional[str] = None,
        connection: dict | None = None,
    ) -> dict[str, Any]:
        self._require_component(component_id)
        api = self._connection_api(connection)
        if requested_action == "connect" and connection is None:
            raise LibrarianComponentError("Connecting requires an explicitly confirmed Library location")
        with self._bundled_component() as component:
            plan = (api.coordinator.preview_adoption(component) if requested_action == "adopt" else api.coordinator.preview(component))
            expected = "update" if plan.action == "upgrade" else plan.action
            if requested_action is not None and requested_action != expected and not (
                requested_action in {"repair", "connect"} and plan.action in ({"repair", "no_change"} if requested_action == "connect" else {"no_change"})
            ):
                raise LibrarianComponentError(
                    f"requested {requested_action} but the current exact plan is {expected}"
                )
            try:
                result = api.coordinator.dispatch(
                    plan,
                    consent_token=consent_plan_id,
                )
            except DispatchError as exc:
                raise LibrarianComponentOperationError(str(exc), exc.result,
                    failure_result=exc.failure_result, failure_receipt_ref=exc.failure_receipt_ref) from exc
            output = result.to_dict(component, plan.target_reference, plan.changes)
        output["message"] = (
            "Librarian was already current."
            if result.status == "no_change"
            else (
                "Existing Librarian was adopted by Hermes, preserved, and passed health checks."
                if plan.action == "adopt"
                else "Librarian was installed by Hermes and passed health checks."
            )
        )
        return output

    def preview_verified_package(
        self,
        package: VerifiedStagedPackageLike,
        *,
        offer_relative: str = "offer.json",
    ) -> dict[str, Any]:
        package = self._verified_component_package(package)
        plan = self.api.preview_package(package, COMPONENT_ID, offer_relative)
        self._verify_resolved_component(plan.component, package)
        return plan.to_dict()

    def apply_verified_package(
        self,
        package: VerifiedStagedPackageLike,
        consent_plan_id: str,
        *,
        offer_relative: str = "offer.json",
    ) -> dict[str, Any]:
        package = self._verified_component_package(package)
        plan = self.api.preview_package(package, COMPONENT_ID, offer_relative)
        self._verify_resolved_component(plan.component, package)
        if plan.plan_id != consent_plan_id:
            raise LibrarianComponentError("verified Librarian package changed after preview")
        result = self.api.dispatch_package(
            package,
            COMPONENT_ID,
            consent_plan_id,
            offer_relative,
        )
        return {
            "operation": result.operation,
            "status": result.status,
            "plan_id": result.plan_id,
            "checks": list(result.checks),
            "receipt_ref": result.receipt_ref,
            "recovery_ref": result.recovery_ref,
            "errors": list(result.errors),
        }

    def _verified_component_package(
        self, package: VerifiedStagedPackageLike
    ) -> VerifiedStagedPackageLike:
        try:
            from wanderloots_release_bridge.models import VerifiedStagedPackage
        except ModuleNotFoundError as exc:
            raise LibrarianComponentError("verified-delivery runtime is unavailable") from exc
        if not isinstance(package, VerifiedStagedPackage):
            raise LibrarianComponentError("Librarian updates require a live verified Release Bridge package")
        policy = self.config.get("verified_package_policy", {})
        if package.product_id != policy.get("product_id"):
            raise LibrarianComponentError("verified package is not the configured Expansion product")
        if package.channel_id != policy.get("channel_id"):
            raise LibrarianComponentError("verified package is not from the configured Expansion channel")
        return package

    def _verify_resolved_component(
        self,
        component: Any,
        package: VerifiedStagedPackageLike,
    ) -> None:
        release = _json(component.release_path)
        self._verify_release_policy(release)
        if (
            component.component_id != COMPONENT_ID
            or component.kind != "hermes_profile"
            or component.adapter != "hermes_profile_v1"
            or component.target_name != "librarian"
            or component.version != release.get("version")
            or component.sha256 != release.get("artifact", {}).get("sha256")
        ):
            raise LibrarianComponentError("resolved Librarian package does not match Library policy")
        previous = self.api.index.get(COMPONENT_ID)
        if previous is not None:
            edges = {
                (getattr(edge, "from_version", None), getattr(edge, "to_version", None))
                for edge in package.upgrade_edges
            }
            expected = (previous.get("version"), component.version)
            if expected not in edges:
                raise LibrarianComponentError(
                    "verified package lacks the exact installed Librarian upgrade edge"
                )

    def preview_rollback(self, component_id: str) -> dict[str, Any]:
        self._require_component(component_id)
        output = self.api.preview_rollback(component_id)
        output["changes"] = [
            {
                "action": "restore" if output.get("recovery_ref") else "remove",
                "path": output.get("target", {}).get("reference", "librarian"),
            }
        ]
        output["recovery_summary"] = (
            "Hermes will restore the digest-bound managed backup."
            if output.get("recovery_ref")
            else "Hermes will remove only the freshly installed managed Librarian profile."
        )
        return output

    def preview_recovery(self, component_id: str) -> dict[str, Any]:
        self._require_component(component_id)
        with self._bundled_component() as component:
            output = self.api.coordinator.preview_recovery(component).to_dict()
        output["recovery_summary"] = (
            "Preserve the exact current managed files in a digest-bound snapshot, then restore the original operation state. User-owned files stay in place."
        )
        return output

    def recover(self, component_id: str, consent_plan_id: str) -> dict[str, Any]:
        self._require_component(component_id)
        try:
            with self._bundled_component() as component:
                result = self.api.coordinator.recover(component, consent_token=consent_plan_id)
        except DispatchError as exc:
            raise LibrarianComponentOperationError(str(exc), exc.result,
                failure_result=exc.failure_result, failure_receipt_ref=exc.failure_receipt_ref) from exc
        return {"operation": result.operation, "status": result.status, "plan_id": result.plan_id,
            "checks": list(result.checks), "errors": list(result.errors),
            "receipt_ref": result.receipt_ref, "recovery_ref": result.recovery_ref,
            "message": "Librarian recovery completed." if result.succeeded() else "Librarian recovery remains held; keep the original evidence."}

    def rollback(self, component_id: str, consent_plan_id: str) -> dict[str, Any]:
        self._require_component(component_id)
        try:
            with self._bundled_component() as component:
                installed = self.api.index.get(component_id) or {}
                reviewed = component if not installed or (installed.get("version"), installed.get("sha256")) == (component.version, component.sha256) else None
                result = self.api.coordinator.rollback(component_id, consent_token=consent_plan_id,
                    component=reviewed)
        except DispatchError as exc:
            raise LibrarianComponentOperationError(str(exc), exc.result,
                failure_result=exc.failure_result, failure_receipt_ref=exc.failure_receipt_ref) from exc
        return {
            "operation": result.operation,
            "status": result.status,
            "plan_id": result.plan_id,
            "checks": list(result.checks),
            "receipt_ref": result.receipt_ref,
            "recovery_ref": result.recovery_ref,
            "errors": list(result.errors),
            "message": (
                "Librarian rollback completed through Hermes."
                if result.succeeded()
                else "Librarian rollback needs manual repair; no success was claimed."
            ),
        }

    @staticmethod
    def _require_component(component_id: str) -> None:
        if component_id != COMPONENT_ID:
            raise LibrarianComponentError(f"unknown Library component: {component_id}")
