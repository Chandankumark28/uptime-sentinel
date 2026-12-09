"""Linux/host health collection (psutil) and Nginx stub_status parsing.

Used both by the backend (to record the health of the host it runs on) and by the
standalone EC2 agent in ``agent/host_agent.py`` which ships the same payload.
"""
from __future__ import annotations

import os
import platform
import re
import socket
import time

import httpx
import psutil


def parse_nginx_stub_status(text: str) -> dict:
    """Parse the output of nginx's ``stub_status`` module."""
    data: dict = {}
    m = re.search(r"Active connections:\s+(\d+)", text)
    if m:
        data["active_connections"] = int(m.group(1))
    m = re.search(r"\n\s*(\d+)\s+(\d+)\s+(\d+)\s*\n", text)
    if m:
        data["accepts"], data["handled"], data["requests"] = map(int, m.groups())
    m = re.search(r"Reading:\s+(\d+)\s+Writing:\s+(\d+)\s+Waiting:\s+(\d+)", text)
    if m:
        data["reading"], data["writing"], data["waiting"] = map(int, m.groups())
    return data


def nginx_status(url: str | None, timeout: float = 3.0) -> dict:
    if not url:
        return {"status": "not_configured"}
    try:
        resp = httpx.get(url, timeout=timeout)
        if resp.status_code != 200:
            return {"status": "error", "error": f"HTTP {resp.status_code}"}
        parsed = parse_nginx_stub_status(resp.text)
        if "active_connections" not in parsed:
            return {"status": "error", "error": "Response is not nginx stub_status output"}
        return {"status": "up", **parsed}
    except httpx.HTTPError as exc:
        return {"status": "down", "error": str(exc)}


def collect_host_metrics(nginx_url: str | None = None) -> dict:
    disk_root = os.environ.get("SystemDrive", "C:") + "\\" if os.name == "nt" else "/"
    try:
        load_1m = os.getloadavg()[0]
    except (AttributeError, OSError):
        load_1m = None  # not available on Windows
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(disk_root)
    nginx = nginx_status(nginx_url)
    return {
        "hostname": socket.gethostname(),
        "platform": f"{platform.system()} {platform.release()}",
        "cpu_percent": psutil.cpu_percent(interval=0.3),
        "memory_percent": vm.percent,
        "disk_percent": disk.percent,
        "load_1m": load_1m,
        "uptime_seconds": time.time() - psutil.boot_time(),
        "nginx_status": nginx.get("status"),
        "nginx_active_connections": nginx.get("active_connections"),
        "extra": {
            "cpu_count": psutil.cpu_count(),
            "memory_total_mb": round(vm.total / 1024 / 1024),
            "disk_total_gb": round(disk.total / 1024**3, 1),
            "nginx": nginx,
        },
    }
