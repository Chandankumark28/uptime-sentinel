"""Low-level probes: HTTP availability/latency and TLS certificate inspection.

These functions are pure I/O helpers with no database access so they can be reused by
the scheduler, the API ("check now"), the GCP probe and unit tests.
"""
from __future__ import annotations

import errno
import hashlib
import math
import socket
import ssl
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from urllib.parse import urlparse

import certifi
import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.x509.oid import ExtensionOID, NameOID

USER_AGENT = "UptimeSentinel-Monitor/1.0 (+uptime monitoring)"


# --------------------------------------------------------------------------- helpers
@lru_cache(maxsize=4)
def make_ssl_context(trust: str = "certifi") -> ssl.SSLContext:
    """Verified TLS context using certifi's CA bundle or the operating system store.

    Cached: loading a CA bundle costs tens of milliseconds and would otherwise block the
    event loop (and inflate concurrent latency measurements) on every check.
    """
    if trust == "system":
        try:
            import truststore

            return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        except Exception:  # pragma: no cover - fallback when truststore is unavailable
            pass
    return ssl.create_default_context(cafile=certifi.where())


def validate_url(url: str) -> str | None:
    """Return an error message if the URL cannot be monitored, else None."""
    try:
        parsed = urlparse(url)
    except ValueError as exc:
        return f"Invalid URL: {exc}"
    if parsed.scheme not in ("http", "https"):
        return "URL must start with http:// or https://"
    if not parsed.hostname:
        return "URL must include a hostname"
    if any(c.isspace() for c in url):
        return "URL must not contain whitespace"
    return None


def _walk_causes(exc: BaseException):
    seen = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        yield cur
        cur = cur.__cause__ or cur.__context__


def classify_exception(exc: BaseException) -> tuple[str, str]:
    """Map a network exception to (error_type, human readable message)."""
    text = str(exc) or exc.__class__.__name__
    if isinstance(exc, httpx.TimeoutException) or isinstance(exc, (TimeoutError, socket.timeout)):
        return "timeout", f"Request timed out ({exc.__class__.__name__})"
    if isinstance(exc, httpx.TooManyRedirects):
        return "redirect", "Too many redirects"
    for cause in _walk_causes(exc):
        if isinstance(cause, socket.gaierror):
            return "dns", f"DNS resolution failed: {cause}"
        if isinstance(cause, ssl.SSLCertVerificationError):
            return "ssl", f"TLS certificate verification failed: {getattr(cause, 'verify_message', None) or cause}"
        if isinstance(cause, ssl.SSLError):
            return "ssl", f"TLS handshake failed: {cause}"
        if isinstance(cause, ConnectionRefusedError) or getattr(cause, "errno", None) == errno.ECONNREFUSED:
            return "connection", "Connection refused"
    lowered = text.lower()
    dns_markers = ("getaddrinfo failed", "name or service not known", "nodename nor servname",
                   "no address associated", "temporary failure in name resolution", "name resolution")
    if any(m in lowered for m in dns_markers):
        return "dns", f"DNS resolution failed: {text}"
    if "certificate" in lowered or "ssl" in lowered:
        return "ssl", f"TLS error: {text}"
    if isinstance(exc, httpx.ConnectError):
        return "connection", f"Connection failed: {text}"
    if isinstance(exc, httpx.RemoteProtocolError):
        return "protocol", f"Protocol error: {text}"
    return "connection", f"{exc.__class__.__name__}: {text}"


# --------------------------------------------------------------------------- HTTP check
@dataclass
class HttpCheckResult:
    url: str
    is_up: bool
    status_code: int | None = None
    latency_ms: float | None = None
    error_type: str | None = None
    error_message: str | None = None
    final_url: str | None = None
    checked_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


def status_is_acceptable(status_code: int, expected_status: int | None) -> bool:
    if expected_status is not None:
        return status_code == expected_status
    return 200 <= status_code < 400


async def check_http(
    url: str,
    timeout: float = 10.0,
    expected_status: int | None = None,
    *,
    trust: str = "certifi",
    transport: httpx.AsyncBaseTransport | None = None,
) -> HttpCheckResult:
    """Perform an HTTP GET and measure availability and latency."""
    problem = validate_url(url)
    if problem:
        return HttpCheckResult(url=url, is_up=False, error_type="invalid_url", error_message=problem)

    client_kwargs: dict = {
        "timeout": httpx.Timeout(timeout),
        "follow_redirects": True,
        "headers": {"User-Agent": USER_AGENT, "Accept": "*/*"},
        "max_redirects": 10,
    }
    if transport is not None:
        client_kwargs["transport"] = transport
    else:
        client_kwargs["verify"] = make_ssl_context(trust)

    start = time.perf_counter()
    try:
        async with httpx.AsyncClient(**client_kwargs) as client:
            response = await client.get(url)
        latency = (time.perf_counter() - start) * 1000
    except Exception as exc:  # every failure mode is a monitoring result, not a crash
        latency = (time.perf_counter() - start) * 1000
        error_type, message = classify_exception(exc)
        return HttpCheckResult(
            url=url,
            is_up=False,
            latency_ms=round(latency, 2) if error_type == "timeout" else None,
            error_type=error_type,
            error_message=message,
        )

    code = response.status_code
    ok = status_is_acceptable(code, expected_status)
    error_type = error_message = None
    if not ok:
        if code >= 500:
            error_type, error_message = "server_error", f"Server error: HTTP {code} {response.reason_phrase}"
        elif expected_status is not None:
            error_type, error_message = "unexpected_status", f"Expected HTTP {expected_status}, got {code}"
        else:
            error_type, error_message = "http_error", f"HTTP error: {code} {response.reason_phrase}"
    return HttpCheckResult(
        url=url,
        is_up=ok,
        status_code=code,
        latency_ms=round(latency, 2),
        error_type=error_type,
        error_message=error_message,
        final_url=str(response.url),
    )


# --------------------------------------------------------------------------- SSL check
@dataclass
class SSLCheckResult:
    hostname: str
    port: int = 443
    issuer: str | None = None
    subject: str | None = None
    serial_number: str | None = None
    fingerprint_sha256: str | None = None
    san: list[str] = field(default_factory=list)
    not_before: datetime | None = None
    not_after: datetime | None = None
    days_remaining: int | None = None
    is_trusted: bool = False
    is_expired: bool = False
    error_type: str | None = None
    error: str | None = None

    @property
    def has_certificate(self) -> bool:
        return self.not_after is not None


def _name_attr(name: x509.Name, oid) -> str | None:
    attrs = name.get_attributes_for_oid(oid)
    return str(attrs[0].value) if attrs else None


def parse_certificate(der: bytes, now: datetime | None = None) -> dict:
    """Extract monitoring-relevant fields from a DER-encoded certificate."""
    now = now or datetime.now(timezone.utc)
    cert = x509.load_der_x509_certificate(der)
    not_after = cert.not_valid_after_utc
    not_before = cert.not_valid_before_utc
    issuer_org = _name_attr(cert.issuer, NameOID.ORGANIZATION_NAME)
    issuer_cn = _name_attr(cert.issuer, NameOID.COMMON_NAME)
    if issuer_org and issuer_cn and issuer_org != issuer_cn:
        issuer = f"{issuer_org} ({issuer_cn})"
    else:
        issuer = issuer_org or issuer_cn or cert.issuer.rfc4514_string()
    subject = _name_attr(cert.subject, NameOID.COMMON_NAME) or cert.subject.rfc4514_string()
    try:
        san_ext = cert.extensions.get_extension_for_oid(ExtensionOID.SUBJECT_ALTERNATIVE_NAME)
        san = san_ext.value.get_values_for_type(x509.DNSName)
    except x509.ExtensionNotFound:
        san = []
    remaining = (not_after - now).total_seconds() / 86400
    return {
        "issuer": issuer,
        "subject": subject,
        "serial_number": format(cert.serial_number, "X"),
        "fingerprint_sha256": cert.fingerprint(hashes.SHA256()).hex(":").upper(),
        "san": list(san),
        "not_before": not_before,
        "not_after": not_after,
        "days_remaining": math.floor(remaining),
        "is_expired": now >= not_after,
    }


def _fetch_der(hostname: str, port: int, timeout: float, context: ssl.SSLContext) -> bytes:
    with socket.create_connection((hostname, port), timeout=timeout) as sock:
        with context.wrap_socket(sock, server_hostname=hostname) as tls:
            der = tls.getpeercert(binary_form=True)
    if not der:
        raise ssl.SSLError("Server did not present a certificate")
    return der


def inspect_certificate(hostname: str, port: int = 443, timeout: float = 10.0, trust: str = "certifi") -> SSLCheckResult:
    """Inspect the TLS certificate of ``hostname:port``.

    First a fully verified handshake is attempted. If verification fails the certificate
    is still retrieved (verification disabled) so expiry/issuer details can be reported,
    and the certificate is flagged as untrusted with the verification error.
    """
    result = SSLCheckResult(hostname=hostname, port=port)
    try:
        der = _fetch_der(hostname, port, timeout, make_ssl_context(trust))
        result.is_trusted = True
    except ssl.SSLCertVerificationError as exc:
        result.error_type = "untrusted"
        result.error = f"Certificate verification failed: {getattr(exc, 'verify_message', None) or getattr(exc, 'reason', None) or exc}"
        insecure = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        insecure.check_hostname = False
        insecure.verify_mode = ssl.CERT_NONE
        try:
            der = _fetch_der(hostname, port, timeout, insecure)
        except Exception as inner:  # pragma: no cover - rare: verify fails then plain fetch fails
            result.error = f"{result.error}; certificate retrieval failed: {inner}"
            return result
    except Exception as exc:
        result.error_type, result.error = classify_exception(exc)
        return result

    try:
        fields = parse_certificate(der)
    except Exception as exc:  # malformed certificate
        result.error_type, result.error = "parse_error", f"Could not parse certificate: {exc}"
        return result
    for key, value in fields.items():
        setattr(result, key, value)
    if result.is_expired:
        result.is_trusted = False
        if not result.error:
            result.error_type, result.error = "expired", "Certificate has expired"
    return result
