"""Availability, latency and error classification of HTTP checks."""
from __future__ import annotations

import asyncio
import socket

import httpx
import pytest

from app.monitoring.checks import check_http, classify_exception, status_is_acceptable, validate_url
from tests.helpers import free_port


def run(coro):
    return asyncio.run(coro)


def transport(status=200, delay=0.0, exc: Exception | None = None):
    async def handler(request: httpx.Request) -> httpx.Response:
        if delay:
            await asyncio.sleep(delay)
        if exc:
            raise exc
        return httpx.Response(status, text="ok")

    return httpx.MockTransport(handler)


def test_available_site_is_up_with_latency():
    r = run(check_http("https://example.test", transport=transport(200)))
    assert r.is_up and r.status_code == 200
    assert r.latency_ms is not None and r.latency_ms >= 0
    assert r.error_type is None


def test_latency_is_measured():
    r = run(check_http("https://slow.test", transport=transport(200, delay=0.25)))
    assert r.is_up
    assert r.latency_ms >= 240


def test_http_500_is_server_error():
    r = run(check_http("https://broken.test", transport=transport(500)))
    assert not r.is_up and r.status_code == 500
    assert r.error_type == "server_error"
    assert "500" in r.error_message


def test_http_404_is_http_error():
    r = run(check_http("https://missing.test", transport=transport(404)))
    assert not r.is_up and r.error_type == "http_error"


def test_expected_status_mismatch_and_match():
    bad = run(check_http("https://x.test", expected_status=201, transport=transport(200)))
    assert not bad.is_up and bad.error_type == "unexpected_status"
    good = run(check_http("https://x.test", expected_status=404, transport=transport(404)))
    assert good.is_up


def test_redirect_status_counts_as_up():
    assert status_is_acceptable(301, None)
    assert not status_is_acceptable(503, None)


def test_timeout_is_classified():
    r = run(check_http("https://hang.test", timeout=1, transport=transport(exc=httpx.ReadTimeout("timed out"))))
    assert not r.is_up and r.error_type == "timeout"


def test_real_connection_timeout():
    # 10.255.255.1 is a non-routable address: the connect attempt times out.
    r = run(check_http("http://10.255.255.1:81/", timeout=1))
    assert not r.is_up
    assert r.error_type in ("timeout", "connection")


def test_dns_failure_is_classified():
    err = httpx.ConnectError("[Errno 11001] getaddrinfo failed")
    err.__cause__ = socket.gaierror(11001, "getaddrinfo failed")
    r = run(check_http("https://nope.test", transport=transport(exc=err)))
    assert r.error_type == "dns"


def test_real_dns_failure():
    r = run(check_http("https://does-not-exist.invalid/", timeout=5))
    assert not r.is_up and r.error_type == "dns"


def test_connection_refused():
    r = run(check_http(f"http://127.0.0.1:{free_port()}/", timeout=3))
    assert not r.is_up and r.error_type == "connection"


@pytest.mark.parametrize("url", ["ftp://example.com", "example.com", "http://", "https:// spaces .com", "not a url"])
def test_invalid_urls(url):
    assert validate_url(url) is not None
    r = run(check_http(url))
    assert not r.is_up and r.error_type == "invalid_url"


def test_valid_urls():
    assert validate_url("https://example.com/health?x=1") is None
    assert validate_url("http://10.0.0.5:8080") is None


def test_classify_ssl_error():
    import ssl

    err = httpx.ConnectError("verify failed")
    err.__cause__ = ssl.SSLCertVerificationError("certificate has expired")
    kind, msg = classify_exception(err)
    assert kind == "ssl"
