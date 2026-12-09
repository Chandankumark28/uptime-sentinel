"""UptimeSentinel external monitoring probe for Google Cloud (Cloud Functions / Cloud Run).

The probe fetches the list of targets from the UptimeSentinel backend, checks each one from
the region it is deployed in, and posts the results back. This gives an *outside-in*
view that detects problems the in-datacenter monitor cannot (regional DNS, CDN, routing).

Deploy as an HTTP Cloud Function (2nd gen) and trigger it with Cloud Scheduler:

    gcloud functions deploy sentinel-probe --gen2 --runtime=python312 --region=europe-west1 \
        --source=. --entry-point=probe_http --trigger-http --no-allow-unauthenticated \
        --set-env-vars=SENTINEL_URL=https://monitor.example.com,PROBE_REGION=europe-west1 \
        --set-secrets=PROBE_TOKEN=sentinel-probe-token:latest

Run locally (no GCP needed) against a local backend:

    python main.py --backend http://127.0.0.1:8020 --region local-cli
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import socket
import time
import uuid
from datetime import datetime, timezone

import httpx

USER_AGENT = "UptimeSentinel-Probe/1.0"


async def check(client: httpx.AsyncClient, target: dict) -> dict:
    url = target["url"]
    expected = target.get("expected_status")
    start = time.perf_counter()
    try:
        resp = await client.get(url, timeout=target.get("timeout_seconds") or 10)
        latency = round((time.perf_counter() - start) * 1000, 2)
        ok = resp.status_code == expected if expected else 200 <= resp.status_code < 400
        return {"url": url, "website_id": target.get("website_id"), "is_up": ok, "status_code": resp.status_code,
                "latency_ms": latency, "error": None if ok else f"HTTP {resp.status_code}",
                "checked_at": datetime.now(timezone.utc).isoformat()}
    except httpx.TimeoutException:
        err = "timeout"
    except httpx.HTTPError as exc:
        err = f"{exc.__class__.__name__}: {exc}"
    return {"url": url, "website_id": target.get("website_id"), "is_up": False, "status_code": None,
            "latency_ms": None, "error": err, "checked_at": datetime.now(timezone.utc).isoformat()}


async def run_probe(backend: str, token: str | None, region: str, probe_id: str | None = None) -> dict:
    headers = {"User-Agent": USER_AGENT}
    if token:
        headers["X-Probe-Token"] = token
    probe_id = probe_id or f"{region}-{socket.gethostname()}-{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient(headers=headers, follow_redirects=True) as client:
        resp = await client.get(f"{backend.rstrip('/')}/api/probes/targets", timeout=15)
        resp.raise_for_status()
        targets = resp.json()
        if not targets:
            return {"probe_id": probe_id, "region": region, "checked": 0, "accepted": 0}
        results = await asyncio.gather(*(check(client, t) for t in targets))
        post = await client.post(f"{backend.rstrip('/')}/api/probes/ingest", timeout=15,
                                 json={"probe_id": probe_id, "region": region, "results": results})
        post.raise_for_status()
    return {"probe_id": probe_id, "region": region, "checked": len(results),
            "down": sum(1 for r in results if not r["is_up"]), "accepted": post.json().get("accepted")}


def probe_http(request=None):  # Cloud Functions entry point
    backend = os.environ["SENTINEL_URL"]
    summary = asyncio.run(run_probe(backend, os.environ.get("PROBE_TOKEN"),
                                    os.environ.get("PROBE_REGION", os.environ.get("FUNCTION_REGION", "gcp"))))
    return json.dumps(summary), 200, {"Content-Type": "application/json"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UptimeSentinel external probe")
    parser.add_argument("--backend", default=os.environ.get("SENTINEL_URL", "http://127.0.0.1:8020"))
    parser.add_argument("--token", default=os.environ.get("PROBE_TOKEN"))
    parser.add_argument("--region", default=os.environ.get("PROBE_REGION", "local-cli"))
    args = parser.parse_args()
    print(json.dumps(asyncio.run(run_probe(args.backend, args.token, args.region)), indent=2))
