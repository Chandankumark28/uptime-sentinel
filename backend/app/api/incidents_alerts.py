"""Incident management, alert history and SSL certificate endpoints."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import log_event
from app.db.models import Alert, Incident, SSLCertificate, Website, utcnow
from app.db.session import SessionLocal, get_db
from app.monitoring import evaluator as ev
from app.monitoring.checks import inspect_certificate
from app.monitoring.engine import CheckTarget, run_check
from app.monitoring.scheduler import apply_outcome_sync
from app.schemas import (
    AlertOut,
    IncidentCreate,
    IncidentDetail,
    IncidentNoteCreate,
    IncidentOut,
    IncidentUpdate,
    Page,
    SSLCertificateOut,
    SSLInspectRequest,
    SSLInspectResponse,
)
from app.services import incidents as svc
from app.services.settings_service import get_settings_model

incidents_router = APIRouter(prefix="/incidents", tags=["Incidents"])
alerts_router = APIRouter(prefix="/alerts", tags=["Alerts"])
ssl_router = APIRouter(prefix="/ssl", tags=["SSL Certificates"])


# =========================================================================== incidents
def _incident_out(inc: Incident, model=IncidentOut):
    data = model.model_validate(inc)
    if inc.website is not None:
        data.website_name = inc.website.name
        data.website_url = inc.website.url
    return data


def _get_incident(db: Session, incident_id: int) -> Incident:
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Incident {incident_id} not found")
    return inc


@incidents_router.get("", response_model=Page, summary="List incidents with filters")
def list_incidents(
    status_filter: str | None = Query(None, alias="status", description="Comma separated: open,investigating,resolved,closed"),
    severity: str | None = Query(None, description="Comma separated: critical,high,medium,low"),
    category: str | None = None,
    website_id: int | None = None,
    q: str | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(Incident)
    if status_filter:
        stmt = stmt.where(Incident.status.in_([s.strip() for s in status_filter.split(",") if s.strip()]))
    if severity:
        stmt = stmt.where(Incident.severity.in_([s.strip() for s in severity.split(",") if s.strip()]))
    if category:
        stmt = stmt.where(Incident.category == category)
    if website_id:
        stmt = stmt.where(Incident.website_id == website_id)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Incident.title).like(like), func.lower(Incident.description).like(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Incident.started_at.desc()).limit(limit).offset(offset))
    return Page(total=total, limit=limit, offset=offset, items=[_incident_out(i) for i in rows])


@incidents_router.post("", response_model=IncidentDetail, status_code=status.HTTP_201_CREATED, summary="Create an incident manually")
def create_incident(payload: IncidentCreate, db: Session = Depends(get_db)):
    if payload.website_id is not None and db.get(Website, payload.website_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Website {payload.website_id} not found")
    inc = Incident(
        website_id=payload.website_id, title=payload.title, description=payload.description,
        category=payload.category, severity=payload.severity, status="open", auto_created=False,
    )
    db.add(inc)
    db.flush()
    svc.add_event(db, inc, "created", f"Incident declared manually: {payload.description or payload.title}", payload.author)
    log_event(db, "incident.opened", f"Incident #{inc.id} declared manually: {inc.title}", "WARNING",
              website_id=inc.website_id, incident_id=inc.id, extra={"author": payload.author})
    db.commit()
    return get_incident(inc.id, db)


@incidents_router.get("/{incident_id}", response_model=IncidentDetail, summary="Incident details, timeline and alerts")
def get_incident(incident_id: int, db: Session = Depends(get_db)):
    inc = _get_incident(db, incident_id)
    detail = _incident_out(inc, IncidentDetail)
    alerts = db.scalars(select(Alert).where(Alert.incident_id == inc.id).order_by(Alert.created_at))
    detail.alerts = [_alert_out(a) for a in alerts]
    return detail


@incidents_router.patch("/{incident_id}", response_model=IncidentDetail, summary="Update status, severity or RCA")
def update_incident(incident_id: int, payload: IncidentUpdate, db: Session = Depends(get_db)):
    inc = _get_incident(db, incident_id)
    changes = payload.model_dump(exclude_unset=True, exclude={"author", "status"})
    labels = {"root_cause": "Root cause analysis", "corrective_actions": "Corrective actions",
              "resolution_notes": "Resolution notes", "severity": "Severity", "title": "Title", "description": "Description"}
    for key, value in changes.items():
        if getattr(inc, key) == value:
            continue
        setattr(inc, key, value)
        if key in ("root_cause", "corrective_actions", "resolution_notes"):
            svc.add_event(db, inc, "rca", f"{labels[key]} updated: {value}", payload.author)
        else:
            svc.add_event(db, inc, "update", f"{labels[key]} changed to '{value}'", payload.author)
    if payload.status is not None:
        try:
            svc.change_status(db, inc, payload.status, payload.author)
        except svc.TransitionError as exc:
            db.rollback()
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc))
    db.commit()
    return get_incident(inc.id, db)


@incidents_router.post("/{incident_id}/notes", response_model=IncidentDetail, status_code=status.HTTP_201_CREATED,
                       summary="Add an investigation note")
def add_note(incident_id: int, payload: IncidentNoteCreate, db: Session = Depends(get_db)):
    inc = _get_incident(db, incident_id)
    svc.add_event(db, inc, "note", payload.message, payload.author)
    inc.updated_at = utcnow()
    log_event(db, "incident.note", f"Note added to incident #{inc.id} by {payload.author}",
              website_id=inc.website_id, incident_id=inc.id)
    db.commit()
    return get_incident(inc.id, db)


@incidents_router.delete("/{incident_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a closed incident")
def delete_incident(incident_id: int, db: Session = Depends(get_db)):
    inc = _get_incident(db, incident_id)
    if inc.status != "closed":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only closed incidents can be deleted")
    db.delete(inc)
    log_event(db, "incident.deleted", f"Incident #{incident_id} deleted", "WARNING", incident_id=incident_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# =========================================================================== alerts
def _alert_out(a: Alert) -> AlertOut:
    out = AlertOut.model_validate(a)
    out.website_name = a.website.name if a.website else None
    return out


@alerts_router.get("", response_model=Page, summary="Alert history")
def list_alerts(
    severity: str | None = Query(None, description="Comma separated: OK,INFO,WARNING,CRITICAL,UNKNOWN"),
    category: str | None = None,
    website_id: int | None = None,
    recovery: bool | None = None,
    acknowledged: bool | None = None,
    include_silent: bool = False,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(Alert)
    if not include_silent:
        stmt = stmt.where(~Alert.message.like("[silent]%"))
    if severity:
        stmt = stmt.where(Alert.severity.in_([s.strip().upper() for s in severity.split(",") if s.strip()]))
    if category:
        stmt = stmt.where(Alert.category == category)
    if website_id:
        stmt = stmt.where(Alert.website_id == website_id)
    if recovery is not None:
        stmt = stmt.where(Alert.is_recovery.is_(recovery))
    if acknowledged is not None:
        stmt = stmt.where(Alert.acknowledged.is_(acknowledged))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Alert.created_at.desc(), Alert.id.desc()).limit(limit).offset(offset))
    return Page(total=total, limit=limit, offset=offset, items=[_alert_out(a) for a in rows])


@alerts_router.get("/summary", summary="Unacknowledged alert counts by severity")
def alert_summary(db: Session = Depends(get_db)):
    rows = db.execute(
        select(Alert.severity, func.count(Alert.id))
        .where(Alert.acknowledged.is_(False), Alert.is_recovery.is_(False))
        .group_by(Alert.severity)
    ).all()
    return {"unacknowledged": {sev: int(c) for sev, c in rows}, "total_unacknowledged": sum(int(c) for _, c in rows)}


@alerts_router.get("/conditions", summary="Currently configured alert conditions")
def alert_conditions(db: Session = Depends(get_db)):
    s = get_settings_model(db)
    return {
        "availability": [
            {"severity": "CRITICAL", "condition": f"Check fails {s.failures_before_incident} time(s) in a row (timeout, DNS, connection, TLS, HTTP 4xx/5xx or unexpected status)", "opens_incident": True},
            {"severity": "OK", "condition": "Check succeeds after a failure (recovery notification)", "opens_incident": False},
        ],
        "latency": [
            {"severity": "WARNING", "condition": f"Response time ≥ {s.latency_warning_ms} ms", "opens_incident": False},
            {"severity": "CRITICAL", "condition": f"Response time ≥ {s.latency_critical_ms} ms", "opens_incident": s.incident_on_latency_critical},
        ],
        "ssl": [
            {"severity": "INFO", "condition": f"Certificate expires in ≤ {s.ssl_info_days} days", "opens_incident": False},
            {"severity": "WARNING", "condition": f"Certificate expires in ≤ {s.ssl_warning_days} days", "opens_incident": False},
            {"severity": "CRITICAL", "condition": f"Certificate expires in ≤ {s.ssl_critical_days} days, has expired, or is untrusted", "opens_incident": s.incident_on_ssl_critical},
        ],
        "deduplication": "Alerts fire only when a website's state changes for a category; repeated checks in the same state are suppressed.",
        "recovery_notifications": s.alert_on_recovery,
    }


@alerts_router.post("/{alert_id}/acknowledge", response_model=AlertOut, summary="Acknowledge an alert")
def acknowledge_alert(alert_id: int, db: Session = Depends(get_db)):
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Alert {alert_id} not found")
    if not alert.acknowledged:
        alert.acknowledged = True
        alert.acknowledged_at = utcnow()
        log_event(db, "alert.acknowledged", f"Alert #{alert.id} acknowledged", website_id=alert.website_id)
        db.commit()
    return _alert_out(alert)


@alerts_router.post("/acknowledge-all", summary="Acknowledge all open alerts")
def acknowledge_all(db: Session = Depends(get_db)):
    now = utcnow()
    alerts = list(db.scalars(select(Alert).where(Alert.acknowledged.is_(False))))
    for a in alerts:
        a.acknowledged, a.acknowledged_at = True, now
    if alerts:
        log_event(db, "alert.acknowledged", f"{len(alerts)} alerts acknowledged in bulk")
    db.commit()
    return {"acknowledged": len(alerts)}


# =========================================================================== SSL
@ssl_router.get("/certificates", response_model=list[SSLCertificateOut], summary="Certificates of monitored websites")
def list_certificates(db: Session = Depends(get_db)):
    out = []
    for cert in db.scalars(select(SSLCertificate).order_by(SSLCertificate.days_remaining.asc().nulls_first())):
        item = SSLCertificateOut.model_validate(cert)
        item.website_name, item.website_url = cert.website.name, cert.website.url
        out.append(item)
    return out


@ssl_router.post("/inspect", response_model=SSLInspectResponse, summary="Inspect any host's certificate on demand")
async def inspect(payload: SSLInspectRequest, db: Session = Depends(get_db)):
    s = get_settings_model(db)
    result = await asyncio.to_thread(inspect_certificate, payload.hostname, payload.port, 10.0, get_settings().ssl_trust_store)
    t = ev.Thresholds(s.latency_warning_ms, s.latency_critical_ms, s.ssl_info_days, s.ssl_warning_days, s.ssl_critical_days)
    state = ev.evaluate_ssl(result, t)
    log_event(db, "ssl.inspected", f"Ad-hoc SSL inspection of {payload.hostname}: {state}",
              ssl_status=state, severity=state, error=result.error)
    db.commit()
    return SSLInspectResponse(
        hostname=result.hostname, port=result.port, issuer=result.issuer, subject=result.subject,
        serial_number=result.serial_number, fingerprint_sha256=result.fingerprint_sha256, san=result.san,
        not_before=result.not_before, not_after=result.not_after, days_remaining=result.days_remaining,
        is_trusted=result.is_trusted, is_expired=result.is_expired, status=state, error=result.error,
    )


@ssl_router.post("/certificates/{website_id}/refresh", response_model=SSLCertificateOut, summary="Re-inspect a website certificate now")
async def refresh_certificate(website_id: int, db: Session = Depends(get_db)):
    website = db.get(Website, website_id)
    if website is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Website {website_id} not found")
    if not website.url.startswith("https://") or not website.check_ssl:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "SSL monitoring is not enabled for this website (requires https:// and check_ssl)")
    target = CheckTarget.from_website(website, force_ssl=True)
    db.close()
    outcome = await run_check(target)
    await asyncio.to_thread(apply_outcome_sync, outcome, "manual")
    with SessionLocal() as fresh:
        cert = fresh.scalar(select(SSLCertificate).where(SSLCertificate.website_id == website_id))
        if cert is None:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Certificate could not be retrieved")
        return SSLCertificateOut.model_validate(cert)
