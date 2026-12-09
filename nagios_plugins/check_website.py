#!/usr/bin/env python3
"""check_website - Nagios/Icinga/Naemon compatible website, latency and SSL check.

Standard-library only, so it runs on any monitoring host with Python 3.8+.

Exit codes (Nagios plugin API):
    0 OK, 1 WARNING, 2 CRITICAL, 3 UNKNOWN

Output format:
    WEBSITE <STATE> - <summary> | time=<s>s;<warn>;<crit>;0 size=<B>B ssl_days=<d>;<w>;<c>
    <optional long output lines>

Examples:
    check_website.py -u https://example.com
    check_website.py -u https://example.com -w 1.0 -c 3.0 --ssl-warn 15 --ssl-crit 7
    check_website.py -u https://api.example.com/health -e 200 -t 5 --no-ssl
"""
from __future__ import annotations

import argparse
import datetime as dt
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

OK, WARNING, CRITICAL, UNKNOWN = 0, 1, 2, 3
STATE_NAMES = {OK: "OK", WARNING: "WARNING", CRITICAL: "CRITICAL", UNKNOWN: "UNKNOWN"}
USER_AGENT = "check_website/1.0 (Nagios plugin; UptimeSentinel)"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # pragma: no cover - only with --no-follow
        return None


def build_context(insecure: bool = False, cafile: str | None = None) -> ssl.SSLContext:
    if insecure:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    if cafile:
        return ssl.create_default_context(cafile=cafile)
    try:  # prefer certifi when installed (consistent CA bundle across platforms)
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def http_check(url: str, timeout: float, ctx: ssl.SSLContext, follow: bool = True):
    """Return (status_code, elapsed_seconds, size_bytes, error_message)."""
    handlers = [urllib.request.HTTPSHandler(context=ctx)]
    if not follow:
        handlers.append(_NoRedirect())
    opener = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    start = time.perf_counter()
    try:
        with opener.open(req, timeout=timeout) as resp:
            body = resp.read(1024 * 1024)
            return resp.status, time.perf_counter() - start, len(body), None
    except urllib.error.HTTPError as exc:
        return exc.code, time.perf_counter() - start, 0, None
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, socket.gaierror):
            return None, None, 0, f"DNS resolution failed: {reason}"
        if isinstance(reason, ssl.SSLCertVerificationError):
            return None, None, 0, f"TLS verification failed: {getattr(reason, 'verify_message', None) or reason}"
        if isinstance(reason, (socket.timeout, TimeoutError)):
            return None, None, 0, f"Connection timed out after {timeout}s"
        return None, None, 0, f"Connection failed: {reason}"
    except (socket.timeout, TimeoutError):
        return None, None, 0, f"Connection timed out after {timeout}s"
    except (ConnectionError, OSError) as exc:
        return None, None, 0, f"Connection failed: {exc}"


def ssl_days_remaining(host: str, port: int, timeout: float, ctx: ssl.SSLContext):
    """Return (days_remaining, not_after, error). Uses the verified context."""
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as tls:
                cert = tls.getpeercert()
    except ssl.SSLCertVerificationError as exc:
        return None, None, f"certificate invalid: {getattr(exc, 'verify_message', None) or exc}"
    except (OSError, ssl.SSLError) as exc:
        return None, None, f"TLS connection failed: {exc}"
    if not cert or "notAfter" not in cert:
        return None, None, "no certificate details available (verification disabled?)"
    not_after = dt.datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), tz=dt.timezone.utc)
    days = (not_after - dt.datetime.now(dt.timezone.utc)).total_seconds() / 86400
    return int(days // 1), not_after, None


def evaluate(args, status, elapsed, size, error, ssl_days, ssl_error):
    """Combine results into (exit_code, summary, perfdata, long_output)."""
    problems: list[tuple[int, str]] = []
    perf = []
    if error:
        problems.append((CRITICAL, error))
    else:
        accepted = (status == args.expect) if args.expect else (200 <= status < 400)
        if not accepted:
            expected = f"expected {args.expect}" if args.expect else "expected 2xx/3xx"
            problems.append((CRITICAL, f"HTTP {status} ({expected})"))
        perf.append(f"time={elapsed:.6f}s;{args.warning};{args.critical};0")
        perf.append(f"size={size}B;;;0")
        if elapsed >= args.critical:
            problems.append((CRITICAL, f"response time {elapsed:.3f}s >= {args.critical}s"))
        elif elapsed >= args.warning:
            problems.append((WARNING, f"response time {elapsed:.3f}s >= {args.warning}s"))

    if args.check_ssl:
        if ssl_error:
            problems.append((CRITICAL, f"SSL {ssl_error}"))
        elif ssl_days is not None:
            perf.append(f"ssl_days={ssl_days};{args.ssl_warn};{args.ssl_crit}")
            if ssl_days < 0:
                problems.append((CRITICAL, f"SSL certificate expired {abs(ssl_days)} day(s) ago"))
            elif ssl_days <= args.ssl_crit:
                problems.append((CRITICAL, f"SSL certificate expires in {ssl_days} day(s)"))
            elif ssl_days <= args.ssl_warn:
                problems.append((WARNING, f"SSL certificate expires in {ssl_days} day(s)"))

    code = max((c for c, _ in problems), default=OK)
    if problems:
        summary = "; ".join(msg for c, msg in sorted(problems, key=lambda p: -p[0]))
    else:
        summary = f"HTTP {status} in {elapsed:.3f}s"
        if args.check_ssl and ssl_days is not None:
            summary += f", SSL valid for {ssl_days} days"
    long_lines = [f"URL: {args.url}"]
    if status is not None:
        long_lines.append(f"HTTP status: {status}")
    if elapsed is not None:
        long_lines.append(f"Latency: {elapsed * 1000:.1f} ms (warn {args.warning}s, crit {args.critical}s)")
    if args.check_ssl:
        long_lines.append(f"SSL days remaining: {ssl_days if ssl_days is not None else 'n/a'}"
                          f" (warn {args.ssl_warn}, crit {args.ssl_crit})")
    return code, summary, " ".join(perf), long_lines


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Nagios-compatible website availability, latency and SSL check")
    p.add_argument("-u", "--url", required=True, help="URL to check (http:// or https://)")
    p.add_argument("-w", "--warning", type=float, default=1.0, help="Response time WARNING threshold in seconds (default 1.0)")
    p.add_argument("-c", "--critical", type=float, default=3.0, help="Response time CRITICAL threshold in seconds (default 3.0)")
    p.add_argument("-t", "--timeout", type=float, default=10.0, help="Connection timeout in seconds (default 10)")
    p.add_argument("-e", "--expect", type=int, default=None, help="Expected HTTP status code (default: any 2xx/3xx)")
    p.add_argument("--ssl-warn", type=int, default=15, help="SSL expiry WARNING threshold in days (default 15)")
    p.add_argument("--ssl-crit", type=int, default=7, help="SSL expiry CRITICAL threshold in days (default 7)")
    p.add_argument("--no-ssl", dest="check_ssl", action="store_false", help="Skip SSL certificate checks")
    p.add_argument("--insecure", action="store_true", help="Do not verify TLS certificates for the HTTP request")
    p.add_argument("--cafile", help="CA bundle used for TLS verification")
    p.add_argument("--no-follow", dest="follow", action="store_false", help="Do not follow redirects")
    p.add_argument("-v", "--verbose", action="store_true", help="Print multi-line diagnostic output")
    args = p.parse_args(argv)
    if args.warning >= args.critical:
        p.error("--warning must be lower than --critical")
    if args.ssl_warn <= args.ssl_crit:
        p.error("--ssl-warn must be greater than --ssl-crit")
    return args


def main(argv=None) -> int:
    try:
        args = parse_args(argv)
    except SystemExit as exc:  # argparse errors are UNKNOWN in Nagios semantics
        return UNKNOWN if exc.code else OK
    parsed = urlparse(args.url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        print(f"WEBSITE UNKNOWN - invalid URL '{args.url}' (must be http(s)://host/...)")
        return UNKNOWN
    if parsed.scheme != "https":
        args.check_ssl = False
    try:
        ctx = build_context(args.insecure, args.cafile)
        status, elapsed, size, error = http_check(args.url, args.timeout, ctx, args.follow)
        ssl_days = ssl_error = None
        if args.check_ssl and not (error and error.startswith("DNS")):
            ssl_days, _, ssl_error = ssl_days_remaining(parsed.hostname, parsed.port or 443, args.timeout,
                                                       build_context(False, args.cafile))
        code, summary, perf, long_lines = evaluate(args, status, elapsed, size, error, ssl_days, ssl_error)
    except Exception as exc:  # any unexpected failure must still produce valid plugin output
        print(f"WEBSITE UNKNOWN - plugin error: {exc.__class__.__name__}: {exc}")
        return UNKNOWN
    line = f"WEBSITE {STATE_NAMES[code]} - {summary}"
    if perf:
        line += f" | {perf}"
    print(line)
    if args.verbose:
        print("\n".join(long_lines))
    return code


if __name__ == "__main__":
    sys.exit(main())
