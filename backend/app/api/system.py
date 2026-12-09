"""Logs, analytics, configuration, integrations, cloud probes, infrastructure and health."""
from __future__ import annotations

import asyncio
import hmac
import json
import time
import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import PlainTextResponse
from pydantic import ValidationError
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import log_event, set_log_level, shipper_status
from app.db.models import ApplicationLog, HostMetric, LogArchive, ProbeResult, Website, utcnow
from app.db.session import get_db
from app.integrations import azure_archive
from app.integrations.metrics import render_metrics
from app.integrations.system_health import collect_host_metrics
from app.monitoring.checks import check_http
from app.monitoring.scheduler import scheduler
from app.schemas import (
    ArchiveRequest,
    DemoMode,
    HostMetricOut,
    HostReport,
    LogArchiveOut,
    LogOut,
    Page,
    ProbeIngest,
    ProbeResultOut,
)
from app.services import analytics
from app.services.settings_service import MonitoringSettings, get_settings_model, update_settings

logs_router = APIRouter(prefix="/logs", tags=["Logs"])
analytics_router = APIRouter(prefix="/analytics", tags=["Analytics & Reporting"])
system_router = APIRouter(tags=["System & Configuration"])
cloud_router = APIRouter(tags=["Cloud & Infrastructure"])
demo_router = APIRouter(prefix="/demo", tags=["Demo / Simulation"])

STARTED_AT = time.time()


# =========================================================================== logs
def _log_query(q, level, event, severity, website_id, hours):
    stmt = select(ApplicationLog)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(
            func.lower(ApplicationLog.message).like(like),
            func.lower(ApplicationLog.website_url).like(like),
            func.lower(ApplicationLog.error).like(like),
            func.lower(ApplicationLog.event).like(like),
        ))
    if level:
        stmt = stmt.where(ApplicationLog.level.in_([lv.strip().upper() for lv in level.split(",") if lv.strip()]))
    if event:
        stmt = stmt.where(ApplicationLog.event.like(f"{event}%"))
    if severity:
        stmt = stmt.where(ApplicationLog.severity.in_([s.strip().upper() for s in severity.split(",") if s.strip()]))
    if website_id:
        stmt = stmt.where(ApplicationLog.website_id == website_id)
    if hours:
        stmt = stmt.where(ApplicationLog.timestamp >= utcnow() - timedelta(hours=hours))
    return stmt


@logs_router.get("", response_model=Page, summary="Search structured JSON logs")
def list_logs(
    q: str | None = Query(None, description="Free-text search across message, URL, error and event"),
    level: str | None = Query(None, description="Comma separated: DEBUG,INFO,WARNING,ERROR"),
    event: str | None = Query(None, description="Event prefix, e.g. check. or incident."),
    severity: str | None = None,
    website_id: int | None = None,
    hours: float | None = Query(None, gt=0, le=24 * 365),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = _log_query(q, level, event, severity, website_id, hours)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(ApplicationLog.timestamp.desc(), ApplicationLog.id.desc()).limit(limit).offset(offset))
    return Page(total=total, limit=limit, offset=offset, items=[LogOut.model_validate(r) for r in rows])


@logs_router.get("/events", summary="Distinct event types")
def log_event_types(db: Session = Depends(get_db)):
    return sorted(db.scalars(select(ApplicationLog.event).distinct()))


@logs_router.get("/export", summary="Download matching logs as JSON lines")
def export_logs(
    q: str | None = None, level: str | None = None, event: str | None = None, severity: str | None = None,
    website_id: int | None = None, hours: float | None = Query(24, gt=0, le=24 * 365),
    db: Session = Depends(get_db),
):
    stmt = _log_query(q, level, event, severity, website_id, hours).order_by(ApplicationLog.timestamp).limit(50000)
    lines = [LogOut.model_validate(r).model_dump_json() for r in db.scalars(stmt)]
    return Response(
        "\n".join(lines) + ("\n" if lines else ""),
        media_type="application/x-ndjson",
        headers={"Content-Disposition": f'attachment; filename="sentinel-logs-{utcnow():%Y%m%d%H%M}.jsonl"'},
    )


# =========================================================================== analytics
@analytics_router.get("/overview", summary="Dashboard KPIs")
def get_overview(db: Session = Depends(get_db)):
    return analytics.overview(db)


@analytics_router.get("/timeseries", summary="Uptime and latency time series")
def get_timeseries(hours: float = Query(24, gt=0, le=24 * 90), website_id: int | None = None, db: Session = Depends(get_db)):
    return analytics.timeseries(db, hours, website_id)


@analytics_router.get("/latency-by-website", summary="Per-website latency series")
def get_latency_by_website(hours: float = Query(24, gt=0, le=24 * 90), db: Session = Depends(get_db)):
    return analytics.latency_by_website(db, hours)


@analytics_router.get("/incidents", summary="Incident frequency, downtime and MTTR")
def get_incident_stats(days: int = Query(30, ge=1, le=365), db: Session = Depends(get_db)):
    return analytics.incident_stats(db, days)


@analytics_router.get("/report", summary="Per-website availability report")
def get_report(days: int = Query(30, ge=1, le=365), db: Session = Depends(get_db)):
    return analytics.website_report(db, days)


@analytics_router.get("/report.csv", summary="Download the availability report as CSV", response_class=PlainTextResponse)
def get_report_csv(days: int = Query(30, ge=1, le=365), db: Session = Depends(get_db)):
    csv_text = analytics.report_csv(analytics.website_report(db, days))
    return Response(csv_text, media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="sentinel-report-{days}d.csv"'})


# =========================================================================== system / settings
@system_router.get("/health", summary="Liveness and dependency health")
def health(db: Session = Depends(get_db)):
    db_ok, db_error = True, None
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover - only when DB is down
        db_ok, db_error = False, str(exc)
    sched = scheduler.status()
    healthy = db_ok
    return {
        "status": "ok" if healthy else "degraded",
        "database": {"ok": db_ok, "error": db_error, "dialect": db.get_bind().dialect.name},
        "scheduler": sched,
        "uptime_seconds": round(time.time() - STARTED_AT, 1),
        "time": utcnow(),
    }


@system_router.get("/settings", response_model=MonitoringSettings, summary="Monitoring configuration")
def read_settings(db: Session = Depends(get_db)):
    return get_settings_model(db)


@system_router.put("/settings", response_model=MonitoringSettings, summary="Update monitoring configuration")
def write_settings(changes: dict, db: Session = Depends(get_db)):
    try:
        updated = update_settings(db, changes)
    except ValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, json.loads(exc.json()))
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
    set_log_level(updated.log_level)
    log_event(db, "settings.updated", f"Monitoring settings updated: {', '.join(sorted(changes))}", extra={"changes": changes})
    db.commit()
    return updated


@system_router.get("/integrations", summary="Status of optional integrations")
def integrations(db: Session = Depends(get_db)):
    s = get_settings()
    azure_ok, azure_msg = azure_archive.azure_available(s)
    last_archive = db.scalars(select(LogArchive).order_by(LogArchive.created_at.desc())).first()
    last_probe = db.scalars(select(ProbeResult).where(~ProbeResult.region.like("local%")).order_by(ProbeResult.checked_at.desc())).first()
    last_agent = db.scalars(select(HostMetric).where(HostMetric.source == "agent").order_by(HostMetric.reported_at.desc())).first()
    shipper = shipper_status()
    return {
        "database": {"configured": True, "dialect": "sqlite" if s.is_sqlite else "postgresql",
                     "detail": "SQLite local fallback" if s.is_sqlite else "PostgreSQL"},
        "json_logging": {"configured": True, "detail": str(s.log_dir / s.log_file_name)},
        "elasticsearch": {"configured": bool(s.elasticsearch_url), "detail": s.elasticsearch_url or "ELASTICSEARCH_URL not set",
                          "shipper": shipper},
        "logstash": {"configured": bool(s.logstash_host),
                     "detail": f"{s.logstash_host}:{s.logstash_port}" if s.logstash_host else "LOGSTASH_HOST not set"},
        "kibana": {"configured": bool(s.kibana_url), "detail": s.kibana_url or "KIBANA_URL not set"},
        "grafana": {"configured": bool(s.grafana_url), "detail": s.grafana_url or "GRAFANA_URL not set",
                    "metrics_endpoint": "/metrics"},
        "azure_blob": {"configured": azure_ok, "detail": azure_msg,
                       "last_archive": LogArchiveOut.model_validate(last_archive).model_dump(mode="json") if last_archive else None},
        "gcp_probe": {"configured": bool(s.probe_token), "detail": "PROBE_TOKEN set - remote probes accepted" if s.probe_token
                      else "PROBE_TOKEN not set - only local (loopback) probes accepted",
                      "project": s.gcp_project_id,
                      "last_remote_result_at": last_probe.checked_at if last_probe else None},
        "aws_ec2_agent": {"configured": last_agent is not None,
                          "detail": f"Last report from {last_agent.hostname}" if last_agent else "No host agent has reported yet",
                          "last_report_at": last_agent.reported_at if last_agent else None},
    }


@system_router.get("/system/info", summary="Runtime information")
def system_info():
    s = get_settings()
    return {
        "app_name": s.app_name,
        "environment": s.environment,
        "version": "1.0.0",
        "database": "sqlite" if s.is_sqlite else "postgresql",
        "demo_mode": s.demo_mode,
        "ssl_trust_store": s.ssl_trust_store,
        "scheduler": scheduler.status(),
    }


@system_router.post("/system/scheduler/run", summary="Run one scheduler tick now")
async def run_scheduler_tick():
    await scheduler.tick()
    return scheduler.status()


# =========================================================================== cloud: probes / agents / archive
def require_probe_token(request: Request, x_probe_token: str | None = Header(None)) -> None:
    token = get_settings().probe_token
    if token:
        if not x_probe_token or not hmac.compare_digest(x_probe_token.encode(), token.encode()):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing X-Probe-Token")
        return
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Set PROBE_TOKEN to accept probes from remote hosts")


@cloud_router.get("/probes/targets", dependencies=[Depends(require_probe_token)], summary="Targets for external probes")
def probe_targets(db: Session = Depends(get_db)):
    return [
        {"website_id": w.id, "url": w.url, "timeout_seconds": w.timeout_seconds, "expected_status": w.expected_status}
        for w in db.scalars(select(Website).where(Website.is_active.is_(True)))
    ]


@cloud_router.post("/probes/ingest", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(require_probe_token)],
                   summary="Ingest results from an external (GCP) probe")
def probe_ingest(payload: ProbeIngest, db: Session = Depends(get_db)):
    known = {w.id for w in db.scalars(select(Website))}
    for r in payload.results:
        db.add(ProbeResult(
            probe_id=payload.probe_id, region=payload.region,
            website_id=r.website_id if r.website_id in known else None, url=r.url,
            checked_at=r.checked_at or utcnow(), is_up=r.is_up, status_code=r.status_code,
            latency_ms=r.latency_ms, error=r.error,
        ))
    down = sum(1 for r in payload.results if not r.is_up)
    log_event(db, "probe.ingested", f"Probe {payload.probe_id} ({payload.region}) reported {len(payload.results)} results, {down} down",
              "WARNING" if down else "INFO", extra={"probe_id": payload.probe_id, "region": payload.region})
    db.commit()
    return {"accepted": len(payload.results)}


@cloud_router.post("/probes/run-local", summary="Run a probe in local simulation mode")
async def probe_run_local(db: Session = Depends(get_db)):
    """Executes the same logic as the GCP probe, in-process, labelled ``local-simulation``.

    This exercises the full probe pipeline without cloud credentials. It is clearly
    labelled as a simulation and is never reported as a GCP result.
    """
    sites = [(w.id, w.url, w.timeout_seconds, w.expected_status)
             for w in db.scalars(select(Website).where(Website.is_active.is_(True)))]
    results = await asyncio.gather(*(check_http(u, t, e, trust=get_settings().ssl_trust_store) for _, u, t, e in sites))
    probe_id = f"local-{uuid.uuid4().hex[:8]}"
    for (wid, url, _, _), r in zip(sites, results):
        db.add(ProbeResult(probe_id=probe_id, region="local-simulation", website_id=wid, url=url, is_up=r.is_up,
                           status_code=r.status_code, latency_ms=r.latency_ms, error=r.error_message))
    log_event(db, "probe.ingested", f"Local simulated probe {probe_id} checked {len(sites)} websites",
              extra={"probe_id": probe_id, "region": "local-simulation"})
    db.commit()
    return {"probe_id": probe_id, "region": "local-simulation", "checked": len(sites),
            "down": sum(1 for r in results if not r.is_up)}


@cloud_router.get("/probes/results", response_model=Page, summary="Results recorded from probes")
def probe_results(region: str | None = None, website_id: int | None = None,
                  limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    stmt = select(ProbeResult)
    if region:
        stmt = stmt.where(ProbeResult.region == region)
    if website_id:
        stmt = stmt.where(ProbeResult.website_id == website_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(ProbeResult.checked_at.desc()).limit(limit).offset(offset))
    return Page(total=total, limit=limit, offset=offset, items=[ProbeResultOut.model_validate(r) for r in rows])


@cloud_router.get("/probes/summary", summary="Latest probe status per region and website")
def probe_summary(db: Session = Depends(get_db)):
    sub = (select(ProbeResult.region, ProbeResult.url, func.max(ProbeResult.checked_at).label("latest"))
           .group_by(ProbeResult.region, ProbeResult.url).subquery())
    rows = db.scalars(select(ProbeResult).join(
        sub, (ProbeResult.region == sub.c.region) & (ProbeResult.url == sub.c.url) & (ProbeResult.checked_at == sub.c.latest)
    ).order_by(ProbeResult.region, ProbeResult.url))
    return [ProbeResultOut.model_validate(r) for r in rows]


@cloud_router.post("/infrastructure/report", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(require_probe_token)],
                   summary="Host health report from an EC2/Linux agent")
def host_report(payload: HostReport, db: Session = Depends(get_db)):
    db.add(HostMetric(source="agent", **payload.model_dump(exclude={"extra"}),
                      extra=json.dumps(payload.extra) if payload.extra else None))
    level = "WARNING" if (payload.cpu_percent or 0) > 90 or (payload.disk_percent or 0) > 90 or payload.nginx_status == "down" else "INFO"
    log_event(db, "host.report", f"Host {payload.hostname}: CPU {payload.cpu_percent}% MEM {payload.memory_percent}% "
              f"DISK {payload.disk_percent}% nginx={payload.nginx_status}", level,
              extra={"hostname": payload.hostname})
    db.commit()
    return {"accepted": True}


@cloud_router.get("/infrastructure/hosts", summary="Latest health of each reporting host")
def hosts(db: Session = Depends(get_db)):
    sub = select(HostMetric.hostname, HostMetric.source, func.max(HostMetric.reported_at).label("latest")) \
        .group_by(HostMetric.hostname, HostMetric.source).subquery()
    rows = db.scalars(select(HostMetric).join(
        sub, (HostMetric.hostname == sub.c.hostname) & (HostMetric.source == sub.c.source) & (HostMetric.reported_at == sub.c.latest)
    ))
    now = utcnow()
    out = []
    for r in rows:
        item = HostMetricOut.model_validate(r).model_dump(mode="json")
        item["stale"] = (now - r.reported_at).total_seconds() > 300
        item["extra"] = json.loads(r.extra) if r.extra else None
        out.append(item)
    return out


@cloud_router.get("/infrastructure/hosts/{hostname}/history", response_model=list[HostMetricOut], summary="Host metric history")
def host_history(hostname: str, hours: float = Query(6, gt=0, le=24 * 30), db: Session = Depends(get_db)):
    return list(db.scalars(select(HostMetric).where(
        HostMetric.hostname == hostname, HostMetric.reported_at >= utcnow() - timedelta(hours=hours)
    ).order_by(HostMetric.reported_at).limit(2000)))


@cloud_router.get("/infrastructure/local", summary="Live health of the host running the backend")
async def local_host():
    return await asyncio.to_thread(collect_host_metrics)


@cloud_router.post("/integrations/archive", response_model=LogArchiveOut, summary="Archive logs to Azure Blob (or local fallback)")
def run_archive(payload: ArchiveRequest, db: Session = Depends(get_db)):
    record = azure_archive.archive_logs(db, payload.hours)
    db.commit()
    return record


@cloud_router.get("/integrations/archives", response_model=list[LogArchiveOut], summary="Archive history")
def list_archives(limit: int = Query(20, ge=1, le=200), db: Session = Depends(get_db)):
    return list(db.scalars(select(LogArchive).order_by(LogArchive.created_at.desc()).limit(limit)))


# =========================================================================== demo target
_demo_state = {"mode": "up", "changed_at": datetime.now().isoformat()}


@demo_router.get("/target", summary="Controllable demo endpoint used to simulate outages")
async def demo_target():
    if not get_settings().demo_mode:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demo mode disabled")
    mode = _demo_state["mode"]
    if mode == "down":
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Simulated outage")
    if mode == "error":
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Simulated server error")
    if mode == "slow":
        await asyncio.sleep(1.6)
    return {"service": "demo-target", "mode": mode, "time": utcnow()}


@demo_router.get("/target/mode", summary="Current demo target mode")
def get_demo_mode():
    return _demo_state


@demo_router.post("/target/mode", summary="Switch the demo target between up/down/slow/error")
def set_demo_mode(payload: DemoMode, db: Session = Depends(get_db)):
    if not get_settings().demo_mode:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demo mode disabled")
    _demo_state["mode"] = payload.mode
    _demo_state["changed_at"] = datetime.now().isoformat()
    log_event(db, "demo.mode_changed", f"Demo target switched to '{payload.mode}'", "WARNING" if payload.mode != "up" else "INFO")
    db.commit()
    return _demo_state


# =========================================================================== metrics
metrics_router = APIRouter(tags=["System & Configuration"])


@metrics_router.get("/metrics", summary="Prometheus metrics for Grafana", response_class=PlainTextResponse)
def metrics():
    return Response(render_metrics(), media_type="text/plain; version=0.0.4")
