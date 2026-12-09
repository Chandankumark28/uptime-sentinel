"""Prometheus exposition (/metrics) consumed by Prometheus and visualised in Grafana.

Values are read from the database at scrape time, so metrics are correct even with
multiple backend replicas or after restarts.
"""
from __future__ import annotations

from datetime import timedelta

from prometheus_client import CollectorRegistry, generate_latest
from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily
from sqlalchemy import func, select

from app.db.models import Alert, Incident, MonitoringResult, Website, utcnow
from app.db.session import SessionLocal
from app.services.analytics import uptime_by_website
from app.services.incidents import ACTIVE_STATUSES


class MonitoringCollector:
    def collect(self):
        db = SessionLocal()
        try:
            websites = list(db.scalars(select(Website)))
            day = uptime_by_website(db, utcnow() - timedelta(hours=24))
            labels = ["website", "url"]
            up = GaugeMetricFamily("sentinel_website_up", "1 if the last check succeeded", labels=labels)
            latency = GaugeMetricFamily("sentinel_response_latency_ms", "Latency of the last check (ms)", labels=labels)
            uptime = GaugeMetricFamily("sentinel_uptime_ratio_24h", "Uptime ratio over 24h (0-1)", labels=labels)
            avg_lat = GaugeMetricFamily("sentinel_avg_latency_ms_24h", "Average latency over 24h (ms)", labels=labels)
            ssl_days = GaugeMetricFamily("sentinel_ssl_days_remaining", "Days until certificate expiry", labels=labels)
            ssl_valid = GaugeMetricFamily("sentinel_ssl_trusted", "1 if certificate is trusted and unexpired", labels=labels)
            for w in websites:
                lv = [w.name, w.url]
                if w.last_checked_at is not None:
                    up.add_metric(lv, 1.0 if w.status in ("UP", "DEGRADED") else 0.0)
                if w.last_latency_ms is not None:
                    latency.add_metric(lv, w.last_latency_ms)
                stats = day.get(w.id)
                if stats and stats["uptime_percent"] is not None:
                    uptime.add_metric(lv, stats["uptime_percent"] / 100)
                if stats and stats["avg_latency_ms"] is not None:
                    avg_lat.add_metric(lv, stats["avg_latency_ms"])
                cert = w.ssl_certificate
                if cert is not None and cert.days_remaining is not None:
                    ssl_days.add_metric(lv, cert.days_remaining)
                    ssl_valid.add_metric(lv, 1.0 if cert.is_trusted and not cert.is_expired else 0.0)
            yield from (up, latency, uptime, avg_lat, ssl_days, ssl_valid)

            checks = CounterMetricFamily("sentinel_checks", "Total checks performed", labels=["result"])
            for is_up, count in db.execute(select(MonitoringResult.is_up, func.count()).group_by(MonitoringResult.is_up)):
                checks.add_metric(["success" if is_up else "failure"], count)
            yield checks

            alerts = CounterMetricFamily("sentinel_alerts", "Alerts raised", labels=["severity"])
            for sev, count in db.execute(select(Alert.severity, func.count()).group_by(Alert.severity)):
                alerts.add_metric([sev], count)
            yield alerts

            incidents = GaugeMetricFamily("sentinel_incidents", "Incidents by status", labels=["status", "severity"])
            for status, sev, count in db.execute(
                select(Incident.status, Incident.severity, func.count()).group_by(Incident.status, Incident.severity)
            ):
                incidents.add_metric([status, sev], count)
            yield incidents

            active = db.scalar(select(func.count(Incident.id)).where(Incident.status.in_(ACTIVE_STATUSES))) or 0
            g = GaugeMetricFamily("sentinel_active_incidents", "Open or investigating incidents")
            g.add_metric([], active)
            yield g

            downtime = GaugeMetricFamily(
                "sentinel_downtime_seconds_24h", "Downtime in the last 24h from availability incidents", labels=labels
            )
            since = utcnow() - timedelta(hours=24)
            now = utcnow()
            for w in websites:
                secs = 0.0
                for inc in w.incidents:
                    if inc.category != "availability":
                        continue
                    start, end = max(inc.started_at, since), (inc.resolved_at or now)
                    secs += max(0.0, (end - start).total_seconds())
                downtime.add_metric([w.name, w.url], secs)
            yield downtime
        finally:
            db.close()


registry = CollectorRegistry()
registry.register(MonitoringCollector())


def render_metrics() -> bytes:
    return generate_latest(registry)
