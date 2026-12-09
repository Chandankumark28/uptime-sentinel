"""Turns raw probe results into Nagios-style states (OK/INFO/WARNING/CRITICAL/UNKNOWN)."""
from __future__ import annotations

from dataclasses import dataclass

from app.monitoring.checks import HttpCheckResult, SSLCheckResult

OK, INFO, WARNING, CRITICAL, UNKNOWN = "OK", "INFO", "WARNING", "CRITICAL", "UNKNOWN"
SEVERITY_RANK = {OK: 0, INFO: 1, UNKNOWN: 2, WARNING: 3, CRITICAL: 4}


def worst(*states: str | None) -> str:
    present = [s for s in states if s]
    return max(present, key=lambda s: SEVERITY_RANK[s]) if present else OK


@dataclass(frozen=True)
class Thresholds:
    latency_warning_ms: int = 1000
    latency_critical_ms: int = 3000
    ssl_info_days: int = 30
    ssl_warning_days: int = 15
    ssl_critical_days: int = 7


def evaluate_availability(result: HttpCheckResult) -> str:
    if result.error_type == "invalid_url":
        return UNKNOWN
    return OK if result.is_up else CRITICAL


def evaluate_latency(result: HttpCheckResult, t: Thresholds) -> str | None:
    """Latency is only meaningful when the site answered; returns None otherwise."""
    if not result.is_up or result.latency_ms is None:
        return None
    if result.latency_ms >= t.latency_critical_ms:
        return CRITICAL
    if result.latency_ms >= t.latency_warning_ms:
        return WARNING
    return OK


def evaluate_ssl(result: SSLCheckResult, t: Thresholds) -> str:
    """SSL alert levels: 30d INFO, 15d WARNING, 7d CRITICAL, expired/invalid CRITICAL."""
    if not result.has_certificate:
        # Could not reach the host / no TLS at all: the availability check owns that failure.
        return CRITICAL if result.error_type in ("ssl", "untrusted", "parse_error") else UNKNOWN
    if result.is_expired or not result.is_trusted:
        return CRITICAL
    days = result.days_remaining if result.days_remaining is not None else 0
    if days <= t.ssl_critical_days:
        return CRITICAL
    if days <= t.ssl_warning_days:
        return WARNING
    if days <= t.ssl_info_days:
        return INFO
    return OK


def website_status(availability: str, latency: str | None, ssl_state: str | None) -> str:
    if availability == CRITICAL:
        return "DOWN"
    if availability == UNKNOWN:
        return "UNKNOWN"
    if latency in (WARNING, CRITICAL) or ssl_state in (WARNING, CRITICAL):
        return "DEGRADED"
    return "UP"


def ssl_message(result: SSLCheckResult, state: str) -> str:
    if not result.has_certificate:
        return f"SSL {state}: {result.error or 'certificate unavailable'}"
    if result.is_expired:
        return f"SSL CRITICAL: certificate for {result.hostname} EXPIRED {abs(result.days_remaining or 0)} day(s) ago"
    if not result.is_trusted:
        return f"SSL CRITICAL: certificate for {result.hostname} is not trusted ({result.error})"
    return f"SSL {state}: certificate for {result.hostname} expires in {result.days_remaining} day(s)"
