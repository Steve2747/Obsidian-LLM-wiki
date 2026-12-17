"""Ed25519 release signing and trusted-key helpers."""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path
from typing import Mapping, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from .errors import ContractError, TrustError


def b64url_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def b64url_decode(value: str) -> bytes:
    if not isinstance(value, str) or not value:
        raise ContractError("expected non-empty base64url text")
    try:
        padding = "=" * (-len(value) % 4)
        decoded = base64.b64decode(value + padding, altchars=b"-_", validate=True)
    except (ValueError, TypeError) as exc:
        raise ContractError("invalid base64url text") from exc
    if b64url_encode(decoded) != value:
        raise ContractError("base64url text is not canonical")
    return decoded


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path, *, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def generate_private_key(path: Path, *, password: Optional[bytes] = None) -> None:
    """Create a new private signing key without ever overwriting an existing key."""

    if path.exists():
        raise FileExistsError("refusing to overwrite signing key: %s" % path)
    path.parent.mkdir(parents=True, exist_ok=True)
    key = Ed25519PrivateKey.generate()
    encryption = (
        serialization.BestAvailableEncryption(password)
        if password
        else serialization.NoEncryption()
    )
    encoded = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=encryption,
    )
    descriptor = path.open("xb")
    try:
        descriptor.write(encoded)
    finally:
        descriptor.close()
    path.chmod(0o600)


def load_private_key(path: Path, *, password: Optional[bytes] = None) -> Ed25519PrivateKey:
    key = serialization.load_pem_private_key(path.read_bytes(), password=password)
    if not isinstance(key, Ed25519PrivateKey):
        raise ContractError("private key is not Ed25519")
    return key


def public_key_text(private_key: Ed25519PrivateKey) -> str:
    raw = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return b64url_encode(raw)


def load_public_key(value: str) -> Ed25519PublicKey:
    raw = b64url_decode(value)
    if len(raw) != 32:
        raise ContractError("Ed25519 public key must contain 32 bytes")
    return Ed25519PublicKey.from_public_bytes(raw)


def sign(private_key: Ed25519PrivateKey, value: bytes) -> str:
    return b64url_encode(private_key.sign(value))


def verify_signature(public_key: Ed25519PublicKey, signature: str, value: bytes) -> None:
    try:
        public_key.verify(b64url_decode(signature), value)
    except InvalidSignature as exc:
        raise TrustError("Ed25519 signature verification failed") from exc


def require_trusted_key(trusted_keys: Mapping[str, str], key_id: str) -> Ed25519PublicKey:
    if key_id not in trusted_keys:
        raise TrustError("untrusted signing key: %s" % key_id)
    return load_public_key(trusted_keys[key_id])
