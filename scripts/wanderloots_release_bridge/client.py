"""Product-independent check, authorize, download, verify, and stage client."""

from __future__ import annotations

import hashlib
import secrets
import time
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Mapping, Optional
from urllib.parse import urlparse

from .archive import DEFAULT_ARCHIVE_LIMITS, ArchiveLimits, stage_verified_package
from .canonical import load_json_bytes
from .channel import DEFAULT_CHANNEL_POLICY, ChannelPolicy, verify_channel
from .crypto import b64url_decode, b64url_encode
from .errors import AuthorizationError, ContractError, DownloadError, ReleaseBridgeError
from .models import (
    AuthorizationSession,
    DownloadedRelease,
    DownloadGrant,
    ReleaseOffer,
    VerifiedDelivery,
)
from .transport import BoundedTransport
from .validation import (
    parse_time,
    require_exact_keys,
    require_int,
    require_mapping,
    require_text,
)


class ReleaseBridgeClient:
    def __init__(
        self,
        *,
        trusted_keys: Mapping[str, str],
        transport: Optional[BoundedTransport] = None,
        browser_open: Callable[[str], bool] = webbrowser.open,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.trusted_keys = dict(trusted_keys)
        self.transport = transport or BoundedTransport()
        self.browser_open = browser_open
        self.sleep = sleep

    @staticmethod
    def new_verifier() -> str:
        return b64url_encode(secrets.token_bytes(32))

    @staticmethod
    def challenge_for(verifier: str) -> str:
        raw = b64url_decode(verifier)
        if len(raw) != 32:
            raise ContractError("authorization verifier must contain 32 bytes")
        return b64url_encode(hashlib.sha256(verifier.encode("ascii")).digest())

    def _endpoint_origin(self, value: str, name: str):
        text = require_text(value, name, maximum=2048)
        parsed = urlparse(text)
        allowed = {"https"}
        if self.transport.allow_http_for_tests:
            allowed.add("http")
        if (
            parsed.scheme not in allowed
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.fragment
        ):
            raise ContractError("%s must use an allowed absolute URL" % name)
        try:
            port = parsed.port
        except ValueError as exc:
            raise ContractError("%s contains an invalid port" % name) from exc
        if port is None:
            port = 443 if parsed.scheme == "https" else 80
        return parsed.scheme, parsed.hostname.lower(), port

    def check(
        self,
        channel_url: str,
        *,
        product_id: str,
        channel_id: str,
        installed_version: str,
        bootstrap_version: str,
        minimum_sequence: int = 0,
        now: Optional[datetime] = None,
        policy: ChannelPolicy = DEFAULT_CHANNEL_POLICY,
    ) -> ReleaseOffer:
        response = self.transport.request_bytes("GET", channel_url, max_bytes=256 * 1024)
        channel = load_json_bytes(response.body, max_bytes=256 * 1024)
        return verify_channel(
            channel,
            trusted_keys=self.trusted_keys,
            expected_product_id=product_id,
            expected_channel_id=channel_id,
            installed_version=installed_version,
            bootstrap_version=bootstrap_version,
            minimum_sequence=minimum_sequence,
            now=now,
            policy=policy,
        )

    def start_authorization(self, offer: ReleaseOffer, verifier: str) -> AuthorizationSession:
        request = {
            "schema_version": 1,
            "product_id": offer.product_id,
            "channel_id": offer.channel_id,
            "version": offer.version,
            "package_sha256": offer.package_sha256,
            "challenge": self.challenge_for(verifier),
            "challenge_method": "S256",
        }
        raw, _ = self.transport.request_json(
            "POST", offer.authorization_start_url, value=request, max_bytes=64 * 1024
        )
        value = require_mapping(raw, "authorization response")
        require_exact_keys(
            value,
            (
                "schema_version",
                "authorization_id",
                "browser_url",
                "poll_token",
                "expires_at",
                "poll_interval_seconds",
            ),
        )
        if value["schema_version"] != 1:
            raise ContractError("unsupported authorization response schema")
        authorization_id = require_text(value["authorization_id"], "authorization_id", maximum=32)
        if len(authorization_id) != 32 or any(
            character not in "0123456789abcdef" for character in authorization_id
        ):
            raise ContractError("authorization_id must contain 32 hexadecimal characters")
        browser_url = require_text(value["browser_url"], "browser_url", maximum=2048)
        start_origin = self._endpoint_origin(
            offer.authorization_start_url, "authorization start_url"
        )
        if self._endpoint_origin(browser_url, "browser_url") != start_origin:
            raise ContractError("browser_url must share the authorization service origin")
        poll_url = offer.authorization_start_url.rstrip("/") + "/%s/poll" % authorization_id
        poll_token = require_text(value["poll_token"], "poll_token", maximum=128)
        if len(b64url_decode(poll_token)) < 32:
            raise ContractError("poll token is too short")
        expires_at = require_text(value["expires_at"], "expires_at", maximum=40)
        parse_time(expires_at, "expires_at")
        interval = require_int(
            value["poll_interval_seconds"], "poll_interval_seconds", minimum=1, maximum=30
        )
        return AuthorizationSession(
            authorization_id=authorization_id,
            browser_url=browser_url,
            poll_url=poll_url,
            poll_token=poll_token,
            expires_at=expires_at,
            poll_interval_seconds=interval,
        )

    def wait_for_grant(
        self,
        session: AuthorizationSession,
        verifier: str,
        *,
        open_browser: bool = True,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> DownloadGrant:
        if open_browser and not self.browser_open(session.browser_url):
            raise AuthorizationError("could not open the authorization page")
        poll_url = session.poll_url
        expires_at = parse_time(session.expires_at, "authorization expires_at")
        authorized = False
        while now().astimezone(timezone.utc) < expires_at:
            request = {"schema_version": 1, "poll_token": session.poll_token}
            if authorized:
                request["verifier"] = verifier
            raw, _ = self.transport.request_json(
                "POST", poll_url, value=request, max_bytes=64 * 1024
            )
            value = require_mapping(raw, "authorization poll response")
            require_exact_keys(value, ("schema_version", "status", "expires_at"), ("grant",))
            if value["schema_version"] != 1:
                raise ContractError("unsupported authorization poll schema")
            response_expiry = parse_time(value["expires_at"], "poll expires_at")
            if response_expiry != expires_at:
                raise ContractError("authorization expiry changed while polling")
            status = require_text(value["status"], "authorization status", maximum=20)
            if status == "pending":
                self.sleep(session.poll_interval_seconds)
                continue
            if status == "authorized" and "grant" not in value:
                authorized = True
                continue
            if status == "authorized" and "grant" in value:
                grant = require_mapping(value["grant"], "download grant")
                require_exact_keys(grant, ("token", "download_url", "expires_at"))
                token = require_text(grant["token"], "grant token", maximum=128)
                if len(b64url_decode(token)) < 32:
                    raise ContractError("download grant is too short")
                download_url = require_text(grant["download_url"], "download_url", maximum=2048)
                if self._endpoint_origin(download_url, "download_url") != self._endpoint_origin(
                    poll_url, "poll_url"
                ):
                    raise ContractError("download_url must share the authorization service origin")
                grant_expires_at = require_text(grant["expires_at"], "grant expires_at", maximum=40)
                if parse_time(grant_expires_at, "grant expires_at") <= now().astimezone(
                    timezone.utc
                ):
                    raise AuthorizationError("download grant is already expired")
                return DownloadGrant(
                    token=token,
                    download_url=download_url,
                    expires_at=grant_expires_at,
                )
            if status in ("denied", "expired", "consumed"):
                raise AuthorizationError("authorization ended with status: %s" % status)
            raise ContractError("unknown authorization status: %s" % status)
        raise AuthorizationError("authorization session expired")

    def download(
        self, offer: ReleaseOffer, grant: DownloadGrant, destination: Path
    ) -> DownloadedRelease:
        response = self.transport.download(
            grant.download_url,
            destination,
            headers={"Authorization": "Bearer " + grant.token},
            expected_length=offer.package_length,
            expected_sha256=offer.package_sha256,
        )
        download_id = response.headers.get("x-wrb-download-id")
        acknowledgement_token = response.headers.get("x-wrb-acknowledgement-token")
        acknowledgement_url = response.headers.get("x-wrb-acknowledgement-url")
        if not download_id or not acknowledgement_token or not acknowledgement_url:
            destination.unlink(missing_ok=True)
            raise DownloadError("protected download omitted acknowledgement headers")
        if len(download_id) != 32 or any(
            character not in "0123456789abcdef" for character in download_id
        ):
            destination.unlink(missing_ok=True)
            raise DownloadError("protected download returned an invalid download ID")
        try:
            if len(b64url_decode(acknowledgement_token)) < 32:
                raise DownloadError("protected download acknowledgement token is too short")
            if self._endpoint_origin(
                acknowledgement_url, "acknowledgement_url"
            ) != self._endpoint_origin(grant.download_url, "download_url"):
                raise DownloadError("acknowledgement_url must share the protected-download origin")
        except ContractError as exc:
            destination.unlink(missing_ok=True)
            raise DownloadError(str(exc)) from exc
        return DownloadedRelease(
            path=destination,
            download_id=download_id,
            acknowledgement_token=acknowledgement_token,
            acknowledgement_url=acknowledgement_url,
        )

    def acknowledge(
        self, downloaded: DownloadedRelease, offer: ReleaseOffer, verified_at: str
    ) -> None:
        raw, _ = self.transport.request_json(
            "POST",
            downloaded.acknowledgement_url,
            value={
                "schema_version": 1,
                "download_id": downloaded.download_id,
                "acknowledgement_token": downloaded.acknowledgement_token,
                "package_sha256": offer.package_sha256,
                "verified_at": verified_at,
            },
            max_bytes=64 * 1024,
        )
        value = require_mapping(raw, "download acknowledgement response")
        require_exact_keys(value, ("schema_version", "status"))
        if value["schema_version"] != 1 or value["status"] != "verified":
            raise DownloadError("delivery service did not accept verified acknowledgement")

    def deliver(
        self,
        offer: ReleaseOffer,
        grant: DownloadGrant,
        *,
        stage_parent: Path,
        now: Optional[datetime] = None,
        limits: ArchiveLimits = DEFAULT_ARCHIVE_LIMITS,
    ) -> VerifiedDelivery:
        downloads = stage_parent / ".downloads"
        destination = downloads / (offer.package_sha256 + ".zip")
        downloaded = self.download(offer, grant, destination)
        package = stage_verified_package(
            downloaded.path,
            offer,
            trusted_keys=self.trusted_keys,
            stage_parent=stage_parent,
            now=now,
            limits=limits,
        )
        acknowledged = False
        acknowledgement_error = None
        try:
            self.acknowledge(downloaded, offer, package.verified_at)
            acknowledged = True
        except ReleaseBridgeError as exc:
            acknowledgement_error = str(exc)
        finally:
            downloaded.path.unlink(missing_ok=True)
        return VerifiedDelivery(
            package=package,
            download_id=downloaded.download_id,
            acknowledged=acknowledged,
            acknowledgement_error=acknowledgement_error,
        )
