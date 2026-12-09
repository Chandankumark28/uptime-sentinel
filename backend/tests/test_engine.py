"""Alert generation, de-duplication, incident creation and recovery."""
from __future__ import annotations

import asyncio
from datetime import timedelta

import httpx
from sqlalchemy import select

from app.db.models import Alert, ApplicationLog, Incident, MonitoringResult, utcnow
from app.monitoring.checks import HttpCheckResult, SSLCheckResult
from app.monitoring.engine import CheckOutcome, CheckTarget, apply_outcome, run_check
from app.services.settings_service import MonitoringSettings, get_settings_model, update_settings
from tests.helpers import der, make_cert


def target(w):
    return CheckTarget(w.id, w.url, 5, None, True, False)


def up(w, latency=120.0):
    return CheckOutcome(target(w), HttpCheckResult(url=w.url, is_up=True, status_code=200, latency_ms=latency), None)


def down(w, error="Server error: HTTP 500", code=500):
    return CheckOutcome(target(w), HttpCheckResult(url=w.url, is_up=False, status_code=code, latency_ms=50,
                                                   error_type="server_error", error_message=error), None)


def with_ssl(w, days, expired=False, trusted=True):
    from app.monitoring.checks import parse_certificate

    cert, _ = make_cert(days, expired=expired)
    r = SSLCheckResult(hostname="shop.example.test")
    for k, v in parse_certificate(der(cert)).items():
        setattr(r, k, v)
    r.is_trusted = trusted and not r.is_expired
    return CheckOutcome(target(w), HttpCheckResult(url=w.url, is_up=True, status_code=200, latency_ms=80), r)


def alerts(db, w, category=None):
    stmt = select(Alert).where(Alert.website_id == w.id).order_by(Alert.id)
    if category:
        stmt = stmt.where(Alert.category == category)
    return list(db.scalars(stmt))


def incidents(db, w):
    return list(db.scalars(select(Incident).where(Incident.website_id == w.id).order_by(Incident.id)))


def apply(db, w, outcome, s=None):
    r = apply_outcome(db, w, outcome, s or get_settings_model(db))
    db.commit()
    return r


def test_healthy_check_records_result_without_alerts(db, website):
    apply(db, website, up(website))
    assert website.status == "UP"
    assert website.last_success_at is not None
    assert db.scalar(select(MonitoringResult).where(MonitoringResult.website_id == website.id)).is_up
    assert alerts(db, website) == []  # initial OK is not an alert
    assert incidents(db, website) == []


def test_failure_opens_incident_and_critical_alert(db, website):
    apply(db, website, down(website))
    assert website.status == "DOWN"
    incs = incidents(db, website)
    assert len(incs) == 1 and incs[0].status == "open" and incs[0].severity == "critical"
    a = alerts(db, website, "availability")
    assert len(a) == 1 and a[0].severity == "CRITICAL" and a[0].incident_id == incs[0].id
    assert incs[0].events[0].event_type == "created"


def test_ongoing_failure_does_not_duplicate_alerts_or_incidents(db, website):
    for _ in range(5):
        apply(db, website, down(website))
    assert len(incidents(db, website)) == 1
    assert len(alerts(db, website, "availability")) == 1
    assert website.consecutive_failures == 5


def test_recovery_resolves_incident_and_sends_recovery_alert(db, website):
    apply(db, website, down(website))
    inc = incidents(db, website)[0]
    inc.started_at = utcnow() - timedelta(minutes=3)
    db.commit()
    apply(db, website, up(website))
    db.refresh(inc)
    assert inc.status == "resolved" and inc.resolved_at is not None
    assert 175 <= inc.duration_seconds <= 200
    a = alerts(db, website, "availability")
    assert [x.severity for x in a] == ["CRITICAL", "OK"]
    assert a[1].is_recovery and a[1].message.startswith("RECOVERY")
    assert any(e.event_type == "recovery" for e in inc.events)
    assert website.status == "UP"


def test_new_outage_after_recovery_opens_new_incident(db, website):
    apply(db, website, down(website))
    apply(db, website, up(website))
    apply(db, website, down(website))
    assert len(incidents(db, website)) == 2
    assert [a.severity for a in alerts(db, website, "availability")] == ["CRITICAL", "OK", "CRITICAL"]


def test_failures_before_incident_threshold(db, website):
    update_settings(db, {"failures_before_incident": 3})
    db.commit()
    apply(db, website, down(website))
    apply(db, website, down(website))
    assert incidents(db, website) == [] and alerts(db, website) == []
    assert website.status == "DEGRADED"
    apply(db, website, down(website))
    assert len(incidents(db, website)) == 1
    assert website.status == "DOWN"


def test_recovery_notifications_can_be_disabled(db, website):
    update_settings(db, {"alert_on_recovery": False})
    db.commit()
    apply(db, website, down(website))
    apply(db, website, up(website))
    visible = [a for a in alerts(db, website) if not a.message.startswith("[silent]")]
    assert [a.severity for a in visible] == ["CRITICAL"]
    assert incidents(db, website)[0].status == "resolved"
    apply(db, website, down(website))  # next failure must alert again
    visible = [a for a in alerts(db, website) if not a.message.startswith("[silent]")]
    assert [a.severity for a in visible] == ["CRITICAL", "CRITICAL"]


def test_latency_warning_and_critical_alerts(db, website):
    apply(db, website, up(website, latency=1500))
    assert website.status == "DEGRADED"
    apply(db, website, up(website, latency=1600))  # same state: no duplicate
    apply(db, website, up(website, latency=5000))
    apply(db, website, up(website, latency=100))
    assert [a.severity for a in alerts(db, website, "latency")] == ["WARNING", "CRITICAL", "OK"]
    assert incidents(db, website) == []  # latency incidents disabled by default


def test_latency_incident_when_enabled(db, website):
    update_settings(db, {"incident_on_latency_critical": True})
    db.commit()
    apply(db, website, up(website, latency=9000))
    inc = incidents(db, website)
    assert len(inc) == 1 and inc[0].category == "latency" and inc[0].severity == "medium"
    apply(db, website, up(website, latency=90))
    db.refresh(inc[0])
    assert inc[0].status == "resolved"


def test_website_latency_override(db, website):
    website.latency_warning_ms, website.latency_critical_ms = 50, 100
    db.commit()
    apply(db, website, up(website, latency=75))
    assert alerts(db, website, "latency")[0].severity == "WARNING"


def test_ssl_expiry_alerts_and_incident(db, website):
    apply(db, website, with_ssl(website, 25))
    assert website.ssl_certificate.status == "INFO"
    apply(db, website, with_ssl(website, 10))
    assert website.ssl_certificate.status == "WARNING"
    apply(db, website, with_ssl(website, 3))
    assert website.ssl_certificate.status == "CRITICAL"
    assert [a.severity for a in alerts(db, website, "ssl")] == ["INFO", "WARNING", "CRITICAL"]
    ssl_incidents = [i for i in incidents(db, website) if i.category == "ssl"]
    assert len(ssl_incidents) == 1 and ssl_incidents[0].severity == "high"
    apply(db, website, with_ssl(website, 300))  # certificate renewed
    db.refresh(ssl_incidents[0])
    assert ssl_incidents[0].status == "resolved"
    assert alerts(db, website, "ssl")[-1].severity == "OK"


def test_expired_certificate_opens_incident(db, website):
    apply(db, website, with_ssl(website, 4, expired=True))
    cert = website.ssl_certificate
    assert cert.is_expired and cert.status == "CRITICAL" and cert.days_remaining < 0
    assert any(i.category == "ssl" for i in incidents(db, website))


def test_every_check_is_logged_with_structured_fields(db, website):
    apply(db, website, down(website))
    log = db.scalar(select(ApplicationLog).where(ApplicationLog.event == "check.failed"))
    assert log.website_url == website.url and log.http_status == 500
    assert log.severity == "CRITICAL" and log.error and log.latency_ms == 50
    assert log.incident_id == incidents(db, website)[0].id
    assert db.scalar(select(ApplicationLog).where(ApplicationLog.event == "incident.opened")) is not None


def test_run_check_end_to_end_with_mock_transport(db, website):
    async def handler(request):
        return httpx.Response(503)

    t = CheckTarget(website.id, website.url, 5, None, False, False)
    outcome = asyncio.run(run_check(t, transport=httpx.MockTransport(handler)))
    apply(db, website, outcome)
    assert website.status == "DOWN" and website.last_status_code == 503


def test_settings_validation(db):
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        update_settings(db, {"latency_warning_ms": 5000, "latency_critical_ms": 1000})
    with pytest.raises(ValidationError):
        update_settings(db, {"ssl_warning_days": 40})  # must be < info (30)
    with pytest.raises(ValueError):
        update_settings(db, {"not_a_setting": 1})
    assert isinstance(get_settings_model(db), MonitoringSettings)
