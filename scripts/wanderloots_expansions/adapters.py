from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any, Iterator

from .digests import sha256_file, sha256_tree
from .kernel import make_plan, _safe_error
from .models import AdapterResult, InstallPlan, ResolvedComponent


def resolve_hermes_root(home: Path | None = None) -> Path:
    """Match native Hermes root selection without importing an installed agent.

    HERMES_HOME may name an active profile; profile lifecycle commands operate
    on its root. Windows uses LOCALAPPDATA, rather than the POSIX default.
    """
    suffix = os.environ.get("HERMES_DATA_DIR_SUFFIX", "")
    native = (
        Path(os.environ.get("LOCALAPPDATA", "").strip() or (Path.home() / "AppData" / "Local")) / ("hermes" + suffix)
        if sys.platform == "win32" else Path.home() / (".hermes" + suffix)
    ).resolve()
    selected = str(home) if home is not None else os.environ.get("HERMES_HOME", "").strip()
    if not selected:
        return native
    expanded = Path(os.path.expandvars(selected)).expanduser().resolve()
    if expanded == native or native in expanded.parents:
        return native
    return expanded.parent.parent if expanded.parent.name == "profiles" else expanded


class HermesProfileAdapter:
    """Thin adapter around Hermes's native profile lifecycle."""

    name = "hermes_profile_v1"

    ADOPTION_CONFIG_KEYS = (
        "model.default",
        "model.provider",
        "model.base_url",
        "agent.reasoning_effort",
        "skills.external_dirs",
        "terminal.backend",
        "terminal.docker_image",
        "terminal.cwd",
        "terminal.timeout",
        "terminal.docker_volumes",
        "terminal.docker_extra_args",
        "terminal.docker_run_as_host_user",
        "terminal.docker_network",
        "terminal.docker_mount_cwd_to_workspace",
        "display.compact",
        "display.personality",
        "display.interface",
        "display.language",
        "display.streaming",
        "display.show_reasoning",
        "display.reasoning_full",
        "display.timestamps",
        "display.final_response_markdown",
        "display.tool_progress",
        "display.friendly_tool_labels",
        "display.turn_summary",
    )
    CONFIG_POLICY_KEYS = (
        "platform_toolsets.cli",
        "agent.disabled_toolsets",
        "terminal.env_passthrough",
    )

    def __init__(self, hermes_home: Path, recovery_dir: Path, hermes_command: str = "hermes", *, library_connection_request: dict | None = None):
        self.hermes_home = resolve_hermes_root(hermes_home)
        self.recovery_dir = recovery_dir.resolve()
        self.hermes_command = hermes_command
        self.library_connection_request = library_connection_request

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return self._run_at_home(self.hermes_home, *args)

    def _run_at_home(self, home: Path, *args: str) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["HERMES_HOME"] = str(home)
        return subprocess.run([self.hermes_command, *args], text=True, encoding="utf-8", errors="replace", capture_output=True, env=env, timeout=120)

    @contextmanager
    def _private_config_home(self, prefix: str) -> Iterator[Path]:
        # Native HERMES_HOME scopes config to this home, while an immediate
        # profiles child retains the owner's committed dependency selection.
        # A hidden name stays outside the native named-profile roster.
        profiles = self.profiles_root
        if profiles.is_symlink():
            raise ValueError("Hermes profiles root is a symlink")
        created_parent = False
        try:
            profiles.mkdir()
            created_parent = True
        except FileExistsError:
            if not profiles.is_dir():
                raise ValueError("Hermes profiles root is not a directory")
        try:
            if profiles.is_symlink():
                raise ValueError("Hermes profiles root is a symlink")
            with tempfile.TemporaryDirectory(prefix=f".{prefix}", dir=profiles) as directory:
                yield Path(directory)
        finally:
            if created_parent:
                try:
                    profiles.rmdir()
                except OSError:
                    # Never remove a sibling created by another owner meanwhile.
                    pass

    def _config_values(self, home: Path, keys: tuple[str, ...]) -> dict[str, Any]:
        config = home / "config.yaml"
        if not config.is_file():
            return dict.fromkeys(keys)
        snapshot = config.read_bytes()
        values: dict[str, Any] = {}
        with self._private_config_home("expansion-config-read-") as isolated:
            isolated_config = isolated / "config.yaml"
            for key in keys:
                # Keep the prepared home, but give every native read the exact
                # snapshot even if an earlier read normalized its private copy.
                isolated_config.unlink(missing_ok=True)
                isolated_config.write_bytes(snapshot)
                result = self._run_at_home(isolated, "config", "get", key, "--json")
                value = result.stdout.strip()
                if result.returncode != 0 or not value:
                    values[key] = None
                    continue
                try:
                    values[key] = json.loads(value)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Hermes returned invalid JSON for config key {key}") from exc
        return values

    def _config_value(self, home: Path, key: str) -> Any | None:
        return self._config_values(home, (key,))[key]

    @staticmethod
    def _config_argument(value: Any) -> str:
        if isinstance(value, str):
            return value
        return json.dumps(value, sort_keys=True, separators=(",", ":"))

    def _set_config_value(self, home: Path, key: str, value: Any) -> None:
        result = self._run_at_home(
            home,
            "config",
            "set",
            key,
            self._config_argument(value),
            "--force",
        )
        if result.returncode != 0:
            detail = _safe_error((result.stderr or result.stdout or "Hermes config set failed").strip())
            raise ValueError(f"could not preserve config key {key}: {detail}")

    def _validate_preserved_config(self, values: Any) -> None:
        if not isinstance(values, dict):
            raise ValueError("reviewed preserved_config is invalid")
        for key, value in values.items():
            if key not in self.ADOPTION_CONFIG_KEYS:
                raise ValueError("adoption plan contains an unapproved config key")
            if key == "skills.external_dirs":
                if not isinstance(value, list) or not all(isinstance(item, str) and item and "\x00" not in item for item in value):
                    raise ValueError("unsupported preserved config value for skills.external_dirs")
            elif key == "terminal.docker_extra_args":
                if type(value) is not list or value not in ([], ["--workdir=/"]):
                    raise ValueError(f"unsupported preserved config value for {key}")
            elif key in {
                "terminal.docker_run_as_host_user",
                "terminal.docker_network",
                "terminal.docker_mount_cwd_to_workspace",
            } and type(value) is not bool:
                raise ValueError(f"unsupported preserved config value for {key}")

    def _adoption_config_values(self, target: Path) -> dict[str, Any]:
        values = {
            key: value
            for key, value in self._config_values(target, self.ADOPTION_CONFIG_KEYS).items()
            if value is not None
        }
        self._validate_preserved_config(values)
        return values

    def _derived_config_sha256(self, payload: Path, values: dict[str, Any]) -> str:
        with self._private_config_home("expansion-adoption-config-") as staged:
            shutil.copy2(payload / "config.yaml", staged / "config.yaml")
            for key, value in values.items():
                self._set_config_value(staged, key, value)
            return sha256_file(staged / "config.yaml")

    def _install_derived_config(self, payload: Path, target: Path, values: dict[str, Any], expected_sha256: str) -> None:
        with self._private_config_home("expansion-adoption-config-") as staged:
            shutil.copy2(payload / "config.yaml", staged / "config.yaml")
            for key, value in values.items():
                self._set_config_value(staged, key, value)
            derived = staged / "config.yaml"
            if sha256_file(derived) != expected_sha256:
                raise ValueError("derived adoption config drifted after consent")
            descriptor, temporary_name = tempfile.mkstemp(prefix=".config.yaml.adopt-", dir=target)
            os.close(descriptor)
            temporary = Path(temporary_name)
            try:
                shutil.copy2(derived, temporary)
                os.replace(temporary, target / "config.yaml")
            finally:
                temporary.unlink(missing_ok=True)

    def _config_policy_matches(self, source: Path, target: Path) -> bool:
        try:
            source_values = self._config_values(source, self.CONFIG_POLICY_KEYS)
            target_values = self._config_values(target, self.CONFIG_POLICY_KEYS)
        except (OSError, ValueError, subprocess.SubprocessError):
            return False
        if source_values["platform_toolsets.cli"] != target_values["platform_toolsets.cli"]:
            return False
        if source_values["terminal.env_passthrough"] != target_values["terminal.env_passthrough"]:
            return False
        required_disabled = source_values["agent.disabled_toolsets"]
        actual_disabled = target_values["agent.disabled_toolsets"]
        return (
            isinstance(required_disabled, list)
            and isinstance(actual_disabled, list)
            and set(required_disabled).issubset(actual_disabled)
        )

    def compatibility_for_release(self, release: dict[str, Any]) -> dict[str, Any]:
        required = release.get("compatibility", {}).get("hermes", {}).get("minimum")
        if not isinstance(required, str) or re.fullmatch(r"\d+\.\d+\.\d+", required) is None:
            return {"status": "invalid_release", "detail": "Hermes minimum is missing or invalid"}
        try:
            result = self._run("--version")
        except FileNotFoundError:
            return {"status": "setup_required", "detail": _safe_error(f"Hermes command is unavailable: {self.hermes_command}")}
        except subprocess.TimeoutExpired:
            return {"status": "setup_required", "detail": "Hermes version check timed out. Check the selected Hermes runtime, then choose Refresh roster."}
        except OSError as exc:
            return {"status": "setup_required", "detail": _safe_error(f"Hermes command could not start: {exc}")}
        if result.returncode != 0:
            return {"status": "setup_required", "detail": _safe_error((result.stderr or result.stdout or "Hermes version check failed").strip())}
        match = re.search(r"\bv?(\d+)\.(\d+)\.(\d+)\b", result.stdout)
        if match is None:
            return {"status": "setup_required", "detail": "Hermes version output is unrecognized"}
        actual = ".".join(match.groups())
        compatible = tuple(map(int, match.groups())) >= tuple(map(int, required.split(".")))
        return {
            "status": "compatible" if compatible else "incompatible",
            "detail": {"actual": actual, "minimum": required},
        }

    @staticmethod
    def _ambiguous_yaml_scalar(value: str) -> bool:
        return value.casefold() in {"null", "true", "false", "yes", "no", "on", "off"} or re.fullmatch(
            r"[+-]?(?:0[xX][0-9a-fA-F_]+|0[bB][01_]+|0[oO][0-7_]+|[0-9][0-9_]*(?:\.[0-9_]*)?(?:[eE][+-]?[0-9_]+)?|\.[0-9_]+(?:[eE][+-]?[0-9_]+)?|\.(?:inf|nan))",
            value, re.I) is not None

    @staticmethod
    def _descriptor_text(root: Path, *, installed: bool = False) -> str:
        """Accept the simple descriptor subset whose native meaning is exact."""
        text = (root / "distribution.yaml").read_text(encoding="utf-8")
        keys: set[str] = set()
        current = None
        plain_scalar = False
        for line in text.splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if line.startswith((" ", "\t")):
                if current == "distribution_owned" and line.startswith(" "):
                    continue  # The bounded ownership parser validates every item.
                # Hermes wraps these installed descriptive scalars. This does
                # not admit nesting, identity/ownership continuations, or a
                # broader YAML subset in untrusted source payloads.
                continuation = line[2:]
                if (installed and current in {"description", "source"} and plain_scalar
                        and re.fullmatch(r"  [^\s].*", line)
                        and not continuation.startswith(("-", "?", ":", "&", "*", "!", "[", "{", "|", ">", "\"", "'"))
                        and not re.search(r":(?:\s|$)|\s#", continuation)):
                    continue
                raise ValueError("distribution descriptor has unsupported nested YAML syntax")
            match = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_-]*):(?: +(.*))?", line)
            if not match or match.group(1) in keys:
                raise ValueError("payload distribution descriptor has ambiguous keys; canonical unique simple YAML keys are required")
            current = match.group(1); keys.add(current)
            value = match.group(2) or ""
            if value.startswith(("&", "*", "!", "[", "{", "|", ">")):
                raise ValueError("distribution descriptor has ambiguous tag, alias, document or merge syntax")
            plain_scalar = (bool(value.strip()) or (installed and current in {"description", "source"})) and not value.startswith(("\"", "'"))
        return text

    @staticmethod
    def _owned_paths(root: Path, *, installed: bool = False) -> list[str]:
        text = HermesProfileAdapter._descriptor_text(root, installed=installed)
        lines = text.splitlines()
        declarations = [index for index, line in enumerate(lines)
            if re.match(r'''^["']?distribution_owned["']?\s*:''', line)]
        if len(declarations) != 1 or lines[declarations[0]] != "distribution_owned:":
            raise ValueError("distribution ownership is missing or ambiguous")
        start = declarations[0]
        result: list[str] = []
        for line in lines[start + 1 :]:
            if not line.startswith(" "):
                break
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            match = re.fullmatch(r'''  - ([A-Za-z0-9_. /-]+|"[A-Za-z0-9_. /-]+"|'[A-Za-z0-9_. /-]+')''', line)
            if not match:
                raise ValueError("distribution ownership uses ambiguous YAML; use a plain bounded path list")
            scalar = match.group(1)
            if scalar[0] not in {"\"", "'"} and (HermesProfileAdapter._ambiguous_yaml_scalar(scalar)
                    or re.fullmatch(r"[0-9_. -]+", scalar)):
                raise ValueError("distribution ownership uses an ambiguous YAML scalar; quote literal paths")
            result.append(scalar.strip("\"'"))
        if not result:
            raise ValueError("distribution_owned is empty")
        if len(result) > 128 or len(json.dumps(result)) > 4096 or len(set(result)) != len(result):
            raise ValueError("distribution ownership list is duplicate or exceeds its bound")
        for owned in result:
            if owned != owned.strip().strip("/"):
                raise ValueError("distribution ownership changes under native whitespace/slash normalization")
            relative = Path(owned)
            if relative.is_absolute() or owned in {"", "."} or ".." in relative.parts or "\\" in owned:
                raise ValueError(f"unsafe distribution-owned path: {owned}")
            protected = {".env", "auth.json", "auth.lock", "active_profile", "memories", "sessions",
                "logs", "local", "cache", "backups", "workspace", "home", "plans", "profiles",
                "state.db", "state.db-shm", "state.db-wal", "hermes_state.db", "gateway_state.json"}
            if relative.parts[0].casefold() in protected or any(part.casefold() in {".env", "auth.json", "auth.lock"} for part in relative.parts):
                raise ValueError(f"distribution ownership cannot include user-owned state: {owned}")
        return result

    @classmethod
    def _owned_manifest(cls, root: Path, *, installed: bool = False) -> list[dict[str, Any]]:
        root = root.resolve(strict=True)
        files: dict[str, Path] = {}
        for owned in cls._owned_paths(root, installed=installed):
            target = (root / owned).resolve(strict=True)
            if target != root and root not in target.parents:
                raise ValueError(f"owned path escapes profile: {owned}")
            candidates = [target] if target.is_file() else sorted(target.rglob("*"))
            for path in candidates:
                if path.is_symlink():
                    raise ValueError(f"owned profile path is a symlink: {path}")
                if path.is_file():
                    files[path.relative_to(root).as_posix()] = path
        return [
            {"path": relative, "sha256": sha256_file(path), "size": path.stat().st_size}
            for relative, path in sorted(files.items())
        ]

    @staticmethod
    def _digest_reference(path: Path) -> str:
        return f"{path}#sha256={sha256_file(path)}"

    @staticmethod
    def _verified_reference(reference: str) -> Path:
        path_text, separator, digest = reference.rpartition("#sha256=")
        if not separator or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("digest-bound reference is invalid")
        path = Path(path_text).resolve(strict=True)
        if sha256_file(path) != digest:
            raise ValueError(f"digest-bound reference drifted: {path}")
        return path

    @staticmethod
    def _manifest_digest(manifest: list[dict[str, Any]]) -> str:
        encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(encoded).hexdigest()

    @staticmethod
    def _path_within(root: Path, relative: str) -> Path:
        relative_path = Path(relative)
        if relative_path.is_absolute() or relative in {"", "."} or ".." in relative_path.parts:
            raise ValueError(f"unsafe distribution-owned path: {relative}")
        root = root.resolve()
        candidate = root / relative_path
        resolved = candidate.resolve(strict=False)
        if resolved != root and root not in resolved.parents:
            raise ValueError(f"distribution-owned path escapes profile: {relative}")
        return candidate

    @classmethod
    def _copy_owned(cls, source: Path, destination: Path, owned_paths: list[str], *, allow_missing: bool = False) -> list[str]:
        source = source.resolve(strict=True)
        destination.mkdir(parents=True, exist_ok=True)
        missing: list[str] = []
        for relative in owned_paths:
            source_path = cls._path_within(source, relative)
            if not source_path.exists():
                if allow_missing:
                    missing.append(relative)
                    continue
                raise ValueError(f"distribution-owned path is missing: {relative}")
            if source_path.is_symlink():
                raise ValueError(f"distribution-owned path is a symlink: {relative}")
            destination_path = cls._path_within(destination, relative)
            destination_path.parent.mkdir(parents=True, exist_ok=True)
            if source_path.is_dir():
                shutil.copytree(source_path, destination_path)
            else:
                shutil.copy2(source_path, destination_path)
        return missing

    @classmethod
    def _files_manifest(cls, root: Path, owned_paths: list[str]) -> list[dict[str, Any]]:
        root = root.resolve(strict=True)
        files: dict[str, Path] = {}
        for relative in owned_paths:
            selected = cls._path_within(root, relative)
            if not selected.exists():
                continue
            candidates = [selected] if selected.is_file() or selected.is_symlink() else sorted(selected.rglob("*"))
            for path in candidates:
                if path.is_symlink():
                    raise ValueError(f"recovery payload contains a symlink: {path}")
                if path.is_file():
                    files[path.relative_to(root).as_posix()] = path
        return [
            {"path": relative, "sha256": sha256_file(path), "size": path.stat().st_size}
            for relative, path in sorted(files.items())
        ]

    @classmethod
    def _remove_owned(cls, root: Path, owned_paths: list[str]) -> None:
        root = root.resolve(strict=True)
        for relative in sorted(owned_paths, key=lambda item: len(Path(item).parts), reverse=True):
            target = cls._path_within(root, relative)
            if target.is_symlink() or target.is_file():
                target.unlink(missing_ok=True)
            elif target.is_dir():
                shutil.rmtree(target)

    def _snapshot_owned(self, plan: InstallPlan, target: Path) -> str:
        # The reviewed payload declares the files this operation replaces.
        # Mutable local distribution metadata cannot expand that authority.
        owned_paths = self._owned_paths(plan.component.payload_path)
        if plan.adapter_context.get("library_connection"):
            owned_paths = [*owned_paths, ".env"]
        snapshots = self.recovery_dir / "snapshots"
        snapshots.mkdir(parents=True, exist_ok=True)
        temporary = Path(
            tempfile.mkdtemp(
                prefix=f".{plan.component.component_id}-{plan.plan_id[:16]}-",
                dir=snapshots,
            )
        )
        snapshot_name = temporary.name[1:] if temporary.name.startswith(".") else temporary.name
        final = snapshots / snapshot_name
        manifest_path = final / "snapshot.json"
        try:
            payload = temporary / "payload"
            if plan.adapter_context.get("library_connection") and not target.exists():
                payload.mkdir()
                missing_owned = list(owned_paths)
            else:
                missing_owned = self._copy_owned(
                    target, payload, owned_paths,
                    allow_missing=bool(plan.adapter_context.get("library_connection")) or plan.action in {"repair", "adopt"},
                )
            snapshot = {
                "schema_version": "1.0.0",
                "component_id": plan.component.component_id,
                "target": str(target.resolve()),
                "owned_paths": owned_paths,
                "missing_owned": missing_owned,
                "files_manifest": self._files_manifest(payload, owned_paths),
            }
            if plan.adapter_context.get('library_connection'):
                snapshot.update(library_connection=plan.adapter_context['library_connection'],connection_plan_id=plan.plan_id)
            (temporary / "snapshot.json").write_text(
                json.dumps(snapshot, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            os.replace(temporary, final)
        finally:
            if temporary.exists():
                shutil.rmtree(temporary)
        return self._digest_reference(manifest_path)

    def _verified_snapshot(self, reference: str, target: Path) -> tuple[Path, list[str], list[str]]:
        manifest_path = self._verified_reference(reference)
        value = json.loads(manifest_path.read_text(encoding="utf-8"))
        required = {"schema_version", "component_id", "target", "owned_paths", "missing_owned", "files_manifest"}
        optional={'library_connection','connection_plan_id'}
        if not isinstance(value, dict) or set(value) not in (required,required|optional) or value["schema_version"] != "1.0.0":
            raise ValueError("recovery snapshot manifest is invalid")
        if 'library_connection' in value:
            from .profile_connection import validate_saved_binding
            validate_saved_binding(value['library_connection'])
            if not re.fullmatch('[a-f0-9]{64}',value.get('connection_plan_id','')):
                raise ValueError('Recovery connection plan identity is invalid')
        if value["target"] != str(target.resolve()):
            raise ValueError("recovery snapshot target does not match rollback target")
        owned_paths = value["owned_paths"]
        if not isinstance(owned_paths, list) or not all(isinstance(item, str) for item in owned_paths):
            raise ValueError("recovery snapshot ownership list is invalid")
        missing_owned = value["missing_owned"]
        if not isinstance(missing_owned, list) or not all(isinstance(item, str) and item in owned_paths for item in missing_owned):
            raise ValueError("recovery snapshot missing-path list is invalid")
        payload = manifest_path.parent / "payload"
        if self._files_manifest(payload, owned_paths) != value["files_manifest"]:
            raise ValueError("recovery snapshot payload drifted")
        return payload, owned_paths, missing_owned

    def _target_matches(self, source: Path, target: Path) -> bool:
        try:
            source_manifest = self._owned_manifest(source)
            target_manifest = self._owned_manifest(target, installed=True)
            mutable = {"config.yaml", "distribution.yaml"}
            unchanged_source = [item for item in source_manifest if item["path"] not in mutable]
            unchanged_target = [item for item in target_manifest if item["path"] not in mutable]
            return (
                unchanged_source == unchanged_target
                and self._owned_paths(source) == self._owned_paths(target, installed=True)
                and self._config_policy_matches(source, target)
            )
        except (OSError, ValueError):
            return False

    @property
    def profiles_root(self) -> Path:
        return self.hermes_home / "profiles"

    @classmethod
    def _owned_state_sha256(cls, target: Path, owned_paths: list[str]) -> str:
        """Hash affected files, directories and absences, including malformed metadata."""
        if target.is_symlink():
            raise ValueError("Hermes profile target is a symlink")
        state: list[dict[str, Any]] = []
        for relative in sorted(owned_paths):
            path = cls._path_within(target, relative)
            if path.is_symlink():
                raise ValueError(f"distribution-owned path is a symlink: {relative}")
            if not path.exists():
                state.append({"path": relative, "kind": "missing"})
                continue
            for selected in [path, *sorted(path.rglob("*"))] if path.is_dir() else [path]:
                if selected.is_symlink():
                    raise ValueError("affected profile path is a symlink")
                entry: dict[str, Any] = {"path": selected.relative_to(target).as_posix(),
                    "kind": "directory" if selected.is_dir() else "file"}
                if selected.is_file():
                    entry["sha256"] = sha256_file(selected)
                state.append(entry)
        return cls._manifest_digest(state)

    def _validate_payload_target(self, component: ResolvedComponent) -> None:
        if (re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", component.target_name) is None
                or component.target_name.casefold() == "default"):
            raise ValueError("Hermes expansion requires a safe canonical lowercase non-Default single-segment profile name")
        text = self._descriptor_text(component.payload_path)
        for key, expected in (("name", component.target_name), ("version", component.version)):
            keys = re.findall(rf'''^["']?{key}["']?\s*:.*$''', text, re.M)
            values = re.findall(rf"^{key}:\s*(.*?)\s*$", text, re.M)
            if values and values[0] and values[0][0] not in {"\"", "'"} and self._ambiguous_yaml_scalar(values[0]):
                raise ValueError(f"payload distribution {key} is an ambiguous YAML scalar; quote its literal value")
            if len(keys) != 1 or len(values) != 1 or values[0].strip("\"'") != expected:
                raise ValueError(f"payload distribution {key} does not match the reviewed component target")

    def _retry_receipt(self, component: ResolvedComponent, target: Path, failure: dict[str, Any]) -> str:
        reference, _ = self._retry_evidence(component.component_id, component.version, component.sha256, target, failure)
        if any(self._path_within(target, relative).exists() for relative in self._owned_paths(component.payload_path)):
            raise ValueError("retry has a distribution-owned collision; preserve it and inspect before adoption")
        return reference

    def _retry_evidence(self, component_id: str, version: str, sha256: str,
                        target: Path, failure: dict[str, Any]) -> tuple[str, list[str]]:
        reference = failure.get("failure_receipt_ref", "")
        path = self._verified_reference(reference)
        value = json.loads(path.read_text(encoding="utf-8"))
        completed_rollback = failure.get("operation") == "rollback"
        if (value.get("component_id") != component_id
                or value.get("component_sha256" if completed_rollback else "sha256") != sha256
                or value.get("version") != version
                or value.get("target" if completed_rollback else "target_reference") != str(target)
                or value.get("target_created_by_operation") is not True
                or (not completed_rollback and value.get("compensation_result", {}).get("status") != "succeeded")):
            raise ValueError("failure receipt does not authorize retry of this target")
        owned = value.get("affected_owned_paths", [])
        if not isinstance(owned, list) or not owned or not all(isinstance(path, str) for path in owned):
            raise ValueError("retry receipt lacks affected ownership evidence")
        return reference, owned

    def retry_status(self, release: dict[str, Any], failure: dict[str, Any]) -> dict[str, Any]:
        target = self.profiles_root / release["target"]["name"]
        try:
            reference, owned = self._retry_evidence(release["component_id"], release["version"], release["artifact"]["sha256"], target, failure)
            if target.is_symlink() or any(self._path_within(target, relative).exists() for relative in owned):
                raise ValueError("retry target has new owned files; preserve and inspect them")
            return {"status": "retry_available", "failure_receipt_ref": reference}
        except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
            return {"status": "recovery_required", "detail": str(exc), "failure_receipt_ref": failure.get("failure_receipt_ref")}

    def plan_retry(self, component: ResolvedComponent, previous: dict[str, Any] | None,
                   failure: dict[str, Any]) -> InstallPlan:
        return self._plan(component, previous, failure)

    def plan_recovery(self, component: ResolvedComponent, failure: dict[str, Any],
                      pending: dict[str, Any], indexed: dict[str, Any] | None) -> InstallPlan:
        self._validate_payload_target(component)
        target = self.profiles_root / component.target_name
        owned = self._owned_paths(component.payload_path)
        reference = failure.get("failure_receipt_ref", "")
        path = self._verified_reference(reference)
        if path.stat().st_size > 32000:
            raise ValueError("failure receipt exceeds its bounded recovery contract")
        value = json.loads(path.read_text(encoding="utf-8"))
        pending_id, operation = next(iter(pending.items()))
        if (value.get("schema_version") != "1.0.0" or value.get("component_id") != component.component_id
                or value.get("version") != component.version or value.get("sha256") != component.sha256
                or value.get("target_reference") != str(target)
                or value.get("affected_owned_paths") != owned
                or value.get("plan_id") != pending_id
                or operation.get("target_reference") != str(target)):
            raise ValueError("failure receipt does not match the pending reviewed component")
        original_action = value.get("operation")
        if original_action not in {"install", "repair", "adopt", "upgrade"}:
            raise ValueError("failure receipt is not an install operation recovery proof")
        applied = value.get("applied_result") or value.get("failure_result")
        if not isinstance(applied, dict):
            raise ValueError("failure receipt lacks the original native result")
        if not applied.get("recovery_ref") and value.get("target_created_by_operation") is not True:
            raise ValueError("existing target recovery lacks its original snapshot; preserve the profile")
        if applied.get("recovery_ref"):
            _, snapshot_owned, _ = self._verified_snapshot(applied["recovery_ref"], target)
            manifest=json.loads(self._verified_reference(applied['recovery_ref']).read_text(encoding='utf-8'))
            connection=manifest.get('library_connection')
            if connection and manifest.get('connection_plan_id')!=pending_id:
                raise ValueError('Connection recovery snapshot belongs to another operation')
            if snapshot_owned != (owned+['.env'] if connection else owned):
                raise ValueError("original recovery snapshot ownership differs from the reviewed payload")
        else:connection=None
        environment_sha=None
        if connection:
            from .profile_connection import environment,digest
            raw,_=environment(target/'.env')
            environment_sha=digest(raw) if (target/'.env').exists() else None
        current_sha = self._owned_state_sha256(target, owned)
        changes = [{"action": "recover", "path": str(target), "replace_paths": owned,
            "failure_receipt_ref": reference, "before_owned_sha256": current_sha,
            "pending_plan_ids": list(pending), "original_previous": operation.get("previous"),
            "current_index": indexed, "preserve_current_owned_snapshot": True}]
        if connection:
            changes[0].update(library_connection=connection,before_environment_sha256=environment_sha,preserve_current_environment_snapshot=True)
        return make_plan(component, "recover", str(target), indexed, changes,
            {"recovery_requested": True, "before_owned_sha256": current_sha,
             "library_connection":connection,"before_environment_sha256":environment_sha,
             "original_previous": operation.get("previous"), "recovery_applied_result": applied,
             "original_action": original_action, "target_created_by_operation": value.get("target_created_by_operation") is True,
             "pending_plan_ids": list(pending),
             "created_empty_directory_candidates": next((check.get("created_empty_directory_candidates") for check in applied.get("checks", []) if "created_empty_directory_candidates" in check), [])})

    def recovery_owned_paths(self, component: ResolvedComponent) -> list[str]:
        self._validate_payload_target(component)
        return self._owned_paths(component.payload_path)

    def health_for_record(self, record: dict[str, Any]) -> dict[str, Any]:
        """Read live target bytes; the installed index is evidence, not health."""

        target = Path(record.get("target", {}).get("reference", ""))
        if not target.is_dir():
            return {"status": "missing", "detail": "indexed Hermes profile directory is absent"}
        try:
            receipt_path = self._verified_reference(record["target_receipt_ref"])
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            if receipt.get("target") != str(target):
                raise ValueError("target receipt references a different profile")
            try:
                current = self._owned_manifest(target, installed=True)
            except (OSError, ValueError) as exc:
                return {"status": "drifted", "detail": f"distribution-owned paths are missing or invalid: {exc}"}
            expected = receipt.get("installed_owned_files")
            if isinstance(expected, list):
                # Config is a mixed surface: only explicitly supported preference
                # keys may change; every other semantic value remains receipt-bound.
                if [item for item in current if item["path"] != "config.yaml"] != [item for item in expected if item["path"] != "config.yaml"]:
                    return {"status": "drifted", "detail": "distribution-owned bytes differ from the target receipt"}
                config_ref = receipt.get("installed_config_ref")
                if current == expected:
                    pass  # Exact original bytes need no native config rewrite or read.
                elif config_ref:
                    baseline = self._verified_reference(config_ref)
                    preserved = self._adoption_config_values(target)
                    if self._derived_config_sha256(target, preserved) != self._derived_config_sha256(baseline.parent, preserved):
                        return {"status": "drifted", "detail": "config differs outside supported personal preferences"}
                elif self._manifest_digest(current) != receipt["installed_owned_sha256"]:
                    return {"status": "drifted", "detail": "legacy config needs one reviewed repair before personal preferences can be verified"}
            elif self._manifest_digest(current) != receipt["installed_owned_sha256"]:
                return {"status": "drifted", "detail": "distribution-owned bytes differ from the target receipt"}
            info = self._run("profile", "info", record["target"].get("name") or target.name)
            show = self._run("profile", "show", record["target"].get("name") or target.name)
            if info.returncode or show.returncode:
                return {"status": "unhealthy", "detail": "Hermes cannot read the indexed profile"}
            return {"status": "healthy", "detail": "live distribution-owned bytes match the receipt"}
        except (OSError, ValueError, KeyError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
            return {"status": "unverifiable", "detail": str(exc)}

    def plan(self, component: ResolvedComponent, previous: dict[str, Any] | None) -> InstallPlan:
        return self._plan(component, previous)

    def _plan(self, component: ResolvedComponent, previous: dict[str, Any] | None,
              failure: dict[str, Any] | None = None) -> InstallPlan:
        self._validate_payload_target(component)
        compatibility = self.compatibility_for_release({"compatibility": component.compatibility})
        if compatibility["status"] != "compatible":
            raise ValueError(f"Hermes compatibility check failed: {compatibility['status']} ({compatibility['detail']})")
        target = self.profiles_root / component.target_name
        if target.is_symlink():
            raise ValueError("Hermes profile target is a symlink")
        existing = target.is_dir()
        retry_ref = None
        if existing and previous is None:
            if not failure:
                raise ValueError(f"unmanaged profile collision: {component.target_name}")
            retry_ref = self._retry_receipt(component, target, failure)
        if previous and previous.get("target", {}).get("reference") != str(target):
            raise ValueError("installed index target does not match Hermes profile path")
        indexed_match = bool(previous and previous["version"] == component.version and previous["sha256"] == component.sha256)
        target_matches = existing and self._target_matches(component.payload_path, target)
        if indexed_match and target_matches and previous:
            target_matches = self.health_for_record(previous)["status"] == "healthy"
        if indexed_match and target_matches:
            action = "no_change"
            changes: list[dict[str, Any]] = []
        elif indexed_match:
            action = "repair"
            changes = [{"action": "repair", "path": str(target), "ownership": "hermes_distribution", "replace_paths": self._owned_paths(component.payload_path)}]
        else:
            action = "upgrade" if existing and not retry_ref else "install"
            changes = [{"action": action, "path": str(target), "ownership": "hermes_distribution", "replace_paths": self._owned_paths(component.payload_path)}]
        context: dict[str, Any] = {"existing": existing, "target_matches_staged_payload": target_matches}
        if action != "no_change":
            affected_digest = self._owned_state_sha256(target, self._owned_paths(component.payload_path))
            context["before_owned_sha256"] = affected_digest
            changes.append({"action": "verify_affected_state", "before_owned_sha256": affected_digest})
            if existing and previous:
                preserved = self._adoption_config_values(target)
                derived_values = {**preserved, **self._config_values(component.payload_path, self.CONFIG_POLICY_KEYS)}
                derived = self._derived_config_sha256(target, derived_values)
                context.update(preserved_config=preserved, derived_config_sha256=derived,
                               preserve_full_config=True, derived_config_values=derived_values)
                changes.append({"action": "preserve_config", "keys": preserved, "derived_config_sha256": derived})
            if retry_ref:
                context.update(retry_existing=True, failure_receipt_ref=retry_ref,
                    before_target_sha256=sha256_tree(target))
                changes.append({"action": "retry_compensated_install", "failure_receipt_ref": retry_ref,
                    "before_target_sha256": context["before_target_sha256"], "preserve_user_owned": True})
        if self.library_connection_request is not None:
            from . import profile_connection
            request = self.library_connection_request
            binding = profile_connection.preview(Path(request["root"]), Path(request["vault"]), target, replace=request["replace"])
            preserved = self._adoption_config_values(target) if existing else {}
            external = list(preserved.get("skills.external_dirs", []))
            if binding["old_root"] and binding["old_root"] != binding["root"]:
                old_skill = str(Path(binding["old_root"]) / profile_connection.SKILL)
                external = [entry for entry in external if entry != old_skill]
            if binding["skill_directory"] not in external:
                external.append(binding["skill_directory"])
            preserved["skills.external_dirs"] = external
            preserved = profile_connection.remap_current_paths(preserved, binding)
            self._validate_preserved_config(preserved)
            floor = self._config_values(component.payload_path, self.CONFIG_POLICY_KEYS)
            config_values = {**preserved, **floor}
            base = target if existing else component.payload_path
            derived = self._derived_config_sha256(base, config_values)
            unchanged = existing and sha256_file(target / "config.yaml") == derived and binding["before_env_sha256"] == binding["after_env_sha256"]
            if action == "no_change" and not unchanged:
                action = "repair"
                changes = [{"action": "repair", "path": str(target), "ownership": "hermes_distribution", "replace_paths": self._owned_paths(component.payload_path)}]
            context.update(library_connection=binding, preserved_config=preserved,
                           connection_config_values=config_values, connection_existing_config=existing,
                           derived_config_values=config_values,
                           derived_config_sha256=derived,
                           before_owned_sha256=self._owned_state_sha256(target, self._owned_paths(component.payload_path)))
            changes = [item for item in changes if item.get("action") != "preserve_config"]
            changes.extend([{"action": "connect_library", **binding},
                            {"action": "preserve_config", "keys": preserved, "derived_config_sha256": derived,
                             "base": "existing_config" if existing else "distribution"}])
        return make_plan(
            component,
            action,
            str(target),
            previous,
            changes,
            context,
        )

    def plan_adoption(self, component: ResolvedComponent, previous: dict[str, Any] | None) -> InstallPlan:
        self._validate_payload_target(component)
        if previous is not None:
            raise ValueError("a managed component cannot be adopted")
        compatibility = self.compatibility_for_release({"compatibility": component.compatibility})
        if compatibility["status"] != "compatible":
            raise ValueError(f"Hermes compatibility check failed: {compatibility['status']} ({compatibility['detail']})")
        target = self.profiles_root / component.target_name
        if not target.is_dir():
            raise ValueError(f"adoption requires an existing unmanaged profile: {component.target_name}")
        if (target / "distribution.yaml").exists():
            raise ValueError(f"profile has distribution metadata but is absent from the installed index: {component.target_name}")
        preserved = self._adoption_config_values(target)
        derived_values = {**preserved, **self._config_values(component.payload_path, self.CONFIG_POLICY_KEYS)}
        derived_digest = self._derived_config_sha256(target, derived_values)
        before_owned = self._owned_state_sha256(target, self._owned_paths(component.payload_path))
        changes = [
            {
                "action": "adopt",
                "path": str(target),
                "ownership": "hermes_distribution",
                "replace_paths": self._owned_paths(component.payload_path),
                "preserve_user_owned": True,
                "before_owned_sha256": before_owned,
            },
            {
                "action": "preserve_config",
                "keys": preserved,
                "derived_config_sha256": derived_digest,
                "before_owned_sha256": before_owned,
            },
        ]
        return make_plan(
            component,
            "adopt",
            str(target),
            None,
            changes,
            {
                "existing": True,
                "unmanaged": True,
                "preserved_config": preserved,
                "preserve_full_config": True,
                "derived_config_values": derived_values,
                "derived_config_sha256": derived_digest,
                "before_owned_sha256": before_owned,
            },
        )

    def adoption_available(self, target_name: str) -> bool:
        target = self.profiles_root / target_name
        return target.is_dir() and not (target / "distribution.yaml").exists()

    def apply_with_progress(self, plan: InstallPlan, before_mutation: Any) -> AdapterResult:
        return self.apply(plan, before_mutation=before_mutation)

    def apply(self, plan: InstallPlan, *, before_mutation: Any = None) -> AdapterResult:
        recovery_ref: str | None = None
        target = Path(plan.target_reference)
        owned_paths = self._owned_paths(plan.component.payload_path)
        before_dirs: set[str] = set()
        def mutation_checks() -> tuple[dict[str, Any], ...]:
            checks: list[dict[str, Any]] = [{"mutation_started": True}]
            try:
                directories = {path.relative_to(target).as_posix() for path in target.rglob("*") if path.is_dir() and not path.is_symlink()} if target.is_dir() else set()
                checks.append({"created_empty_directory_candidates": sorted(directories - before_dirs)})
                checks.append({"post_mutation_owned_sha256": self._owned_state_sha256(target, owned_paths)})
                if plan.adapter_context.get("library_connection"):
                    from .profile_connection import environment, digest
                    raw, _ = environment(target / ".env")
                    checks.append({"post_mutation_environment_sha256": digest(raw) if (target / ".env").exists() else None})
            except (OSError, ValueError) as exc:
                # Inspection must never discard a known native exit/diagnostic
                # or the original recovery reference. Invalid paths hold safely.
                checks.append({"post_mutation_inspection_failed": str(exc)})
            return tuple(checks)
        try:
            self._validate_payload_target(plan.component)
            if plan.adapter_context.get("library_connection"):
                from . import profile_connection
                profile_connection.validate(plan.adapter_context["library_connection"], target, plan.changes)
                values = plan.adapter_context.get("connection_config_values")
                expected_values = {**plan.adapter_context.get("preserved_config", {}), **self._config_values(plan.component.payload_path, self.CONFIG_POLICY_KEYS)}
                if values != expected_values:
                    raise ValueError("Connection configuration differs from the reviewed preservation/security floor")
            if plan.adapter_context.get("preserve_full_config"):
                expected_values = {**plan.adapter_context.get("preserved_config", {}), **self._config_values(plan.component.payload_path, self.CONFIG_POLICY_KEYS)}
                if plan.adapter_context.get("derived_config_values") != expected_values:
                    raise ValueError("Preserved configuration differs from the approved security floor")
            if "preserved_config" in plan.adapter_context:
                self._validate_preserved_config(plan.adapter_context["preserved_config"])
                if not isinstance(plan.adapter_context.get("derived_config_sha256"), str):
                    raise ValueError("adoption plan derived config digest is invalid")
            expected = plan.adapter_context.get("before_owned_sha256")
            if not isinstance(expected, str) or expected != self._owned_state_sha256(target, owned_paths):
                raise ValueError("affected profile bytes changed after preview; re-preview before installation")
            if plan.adapter_context.get("retry_existing"):
                if plan.adapter_context.get("before_target_sha256") != sha256_tree(target):
                    raise ValueError("retry target changed after preview")
            before_dirs = {path.relative_to(target).as_posix() for path in target.rglob("*") if path.is_dir() and not path.is_symlink()} if target.is_dir() else set()
            if (plan.action in {"upgrade", "repair", "adopt"} and target.is_dir()) or plan.adapter_context.get("library_connection"):
                recovery_ref = self._snapshot_owned(plan, target)
            if expected != self._owned_state_sha256(target, owned_paths):
                raise ValueError("affected profile bytes changed while preparing recovery; re-preview")
            if before_mutation is not None:
                before_mutation(recovery_ref)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            return AdapterResult("apply", "failed", plan.plan_id, checks=({"mutation_started": False},), errors=(str(exc),))
        args = ["profile", "install", str(plan.component.payload_path), "-y"]
        if (plan.action in {"upgrade", "repair", "adopt"} or plan.adapter_context.get("retry_existing")) and target.is_dir():
            args.append("--force")
        try:
            installed = self._run(*args)
        except (OSError, subprocess.SubprocessError) as exc:
            return AdapterResult(
                "apply",
                "failed",
                plan.plan_id,
                checks=(*mutation_checks(), {"mutation_completion_unknown": True}),
                errors=(str(exc),),
                recovery_ref=recovery_ref,
            )
        if installed.returncode != 0:
            return AdapterResult("apply", "failed", plan.plan_id, checks=(*mutation_checks(), {"native_install_exit": installed.returncode}), errors=(installed.stderr or installed.stdout,), recovery_ref=recovery_ref)
        if "preserved_config" in plan.adapter_context:
            try:
                preserved = plan.adapter_context.get("preserved_config", {})
                self._validate_preserved_config(preserved)
                expected = plan.adapter_context.get("derived_config_sha256")
                if not isinstance(expected, str):
                    raise ValueError("adoption plan derived config digest is invalid")
                base = plan.component.payload_path
                if plan.adapter_context.get("preserve_full_config"):
                    if recovery_ref is None:
                        raise ValueError("Preservation lacks the original config snapshot")
                    base, _, _ = self._verified_snapshot(recovery_ref, target)
                    preserved = plan.adapter_context["derived_config_values"]
                if plan.adapter_context.get("library_connection"):
                    preserved = plan.adapter_context["connection_config_values"]
                    if plan.adapter_context.get("connection_existing_config"):
                        if recovery_ref is None:
                            raise ValueError("Connection lacks its original config snapshot")
                        base, _, _ = self._verified_snapshot(recovery_ref, target)
                self._install_derived_config(base, target, preserved, expected)
                if sha256_file(target / "config.yaml") != expected:
                    raise ValueError("adopted config does not match its consent-bound digest")
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                return AdapterResult(
                    "apply",
                    "failed",
                    plan.plan_id,
                    checks=(*mutation_checks(), {"native_install_exit": 0}),
                    errors=(str(exc),),
                    recovery_ref=recovery_ref,
                )
        if plan.adapter_context.get("library_connection"):
            try:
                from .profile_connection import apply as apply_connection
                apply_connection(plan.adapter_context["library_connection"], target)
            except (OSError, ValueError) as exc:
                return AdapterResult("apply", "failed", plan.plan_id, checks=(*mutation_checks(), {"native_install_exit": 0}), errors=(str(exc),), recovery_ref=recovery_ref)
        return AdapterResult("apply", "succeeded", plan.plan_id, checks=(*mutation_checks(), {"native_install_exit": 0}), recovery_ref=recovery_ref)

    def health(self, plan: InstallPlan, applied: AdapterResult) -> AdapterResult:
        info = self._run("profile", "info", plan.component.target_name)
        show = self._run("profile", "show", plan.component.target_name)
        target = Path(plan.target_reference)
        distribution = target / "distribution.yaml"
        source_manifest = self._owned_manifest(plan.component.payload_path)
        try:
            installed_manifest = self._owned_manifest(target, installed=True) if distribution.is_file() else []
        except (OSError, ValueError):
            installed_manifest = []
        mutable = {"config.yaml", "distribution.yaml"}
        unchanged_source = [item for item in source_manifest if item["path"] not in mutable]
        unchanged_installed = [item for item in installed_manifest if item["path"] not in mutable]
        owned_bytes_match = unchanged_source == unchanged_installed
        config_policy_match = self._config_policy_matches(plan.component.payload_path, target)
        adopted_config_match = True
        connection_match = True
        if plan.adapter_context.get('library_connection'):
            from .profile_connection import environment,digest
            try:
                raw,_=environment(target/'.env')
                connection_match=(target/'.env').is_file() and digest(raw)==plan.adapter_context['library_connection']['after_env_sha256']
            except (ValueError,OSError):connection_match=False
        if "preserved_config" in plan.adapter_context:
            expected_config = plan.adapter_context.get("derived_config_sha256")
            adopted_config_match = isinstance(expected_config, str) and sha256_file(target / "config.yaml") == expected_config
        ownership_match = False
        if distribution.is_file():
            try:
                ownership_match = self._owned_paths(plan.component.payload_path) == self._owned_paths(target, installed=True)
            except (OSError, ValueError):
                ownership_match = False
        checks = (
            {"profile_info_exit": info.returncode},
            {"profile_show_exit": show.returncode},
            {"distribution_manifest_present": distribution.is_file()},
            {"expected_version_read_back": plan.component.version in info.stdout},
            {"installed_owned_bytes_match_staged_payload": owned_bytes_match},
            {"config_security_floor_matches": config_policy_match},
            {"adopted_config_matches_consent": adopted_config_match},
            {"connection_environment_matches_consent":connection_match},
            {"installed_distribution_retains_declared_ownership": ownership_match},
        )
        if info.returncode or show.returncode or not distribution.is_file() or plan.component.version not in info.stdout or not owned_bytes_match or not config_policy_match or not adopted_config_match or not connection_match or not ownership_match:
            return AdapterResult("health", "failed", plan.plan_id, checks=checks, errors=(info.stderr, show.stderr), recovery_ref=applied.recovery_ref)
        self.recovery_dir.mkdir(parents=True, exist_ok=True)
        receipt = self.recovery_dir / "receipts" / f"{plan.component.component_id}-{plan.plan_id}.json"
        receipt.parent.mkdir(parents=True, exist_ok=True)
        config_snapshot = receipt.parent / (receipt.stem + "-config") / "config.yaml"
        config_snapshot.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target / "config.yaml", config_snapshot)
        receipt.write_text(
            json.dumps(
                {
                    "schema_version": "1.0.0",
                    "component_id": plan.component.component_id,
                    "version": plan.component.version,
                    "component_sha256": plan.component.sha256,
                    "affected_owned_paths": self._owned_paths(plan.component.payload_path),
                    "source_tree_sha256": sha256_tree(plan.component.payload_path),
                    "installed_owned_sha256": self._manifest_digest(installed_manifest),
                    "installed_owned_files": installed_manifest,
                    "installed_config_ref": self._digest_reference(config_snapshot),
                    "created_empty_directory_candidates": next((item["created_empty_directory_candidates"] for item in applied.checks if "created_empty_directory_candidates" in item), []),
                    "target_created_by_operation": not plan.adapter_context.get("existing", True) or bool(plan.adapter_context.get("retry_existing")),
                    "target": str(target),
                    "library_connection": plan.adapter_context.get("library_connection"),
                    "connection_environment_sha256": next((item["post_mutation_environment_sha256"] for item in applied.checks if "post_mutation_environment_sha256" in item), None),
                    "recovery_ref": applied.recovery_ref,
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        return AdapterResult(
            "health",
            "succeeded",
            plan.plan_id,
            checks=checks,
            receipt_ref=self._digest_reference(receipt),
            recovery_ref=applied.recovery_ref,
        )

    def _rollback_outcome_receipt(self, plan: InstallPlan, applied: AdapterResult,
                                  owned: list[str], *, created: bool,
                                  preserved_current_ref: str | None = None) -> str:
        """New proof from a verified rollback, including legacy health receipts."""
        value = {"schema_version": "1.0.0", "operation": "rollback", "status": "succeeded",
            "component_id": plan.component.component_id, "version": plan.component.version,
            "component_sha256": plan.component.sha256, "target": plan.target_reference,
            "affected_owned_paths": owned, "target_created_by_operation": created,
            "prior_receipt_ref": applied.receipt_ref, "recovery_ref": applied.recovery_ref,
            "preserved_current_ref": preserved_current_ref,
            "plan_id": plan.adapter_context.get("completion_plan_id", plan.plan_id),
            "pending_plan_ids": plan.adapter_context.get("pending_plan_ids", []),
            "post_recovery_owned_sha256": self._owned_state_sha256(Path(plan.target_reference), owned)}
        directory = self.recovery_dir / "receipts"
        directory.mkdir(parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(prefix="rollback-", suffix=".json", dir=directory)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2, sort_keys=True)
            handle.write("\n"); handle.flush(); os.fsync(handle.fileno())
        return self._digest_reference(Path(name))

    def rollback(self, plan: InstallPlan, applied: AdapterResult) -> AdapterResult:
        if {"mutation_started": False} in applied.checks:
            return AdapterResult("rollback", "succeeded", plan.plan_id, checks=({"no_mutation_to_reverse": True},))
        preserved_current_ref = None
        try:
            target = Path(plan.target_reference)
            if plan.adapter_context.get("recovery_requested"):
                owned = self._owned_paths(plan.component.payload_path)
                if plan.adapter_context.get('library_connection'):
                    from .profile_connection import environment,digest
                    raw,_=environment(target/'.env')
                    current=digest(raw) if (target/'.env').exists() else None
                    if current!=plan.adapter_context['before_environment_sha256']:
                        raise ValueError('Environment changed after the exact recovery preview')
                expected = plan.adapter_context["before_owned_sha256"]
                if expected != self._owned_state_sha256(target, owned):
                    raise ValueError("affected bytes changed after recovery preview")
                if target.is_dir():
                    preserved_current_ref = self._snapshot_owned(replace(plan, action="repair"), target)
                if expected != self._owned_state_sha256(target, owned):
                    raise ValueError("affected bytes changed while preserving recovery snapshot")
                if plan.adapter_context.get('library_connection'):
                    raw,_=environment(target/'.env')
                    current=digest(raw) if (target/'.env').exists() else None
                    if current!=plan.adapter_context['before_environment_sha256']:
                        raise ValueError('Environment changed while preserving its recovery snapshot')
                # Explicit consent is for these exact current bytes, with a
                # durable copy retained before the original snapshot is restored.
                applied = replace(applied, receipt_ref=None, checks=(
                    {"post_mutation_owned_sha256": expected},
                    {"post_mutation_environment_sha256":plan.adapter_context.get('before_environment_sha256')},
                    {"created_empty_directory_candidates": plan.adapter_context.get("created_empty_directory_candidates", [])}))
            if any("post_mutation_inspection_failed" in check for check in applied.checks):
                raise ValueError("post-mutation paths could not be verified; preserve them for explicit recovery")
            if applied.receipt_ref:
                receipt_path = self._verified_reference(applied.receipt_ref)
                receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
                if (receipt.get("component_id") != plan.component.component_id
                        or receipt.get("version") != plan.component.version
                        or receipt.get("target") != plan.target_reference
                        or receipt.get("component_sha256", plan.component.sha256) != plan.component.sha256):
                    raise ValueError("health receipt does not match the rollback component and target")
                current_manifest = self._owned_manifest(Path(plan.target_reference), installed=True)
                current_digest = self._manifest_digest(current_manifest)
                if current_digest != receipt["installed_owned_sha256"]:
                    raise ValueError("installed distribution-owned bytes drifted after receipt")
            target = Path(plan.target_reference)
            connection = plan.adapter_context.get("library_connection") or (receipt.get("library_connection") if applied.receipt_ref else None)
            if connection:
                from .profile_connection import environment, digest
                raw, _ = environment(target / ".env")
                observed_env = receipt.get("connection_environment_sha256") if applied.receipt_ref else next((item["post_mutation_environment_sha256"] for item in applied.checks if "post_mutation_environment_sha256" in item), None)
                current_env = digest(raw) if (target / ".env").exists() else None
                if not plan.adapter_context.get('recovery_requested') and current_env not in {connection['before_env_sha256'],connection['after_env_sha256']} and not (connection['before_env_sha256'] is None and raw==b''):
                    raise ValueError('Unreviewed environment edit during connection; preserve it for explicit recovery')
                if current_env != observed_env:
                    raise ValueError("Profile environment changed after the reviewed connection; preserve it for explicit recovery")
            observed = next((item["post_mutation_owned_sha256"] for item in applied.checks if "post_mutation_owned_sha256" in item), None)
            if observed and observed != self._owned_state_sha256(target, self._owned_paths(plan.component.payload_path)):
                raise ValueError("affected profile bytes changed after native mutation; preserve them for explicit recovery")
            if applied.recovery_ref:
                backup, previous_owned, previous_missing = self._verified_snapshot(applied.recovery_ref, target)
                if ".env" in previous_owned and not connection:
                    raise ValueError("Connection recovery requires its original environment proof; retain the snapshot")
            elif plan.action == "upgrade":
                raise ValueError("upgrade rollback lacks a distribution recovery snapshot")
            else:
                backup = None
                previous_owned = []
                previous_missing = []
            current_owned = self._owned_paths(plan.component.payload_path)
            if applied.receipt_ref and current_owned != self._owned_paths(target, installed=True):
                raise ValueError("reviewed rollback ownership differs from the installed receipt")
            if connection:
                current_owned = [*current_owned, ".env"]
        except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
            return AdapterResult("rollback", "partial_repair_required", plan.plan_id, errors=(str(exc),), receipt_ref=applied.receipt_ref, recovery_ref=applied.recovery_ref)
        try:
            if target.exists() and not target.is_dir():
                raise ValueError("recovery target is not a profile directory")
            if target.is_dir():
                self._remove_owned(target, current_owned)
            if backup is not None:
                restored_missing = self._copy_owned(backup, target, previous_owned, allow_missing=True)
                if (
                    restored_missing != previous_missing
                    or self._files_manifest(backup, previous_owned) != self._files_manifest(target, previous_owned)
                ):
                    raise ValueError("restored distribution-owned bytes do not match recovery snapshot")
                checks = ({"pre_operation_distribution_state_restored": True}, {"user_owned_paths_preserved": True})
            else:
                checks = ({"distribution_owned_removed": True}, {"user_owned_paths_preserved": True})
            created = next((item["created_empty_directory_candidates"] for item in applied.checks if "created_empty_directory_candidates" in item), [])
            if applied.receipt_ref:
                created = receipt.get("created_empty_directory_candidates", [])
            removed = []
            for relative in sorted(created, key=lambda value: len(Path(value).parts), reverse=True):
                directory = self._path_within(target, relative)
                if directory.is_dir() and not directory.is_symlink() and not any(directory.iterdir()):
                    directory.rmdir(); removed.append(relative)
            if not plan.adapter_context.get("existing", True) and target.is_dir() and not any(target.iterdir()):
                target.rmdir()
            checks = (*checks, {"created_empty_directories_removed": removed})
        except (OSError, ValueError) as exc:
            return AdapterResult(
                "rollback",
                "partial_repair_required",
                plan.plan_id,
                checks=({"whole_profile_delete_not_attempted": True},),
                errors=(str(exc),),
                receipt_ref=applied.receipt_ref,
                recovery_ref=applied.recovery_ref,
            )
        try:
            # A legacy successful install is creation proof only when its
            # indexed action was install and there is no prior record/snapshot.
            created_by_operation = (plan.action == "install" and plan.previous is None and applied.receipt_ref is not None and applied.recovery_ref is None)
            if plan.adapter_context.get("recovery_requested"):
                created_by_operation = plan.adapter_context["target_created_by_operation"]
            receipt_ref = self._rollback_outcome_receipt(plan, applied, current_owned,
                created=created_by_operation, preserved_current_ref=preserved_current_ref)
        except (OSError, ValueError) as exc:
            return AdapterResult("rollback", "partial_repair_required", plan.plan_id,
                checks=checks, errors=(str(exc),), recovery_ref=applied.recovery_ref)
        return AdapterResult(
            "rollback",
            "succeeded",
            plan.plan_id,
            checks=(*checks, {"whole_profile_delete_not_attempted": True}),
            receipt_ref=receipt_ref,
            recovery_ref=applied.recovery_ref,
        )
