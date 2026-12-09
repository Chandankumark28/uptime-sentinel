"""UptimeSentinel host agent for Linux servers (e.g. AWS EC2 running Nginx).

Collects CPU, memory, disk, load average, uptime and Nginx ``stub_status`` metrics and
reports them to the UptimeSentinel backend every ``--interval`` seconds.

    pip install psutil httpx
    python host_agent.py --backend https://monitor.example.com --token $PROBE_TOKEN \
        --nginx-status http://127.0.0.1/nginx_status --interval 60

Use ``--once`` to send a single report (useful for cron or testing).
A systemd unit is provided in deploy/aws/sentinel-agent.service.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import socket
import sys
import time

import httpx
import psutil


def parse_stub_status(text: str) -> dict:
    data = {}
    m = re.search(r"Active connections:\s+(\d+)", text)
    if m:
        data["active_connections"] = int(m.group(1))
    m = re.search(r"Reading:\s+(\d+)\s+Writing:\s+(\d+)\s+Waiting:\s+(\d+)", text)
    if m:
        data["reading"], data["writing"], data["waiting"] = map(int, m.groups())
    return data


def collect(nginx_url: str | None) -> dict:
    nginx = {"status": "not_configured"}
    if nginx_url:
        try:
            r = httpx.get(nginx_url, timeout=3)
            parsed = parse_stub_status(r.text) if r.status_code == 200 else {}
            nginx = {"status": "up", **parsed} if "active_connections" in parsed else {"status": "error", "http": r.status_code}
        except httpx.HTTPError as exc:
            nginx = {"status": "down", "error": str(exc)}
    try:
        load_1m = os.getloadavg()[0]
    except (AttributeError, OSError):
        load_1m = None
    disk_root = os.environ.get("SystemDrive", "C:") + "\\" if os.name == "nt" else "/"
    vm = psutil.virtual_memory()
    return {
        "hostname": socket.gethostname(),
        "platform": f"{platform.system()} {platform.release()}",
        "cpu_percent": psutil.cpu_percent(interval=0.5),
        "memory_percent": vm.percent,
        "disk_percent": psutil.disk_usage(disk_root).percent,
        "load_1m": load_1m,
        "uptime_seconds": time.time() - psutil.boot_time(),
        "nginx_status": nginx["status"],
        "nginx_active_connections": nginx.get("active_connections"),
        "extra": {"nginx": nginx, "cpu_count": psutil.cpu_count(), "agent": "sentinel-host-agent/1.0",
                  "ec2_instance_id": ec2_instance_id()},
    }


def ec2_instance_id() -> str | None:
    """Read the instance id from the EC2 metadata service (IMDSv2); None when not on EC2."""
    try:
        token = httpx.put("http://169.254.169.254/latest/api/token", timeout=0.5,
                          headers={"X-aws-ec2-metadata-token-ttl-seconds": "60"}).text
        return httpx.get("http://169.254.169.254/latest/meta-data/instance-id", timeout=0.5,
                         headers={"X-aws-ec2-metadata-token": token}).text
    except httpx.HTTPError:
        return None


def report(backend: str, token: str | None, payload: dict) -> int:
    headers = {"X-Probe-Token": token} if token else {}
    r = httpx.post(f"{backend.rstrip('/')}/api/infrastructure/report", json=payload, headers=headers, timeout=10)
    return r.status_code


def main() -> int:
    p = argparse.ArgumentParser(description="UptimeSentinel host health agent")
    p.add_argument("--backend", default=os.environ.get("SENTINEL_URL", "http://127.0.0.1:8020"))
    p.add_argument("--token", default=os.environ.get("PROBE_TOKEN"))
    p.add_argument("--nginx-status", default=os.environ.get("NGINX_STATUS_URL"))
    p.add_argument("--interval", type=float, default=60)
    p.add_argument("--once", action="store_true")
    args = p.parse_args()
    while True:
        payload = collect(args.nginx_status)
        try:
            code = report(args.backend, args.token, payload)
            print(json.dumps({"reported": code, "hostname": payload["hostname"], "cpu": payload["cpu_percent"],
                              "mem": payload["memory_percent"], "nginx": payload["nginx_status"]}), flush=True)
            if code >= 400 and args.once:
                return 1
        except httpx.HTTPError as exc:
            print(json.dumps({"error": str(exc)}), file=sys.stderr, flush=True)
            if args.once:
                return 1
        if args.once:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
