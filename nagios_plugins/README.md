# check_website — Nagios-compatible plugin

A standard-library-only Python plugin that checks **availability**, **latency** and
**SSL certificate expiry** and follows the [Nagios plugin API](https://nagios-plugins.org/doc/guidelines.html).

| Exit code | State    | When |
|-----------|----------|------|
| 0 | OK       | HTTP 2xx/3xx (or `--expect`), latency under thresholds, certificate valid |
| 1 | WARNING  | latency ≥ `-w`, or certificate expires within `--ssl-warn` days |
| 2 | CRITICAL | connection failure, timeout, DNS failure, HTTP error, latency ≥ `-c`, certificate expired/invalid/within `--ssl-crit` days |
| 3 | UNKNOWN  | invalid arguments or URL, unexpected plugin error |

```bash
./check_website.py -u https://example.com -w 1.0 -c 3.0 --ssl-warn 15 --ssl-crit 7 -v
WEBSITE OK - HTTP 200 in 0.310s, SSL valid for 75 days | time=0.310231s;1.0;3.0;0 size=577B;;;0 ssl_days=75;15;7
```

Performance data (`time`, `size`, `ssl_days`) is graphable by PNP4Nagios, Grafana (via
Nagflux/InfluxDB) or Icinga Web. See `config/sentinel.cfg` for command/service definitions.
Tests: `pytest backend/tests/test_nagios_plugin.py`.
