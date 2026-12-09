"""REST API endpoint tests (validation, status codes, persistence)."""
from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from app.monitoring.checks import HttpCheckResult
from app.monitoring.engine import CheckOutcome


@pytest.fixture()
def fake_check(monkeypatch):
    """Replace network checks used by the API with a controllable fake."""
    state = {"up": True, "status": 200, "latency": 88.0}

    async def fake_run_check(target, transport=None):
        http = HttpCheckResult(
            url=target.url, is_up=state["up"], status_code=state["status"], latency_ms=state["latency"],
            error_type=None if state["up"] else "server_error",
            error_message=None if state["up"] else f"Server error: HTTP {state['status']}",
        )
        return CheckOutcome(target, http, None)

    import app.api.websites as w

    monkeypatch.setattr(w, "run_check", fake_run_check)
    return state


def create(client, **kw):
    body = {"name": "Example", "url": "https://example.test", "check_ssl": False, "is_active": True} | kw
    return client.post("/api/websites", json=body)


# ------------------------------------------------------------------ websites
def test_website_crud(client):
    r = create(client, interval_seconds=30)
    assert r.status_code == 201
    w = r.json()
    assert w["status"] == "PENDING" and w["interval_seconds"] == 30 and w["timeout_seconds"] == 10.0
    assert client.get(f"/api/websites/{w['id']}").status_code == 200
    assert len(client.get("/api/websites").json()) == 1

    r = client.patch(f"/api/websites/{w['id']}", json={"name": "Renamed", "is_active": False})
    assert r.status_code == 200 and r.json()["name"] == "Renamed" and r.json()["status"] == "PAUSED"
    assert client.get("/api/websites", params={"q": "renam"}).json()[0]["id"] == w["id"]
    assert client.get("/api/websites", params={"status": "UP"}).json() == []

    assert client.delete(f"/api/websites/{w['id']}").status_code == 204
    assert client.get(f"/api/websites/{w['id']}").status_code == 404


@pytest.mark.parametrize("url", ["ftp://example.com", "example.com", "https://", "javascript:alert(1)"])
def test_invalid_url_rejected(client, url):
    r = create(client, url=url)
    assert r.status_code == 422


def test_validation_errors(client):
    assert create(client, interval_seconds=1).status_code == 422
    assert create(client, name="   ").status_code == 422
    assert create(client, latency_warning_ms=500, latency_critical_ms=100).status_code == 422


def test_duplicate_url_conflict(client):
    assert create(client).status_code == 201
    assert create(client, name="Again").status_code == 409


def test_not_found(client):
    assert client.get("/api/websites/999").status_code == 404
    assert client.patch("/api/websites/999", json={"name": "x"}).status_code == 404
    assert client.delete("/api/websites/999").status_code == 404
    assert client.get("/api/incidents/999").status_code == 404
    assert client.post("/api/alerts/999/acknowledge").status_code == 404


def test_check_now_down_then_recovery(client, fake_check):
    wid = create(client).json()["id"]
    fake_check.update(up=False, status=500)
    r = client.post(f"/api/websites/{wid}/check")
    assert r.status_code == 200
    body = r.json()
    assert body["result"]["is_up"] is False and body["website"]["status"] == "DOWN"
    assert body["website"]["active_incidents"] == 1

    fake_check.update(up=True, status=200)
    body = client.post(f"/api/websites/{wid}/check").json()
    assert body["website"]["status"] == "UP"
    inc = client.get("/api/incidents").json()["items"][0]
    assert inc["status"] == "resolved" and inc["website_name"] == "Example"

    hist = client.get(f"/api/websites/{wid}/results").json()
    assert hist["total"] == 2
    assert client.get(f"/api/websites/{wid}/results", params={"failures_only": True}).json()["total"] == 1
    alerts = client.get("/api/alerts").json()["items"]
    assert [a["severity"] for a in alerts] == ["OK", "CRITICAL"]
    ts = client.get(f"/api/websites/{wid}/timeseries", params={"hours": 1}).json()
    assert sum(p["checks"] for p in ts["points"]) == 2


def test_empty_monitoring_history(client):
    wid = create(client).json()["id"]
    assert client.get(f"/api/websites/{wid}/results").json() == {"total": 0, "limit": 100, "offset": 0, "items": []}
    assert client.get(f"/api/websites/{wid}/timeseries").json()["points"] == []
    o = client.get("/api/analytics/overview").json()
    assert o["total_websites"] == 1 and o["average_uptime_percent"] is None and o["checks_24h"] == 0
    assert client.get("/api/analytics/timeseries").json()["points"] == []
    assert client.get("/api/analytics/incidents", params={"days": 7}).json()["total_downtime_minutes"] == 0
    report = client.get("/api/analytics/report").json()
    assert report[0]["uptime_24h"] is None and report[0]["checks"] == 0
    csv = client.get("/api/analytics/report.csv")
    assert csv.status_code == 200 and csv.text.startswith("website_id,name,url")


# ------------------------------------------------------------------ incidents
def test_manual_incident_lifecycle(client):
    r = client.post("/api/incidents", json={"title": "DB failover", "severity": "high", "category": "infrastructure"})
    assert r.status_code == 201
    iid = r.json()["id"]
    assert r.json()["auto_created"] is False

    r = client.patch(f"/api/incidents/{iid}", json={"status": "investigating", "author": "alice"})
    assert r.status_code == 200 and r.json()["acknowledged_at"]
    r = client.post(f"/api/incidents/{iid}/notes", json={"message": "Primary DB unreachable", "author": "alice"})
    assert r.status_code == 201
    r = client.patch(f"/api/incidents/{iid}", json={
        "root_cause": "Disk full on primary", "corrective_actions": "Added disk alerts", "resolution_notes": "Failover",
    })
    assert r.json()["root_cause"] == "Disk full on primary"
    r = client.patch(f"/api/incidents/{iid}", json={"status": "resolved"})
    assert r.json()["resolved_at"]
    assert client.delete(f"/api/incidents/{iid}").status_code == 409  # only closed can be deleted
    r = client.patch(f"/api/incidents/{iid}", json={"status": "closed"})
    detail = r.json()
    assert detail["closed_at"]
    types = [e["event_type"] for e in detail["events"]]
    assert types[0] == "created" and "note" in types and "rca" in types and types.count("status_change") == 3
    assert client.delete(f"/api/incidents/{iid}").status_code == 204


def test_invalid_incident_transition(client):
    iid = client.post("/api/incidents", json={"title": "Test incident"}).json()["id"]
    client.patch(f"/api/incidents/{iid}", json={"status": "closed"})
    r = client.patch(f"/api/incidents/{iid}", json={"status": "resolved"})
    assert r.status_code == 409
    assert client.patch(f"/api/incidents/{iid}", json={"status": "bogus"}).status_code == 422


def test_incident_filters(client):
    client.post("/api/incidents", json={"title": "Alpha outage", "severity": "critical"})
    client.post("/api/incidents", json={"title": "Beta slowness", "severity": "low"})
    assert client.get("/api/incidents", params={"severity": "critical"}).json()["total"] == 1
    assert client.get("/api/incidents", params={"q": "beta"}).json()["total"] == 1
    assert client.get("/api/incidents", params={"status": "open,investigating"}).json()["total"] == 2


# ------------------------------------------------------------------ alerts, logs, settings
def test_alert_acknowledgement(client, fake_check):
    wid = create(client).json()["id"]
    fake_check.update(up=False, status=503)
    client.post(f"/api/websites/{wid}/check")
    assert client.get("/api/alerts/summary").json()["total_unacknowledged"] == 1
    aid = client.get("/api/alerts", params={"acknowledged": False}).json()["items"][0]["id"]
    assert client.post(f"/api/alerts/{aid}/acknowledge").json()["acknowledged"] is True
    assert client.get("/api/alerts/summary").json()["total_unacknowledged"] == 0
    cond = client.get("/api/alerts/conditions").json()
    assert {"availability", "latency", "ssl", "deduplication"} <= set(cond)


def test_logs_search_and_export(client, fake_check):
    wid = create(client).json()["id"]
    fake_check.update(up=False, status=500)
    client.post(f"/api/websites/{wid}/check")
    page = client.get("/api/logs", params={"event": "check.", "level": "ERROR"}).json()
    assert page["total"] >= 1
    entry = page["items"][0]
    assert entry["website_url"] == "https://example.test" and entry["http_status"] == 500 and entry["severity"] == "CRITICAL"
    assert client.get("/api/logs", params={"q": "example.test"}).json()["total"] >= 1
    assert "check.failed" in client.get("/api/logs/events").json()
    export = client.get("/api/logs/export", params={"event": "check."})
    assert export.status_code == 200
    assert json.loads(export.text.splitlines()[0])["event"].startswith("check.")


def test_settings_roundtrip_and_validation(client):
    s = client.get("/api/settings").json()
    assert s["ssl_info_days"] == 30 and s["ssl_warning_days"] == 15 and s["ssl_critical_days"] == 7
    r = client.put("/api/settings", json={"latency_warning_ms": 800, "default_interval_seconds": 120})
    assert r.status_code == 200 and r.json()["latency_warning_ms"] == 800
    assert client.get("/api/settings").json()["default_interval_seconds"] == 120
    assert client.put("/api/settings", json={"latency_warning_ms": 99999}).status_code == 422
    assert client.put("/api/settings", json={"unknown": 1}).status_code == 422
    assert create(client).json()["interval_seconds"] == 120  # new default applied


# ------------------------------------------------------------------ system, cloud, observability
def test_health_and_info(client):
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["database"]["ok"] is True
    assert client.get("/api/system/info").json()["database"] == "sqlite"
    assert client.get("/openapi.json").status_code == 200


def test_integrations_report_unconfigured_cloud(client):
    i = client.get("/api/integrations").json()
    assert i["azure_blob"]["configured"] is False
    assert i["elasticsearch"]["configured"] is False
    assert i["aws_ec2_agent"]["configured"] is False
    assert i["json_logging"]["configured"] is True


def test_archive_falls_back_to_local_storage(client, fake_check):
    wid = create(client).json()["id"]
    client.post(f"/api/websites/{wid}/check")
    r = client.post("/api/integrations/archive", json={"hours": 1})
    assert r.status_code == 200
    a = r.json()
    assert a["target"] == "local" and a["status"] == "success" and a["record_count"] >= 1
    lines = gzip.decompress(Path(a["location"]).read_bytes()).decode().strip().splitlines()
    assert len(lines) == a["record_count"]
    assert client.get("/api/integrations/archives").json()[0]["id"] == a["id"]


def test_azure_failure_is_reported_not_faked(client, monkeypatch):
    """With a connection string but an unreachable/invalid account, archive must report failure."""
    from app.core.config import get_settings
    from app.integrations import azure_archive

    monkeypatch.setattr(azure_archive, "azure_available", lambda s=None: (True, "forced"))
    monkeypatch.setattr(get_settings(), "azure_storage_connection_string", "DefaultEndpointsProtocol=https;AccountName=x;AccountKey=bad")
    r = client.post("/api/integrations/archive", json={"hours": 1}).json()
    assert r["target"] == "azure" and r["status"] == "failed" and r["error"]


def test_probe_ingest_and_token(client, monkeypatch):
    wid = create(client).json()["id"]
    targets = client.get("/api/probes/targets").json()  # loopback client allowed without token
    assert targets[0]["website_id"] == wid
    payload = {"probe_id": "gcp-eu-1", "region": "europe-west1",
               "results": [{"url": "https://example.test", "website_id": wid, "is_up": True, "status_code": 200, "latency_ms": 42}]}
    assert client.post("/api/probes/ingest", json=payload).status_code == 202
    assert client.get("/api/probes/results", params={"region": "europe-west1"}).json()["total"] == 1
    assert client.get("/api/probes/summary").json()[0]["region"] == "europe-west1"

    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "probe_token", "s3cret")
    assert client.post("/api/probes/ingest", json=payload).status_code == 401
    assert client.post("/api/probes/ingest", json=payload, headers={"X-Probe-Token": "s3cret"}).status_code == 202


def test_host_agent_report(client):
    r = client.post("/api/infrastructure/report", json={
        "hostname": "ip-10-0-1-23", "platform": "Linux 6.1", "cpu_percent": 12.5, "memory_percent": 40,
        "disk_percent": 55, "load_1m": 0.3, "nginx_status": "up", "nginx_active_connections": 7,
    })
    assert r.status_code == 202
    hosts = client.get("/api/infrastructure/hosts").json()
    assert hosts[0]["hostname"] == "ip-10-0-1-23" and hosts[0]["source"] == "agent" and hosts[0]["stale"] is False
    assert client.get("/api/integrations").json()["aws_ec2_agent"]["configured"] is True
    assert client.post("/api/infrastructure/report", json={"hostname": "x", "cpu_percent": 300}).status_code == 422


def test_ssl_inspect_validation(client):
    assert client.post("/api/ssl/inspect", json={"hostname": "bad host/"}).status_code == 422
    assert client.get("/api/ssl/certificates").json() == []


def test_metrics_endpoint(client, fake_check):
    wid = create(client).json()["id"]
    client.post(f"/api/websites/{wid}/check")
    text = client.get("/metrics").text
    assert 'sentinel_website_up{url="https://example.test",website="Example"} 1.0' in text
    assert "sentinel_uptime_ratio_24h" in text and "sentinel_active_incidents" in text


def test_demo_target_modes(client):
    assert client.get("/api/demo/target").status_code == 200
    client.post("/api/demo/target/mode", json={"mode": "down"})
    assert client.get("/api/demo/target").status_code == 503
    client.post("/api/demo/target/mode", json={"mode": "error"})
    assert client.get("/api/demo/target").status_code == 500
    client.post("/api/demo/target/mode", json={"mode": "up"})
    assert client.post("/api/demo/target/mode", json={"mode": "nope"}).status_code == 422


def test_unknown_api_route_returns_json_404(client):
    """Unknown /api paths must not fall through to the SPA index page."""
    r = client.get("/api/definitely-not-a-route")
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/json")
