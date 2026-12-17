"""Small, product-owned runtime for verified software delivery.

The core Librarian remains dependency-free.  When a human asks it to check for
updates for the first time, this module downloads, verifies, and extracts only
the compatible hash-locked wheels into the hidden transient product runtime.
It never installs into the user's Python environment.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, List, Mapping, Optional

from .paths import RUNTIME_PRODUCT_UPDATE_DIR
from .storage import atomic_write_json, file_lock, resolve_relative


RUNTIME_LOCK_REL = "scripts/wanderloots_release_bridge/runtime-lock.json"
RUNTIME_INSTALL_REL = f"{RUNTIME_PRODUCT_UPDATE_DIR}/python-deps"
PYPI_METADATA_MAX_BYTES = 2 * 1024 * 1024
WHEEL_MAX_BYTES = 16 * 1024 * 1024
EXPECTED_DISTRIBUTIONS = {
    "cffi",
    "cryptography",
    "packaging",
    "pycparser",
    "typing_extensions",
}


class UpdateRuntimeError(RuntimeError):
    pass


@dataclass(frozen=True)
class RuntimeTarget:
    python_tag: str
    target: str

    @classmethod
    def current(cls) -> "RuntimeTarget":
        if platform.python_implementation() != "CPython":
            raise UpdateRuntimeError(
                "verified software updates require the standard CPython runtime"
            )
        version = sys.version_info[:3]
        if version < (3, 9):
            raise UpdateRuntimeError(
                "verified software updates require Python 3.9.2 or newer"
            )
        if version[:2] == (3, 9) and version < (3, 9, 2):
            raise UpdateRuntimeError(
                "verified software updates require Python 3.9.2 or newer"
            )
        python_tag = f"cp{version[0]}{version[1]}"
        system = platform.system().lower()
        machine = platform.machine().lower()
        if machine in {"amd64", "x64"}:
            machine = "x86_64"
        elif machine in {"aarch64"}:
            machine = "arm64"
        if system == "darwin" and machine in {"x86_64", "arm64"}:
            target = f"macos-{machine}"
        elif system == "windows" and machine == "x86_64":
            target = "windows-x86_64"
        elif system == "linux" and machine in {"x86_64", "arm64"}:
            target = f"linux-{machine}"
        else:
            raise UpdateRuntimeError(
                f"verified software updates do not yet bundle wheels for {system}/{machine}"
            )
        return cls(python_tag=python_tag, target=target)


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _artifact(value: Mapping[str, Any], *, distribution: str, version: str) -> Dict[str, str]:
    filename = value.get("filename")
    digest = value.get("sha256")
    if not isinstance(filename, str) or not filename.endswith(".whl"):
        raise UpdateRuntimeError(f"locked {distribution} wheel filename is invalid")
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(char not in "0123456789abcdef" for char in digest)
    ):
        raise UpdateRuntimeError(f"locked {distribution} wheel digest is invalid")
    return {
        "distribution": distribution,
        "version": version,
        "filename": filename,
        "sha256": digest,
    }


def load_runtime_lock(path: Path) -> Dict[str, Any]:
    try:
        raw = path.read_bytes()
        value = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        raise UpdateRuntimeError(f"verified-update runtime lock is unreadable: {path}") from exc
    if not isinstance(value, dict) or value.get("schema_version") != 1:
        raise UpdateRuntimeError("verified-update runtime lock has an unsupported schema")
    # Validate the complete lock now, not only the current platform slice.
    locked_artifacts(value)
    return value


def locked_artifacts(lock: Mapping[str, Any]) -> List[Dict[str, str]]:
    artifacts: Dict[str, Dict[str, str]] = {}

    def include(item: Dict[str, str]) -> None:
        previous = artifacts.get(item["filename"])
        if previous is not None and previous != item:
            raise UpdateRuntimeError(
                f"runtime lock repeats {item['filename']} with different evidence"
            )
        artifacts[item["filename"]] = item

    common = lock.get("common")
    if not isinstance(common, list):
        raise UpdateRuntimeError("runtime lock common wheels are missing")
    for value in common:
        if not isinstance(value, dict):
            raise UpdateRuntimeError("runtime lock contains an invalid common wheel")
        distribution = value.get("distribution")
        version = value.get("version")
        if not isinstance(distribution, str) or not isinstance(version, str):
            raise UpdateRuntimeError("runtime lock common wheel identity is invalid")
        include(_artifact(value, distribution=distribution, version=version))

    crypto = lock.get("cryptography")
    if not isinstance(crypto, dict) or not isinstance(crypto.get("version"), str):
        raise UpdateRuntimeError("runtime lock cryptography section is invalid")
    crypto_files = crypto.get("files")
    if not isinstance(crypto_files, dict):
        raise UpdateRuntimeError("runtime lock cryptography wheels are missing")
    for value in crypto_files.values():
        if not isinstance(value, dict):
            raise UpdateRuntimeError("runtime lock cryptography wheel is invalid")
        include(
            _artifact(
                value,
                distribution="cryptography",
                version=crypto["version"],
            )
        )

    python = lock.get("python")
    if not isinstance(python, dict):
        raise UpdateRuntimeError("runtime lock Python matrix is missing")
    for python_tag, value in python.items():
        if not isinstance(python_tag, str) or not isinstance(value, dict):
            raise UpdateRuntimeError("runtime lock Python matrix is invalid")
        cffi = value.get("cffi")
        if not isinstance(cffi, dict) or not isinstance(cffi.get("version"), str):
            raise UpdateRuntimeError(f"runtime lock {python_tag} cffi section is invalid")
        files = cffi.get("files")
        if not isinstance(files, dict):
            raise UpdateRuntimeError(f"runtime lock {python_tag} cffi wheels are missing")
        for wheel in files.values():
            if not isinstance(wheel, dict):
                raise UpdateRuntimeError(f"runtime lock {python_tag} cffi wheel is invalid")
            include(_artifact(wheel, distribution="cffi", version=cffi["version"]))

    distributions = {item["distribution"] for item in artifacts.values()}
    if distributions != EXPECTED_DISTRIBUTIONS:
        raise UpdateRuntimeError(
            "runtime lock must contain exactly: "
            + ", ".join(sorted(EXPECTED_DISTRIBUTIONS))
        )
    return [artifacts[name] for name in sorted(artifacts)]


def select_runtime_artifacts(
    lock: Mapping[str, Any], target: RuntimeTarget
) -> List[Dict[str, str]]:
    python = lock.get("python")
    value = python.get(target.python_tag) if isinstance(python, dict) else None
    if not isinstance(value, dict):
        raise UpdateRuntimeError(
            f"verified software updates do not yet bundle wheels for {target.python_tag}"
        )
    targets = value.get("targets")
    if not isinstance(targets, list) or target.target not in targets:
        raise UpdateRuntimeError(
            f"verified software updates do not support {target.python_tag}/{target.target}"
        )
    common = lock.get("common")
    crypto = lock.get("cryptography")
    cffi = value.get("cffi")
    if not isinstance(common, list) or not isinstance(crypto, dict) or not isinstance(cffi, dict):
        raise UpdateRuntimeError("verified-update runtime lock is incomplete")
    crypto_files = crypto.get("files")
    cffi_files = cffi.get("files")
    if not isinstance(crypto_files, dict) or not isinstance(cffi_files, dict):
        raise UpdateRuntimeError("verified-update runtime target matrix is incomplete")
    crypto_wheel = crypto_files.get(target.target)
    cffi_wheel = cffi_files.get(target.target)
    if not isinstance(crypto_wheel, dict) or not isinstance(cffi_wheel, dict):
        raise UpdateRuntimeError(
            f"verified-update wheels are missing for {target.python_tag}/{target.target}"
        )
    selected = [
        _artifact(item, distribution=item["distribution"], version=item["version"])
        for item in common
    ]
    selected.append(
        _artifact(
            crypto_wheel,
            distribution="cryptography",
            version=str(crypto["version"]),
        )
    )
    selected.append(
        _artifact(cffi_wheel, distribution="cffi", version=str(cffi["version"]))
    )
    if {item["distribution"] for item in selected} != EXPECTED_DISTRIBUTIONS:
        raise UpdateRuntimeError("verified-update target did not resolve one complete runtime")
    return sorted(selected, key=lambda item: item["distribution"])


def _safe_https_url(value: Any, hostname: str) -> bool:
    if not isinstance(value, str):
        return False
    parsed = urllib.parse.urlparse(value)
    return bool(
        parsed.scheme == "https"
        and parsed.hostname == hostname
        and parsed.port is None
        and parsed.username is None
        and parsed.password is None
    )


def _bounded_response_bytes(response: Any, *, max_bytes: int) -> bytes:
    declared = response.headers.get("Content-Length")
    if declared is not None:
        try:
            if int(declared) > max_bytes:
                raise UpdateRuntimeError("verified-update download exceeded its size limit")
        except ValueError as exc:
            raise UpdateRuntimeError("verified-update download length is invalid") from exc
    payload = response.read(max_bytes + 1)
    if len(payload) > max_bytes:
        raise UpdateRuntimeError("verified-update download exceeded its size limit")
    return payload


def fetch_locked_artifact(
    item: Mapping[str, str],
    *,
    opener: Optional[Callable[..., Any]] = None,
) -> bytes:
    """Fetch one official wheel whose identity remains wholly lock-authorized."""

    open_url = opener or urllib.request.urlopen
    distribution = urllib.parse.quote(item["distribution"], safe="")
    version = urllib.parse.quote(item["version"], safe="")
    metadata_url = f"https://pypi.org/pypi/{distribution}/{version}/json"
    request = urllib.request.Request(
        metadata_url,
        headers={
            "Accept": "application/json",
            "User-Agent": "Agentic-Librarian-Verified-Update/2.0.5",
        },
    )
    try:
        with open_url(request, timeout=30) as response:
            if not _safe_https_url(response.geturl(), "pypi.org"):
                raise UpdateRuntimeError("official wheel metadata redirected unexpectedly")
            metadata_bytes = _bounded_response_bytes(
                response, max_bytes=PYPI_METADATA_MAX_BYTES
            )
        metadata = json.loads(metadata_bytes)
    except UpdateRuntimeError:
        raise
    except (OSError, urllib.error.URLError, json.JSONDecodeError) as exc:
        raise UpdateRuntimeError(
            f"could not retrieve the official metadata for {item['distribution']}"
        ) from exc
    urls = metadata.get("urls") if isinstance(metadata, dict) else None
    candidates = [
        value
        for value in urls or []
        if isinstance(value, dict)
        and value.get("filename") == item["filename"]
        and value.get("packagetype") == "bdist_wheel"
    ]
    if len(candidates) != 1:
        raise UpdateRuntimeError(
            f"official metadata does not contain the locked wheel {item['filename']}"
        )
    candidate = candidates[0]
    if candidate.get("digests", {}).get("sha256") != item["sha256"]:
        raise UpdateRuntimeError(
            f"official metadata digest changed for {item['filename']}"
        )
    wheel_url = candidate.get("url")
    if not _safe_https_url(wheel_url, "files.pythonhosted.org"):
        raise UpdateRuntimeError(
            f"official metadata returned an unsafe wheel URL for {item['filename']}"
        )
    wheel_request = urllib.request.Request(
        wheel_url,
        headers={"User-Agent": "Agentic-Librarian-Verified-Update/2.0.5"},
    )
    try:
        with open_url(wheel_request, timeout=60) as response:
            if not _safe_https_url(response.geturl(), "files.pythonhosted.org"):
                raise UpdateRuntimeError("official wheel download redirected unexpectedly")
            payload = _bounded_response_bytes(response, max_bytes=WHEEL_MAX_BYTES)
    except UpdateRuntimeError:
        raise
    except (OSError, urllib.error.URLError) as exc:
        raise UpdateRuntimeError(
            f"could not download the locked wheel {item['filename']}"
        ) from exc
    if _sha256_bytes(payload) != item["sha256"]:
        raise UpdateRuntimeError(
            f"downloaded wheel digest mismatch: {item['filename']}"
        )
    return payload


def _safe_wheel_path(name: str) -> PurePosixPath:
    if not name or "\\" in name or "\x00" in name:
        raise UpdateRuntimeError("wheel contains an unsafe path")
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise UpdateRuntimeError(f"wheel contains an unsafe path: {name}")
    return path


def _installed_wheel_path(path: PurePosixPath) -> Optional[PurePosixPath]:
    for index, part in enumerate(path.parts):
        if part.endswith(".data"):
            if index + 2 > len(path.parts):
                raise UpdateRuntimeError("wheel .data path is incomplete")
            scheme = path.parts[index + 1]
            if scheme not in {"purelib", "platlib"}:
                # Runtime dependencies must never install scripts, headers, or
                # arbitrary data outside the private site-packages root.
                return None
            remainder = path.parts[index + 2 :]
            if not remainder:
                return None
            return PurePosixPath(*remainder)
    return path


def extract_wheel_bytes(data: bytes, destination: Path, *, filename: str) -> None:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise UpdateRuntimeError(f"locked wheel is not a ZIP archive: {filename}") from exc
    with archive:
        for info in archive.infolist():
            path = _safe_wheel_path(info.filename)
            mode = info.external_attr >> 16
            file_type = stat.S_IFMT(mode)
            if file_type and not (
                stat.S_ISREG(mode) or stat.S_ISDIR(mode)
            ):
                raise UpdateRuntimeError(f"wheel contains a special file: {info.filename}")
            installed = _installed_wheel_path(path)
            if installed is None:
                continue
            target = destination.joinpath(*installed.parts)
            try:
                target.resolve().relative_to(destination.resolve())
            except ValueError as exc:
                raise UpdateRuntimeError(f"wheel escaped its runtime: {info.filename}") from exc
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            payload = archive.read(info)
            if target.exists():
                if target.read_bytes() != payload:
                    raise UpdateRuntimeError(
                        f"locked wheels collide at {installed.as_posix()}"
                    )
                continue
            with target.open("xb") as handle:
                handle.write(payload)


def _tree_sha256(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(
        item
        for item in root.rglob("*")
        if item.is_file()
        and item.suffix != ".pyc"
        and "__pycache__" not in item.parts
    ):
        relative = path.relative_to(root).as_posix().encode("utf-8")
        payload = path.read_bytes()
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)
        digest.update(len(payload).to_bytes(8, "big"))
        digest.update(payload)
    return digest.hexdigest()


def _probe_runtime(site_packages: Path) -> None:
    probe = r'''
import sys
sys.path.insert(0, sys.argv[1])
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import cffi, packaging, pycparser, typing_extensions
private_key = Ed25519PrivateKey.generate()
message = b"agentic-librarian-private-update-runtime"
signature = private_key.sign(message)
private_key.public_key().verify(signature, message)
'''
    completed = subprocess.run(
        [sys.executable, "-I", "-B", "-c", probe, str(site_packages)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if completed.returncode != 0:
        detail = completed.stderr.strip().splitlines()[-1:] or ["import probe failed"]
        raise UpdateRuntimeError(
            "bundled verified-update runtime failed its cryptographic probe: "
            + detail[0]
        )


def _activate(site_packages: Path) -> None:
    value = str(site_packages)
    if value not in sys.path:
        sys.path.insert(0, value)


def ensure_update_runtime(
    root: Path,
    *,
    target: Optional[RuntimeTarget] = None,
    artifact_loader: Optional[Callable[[Mapping[str, str]], bytes]] = None,
) -> Path:
    root = root.resolve()
    selected_target = target or RuntimeTarget.current()
    lock_path = resolve_relative(root, RUNTIME_LOCK_REL)
    lock_bytes = lock_path.read_bytes() if lock_path.is_file() else b""
    lock_sha256 = _sha256_bytes(lock_bytes)
    lock = load_runtime_lock(lock_path)
    selected = select_runtime_artifacts(lock, selected_target)
    runtime_name = (
        f"{lock_sha256[:16]}-{selected_target.python_tag}-{selected_target.target}"
    )
    runtime_base = resolve_relative(root, RUNTIME_INSTALL_REL)
    destination = runtime_base / runtime_name
    site_packages = destination / "site-packages"
    evidence_path = destination / "evidence.json"

    with file_lock(root, "product-update-runtime"):
        if site_packages.is_dir() and evidence_path.is_file():
            try:
                evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                evidence = {}
            if (
                evidence.get("lock_sha256") == lock_sha256
                and evidence.get("python_tag") == selected_target.python_tag
                and evidence.get("target") == selected_target.target
                and evidence.get("artifacts") == selected
                and evidence.get("tree_sha256") == _tree_sha256(site_packages)
            ):
                _probe_runtime(site_packages)
                _activate(site_packages)
                return site_packages
            raise UpdateRuntimeError(
                "the private verified-update runtime changed; remove its generated "
                f"folder and check again: {destination}"
            )

        if destination.exists():
            raise UpdateRuntimeError(
                "the private verified-update runtime is incomplete; remove its generated "
                f"folder and check again: {destination}"
            )
        runtime_base.mkdir(parents=True, exist_ok=True)
        temporary = Path(
            tempfile.mkdtemp(prefix=f".{runtime_name}.partial-", dir=runtime_base)
        )
        try:
            temporary_site = temporary / "site-packages"
            temporary_site.mkdir()
            load_artifact = artifact_loader or fetch_locked_artifact
            for item in selected:
                payload = load_artifact(item)
                if _sha256_bytes(payload) != item["sha256"]:
                    raise UpdateRuntimeError(
                        f"locked wheel digest mismatch: {item['filename']}"
                    )
                extract_wheel_bytes(
                    payload,
                    temporary_site,
                    filename=item["filename"],
                )
            tree_sha256 = _tree_sha256(temporary_site)
            _probe_runtime(temporary_site)
            atomic_write_json(
                temporary / "evidence.json",
                {
                    "schema_version": 1,
                    "lock_sha256": lock_sha256,
                    "python_tag": selected_target.python_tag,
                    "target": selected_target.target,
                    "artifacts": selected,
                    "tree_sha256": tree_sha256,
                },
            )
            os.replace(temporary, destination)
        finally:
            if temporary.exists():
                shutil.rmtree(temporary)
        _activate(site_packages)
        return site_packages
