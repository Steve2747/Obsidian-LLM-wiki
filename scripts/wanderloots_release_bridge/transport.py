"""Small bounded HTTPS transport with deliberate redirect behavior."""

from __future__ import annotations

import hashlib
import os
import urllib.error
import urllib.parse
import urllib.request
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional

from .canonical import canonical_json_bytes, load_json_bytes
from .errors import DownloadError


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


@dataclass(frozen=True)
class TransportResponse:
    status: int
    headers: Mapping[str, str]
    body: bytes
    url: str


class BoundedTransport:
    """Synchronous transport suitable for a thin launcher or background worker."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 20.0,
        max_redirects: int = 3,
        allow_http_for_tests: bool = False,
        user_agent: str = "Wanderloots-Release-Bridge/0.1",
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_redirects = max_redirects
        self.allow_http_for_tests = allow_http_for_tests
        self.user_agent = user_agent
        self._opener = urllib.request.build_opener(_NoRedirect())

    def _validate_url(self, value: str) -> urllib.parse.ParseResult:
        parsed = urllib.parse.urlparse(value)
        allowed = {"https"}
        if self.allow_http_for_tests:
            allowed.add("http")
        if parsed.scheme not in allowed or not parsed.netloc:
            raise DownloadError("transport URL must use an allowed absolute scheme")
        if parsed.username or parsed.password or parsed.fragment:
            raise DownloadError("transport URL contains forbidden credentials or fragment")
        return parsed

    def _open(
        self,
        method: str,
        url: str,
        *,
        headers: Optional[Mapping[str, str]] = None,
        body: Optional[bytes] = None,
    ):
        current_url = url
        current_headers = dict(headers or {})
        current_headers.setdefault("User-Agent", self.user_agent)
        for redirect_count in range(self.max_redirects + 1):
            current_parsed = self._validate_url(current_url)
            request = urllib.request.Request(
                current_url,
                data=body,
                headers=current_headers,
                method=method,
            )
            try:
                return self._opener.open(request, timeout=self.timeout_seconds), current_url
            except urllib.error.HTTPError as exc:
                if exc.code not in (301, 302, 303, 307, 308):
                    detail = exc.read(4096).decode("utf-8", "replace")
                    raise DownloadError(
                        "HTTP %d from delivery service: %s" % (exc.code, detail)
                    ) from exc
                if redirect_count >= self.max_redirects:
                    raise DownloadError("delivery redirect limit exceeded") from exc
                location = exc.headers.get("Location")
                if not location:
                    raise DownloadError("delivery redirect lacks a location") from exc
                next_url = urllib.parse.urljoin(current_url, location)
                next_parsed = self._validate_url(next_url)
                if next_parsed.scheme != current_parsed.scheme and not self.allow_http_for_tests:
                    raise DownloadError(
                        "delivery redirect attempted to change transport security"
                    ) from exc
                if next_parsed.netloc != current_parsed.netloc:
                    current_headers.pop("Authorization", None)
                if exc.code == 303:
                    method = "GET"
                    body = None
                    current_headers.pop("Content-Type", None)
                current_url = next_url
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise DownloadError("delivery request failed: %s" % exc) from exc
        raise DownloadError("unreachable redirect state")

    def request_bytes(
        self,
        method: str,
        url: str,
        *,
        headers: Optional[Mapping[str, str]] = None,
        body: Optional[bytes] = None,
        max_bytes: int = 1024 * 1024,
    ) -> TransportResponse:
        response, final_url = self._open(method, url, headers=headers, body=body)
        with response:
            content_length = response.headers.get("Content-Length")
            if content_length is not None:
                try:
                    if int(content_length) > max_bytes:
                        raise DownloadError("response exceeds declared byte limit")
                except ValueError as exc:
                    raise DownloadError("invalid Content-Length response header") from exc
            value = response.read(max_bytes + 1)
            if len(value) > max_bytes:
                raise DownloadError("response exceeds byte limit")
            return TransportResponse(
                status=response.status,
                headers={key.lower(): value for key, value in response.headers.items()},
                body=value,
                url=final_url,
            )

    def request_json(
        self,
        method: str,
        url: str,
        *,
        value=None,
        headers: Optional[Mapping[str, str]] = None,
        max_bytes: int = 1024 * 1024,
    ):
        request_headers = dict(headers or {})
        body = None
        if value is not None:
            body = canonical_json_bytes(value)
            request_headers["Content-Type"] = "application/json"
        request_headers.setdefault("Accept", "application/json")
        response = self.request_bytes(
            method, url, headers=request_headers, body=body, max_bytes=max_bytes
        )
        return load_json_bytes(response.body, max_bytes=max_bytes), response

    def download(
        self,
        url: str,
        destination: Path,
        *,
        headers: Optional[Mapping[str, str]],
        expected_length: int,
        expected_sha256: str,
    ) -> TransportResponse:
        if destination.exists():
            raise DownloadError("refusing to overwrite an existing download")
        destination.parent.mkdir(parents=True, exist_ok=True)
        response, final_url = self._open("GET", url, headers=headers)
        digest = hashlib.sha256()
        written = 0
        try:
            with response, destination.open("xb") as handle:
                content_length = response.headers.get("Content-Length")
                if content_length is not None:
                    try:
                        if int(content_length) != expected_length:
                            raise DownloadError(
                                "download Content-Length does not match signed metadata"
                            )
                    except ValueError as exc:
                        raise DownloadError("invalid download Content-Length header") from exc
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > expected_length:
                        raise DownloadError("download exceeds signed package length")
                    digest.update(chunk)
                    handle.write(chunk)
                handle.flush()
                os.fsync(handle.fileno())
            if written != expected_length:
                raise DownloadError("download ended before signed package length")
            if digest.hexdigest() != expected_sha256:
                raise DownloadError("download digest does not match signed metadata")
            return TransportResponse(
                status=response.status,
                headers={key.lower(): value for key, value in response.headers.items()},
                body=b"",
                url=final_url,
            )
        except Exception:
            with suppress(FileNotFoundError):
                destination.unlink()
            raise
