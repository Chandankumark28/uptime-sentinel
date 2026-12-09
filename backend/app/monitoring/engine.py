"""Monitoring engine: runs probes for a website and applies the results.

``run_check`` performs network I/O only. ``apply_outcome`` persists the result,
updates website state, de-duplicates alerts and opens/resolves incidents.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import log_event
from app.db.models import MonitoringResult, SSLCertificate, Website, utcnow
from app.monitoring import evaluator as ev
from app.monitoring.checks import HttpCheckResult, SSLCheckResult, check_http, inspect_certificate
from app.services import alerts as alert_service
from app.services import incidents as incident_service
from app.services.settings_service import MonitoringSettings

SSL_RECHECK_SECONDS = 3600  # certificates rarely change; inspect at most hourly unless forced


@dataclass(frozen=True)
class CheckTarget:
    website_id: int
    url: str
    timeout: float
    expected_status: int | None
    check_ssl: bool
    ssl_due: bool

    @classmethod
    def from_website(cls, w: Website, force_ssl: bool = False) -> CheckTarget:
        cert = w.ssl_certificate
        due = force_ssl or cert is None or (utcnow() - cert.checked_at).total_seconds() >= SSL_RECHECK_SECONDS
        return cls(w.id, w.url, w.timeout_seconds, w.expected_status, w.check_ssl, due)


@dataclass
class CheckOutcome:
    target: CheckTarget
    http: HttpCheckResult
    ssl: SSLCheckResult | None


async def run_check(target: CheckTarget, transport=None) -> CheckOutcome:
    trust = get_settings().ssl_trust_store
    http = await check_http(target.url, target.timeout, target.expected_status, trust=trust, transport=transport)
    ssl_result = None
    parsed = urlparse(target.url)
    if (
        target.check_ssl
        and parsed.scheme == "https"
        and parsed.hostname
        and (target.ssl_due or http.error_type == "ssl")
        and http.error_type not in ("dns", "invalid_url")
    ):
        ssl_result = await asyncio.to_thread(
            inspect_certificate, parsed.hostname, parsed.port or 443, min(target.timeout, 15.0), trust
        )
    return CheckOutcome(target, http, ssl_result)


def thresholds_for(website: Website, s: MonitoringSettings) -> ev.Thresholds:
    warn = website.latency_warning_ms or s.latency_warning_ms
    crit = website.latency_critical_ms or s.latency_critical_ms
    if warn >= crit:
        warn, crit = s.latency_warning_ms, s.latency_critical_ms
    return ev.Thresholds(warn, crit, s.ssl_info_days, s.ssl_warning_days, s.ssl_critical_days)


def _store_certificate(db: Session, website: Website, r: SSLCheckResult, state: str) -> None:
    cert = website.ssl_certificate
    if cert is None:
        cert = SSLCertificate(website_id=website.id, hostname=r.hostname, port=r.port)
        db.add(cert)
        website.ssl_certificate = cert
    cert.hostname, cert.port = r.hostname, r.port
    cert.checked_at = utcnow()
    cert.error = r.error
    cert.status = state
    if r.has_certificate:
        cert.issuer, cert.subject = r.issuer, r.subject
        cert.serial_number, cert.fingerprint_sha256 = r.serial_number, r.fingerprint_sha256
        cert.san = json.dumps(r.san)
        cert.not_before, cert.not_after = r.not_before, r.not_after
        cert.days_remaining = r.days_remaining
        cert.is_trusted, cert.is_expired = r.is_trusted, r.is_expired
    else:
        cert.is_trusted = False


def _resolve_if_active(db: Session, website: Website, category: str, message: str) -> None:
    inc = incident_service.find_active_incident(db, website.id, category)
    if inc is not None:
        incident_service.auto_resolve(db, inc, message)


def apply_outcome(
    db: Session, website: Website, outcome: CheckOutcome, s: MonitoringSettings, source: str = "scheduler"
) -> MonitoringResult:
    http, ssl_r = outcome.http, outcome.ssl
    t = thresholds_for(website, s)
    now = utcnow()

    availability = ev.evaluate_availability(http)
    latency_state = ev.evaluate_latency(http, t)
    ssl_state: str | None = None
    if ssl_r is not None:
        ssl_state = ev.evaluate_ssl(ssl_r, t)
        if ssl_state != ev.UNKNOWN or website.ssl_certificate is None:
            _store_certificate(db, website, ssl_r, ssl_state)
    elif website.ssl_certificate is not None and website.check_ssl:
        cert = website.ssl_certificate
        if cert.not_after is not None:  # keep days_remaining fresh between inspections
            cert.days_remaining = int((cert.not_after - now).total_seconds() // 86400)
            cert.is_expired = now >= cert.not_after
    cert = website.ssl_certificate if website.check_ssl else None

    severity = ev.worst(availability, latency_state, ssl_state if ssl_state != ev.UNKNOWN else None)
    result = MonitoringResult(
        website_id=website.id,
        checked_at=http.checked_at,
        is_up=http.is_up,
        status_code=http.status_code,
        latency_ms=http.latency_ms,
        error_type=http.error_type,
        error_message=http.error_message,
        severity=severity,
        ssl_days_remaining=cert.days_remaining if cert else None,
        source=source,
    )
    db.add(result)

    # ---- website state
    website.last_checked_at = now
    website.last_status_code = http.status_code
    website.last_latency_ms = http.latency_ms
    website.last_error = http.error_message
    website.next_check_at = now + timedelta(seconds=website.interval_seconds)
    if http.is_up:
        website.last_success_at = now
        website.consecutive_failures = 0
    else:
        website.consecutive_failures = (website.consecutive_failures or 0) + 1
    effective_ssl = ssl_state if ssl_state not in (None, ev.UNKNOWN) else (cert.status if cert else None)
    website.status = ev.website_status(availability, latency_state, effective_ssl)
    db.flush()

    # ---- availability: alerts + incidents
    incident_id = None
    if availability == ev.CRITICAL:
        if website.consecutive_failures >= s.failures_before_incident:
            inc = incident_service.find_active_incident(db, website.id, "availability")
            if inc is None:
                inc = incident_service.open_incident(
                    db, website, "availability", f"{website.name} is down",
                    http.error_message or "Website unavailable",
                )
            incident_id = inc.id
            alert_service.process_state(
                db, website, "availability", ev.CRITICAL,
                f"{website.name} is DOWN — {http.error_message}", incident_id=inc.id,
            )
        else:
            website.status = "DEGRADED"  # failing, awaiting confirmation threshold
    elif availability == ev.OK:
        alert_service.process_state(
            db, website, "availability", ev.OK,
            f"{website.name} is UP again (HTTP {http.status_code}, {http.latency_ms:.0f} ms)",
            alert_on_recovery=s.alert_on_recovery,
        )
        _resolve_if_active(db, website, "availability", f"Service recovered: HTTP {http.status_code} in {http.latency_ms:.0f} ms")
    else:
        alert_service.process_state(db, website, "availability", ev.UNKNOWN, f"{website.name}: {http.error_message}")

    # ---- latency
    if latency_state is not None:
        msg = f"{website.name} response time {http.latency_ms:.0f} ms (warn ≥ {t.latency_warning_ms} ms, crit ≥ {t.latency_critical_ms} ms)"
        lat_incident = None
        if latency_state == ev.CRITICAL and s.incident_on_latency_critical:
            lat_incident = incident_service.find_active_incident(db, website.id, "latency") or incident_service.open_incident(
                db, website, "latency", f"{website.name} response time critical", msg
            )
        alert_service.process_state(
            db, website, "latency", latency_state, msg,
            alert_on_recovery=s.alert_on_recovery, incident_id=lat_incident.id if lat_incident else None,
        )
        if latency_state != ev.CRITICAL:
            _resolve_if_active(db, website, "latency", f"Latency back to {latency_state}: {http.latency_ms:.0f} ms")

    # ---- SSL
    if ssl_r is not None and ssl_state not in (None, ev.UNKNOWN):
        msg = ev.ssl_message(ssl_r, ssl_state)
        ssl_incident = None
        if ssl_state == ev.CRITICAL and s.incident_on_ssl_critical:
            ssl_incident = incident_service.find_active_incident(db, website.id, "ssl") or incident_service.open_incident(
                db, website, "ssl", f"SSL certificate problem on {ssl_r.hostname}", msg
            )
        alert_service.process_state(
            db, website, "ssl", ssl_state, msg,
            alert_on_recovery=s.alert_on_recovery, incident_id=ssl_incident.id if ssl_incident else None,
        )
        if ssl_state != ev.CRITICAL:
            _resolve_if_active(db, website, "ssl", f"Certificate healthy again: {msg}")

    # ---- structured event log
    if s.log_check_events or not http.is_up:
        log_event(
            db,
            "check.completed" if http.is_up else "check.failed",
            f"{website.name}: {'UP' if http.is_up else 'DOWN'}"
            + (f" HTTP {http.status_code}" if http.status_code else "")
            + (f" in {http.latency_ms:.0f} ms" if http.latency_ms is not None else "")
            + (f" — {http.error_message}" if http.error_message else ""),
            "INFO" if severity in (ev.OK, ev.INFO) else ("WARNING" if severity in (ev.WARNING, ev.UNKNOWN) else "ERROR"),
            website_id=website.id,
            website=website.url,
            http_status=http.status_code,
            latency_ms=http.latency_ms,
            ssl_status=cert.status if cert else None,
            severity=severity,
            error=http.error_message,
            incident_id=incident_id,
            extra={"source": source, "error_type": http.error_type, "ssl_days_remaining": cert.days_remaining if cert else None},
        )
    db.flush()
    return result
