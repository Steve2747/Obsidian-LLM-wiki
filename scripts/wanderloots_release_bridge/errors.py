"""Typed, user-safe failures for fail-closed delivery operations."""


class ReleaseBridgeError(Exception):
    """Base class for expected release-bridge failures."""


class ContractError(ReleaseBridgeError):
    """Input does not satisfy the versioned protocol contract."""


class TrustError(ReleaseBridgeError):
    """Signature, digest, key, freshness, or edge validation failed."""


class DownloadError(ReleaseBridgeError):
    """A bounded network download could not be completed safely."""


class ArchiveError(ReleaseBridgeError):
    """A package archive is unsafe, inconsistent, or malformed."""


class AuthorizationError(ReleaseBridgeError):
    """Member authorization was denied, expired, or invalid."""
