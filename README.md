# UptimeSentinel — Website Uptime, SSL & Incident Response Monitoring

UptimeSentinel monitors websites and APIs. It checks availability, response time and TLS certificates, raises alerts without duplicates, opens and resolves incidents on its own, and keeps a timeline and root-cause analysis for each incident. Every event is written as structured JSON for ELK, and metrics are exposed for Grafana. The dark dashboard is built with React.

![Overview](docs/screenshots/01-overview.jpg)

## Features

| Area | What it does |
|---|---|
| **Monitoring engine** | Async scheduler with a per-site interval and timeout, and concurrency limited by a semaphore. Each check records HTTP status, latency, response size, redirects and a classified error type: `timeout`, `dns`, `ssl`, `connection`, `server_error`, `http_error`, `unexpected_status` or `invalid_url`. |
| **SSL inspection** | Verified TLS handshake first. Untrusted certificates (self-signed, expired) are then read again without verification so their details can still be stored. Records issuer, subject, SANs, validity window and days left. Thresholds: ≤30 d INFO, ≤15 d WARNING, ≤7 d or expired/untrusted CRITICAL. |
| **Alerting** | Nagios-style states (OK, INFO, WARNING, CRITICAL, UNKNOWN) for availability, latency and SSL. An alert is raised only when a state *changes*. Recovery (OK) alerts are sent on return to health, and alerts can be acknowledged. |
| **Incidents** | Opened automatically after N consecutive failures (configurable) and resolved automatically on recovery, with duration computed. Status flow Open → Investigating → Resolved → Closed with guarded transitions. Each incident has notes, an RCA (root cause, corrective and preventive actions) and a full timeline. |
| **Logging** | Structured JSON logs go to stdout, a rotating `events.jsonl` file and the database, which the Logs page searches. Logs can also be shipped (non-blocking) to Elasticsearch `_bulk` or Logstash TCP. |
| **Dashboards** | 8 pages: Overview, Websites, SSL, Incidents, Alerts, Logs, Analytics, Settings, plus Infrastructure and per-site and per-incident detail views. |
| **Analytics** | Uptime and latency trends, incident frequency, downtime, MTTR, a per-site availability report and CSV export. |
| **Nagios plugin** | `nagios_plugins/check_website.py` uses only the standard library and follows the Nagios conventions: exit codes 0/1/2/3 and perfdata. |
| **Prometheus / Grafana** | `/metrics` endpoint plus a provisioned Grafana dashboard. |
| **AWS EC2 + Nginx** | A host agent reports CPU, memory, disk, load and Nginx `stub_status`. Includes a systemd unit, Nginx config and user-data bootstrap. |
| **GCP external probe** | A Cloud Function / CLI that checks every target from another region and posts the results back. |
| **Azure Blob archival** | Gzipped JSONL log archives. Falls back to a local folder when no credentials are set. |
| **Demo / simulation** | Built-in controllable target (`/api/demo/target`) with up, down, slow and error modes, so you can run a full outage and recovery demo offline. |

## Quick start (local, no Docker)

Requires Python 3.11+ and Node 20+.

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r backend\requirements-dev.txt
cd frontend; npm install; npm run build; cd ..
.\.venv\Scripts\uvicorn app.main:app --app-dir backend --port 8020
```

Open **http://localhost:8020** for the dashboard and **http://localhost:8020/docs** for Swagger.

On first start the server creates `backend/data/uptime.db` with SQLite, applies the Alembic migrations, seeds 8 demo websites and starts the scheduler.

For frontend development with hot reload, keep the backend running and in a second terminal run:

```powershell
cd frontend; npm run dev
```

The dev UI is then at **http://localhost:5190**; it proxies `/api` to port 8020. Alternatively, run `.\start.ps1`, which installs everything and starts the backend.

## Docker

```powershell
Copy-Item .env.example .env   # then set POSTGRES_PASSWORD (and GRAFANA_ADMIN_PASSWORD for observability)
docker compose up -d --build
docker compose -f docker-compose.yml -f docker-compose.observability.yml up -d --build
```

| Service | URL |
|---|---|
| Dashboard + API | http://localhost:8020 |
| Swagger / ReDoc | http://localhost:8020/docs · /redoc |
| Prometheus metrics | http://localhost:8020/metrics |
| Kibana | http://localhost:5601 (index pattern `uptime-events-*`) |
| Grafana | http://localhost:3000 (dashboard "UptimeSentinel Overview") |
| Prometheus | http://localhost:9090 |

## Tests

```powershell
cd backend; ..\.venv\Scripts\python -m pytest --cov=app
cd frontend; npm test
```

See [docs/TESTING.md](docs/TESTING.md) for what is covered.

## Project layout

```
backend/            FastAPI app (app/), Alembic migrations, pytest suite
  app/api/          REST routers
  app/monitoring/   checks (HTTP/SSL), evaluator (thresholds), engine, scheduler
  app/services/     alerts, incidents, analytics, settings
  app/integrations/ Prometheus metrics, Azure archive, host/Nginx health
frontend/           React + Vite + TypeScript + Tailwind dashboard
nagios_plugins/     check_website.py + Nagios object config
agent/              host_agent.py (EC2/Linux host + Nginx metrics)
cloud/gcp_probe/    external probe (Cloud Function + CLI)
deploy/aws/         nginx.conf, systemd units, EC2 user-data
observability/      Logstash pipeline, Prometheus config, Grafana provisioning + dashboard
docs/               architecture, API, setup, testing, deployment, integrations, screenshots
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [API reference](docs/API.md)
- [Setup](docs/SETUP.md)
- [Testing](docs/TESTING.md)
- [Deployment (Docker, AWS, GCP, Azure)](docs/DEPLOYMENT.md)
- [Integrations & simulation mode](docs/INTEGRATIONS.md)
- [Nagios plugin](nagios_plugins/README.md)

## Screenshots

| | |
|---|---|
| ![Websites](docs/screenshots/02-websites.jpg) | ![SSL](docs/screenshots/03-ssl.jpg) |
| ![Incident](docs/screenshots/04-incident-detail.jpg) | ![Alerts](docs/screenshots/05-alerts.jpg) |
| ![Logs](docs/screenshots/06-logs.jpg) | ![Analytics](docs/screenshots/07-analytics.jpg) |
| ![Infrastructure](docs/screenshots/08-infrastructure.jpg) | ![Settings](docs/screenshots/09-settings.jpg) |
