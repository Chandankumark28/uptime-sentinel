"""Website registration, management and on-demand health checks."""
from __future__ import annotations

import asyncio
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.logging import log_event
from app.db.models import Incident, MonitoringResult, Website, utcnow
from app.db.session import SessionLocal, get_db
from app.monitoring.engine import CheckTarget, run_check
from app.monitoring.scheduler import apply_outcome_sync
from app.schemas import (
    CheckNowResponse,
    MonitoringResultOut,
    Page,
    SSLCertificateOut,
    WebsiteCreate,
    WebsiteOut,
    WebsiteUpdate,
)
from app.services.analytics import timeseries, uptime_by_website
from app.services.incidents import ACTIVE_STATUSES
from app.services.settings_service import get_settings_model

router = APIRouter(prefix="/websites", tags=["Websites"])


def get_website_or_404(db: Session, website_id: int) -> Website:
    website = db.get(Website, website_id)
    if website is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Website {website_id} not found")
    return website


def enrich(db: Session, websites: list[Website]) -> list[WebsiteOut]:
    now = utcnow()
    day = uptime_by_website(db, now - timedelta(hours=24))
    week = uptime_by_website(db, now - timedelta(days=7))
    active = dict(db.execute(
        select(Incident.website_id, func.count(Incident.id))
        .where(Incident.status.in_(ACTIVE_STATUSES))
        .group_by(Incident.website_id)
    ).all())
    out = []
    for w in websites:
        item = WebsiteOut.model_validate(w)
        item.uptime_24h = day.get(w.id, {}).get("uptime_percent")
        item.uptime_7d = week.get(w.id, {}).get("uptime_percent")
        item.avg_latency_24h = day.get(w.id, {}).get("avg_latency_ms")
        if w.ssl_certificate is not None:
            item.ssl_days_remaining = w.ssl_certificate.days_remaining
            item.ssl_status = w.ssl_certificate.status
        item.active_incidents = int(active.get(w.id, 0))
        out.append(item)
    return out


@router.get("", response_model=list[WebsiteOut], summary="List monitored websites")
def list_websites(
    q: str | None = Query(None, description="Search name or URL"),
    status_filter: str | None = Query(None, alias="status", description="UP, DOWN, DEGRADED, PENDING, UNKNOWN"),
    active: bool | None = None,
    db: Session = Depends(get_db),
):
    stmt = select(Website).order_by(Website.name)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Website.name).like(like), func.lower(Website.url).like(like)))
    if status_filter:
        stmt = stmt.where(Website.status == status_filter.upper())
    if active is not None:
        stmt = stmt.where(Website.is_active.is_(active))
    return enrich(db, list(db.scalars(stmt)))


@router.post("", response_model=WebsiteOut, status_code=status.HTTP_201_CREATED, summary="Register a website")
def create_website(payload: WebsiteCreate, db: Session = Depends(get_db)):
    cfg = get_settings_model(db)
    data = payload.model_dump()
    data["interval_seconds"] = data["interval_seconds"] or cfg.default_interval_seconds
    data["timeout_seconds"] = data["timeout_seconds"] or cfg.default_timeout_seconds
    website = Website(**data, status="PENDING" if payload.is_active else "PAUSED", next_check_at=utcnow())
    db.add(website)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"A website with URL {payload.url} already exists")
    log_event(db, "website.created", f"Website registered: {website.name} ({website.url})",
              website_id=website.id, website=website.url)
    db.commit()
    db.refresh(website)
    return enrich(db, [website])[0]


@router.get("/{website_id}", response_model=WebsiteOut, summary="Get a website")
def get_website(website_id: int, db: Session = Depends(get_db)):
    return enrich(db, [get_website_or_404(db, website_id)])[0]


@router.patch("/{website_id}", response_model=WebsiteOut, summary="Update a website")
@router.put("/{website_id}", response_model=WebsiteOut, include_in_schema=False)
def update_website(website_id: int, payload: WebsiteUpdate, db: Session = Depends(get_db)):
    website = get_website_or_404(db, website_id)
    changes = payload.model_dump(exclude_unset=True)
    warn = changes.get("latency_warning_ms", website.latency_warning_ms)
    crit = changes.get("latency_critical_ms", website.latency_critical_ms)
    if warn and crit and warn >= crit:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "latency_warning_ms must be lower than latency_critical_ms")
    for key, value in changes.items():
        if key in ("name", "url", "interval_seconds", "timeout_seconds", "check_ssl", "is_active") and value is None:
            continue
        setattr(website, key, value)
    if "is_active" in changes:
        website.status = "PENDING" if website.is_active else "PAUSED"
        website.next_check_at = utcnow() if website.is_active else None
    if "url" in changes or "interval_seconds" in changes:
        website.next_check_at = utcnow() if website.is_active else None
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Another website already uses that URL")
    log_event(db, "website.updated", f"Website updated: {website.name}", website_id=website.id,
              website=website.url, extra={"changes": list(changes)})
    db.commit()
    return enrich(db, [website])[0]


@router.delete("/{website_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a website and its history")
def delete_website(website_id: int, db: Session = Depends(get_db)):
    website = get_website_or_404(db, website_id)
    log_event(db, "website.deleted", f"Website deleted: {website.name} ({website.url})", "WARNING",
              website_id=website.id, website=website.url)
    db.delete(website)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{website_id}/check", response_model=CheckNowResponse, summary="Run a health check immediately")
async def check_now(website_id: int, db: Session = Depends(get_db)):
    website = get_website_or_404(db, website_id)
    target = CheckTarget.from_website(website, force_ssl=True)
    db.close()
    outcome = await run_check(target)
    applied = await asyncio.to_thread(apply_outcome_sync, outcome, "manual")
    if applied is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Website was deleted during the check")
    with SessionLocal() as fresh:
        website = fresh.get(Website, website_id)
        result = fresh.get(MonitoringResult, applied["result_id"])
        return CheckNowResponse(
            website=enrich(fresh, [website])[0],
            result=MonitoringResultOut.model_validate(result),
            ssl=SSLCertificateOut.model_validate(website.ssl_certificate) if website.ssl_certificate else None,
        )


@router.get("/{website_id}/results", response_model=Page, summary="Monitoring history for a website")
def website_results(
    website_id: int,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    hours: float | None = Query(None, gt=0, le=24 * 365),
    failures_only: bool = False,
    db: Session = Depends(get_db),
):
    get_website_or_404(db, website_id)
    stmt = select(MonitoringResult).where(MonitoringResult.website_id == website_id)
    if hours:
        stmt = stmt.where(MonitoringResult.checked_at >= utcnow() - timedelta(hours=hours))
    if failures_only:
        stmt = stmt.where(MonitoringResult.is_up.is_(False))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(MonitoringResult.checked_at.desc()).limit(limit).offset(offset))
    return Page(total=total, limit=limit, offset=offset,
                items=[MonitoringResultOut.model_validate(r) for r in rows])


@router.get("/{website_id}/timeseries", summary="Uptime/latency time series for a website")
def website_timeseries(website_id: int, hours: float = Query(24, gt=0, le=24 * 90), db: Session = Depends(get_db)):
    get_website_or_404(db, website_id)
    return timeseries(db, hours, website_id)
