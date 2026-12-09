"""Nagios plugin: exit codes, output format and perfdata."""
from __future__ import annotations

import http.server
import importlib.util
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.helpers import free_port

PLUGIN = Path(__file__).resolve().parents[2] / "nagios_plugins" / "check_website.py"
spec = importlib.util.spec_from_file_location("check_website", PLUGIN)
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path.startswith("/slow"):
            time.sleep(0.4)
        code = 500 if self.path.startswith("/error") else 404 if self.path.startswith("/missing") else 200
        self.send_response(code)
        self.end_headers()
        self.wfile.write(b"hello")

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def run(*args):
    return plugin.main(list(args))


def test_ok(server, capsys):
    assert run("-u", f"{server}/") == plugin.OK
    out = capsys.readouterr().out
    assert out.startswith("WEBSITE OK - HTTP 200")
    assert "| time=" in out and "size=5B" in out


def test_latency_warning_and_critical(server, capsys):
    assert run("-u", f"{server}/slow", "-w", "0.2", "-c", "5") == plugin.WARNING
    assert "WEBSITE WARNING" in capsys.readouterr().out
    assert run("-u", f"{server}/slow", "-w", "0.1", "-c", "0.2") == plugin.CRITICAL


def test_http_500_is_critical(server, capsys):
    assert run("-u", f"{server}/error") == plugin.CRITICAL
    assert "HTTP 500" in capsys.readouterr().out


def test_expected_status(server):
    assert run("-u", f"{server}/missing") == plugin.CRITICAL
    assert run("-u", f"{server}/missing", "-e", "404") == plugin.OK


def test_connection_refused_is_critical(capsys):
    assert run("-u", f"http://127.0.0.1:{free_port()}/", "-t", "2") == plugin.CRITICAL
    out = capsys.readouterr().out
    # Windows retries SYN to a closed port, so a short timeout can fire before the refusal.
    assert "Connection failed" in out or "timed out" in out


def test_dns_failure_is_critical(capsys):
    assert run("-u", "https://does-not-exist.invalid/", "-t", "3") == plugin.CRITICAL
    assert "DNS resolution failed" in capsys.readouterr().out


def test_invalid_url_and_arguments_are_unknown(capsys):
    assert run("-u", "ftp://example.com") == plugin.UNKNOWN
    assert "UNKNOWN" in capsys.readouterr().out
    assert run("-u", "http://x", "-w", "5", "-c", "1") == plugin.UNKNOWN
    assert run() == plugin.UNKNOWN


def _args(**kw):
    base = dict(url="https://x", warning=1.0, critical=3.0, expect=None, check_ssl=True, ssl_warn=15, ssl_crit=7)
    return SimpleNamespace(**(base | kw))


@pytest.mark.parametrize("days,code", [(60, 0), (15, 1), (8, 1), (7, 2), (0, 2), (-3, 2)])
def test_ssl_expiry_states(days, code):
    c, summary, perf, _ = plugin.evaluate(_args(), 200, 0.1, 10, None, days, None)
    assert c == code
    assert f"ssl_days={days};15;7" in perf
    if days < 0:
        assert "expired" in summary


def test_ssl_invalid_is_critical():
    c, summary, _, _ = plugin.evaluate(_args(), 200, 0.1, 10, None, None, "certificate invalid: self-signed")
    assert c == plugin.CRITICAL and "self-signed" in summary


def test_cli_process_exit_code(server):
    proc = subprocess.run([sys.executable, str(PLUGIN), "-u", f"{server}/error"], capture_output=True, text=True, timeout=30)
    assert proc.returncode == 2
    assert proc.stdout.startswith("WEBSITE CRITICAL")
