"""Structured JSON logging with an ELK-ready shipping pipeline.

Sinks:
  * stdout (JSON lines)                         - always on
  * rotating file  logs/events.jsonl            - always on (Filebeat/Logstash can tail it)
  * Elasticsearch _bulk API                     - when ELASTICSEARCH_URL is set
  * Logstash TCP json_lines input               - when LOGSTASH_HOST is set

The network shippers run on a background thread with a bounded queue, so a missing
or slow ELK stack never blocks or breaks monitoring.
"""
from __future__ import annotations

import json
import logging
import queue
import socket
import sys
import threading
import time
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from typing import Any

import httpx

from app.core.config import Settings, get_settings

LOGGER_NAME = "sentinel"
logger = logging.getLogger(LOGGER_NAME)

# Fields copied from LogRecord "extra" into the JSON document
EVENT_FIELDS = (
    "event",
    "website_id",
    "website",
    "http_status",
    "latency_ms",
    "ssl_status",
    "severity",
    "error",
    "incident_id",
    "extra",
)
_RESERVED = set(vars(logging.LogRecord("", 0, "", 0, "", None, None)).keys()) | {"message", "asctime"}


def build_document(record: logging.LogRecord) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "@timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
        "level": record.levelname,
        "logger": record.name,
        "message": record.getMessage(),
        "service": "sentinel-backend",
    }
    for key, value in record.__dict__.items():
        if key in _RESERVED or key.startswith("_"):
            continue
        doc[key] = value
    if record.exc_info:
        doc["exception"] = logging.Formatter().formatException(record.exc_info)
    return doc


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(build_document(record), default=str)


class ShipperHandler(logging.Handler):
    """Non-blocking handler that ships JSON documents to Elasticsearch and/or Logstash."""

    def __init__(self, settings: Settings, batch_size: int = 200, flush_interval: float = 2.0):
        super().__init__()
        self.settings = settings
        self.batch_size = batch_size
        self.flush_interval = flush_interval
        self.q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=10_000)
        self.stats: dict[str, Any] = {
            "shipped": 0,
            "dropped": 0,
            "last_error": None,
            "last_success_at": None,
        }
        self._sock: socket.socket | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="log-shipper", daemon=True)
        self._thread.start()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.q.put_nowait(build_document(record))
        except queue.Full:
            self.stats["dropped"] += 1

    def close(self) -> None:
        self._stop.set()
        super().close()

    # -- worker ---------------------------------------------------------------------
    def _run(self) -> None:
        while not self._stop.is_set():
            batch: list[dict[str, Any]] = []
            deadline = time.monotonic() + self.flush_interval
            while len(batch) < self.batch_size and time.monotonic() < deadline:
                try:
                    batch.append(self.q.get(timeout=0.25))
                except queue.Empty:
                    continue
            if batch:
                self._ship(batch)

    def _ship(self, batch: list[dict[str, Any]]) -> None:
        ok = True
        if self.settings.elasticsearch_url:
            ok &= self._ship_elasticsearch(batch)
        if self.settings.logstash_host:
            ok &= self._ship_logstash(batch)
        if ok:
            self.stats["shipped"] += len(batch)
            self.stats["last_success_at"] = datetime.now(timezone.utc).isoformat()
        else:
            self.stats["dropped"] += len(batch)

    def _ship_elasticsearch(self, batch: list[dict[str, Any]]) -> bool:
        index = f"{self.settings.elasticsearch_index}-{datetime.now(timezone.utc):%Y.%m.%d}"
        lines = []
        for doc in batch:
            lines.append(json.dumps({"index": {"_index": index}}))
            lines.append(json.dumps(doc, default=str))
        headers = {"Content-Type": "application/x-ndjson"}
        if self.settings.elasticsearch_api_key:
            headers["Authorization"] = f"ApiKey {self.settings.elasticsearch_api_key}"
        try:
            resp = httpx.post(
                f"{self.settings.elasticsearch_url.rstrip('/')}/_bulk",
                content="\n".join(lines) + "\n",
                headers=headers,
                timeout=5,
            )
            if resp.status_code >= 300 or resp.json().get("errors"):
                self.stats["last_error"] = f"elasticsearch HTTP {resp.status_code}"
                return False
            return True
        except Exception as exc:  # network errors must never propagate
            self.stats["last_error"] = f"elasticsearch: {exc}"
            return False

    def _ship_logstash(self, batch: list[dict[str, Any]]) -> bool:
        payload = "".join(json.dumps(d, default=str) + "\n" for d in batch).encode()
        for _attempt in range(2):
            try:
                if self._sock is None:
                    self._sock = socket.create_connection(
                        (self.settings.logstash_host, self.settings.logstash_port), timeout=3
                    )
                self._sock.sendall(payload)
                return True
            except OSError as exc:
                self.stats["last_error"] = f"logstash: {exc}"
                if self._sock:
                    try:
                        self._sock.close()
                    finally:
                        self._sock = None
        return False


_shipper: ShipperHandler | None = None


def setup_logging(settings: Settings | None = None) -> None:
    global _shipper
    settings = settings or get_settings()
    root = logging.getLogger(LOGGER_NAME)
    if getattr(root, "_sentinel_configured", False):
        return
    root.setLevel(settings.log_level.upper())
    root.propagate = False
    formatter = JsonFormatter()

    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(formatter)
    root.addHandler(stream)

    settings.log_dir.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        settings.log_dir / settings.log_file_name, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    if settings.elasticsearch_url or settings.logstash_host:
        _shipper = ShipperHandler(settings)
        root.addHandler(_shipper)

    root._sentinel_configured = True  # type: ignore[attr-defined]


def set_log_level(level: str) -> None:
    logging.getLogger(LOGGER_NAME).setLevel(level.upper())


def shipper_status() -> dict[str, Any] | None:
    return dict(_shipper.stats) if _shipper else None


def log_event(
    db,
    event: str,
    message: str,
    level: str = "INFO",
    *,
    website_id: int | None = None,
    website: str | None = None,
    http_status: int | None = None,
    latency_ms: float | None = None,
    ssl_status: str | None = None,
    severity: str | None = None,
    error: str | None = None,
    incident_id: int | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    """Emit a structured monitoring event to all log sinks and persist it to the DB.

    ``db`` may be ``None`` to skip persistence (e.g. during startup).
    """
    fields = {
        "event": event,
        "website_id": website_id,
        "website": website,
        "http_status": http_status,
        "latency_ms": round(latency_ms, 2) if latency_ms is not None else None,
        "ssl_status": ssl_status,
        "severity": severity,
        "error": error,
        "incident_id": incident_id,
        "extra": extra,
    }
    logger.log(getattr(logging, level.upper(), logging.INFO), message, extra=fields)
    if db is not None:
        from app.db.models import ApplicationLog

        db.add(
            ApplicationLog(
                level=level.upper(),
                event=event,
                message=message,
                website_id=website_id,
                website_url=website,
                http_status=http_status,
                latency_ms=fields["latency_ms"],
                ssl_status=ssl_status,
                severity=severity,
                error=error,
                incident_id=incident_id,
                extra=json.dumps(extra, default=str) if extra else None,
            )
        )
