"""SSRF-protected HTTP fetching for research sources.

Security controls:
- HTTP/HTTPS only; credentials in URLs are rejected.
- Hostnames are resolved and every resolved address must be global.
- Redirects are followed manually and revalidated at every hop.
- The connected peer address is checked after the connection is established.
- Timeouts, response-size limits and content-type allowlists are enforced.
- Public web content is returned as untrusted text; it is never executed.
"""

from __future__ import annotations

import ipaddress
import logging
import socket
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import httpx

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_LOCAL_HOSTNAMES = {"localhost", "localhost.localdomain", "ip6-localhost"}


class FetchError(Exception):
    """Raised when a URL cannot be safely or successfully fetched."""


@dataclass
class FetchResult:
    url: str
    final_url: str
    status_code: int
    content_type: str | None
    text: str
    size_bytes: int
    metadata: dict[str, object] = field(default_factory=dict)


def _is_public_address(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return ip.is_global and not (
        ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified
    )


class SafeWebFetcher:
    def __init__(
        self,
        *,
        settings: Settings | None = None,
        timeout_seconds: float | None = None,
        max_bytes: int | None = None,
        max_redirects: int | None = None,
        allowed_content_types: set[str] | None = None,
        allowed_ports: set[int] | None = None,
        user_agent: str | None = None,
        resolver=None,  # type: ignore[no-untyped-def]
    ) -> None:
        self.settings = settings or get_settings()
        self.timeout_seconds = timeout_seconds or self.settings.fetch_timeout_seconds
        self.max_bytes = max_bytes or self.settings.fetch_max_bytes
        self.max_redirects = max_redirects if max_redirects is not None else self.settings.fetch_max_redirects
        self.allowed_content_types = allowed_content_types or self.settings.allowed_content_types
        self.allowed_ports = allowed_ports or self.settings.allowed_fetch_ports
        self.user_agent = user_agent or self.settings.fetch_user_agent
        self._resolver = resolver or socket.getaddrinfo

    def validate_url(self, url: str) -> str:
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"}:
            raise FetchError("Only http and https URLs are allowed")
        if parsed.username or parsed.password:
            raise FetchError("Credentials in URLs are not allowed")
        if not parsed.hostname:
            raise FetchError("URL must contain a hostname")

        hostname = parsed.hostname.rstrip(".").lower()
        if hostname in _LOCAL_HOSTNAMES or hostname.endswith((".localhost", ".local", ".internal", ".home.arpa")):
            raise FetchError("Local hostnames are not allowed")

        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        if port not in self.allowed_ports:
            raise FetchError(f"Port {port} is not allowed")

        try:
            ipaddress.ip_address(hostname)
        except ValueError:
            self._validate_hostname_resolution(hostname, port)
        else:
            if not _is_public_address(hostname):
                raise FetchError("Private, loopback or reserved IP addresses are not allowed")
        return url

    def _validate_hostname_resolution(self, hostname: str, port: int) -> None:
        try:
            addresses = {info[4][0] for info in self._resolver(hostname, port, type=socket.SOCK_STREAM)}
        except socket.gaierror as exc:
            raise FetchError(f"DNS resolution failed: {exc}") from exc
        if not addresses:
            raise FetchError("DNS resolution returned no addresses")
        if any(not _is_public_address(address) for address in addresses):
            raise FetchError("Hostname resolves to a private, loopback or reserved address")

    def _build_headers(self, extra_headers: Mapping[str, str] | None = None) -> dict[str, str]:
        """Start from the default headers and merge caller-supplied overrides.

        Header names are compared case-insensitively so an extension can
        override ``User-Agent`` without producing a duplicate header.
        """
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.1",
            "Accept-Language": "en-US,en;q=0.8,fa;q=0.6",
        }
        for name, value in (extra_headers or {}).items():
            for existing in [key for key in headers if key.lower() == name.lower()]:
                del headers[existing]
            headers[name] = value
        return headers

    def fetch(
        self,
        url: str,
        *,
        extra_headers: Mapping[str, str] | None = None,
        allowed_content_types: set[str] | None = None,
    ) -> FetchResult:
        current = url
        headers = self._build_headers(extra_headers)
        allowed = allowed_content_types if allowed_content_types is not None else self.allowed_content_types
        try:
            with httpx.Client(
                timeout=httpx.Timeout(self.timeout_seconds),
                follow_redirects=False,
                headers=headers,
                trust_env=False,
            ) as client:
                for _ in range(self.max_redirects + 1):
                    self.validate_url(current)
                    with client.stream("GET", current) as response:
                        self._validate_peer(response)
                        if response.status_code in _REDIRECT_STATUSES:
                            location = response.headers.get("location")
                            if not location:
                                raise FetchError("Redirect response missing Location header")
                            current = urljoin(str(response.url), location)
                            continue

                        if response.status_code >= 400:
                            raise FetchError(f"Upstream returned HTTP {response.status_code}")

                        metadata = {
                            "content_type": None,
                            "etag": response.headers.get("etag"),
                            "last_modified": response.headers.get("last-modified"),
                        }

                        if response.status_code == 304:
                            # Conditional requests are a success, not an error:
                            # there is simply no body to return.
                            return FetchResult(
                                url=url,
                                final_url=str(response.url),
                                status_code=304,
                                content_type=None,
                                text="",
                                size_bytes=0,
                                metadata=metadata,
                            )

                        content_type_header = response.headers.get("content-type", "")
                        content_type = content_type_header.split(";")[0].strip().lower()
                        if content_type and content_type not in allowed:
                            raise FetchError(f"Content type '{content_type}' is not allowed")

                        chunks: list[bytes] = []
                        size = 0
                        for chunk in response.iter_bytes():
                            size += len(chunk)
                            if size > self.max_bytes:
                                raise FetchError("Response exceeds the maximum allowed size")
                            chunks.append(chunk)

                        raw = b"".join(chunks)
                        encoding = response.charset_encoding or "utf-8"
                        try:
                            text = raw.decode(encoding, errors="replace")
                        except LookupError:
                            text = raw.decode("utf-8", errors="replace")

                        metadata["content_type"] = content_type or None
                        return FetchResult(
                            url=url,
                            final_url=str(response.url),
                            status_code=response.status_code,
                            content_type=content_type or None,
                            text=text,
                            size_bytes=size,
                            metadata=metadata,
                        )
                raise FetchError("Too many redirects")
        except httpx.TimeoutException as exc:
            raise FetchError("Request timed out") from exc
        except httpx.HTTPError as exc:
            raise FetchError(f"HTTP request failed: {exc}") from exc

    @staticmethod
    def _validate_peer(response: httpx.Response) -> None:
        """Verify the actual peer address when the transport exposes it."""

        stream = response.extensions.get("network_stream")
        if stream is None:
            return
        peer = None
        try:
            peer = stream.get_extra_info("server_addr")
        except Exception:
            peer = None
        if peer is None:
            try:
                peer = stream.get_extra_info("peername")
            except Exception:
                peer = None
        if peer is None:
            return
        address = peer[0] if isinstance(peer, tuple) else str(peer)
        if not _is_public_address(address):
            raise FetchError("Connected peer address is not public")


__all__ = ["FetchError", "FetchResult", "SafeWebFetcher"]
