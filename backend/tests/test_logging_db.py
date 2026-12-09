"""Structured logging, ELK shipping resilience, migrations and database operations."""
from __future__ import annotations

import json
import logging
import time

from sqlalchemy import create_engine, inspect, select

from app.core.config import Settings
from app.core.logging import JsonFormatter, ShipperHandler, log_event
from app.db.models import ApplicationLog, Incident, MonitoringResult, Website
from app.integrations.system_health import collect_host_metrics, parse_nginx_stub_status
from tests.helpers import free_port


def test_json_formatter_includes_event_fields():
    record = logging.LogRecord("sentinel", logging.ERROR, __file__, 1, "Site down", None, None)
    for k, v in {"event": "check.failed", "website": "https://a.test", "http_status": 503, "latency_ms": 12.5,
                 "ssl_status": "OK", "severity": "CRITICAL", "error": "boom", "incident_id": 4}.items():
        setattr(record, k, v)
    doc = json.loads(JsonFormatter().format(record))
    for key in ("@timestamp", "level", "message", "event", "website", "http_status", "latency_ms", "ssl_status",
                "severity", "error", "incident_id"):
        assert key in doc
    assert doc["level"] == "ERROR" and doc["http_status"] == 503


def test_log_event_persists(db):
    log_event(db, "check.failed", "down", "ERROR", website_id=1, website="https://a.test", http_status=500,
              latency_ms=10.123, severity="CRITICAL", error="HTTP 500", incident_id=7, extra={"k": "v"})
    db.commit()
    row = db.scalar(select(ApplicationLog))
    assert row.event == "check.failed" and row.latency_ms == 10.12 and json.loads(row.extra) == {"k": "v"}


def test_shipper_survives_unavailable_elk():
    port = free_port()
    s = Settings(elasticsearch_url=f"http://127.0.0.1:{port}", logstash_host="127.0.0.1", logstash_port=port)
    handler = ShipperHandler(s, flush_interval=0.2)
    rec = logging.LogRecord("sentinel", logging.INFO, __file__, 1, "hello", None, None)
    handler.emit(rec)  # must not raise
    deadline = time.time() + 10
    while time.time() < deadline and handler.stats["dropped"] == 0:
        time.sleep(0.1)
    handler.close()
    assert handler.stats["dropped"] == 1 and handler.stats["shipped"] == 0
    assert handler.stats["last_error"]


def test_shipper_delivers_to_logstash_tcp():
    import socket
    import threading

    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    received = []

    def accept():
        conn, _ = srv.accept()
        conn.settimeout(5)
        received.append(conn.recv(65536))
        conn.close()

    t = threading.Thread(target=accept, daemon=True)
    t.start()
    s = Settings(logstash_host="127.0.0.1", logstash_port=srv.getsockname()[1])
    handler = ShipperHandler(s, flush_interval=0.2)
    rec = logging.LogRecord("sentinel", logging.WARNING, __file__, 1, "ship me", None, None)
    rec.event = "check.failed"
    handler.emit(rec)
    t.join(timeout=10)
    handler.close()
    srv.close()
    doc = json.loads(received[0].decode().splitlines()[0])
    assert doc["message"] == "ship me" and doc["event"] == "check.failed"


def test_alembic_migration_creates_schema(tmp_path):
    from alembic import command
    from alembic.config import Config

    from app.core.config import BACKEND_DIR

    url = f"sqlite:///{(tmp_path / 'mig.db').as_posix()}"
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.attributes["skip_logging_config"] = True
    command.upgrade(cfg, "head")
    tables = set(inspect(create_engine(url)).get_table_names())
    assert {"websites", "monitoring_results", "ssl_certificates", "incidents", "incident_events", "alerts",
            "application_logs", "monitoring_configurations", "probe_results", "host_metrics", "log_archives",
            "alembic_version"} <= tables
    command.downgrade(cfg, "base")
    assert "websites" not in inspect(create_engine(url)).get_table_names()


def test_cascade_delete_and_timezones(db):
    w = Website(name="A", url="https://a.test")
    db.add(w)
    db.flush()
    db.add(MonitoringResult(website_id=w.id, is_up=True, status_code=200, latency_ms=5))
    db.add(Incident(website_id=w.id, title="x"))
    db.commit()
    r = db.scalar(select(MonitoringResult))
    assert r.checked_at.tzinfo is not None
    db.delete(w)
    db.commit()
    assert db.scalar(select(MonitoringResult)) is None and db.scalar(select(Incident)) is None


def test_nginx_stub_status_parsing():
    text = "Active connections: 291 \nserver accepts handled requests\n 16630948 16630948 31070465 \nReading: 6 Writing: 179 Waiting: 106 \n"
    d = parse_nginx_stub_status(text)
    assert d == {"active_connections": 291, "accepts": 16630948, "handled": 16630948, "requests": 31070465,
                 "reading": 6, "writing": 179, "waiting": 106}


def test_collect_host_metrics():
    m = collect_host_metrics()
    assert 0 <= m["cpu_percent"] <= 100 and 0 < m["memory_percent"] <= 100
    assert m["nginx_status"] == "not_configured"
