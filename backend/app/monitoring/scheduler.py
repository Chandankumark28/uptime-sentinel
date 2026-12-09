"""Continuous background scheduler.

Every tick it selects websites whose ``next_check_at`` is due, runs their checks
concurrently (bounded by a semaphore) and applies results in worker threads so the
API event loop never blocks on the database. It also performs housekeeping: data
retention, local host-health sampling and periodic log archival.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import timedelta

from sqlalchemy import delete, or_, select

from app.core.config import get_settings
from app.core.logging import log_event, set_log_level
from app.db.models import ApplicationLog, HostMetric, MonitoringResult, ProbeResult, Website, utcnow
from app.db.session import session_scope
from app.integrations.azure_archive import archive_logs
from app.integrations.system_health import collect_host_metrics
from app.monitoring.engine import CheckOutcome, CheckTarget, apply_outcome, run_check
from app.services.settings_service import get_settings_model

log = logging.getLogger("sentinel.scheduler")


def apply_outcome_sync(outcome: CheckOutcome, source: str = "scheduler") -> dict | None:
    with session_scope() as db:
        website = db.get(Website, outcome.target.website_id)
        if website is None:  # deleted while the check was running
            return None
        result = apply_outcome(db, website, outcome, get_settings_model(db), source=source)
        return {"result_id": result.id, "status": website.status}


class MonitorScheduler:
    def __init__(self) -> None:
        self.settings = get_settings()
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self._sem = asyncio.Semaphore(self.settings.max_concurrent_checks)
        self._in_flight: set[int] = set()
        self.last_tick_at = None
        self.checks_run = 0
        self._last_housekeeping = None
        self._last_host_sample = None
        self._last_archive = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> None:
        if not self.running:
            self._stop.clear()
            self._task = asyncio.create_task(self._loop(), name="monitor-scheduler")

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    def status(self) -> dict:
        return {
            "running": self.running,
            "last_tick_at": self.last_tick_at,
            "checks_run": self.checks_run,
            "in_flight": len(self._in_flight),
            "tick_seconds": self.settings.scheduler_tick_seconds,
        }

    # ---------------------------------------------------------------- loop
    async def _loop(self) -> None:
        log.info("Monitoring scheduler started", extra={"event": "scheduler.started"})
        # Let the API finish starting so the first burst of checks is not skewed by startup work
        try:
            await asyncio.wait_for(self._stop.wait(), timeout=2)
        except asyncio.TimeoutError:
            pass
        while not self._stop.is_set():
            try:
                await self.tick()
            except Exception:  # keep the loop alive no matter what
                log.exception("Scheduler tick failed", extra={"event": "scheduler.error"})
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.settings.scheduler_tick_seconds)
            except asyncio.TimeoutError:
                pass

    def _claim_due(self) -> tuple[list[CheckTarget], bool]:
        now = utcnow()
        with session_scope() as db:
            cfg = get_settings_model(db)
            set_log_level(cfg.log_level)
            if cfg.scheduler_paused:
                return [], True
            due = list(db.scalars(
                select(Website)
                .where(Website.is_active.is_(True), or_(Website.next_check_at.is_(None), Website.next_check_at <= now))
                .order_by(Website.next_check_at)
                .limit(200)
            ))
            targets = []
            for w in due:
                if w.id in self._in_flight:
                    continue
                # Claim: push next_check_at forward so a slow check is not scheduled twice
                w.next_check_at = now + timedelta(seconds=w.interval_seconds)
                targets.append(CheckTarget.from_website(w))
            return targets, False

    async def tick(self) -> None:
        self.last_tick_at = utcnow()
        targets, paused = await asyncio.to_thread(self._claim_due)
        if targets:
            await asyncio.gather(*(self._check_one(t) for t in targets))
        await self._housekeeping()

    async def _check_one(self, target: CheckTarget) -> None:
        self._in_flight.add(target.website_id)
        try:
            async with self._sem:
                outcome = await run_check(target)
            await asyncio.to_thread(apply_outcome_sync, outcome)
            self.checks_run += 1
        except Exception:
            log.exception("Check failed for website %s", target.website_id, extra={"event": "scheduler.check_error"})
        finally:
            self._in_flight.discard(target.website_id)

    # ---------------------------------------------------------------- housekeeping
    async def _housekeeping(self) -> None:
        now = utcnow()
        if self._last_host_sample is None or (now - self._last_host_sample).total_seconds() >= 60:
            self._last_host_sample = now
            await asyncio.to_thread(self._sample_local_host)
        if self._last_housekeeping is None or (now - self._last_housekeeping).total_seconds() >= 3600:
            self._last_housekeeping = now
            await asyncio.to_thread(self._purge_old_data)
        hours = self.settings.archive_interval_hours
        if hours > 0:
            if self._last_archive is None:
                self._last_archive = now  # first archive after one full interval
            elif (now - self._last_archive).total_seconds() >= hours * 3600:
                self._last_archive = now
                await asyncio.to_thread(self._archive, hours)

    @staticmethod
    def _sample_local_host() -> None:
        try:
            m = collect_host_metrics()
        except Exception:
            log.exception("Host metric collection failed", extra={"event": "host.metrics_error"})
            return
        with session_scope() as db:
            db.add(HostMetric(
                hostname=m["hostname"], source="local", platform=m["platform"],
                cpu_percent=m["cpu_percent"], memory_percent=m["memory_percent"], disk_percent=m["disk_percent"],
                load_1m=m["load_1m"], uptime_seconds=m["uptime_seconds"], nginx_status=m["nginx_status"],
                nginx_active_connections=m["nginx_active_connections"], extra=json.dumps(m["extra"]),
            ))

    @staticmethod
    def _purge_old_data() -> None:
        with session_scope() as db:
            days = get_settings_model(db).retention_days
            cutoff = utcnow() - timedelta(days=days)
            removed = 0
            for model, col in (
                (MonitoringResult, MonitoringResult.checked_at),
                (ApplicationLog, ApplicationLog.timestamp),
                (ProbeResult, ProbeResult.checked_at),
                (HostMetric, HostMetric.reported_at),
            ):
                removed += db.execute(delete(model).where(col < cutoff)).rowcount or 0
            if removed:
                log_event(db, "retention.purged", f"Removed {removed} rows older than {days} days")

    @staticmethod
    def _archive(hours: float) -> None:
        with session_scope() as db:
            archive_logs(db, hours=hours)


scheduler = MonitorScheduler()
