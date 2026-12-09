"""SSL certificate inspection and expiry thresholds (30 INFO / 15 WARNING / 7 CRITICAL / expired)."""
from __future__ import annotations

import pytest

from app.monitoring import evaluator as ev
from app.monitoring.checks import SSLCheckResult, inspect_certificate, parse_certificate
from tests.helpers import TLSServer, der, free_port, make_cert

T = ev.Thresholds()


def result_for(days: int, trusted=True, expired=False) -> SSLCheckResult:
    cert, _ = make_cert(days, expired=expired)
    f = parse_certificate(der(cert))
    r = SSLCheckResult(hostname="localhost", is_trusted=trusted and not f["is_expired"])
    for k, v in f.items():
        setattr(r, k, v)
    return r


def test_parse_certificate_fields():
    cert, _ = make_cert(45, hostname="shop.example.test", issuer_org="Acme Trust")
    f = parse_certificate(der(cert))
    assert f["subject"] == "shop.example.test"
    assert f["issuer"] == "Acme Trust (Test Issuing CA)"
    assert f["san"] == ["shop.example.test"]
    assert f["days_remaining"] == 45
    assert not f["is_expired"]
    assert len(f["fingerprint_sha256"].split(":")) == 32


@pytest.mark.parametrize("days,expected", [
    (200, ev.OK), (31, ev.OK), (30, ev.INFO), (16, ev.INFO), (15, ev.WARNING), (8, ev.WARNING),
    (7, ev.CRITICAL), (1, ev.CRITICAL), (0, ev.CRITICAL),
])
def test_expiry_thresholds(days, expected):
    assert ev.evaluate_ssl(result_for(days), T) == expected


def test_expired_certificate_is_critical():
    r = result_for(5, expired=True)
    assert r.is_expired and r.days_remaining < 0
    assert ev.evaluate_ssl(r, T) == ev.CRITICAL
    assert "EXPIRED" in ev.ssl_message(r, ev.CRITICAL)


def test_untrusted_certificate_is_critical():
    r = result_for(300, trusted=False)
    assert ev.evaluate_ssl(r, T) == ev.CRITICAL


def test_custom_thresholds():
    t = ev.Thresholds(ssl_info_days=60, ssl_warning_days=40, ssl_critical_days=20)
    assert ev.evaluate_ssl(result_for(50), t) == ev.INFO
    assert ev.evaluate_ssl(result_for(30), t) == ev.WARNING
    assert ev.evaluate_ssl(result_for(10), t) == ev.CRITICAL


def test_unreachable_host_is_unknown_not_critical():
    r = SSLCheckResult(hostname="x", error_type="dns", error="DNS failed")
    assert ev.evaluate_ssl(r, T) == ev.UNKNOWN


def test_inspect_self_signed_certificate_over_tls(tmp_path):
    cert, key = make_cert(12, hostname="localhost")
    with TLSServer(cert, key, tmp_path) as srv:
        r = inspect_certificate("localhost", srv.port, timeout=5)
    assert r.has_certificate
    assert not r.is_trusted and r.error_type == "untrusted"
    assert r.days_remaining == 12
    assert r.subject == "localhost"
    assert ev.evaluate_ssl(r, T) == ev.CRITICAL


def test_inspect_expired_certificate_over_tls(tmp_path):
    cert, key = make_cert(3, hostname="localhost", expired=True)
    with TLSServer(cert, key, tmp_path) as srv:
        r = inspect_certificate("localhost", srv.port, timeout=5)
    assert r.has_certificate and r.is_expired
    assert ev.evaluate_ssl(r, T) == ev.CRITICAL


def test_inspect_connection_refused():
    r = inspect_certificate("127.0.0.1", free_port(), timeout=2)
    assert not r.has_certificate and r.error_type in ("connection", "timeout")
    from app.monitoring import evaluator as e
    assert e.evaluate_ssl(r, T) == e.UNKNOWN


def test_inspect_dns_failure():
    r = inspect_certificate("does-not-exist.invalid", 443, timeout=3)
    assert not r.has_certificate and r.error_type == "dns"
