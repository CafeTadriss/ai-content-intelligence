"""SSRF protection tests."""

from __future__ import annotations

import pytest

from app.providers.fetch.safe_http import FetchError, SafeWebFetcher


def _resolver_public(host, port, *, type):  # noqa: ANN001, A002
    return [(2, 1, 6, "", ("93.184.216.34", port))]


def _resolver_private(host, port, *, type):  # noqa: ANN001, A002
    return [(2, 1, 6, "", ("10.0.0.5", port))]


def test_rejects_non_http_schemes() -> None:
    fetcher = SafeWebFetcher(resolver=_resolver_public)
    with pytest.raises(FetchError):
        fetcher.validate_url("ftp://example.com/file")


def test_rejects_credentials_in_url() -> None:
    fetcher = SafeWebFetcher(resolver=_resolver_public)
    with pytest.raises(FetchError):
        fetcher.validate_url("https://user:secret@example.com/path")


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/admin",
        "http://127.0.0.1/",
        "http://10.1.2.3/",
        "http://192.168.1.10/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://0.0.0.0/",
    ],
)
def test_rejects_local_and_private_targets(url: str) -> None:
    fetcher = SafeWebFetcher(resolver=_resolver_public)
    with pytest.raises(FetchError):
        fetcher.validate_url(url)


def test_rejects_disallowed_port() -> None:
    fetcher = SafeWebFetcher(resolver=_resolver_public)
    with pytest.raises(FetchError):
        fetcher.validate_url("http://example.com:8080/")


def test_rejects_hostname_that_resolves_private() -> None:
    fetcher = SafeWebFetcher(resolver=_resolver_private)
    with pytest.raises(FetchError):
        fetcher.validate_url("https://internal.example.com/")


def test_accepts_public_hostname_and_ip() -> None:
    fetcher = SafeWebFetcher(resolver=_resolver_public)
    assert fetcher.validate_url("https://example.com/article") == "https://example.com/article"
    assert fetcher.validate_url("https://93.184.216.34/") == "https://93.184.216.34/"
