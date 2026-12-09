# Integrations and simulation mode

Every external integration is optional. When credentials are missing, the system keeps working through a local simulation or fallback, and the **Settings → Integrations** panel (`GET /api/integrations`) shows which mode each integration is in.

| Integration | Enabled by | Without credentials (simulation / fallback) | Verified in development |
|---|---|---|---|
| PostgreSQL | `DATABASE_URL=postgresql+psycopg://…` | SQLite at `backend/data/uptime.db` | SQLite: yes. PostgreSQL: not run (no server available). |
| Structured JSON logs | always on | n/a | Yes: stdout, `backend/logs/events.jsonl`, DB-backed log search. |
| Elasticsearch | `ELASTICSEARCH_URL` (+ `ELASTICSEARCH_API_KEY`) | Logs stay local; the shipper drops batches silently and records `last_error` | Failure path tested. Not run against a real cluster. |
| Logstash | `LOGSTASH_HOST`, `LOGSTASH_PORT` | Same as Elasticsearch | Delivery tested against a local TCP listener. The Logstash pipeline itself was not run. |
| Kibana / Grafana | `KIBANA_URL`, `GRAFANA_URL` (links); compose stack | `/metrics` is always available | `/metrics` verified. Grafana and Kibana not run (no Docker). |
| Azure Blob | `AZURE_STORAGE_CONNECTION_STRING` | Gzipped JSONL archives in `backend/archives/` | Local fallback verified (124 records archived). No Azure account was used. |
| GCP probe | deploy `cloud/gcp_probe`; `PROBE_TOKEN` | `POST /api/probes/run-local` runs the same logic in-process (region `local-simulation`); the CLI runs `main.py` on any machine | CLI run against the live backend: 8 targets checked, results accepted. No GCP deployment. |
| EC2 host agent / Nginx | run `agent/host_agent.py`; `NGINX_STATUS_URL` | The backend samples its own host every 60 s (`local`). Nginx is shown as `not_configured`. | Agent `--once` run on the dev machine and accepted (202). No EC2 instance; the IMDSv2 lookup returns none off-EC2. |
| Nagios / Icinga | `nagios_plugins/check_website.py` + `config/sentinel.cfg` | Runs standalone | Exit codes and perfdata verified by tests and real runs. |

## Enabling the real services

1. Copy `.env.example` to `.env` and set the variables for the integrations you want.
2. Restart the backend.
3. Check **Settings → Integrations**; each enabled integration should show *Active*.

Details for each cloud are in [DEPLOYMENT.md](DEPLOYMENT.md).

## Demo target

`/api/demo/target` is a built-in endpoint whose behaviour you can switch with `POST /api/demo/target/mode` or the outage simulator on the Websites page:

| Mode | Response |
|---|---|
| `up` | 200 |
| `slow` | 200 after a 1.6 s delay, which triggers the latency WARNING |
| `error` | 500 |
| `down` | 503 |

It lets you run the full alert → incident → recovery cycle without depending on any external site. Set `DEMO_MODE=false` to disable it.
