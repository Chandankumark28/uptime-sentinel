"""Analytics and reporting queries (portable across PostgreSQL and SQLite)."""
from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone

from sqlalchemy import Integer, case, cast, func, select
from sqlalchemy.orm import Session

from app.db.models import Alert, Incident, MonitoringResult, SSLCertificate, Website, utcnow
from app.services.incidents import ACTIVE_STATUSES
from app.services.settings_service import get_settings_model


def _epoch(db: Session, column):
    if db.get_bind().dialect.name == "sqlite":
        return cast(func.strftime("%s", column), Integer)
    return cast(func.extract("epoch", column), Integer)


def uptime_by_website(db: Session, since: datetime) -> dict[int, dict]:
    rows = db.execute(
        select(
            MonitoringResult.website_id,
            func.count(MonitoringResult.id),
            func.sum(case((MonitoringResult.is_up, 1), else_=0)),
            func.avg(case((MonitoringResult.is_up, MonitoringResult.latency_ms), else_=None)),
            func.max(MonitoringResult.latency_ms),
            func.min(case((MonitoringResult.is_up, MonitoringResult.latency_ms), else_=None)),
        )
        .where(MonitoringResult.checked_at >= since)
        .group_by(MonitoringResult.website_id)
    ).all()
    out = {}
    for wid, total, up, avg_lat, max_lat, min_lat in rows:
        up = int(up or 0)
        out[wid] = {
            "checks": int(total),
            "up_checks": up,
            "uptime_percent": round(up * 100.0 / total, 3) if total else None,
            "avg_latency_ms": round(float(avg_lat), 2) if avg_lat is not None else None,
            "max_latency_ms": round(float(max_lat), 2) if max_lat is not None else None,
            "min_latency_ms": round(float(min_lat), 2) if min_lat is not None else None,
        }
    return out


def overview(db: Session) -> dict:
    now = utcnow()
    since = now - timedelta(hours=24)
    s = get_settings_model(db)
    websites = list(db.scalars(select(Website)))
    stats = uptime_by_website(db, since)
    uptimes = [v["uptime_percent"] for v in stats.values() if v["uptime_percent"] is not None]
    total_checks = sum(v["checks"] for v in stats.values())
    up_checks = sum(v["up_checks"] for v in stats.values())
    latencies = db.execute(
        select(func.avg(MonitoringResult.latency_ms)).where(
            MonitoringResult.checked_at >= since, MonitoringResult.is_up.is_(True)
        )
    ).scalar()
    active_incidents = db.scalar(select(func.count(Incident.id)).where(Incident.status.in_(ACTIVE_STATUSES))) or 0
    expiring = db.scalar(
        select(func.count(SSLCertificate.id)).where(
            (SSLCertificate.days_remaining <= s.ssl_info_days) | (SSLCertificate.is_trusted.is_(False))
        )
    ) or 0
    alert_rows = db.execute(
        select(Alert.severity, func.count(Alert.id))
        .where(Alert.created_at >= since, Alert.is_recovery.is_(False))
        .group_by(Alert.severity)
    ).all()
    alert_counts = {sev: int(c) for sev, c in alert_rows}
    active = [w for w in websites if w.is_active]
    return {
        "total_websites": len(websites),
        "active_websites": len(active),
        "paused_websites": len(websites) - len(active),
        "websites_up": sum(1 for w in active if w.status == "UP"),
        "websites_degraded": sum(1 for w in active if w.status == "DEGRADED"),
        "websites_down": sum(1 for w in active if w.status == "DOWN"),
        "websites_pending": sum(1 for w in active if w.status in ("PENDING", "UNKNOWN")),
        "average_uptime_percent": round(sum(uptimes) / len(uptimes), 3) if uptimes else None,
        "overall_uptime_percent": round(up_checks * 100.0 / total_checks, 3) if total_checks else None,
        "average_latency_ms": round(float(latencies), 2) if latencies is not None else None,
        "active_incidents": int(active_incidents),
        "ssl_expiring_soon": int(expiring),
        "critical_alerts_24h": alert_counts.get("CRITICAL", 0),
        "warning_alerts_24h": alert_counts.get("WARNING", 0),
        "checks_24h": total_checks,
        "generated_at": now,
    }


def pick_bucket_seconds(hours: float) -> int:
    for limit, bucket in ((1, 60), (6, 300), (24, 900), (72, 3600), (24 * 7, 3 * 3600), (24 * 31, 12 * 3600)):
        if hours <= limit:
            return bucket
    return 86400


def timeseries(db: Session, hours: float = 24, website_id: int | None = None, bucket_seconds: int | None = None) -> dict:
    bucket = bucket_seconds or pick_bucket_seconds(hours)
    since = utcnow() - timedelta(hours=hours)
    epoch = _epoch(db, MonitoringResult.checked_at)
    bucket_col = (epoch // bucket).label("bucket")
    q = (
        select(
            bucket_col,
            func.count(MonitoringResult.id),
            func.sum(case((MonitoringResult.is_up, 1), else_=0)),
            func.avg(case((MonitoringResult.is_up, MonitoringResult.latency_ms), else_=None)),
            func.max(case((MonitoringResult.is_up, MonitoringResult.latency_ms), else_=None)),
        )
        .where(MonitoringResult.checked_at >= since)
        .group_by(bucket_col)
        .order_by(bucket_col)
    )
    if website_id is not None:
        q = q.where(MonitoringResult.website_id == website_id)
    points = []
    for b, total, up, avg_lat, max_lat in db.execute(q).all():
        ts = datetime.fromtimestamp(int(b) * bucket, tz=timezone.utc)
        total, up = int(total), int(up or 0)
        points.append({
            "timestamp": ts,
            "checks": total,
            "failures": total - up,
            "uptime_percent": round(up * 100.0 / total, 2) if total else None,
            "avg_latency_ms": round(float(avg_lat), 2) if avg_lat is not None else None,
            "max_latency_ms": round(float(max_lat), 2) if max_lat is not None else None,
        })
    return {"hours": hours, "bucket_seconds": bucket, "website_id": website_id, "points": points}


def latency_by_website(db: Session, hours: float = 24, limit_points: int = 60) -> dict:
    """Per-website latency series for multi-line charts."""
    bucket = pick_bucket_seconds(hours)
    since = utcnow() - timedelta(hours=hours)
    epoch = _epoch(db, MonitoringResult.checked_at)
    bucket_col = (epoch // bucket).label("bucket")
    rows = db.execute(
        select(MonitoringResult.website_id, bucket_col, func.avg(MonitoringResult.latency_ms))
        .where(MonitoringResult.checked_at >= since, MonitoringResult.is_up.is_(True))
        .group_by(MonitoringResult.website_id, bucket_col)
        .order_by(bucket_col)
    ).all()
    names = {w.id: w.name for w in db.scalars(select(Website))}
    table: dict[int, dict] = {}
    for wid, b, avg in rows:
        key = int(b)
        table.setdefault(key, {"timestamp": datetime.fromtimestamp(key * bucket, tz=timezone.utc)})
        if wid in names:
            table[key][names[wid]] = round(float(avg), 1)
    series = [table[k] for k in sorted(table)][-limit_points:]
    return {"bucket_seconds": bucket, "websites": sorted(set(names.values())), "points": series}


def _overlap_seconds(start: datetime, end: datetime, lo: datetime, hi: datetime) -> float:
    s, e = max(start, lo), min(end, hi)
    return max(0.0, (e - s).total_seconds())


def incident_stats(db: Session, days: int = 30) -> dict:
    now = utcnow()
    start_day = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    incidents = list(db.scalars(
        select(Incident).where((Incident.resolved_at.is_(None)) | (Incident.resolved_at >= start_day))
    ))
    rows = []
    for i in range(days):
        day = start_day + timedelta(days=i)
        day_end = day + timedelta(days=1)
        row = {"date": day.date().isoformat(), "availability": 0, "ssl": 0, "latency": 0, "downtime_minutes": 0.0}
        for inc in incidents:
            if day <= inc.started_at < day_end:
                row[inc.category] = row.get(inc.category, 0) + 1
            if inc.category == "availability":
                row["downtime_minutes"] += _overlap_seconds(inc.started_at, inc.resolved_at or now, day, min(day_end, now)) / 60
        row["downtime_minutes"] = round(row["downtime_minutes"], 2)
        row["total"] = row["availability"] + row["ssl"] + row["latency"]
        rows.append(row)
    by_severity = dict(db.execute(select(Incident.severity, func.count(Incident.id)).group_by(Incident.severity)).all())
    by_status = dict(db.execute(select(Incident.status, func.count(Incident.id)).group_by(Incident.status)).all())
    resolved = [i for i in incidents if i.resolved_at is not None]
    mttr = sum(i.duration_seconds for i in resolved) / len(resolved) if resolved else None
    return {
        "days": days,
        "daily": rows,
        "by_severity": by_severity,
        "by_status": by_status,
        "mttr_seconds": round(mttr, 1) if mttr is not None else None,
        "total_downtime_minutes": round(sum(r["downtime_minutes"] for r in rows), 2),
    }


def website_report(db: Session, days: int = 30) -> list[dict]:
    now = utcnow()
    windows = {"24h": now - timedelta(hours=24), "7d": now - timedelta(days=7), "30d": now - timedelta(days=30)}
    stats = {k: uptime_by_website(db, since) for k, since in windows.items()}
    period_start = now - timedelta(days=days)
    period = uptime_by_website(db, period_start)
    out = []
    for w in db.scalars(select(Website).order_by(Website.name)):
        incs = [i for i in w.incidents if i.started_at >= period_start]
        downtime = sum(
            _overlap_seconds(i.started_at, i.resolved_at or now, period_start, now)
            for i in w.incidents if i.category == "availability"
        )
        p = period.get(w.id, {})
        out.append({
            "website_id": w.id,
            "name": w.name,
            "url": w.url,
            "status": w.status,
            "uptime_24h": stats["24h"].get(w.id, {}).get("uptime_percent"),
            "uptime_7d": stats["7d"].get(w.id, {}).get("uptime_percent"),
            "uptime_30d": stats["30d"].get(w.id, {}).get("uptime_percent"),
            "checks": p.get("checks", 0),
            "avg_latency_ms": p.get("avg_latency_ms"),
            "max_latency_ms": p.get("max_latency_ms"),
            "incidents": len(incs),
            "downtime_minutes": round(downtime / 60, 2),
            "ssl_days_remaining": w.ssl_certificate.days_remaining if w.ssl_certificate else None,
        })
    return out


def report_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    if not rows:
        buf.write("website_id,name,url\n")
        return buf.getvalue()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()
