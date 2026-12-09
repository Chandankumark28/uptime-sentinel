# Architecture

```
                 ┌──────────────────────── React dashboard (Vite build, served by FastAPI or :5190 dev) ──┐
                 │ Overview · Websites · SSL · Incidents · Alerts · Logs · Analytics · Infra · Settings   │
                 └───────────────────────────────┬────────────────────────────────────────────────────────┘
                                                 │ REST /api (JSON)
┌────────────────────────────────────────────────▼───────────────────────────────────────────────────────┐
│ FastAPI backend (uvicorn :8020)                                                                         │
│                                                                                                         │
│  MonitorScheduler (asyncio) ── claims due websites ──► engine.run_check ─► checks.check_http (httpx)    │
│        │ every tick (5 s)                                               └► checks.inspect_certificate   │
│        │                                                                                                │
│        └► engine.apply_outcome ─► evaluator (OK/INFO/WARNING/CRITICAL) ─► alerts.process_state (dedup)  │
│                                   │                                    └► incidents.open/auto_resolve   │
│                                   └► log_event ─► JSON stdout · events.jsonl · DB · ES/Logstash shipper │
│                                                                                                         │
│  Housekeeping: host sample (60 s) · retention purge (hourly) · Azure/local log archive (24 h)           │
│  /metrics  (Prometheus collector reading the DB)                                                        │
└──────────────┬───────────────────────────────┬───────────────────────────────┬─────────────────────────┘
               │ SQLAlchemy 2 + Alembic        │ X-Probe-Token                 │ X-Probe-Token
        PostgreSQL / SQLite             GCP probe (Cloud Function)      EC2 host agent (psutil + Nginx)
```

## Backend modules

| Module | Responsibility |
|---|---|
| `app/core/config.py` | Typed settings from env / `.env` (pydantic-settings). |
| `app/core/logging.py` | `JsonFormatter`, rotating JSONL file, non-blocking `ShipperHandler` (Elasticsearch `_bulk` / Logstash TCP), `log_event()` which also persists `ApplicationLog` rows. |
| `app/db/models.py` | `Website`, `MonitoringResult`, `SSLCertificate`, `Incident`, `IncidentEvent`, `Alert`, `ApplicationLog`, `MonitoringConfiguration`, `ProbeResult`, `HostMetric`, `LogArchive`. All timestamps are timezone-aware UTC (`UTCDateTime`). |
| `alembic/versions/0001_initial_schema.py` | Schema migration (batch mode on SQLite). Applied automatically at start when `AUTO_MIGRATE=true`. |
| `app/monitoring/checks.py` | URL validation, HTTP check with error classification, TLS certificate inspection and parsing (`cryptography`). |
| `app/monitoring/evaluator.py` | Pure threshold logic → states. |
| `app/monitoring/engine.py` | Runs a check, then applies the outcome: stores results/certs, updates website state, raises alerts and incidents, logs. |
| `app/monitoring/scheduler.py` | Asyncio loop, concurrency semaphore, DB work in threads, housekeeping. |
| `app/services/alerts.py` | De-duplication: an alert is created only when `(website, category)` state differs from the last alert. Recovery alerts. |
| `app/services/incidents.py` | Lifecycle, allowed transitions, timeline events, auto-resolve, MTTR inputs. |
| `app/services/analytics.py` | Bucketed time series in SQL, uptime per site, incident stats, CSV report. |
| `app/services/settings_service.py` | Validated runtime configuration stored in `monitoring_configurations`. |
| `app/integrations/` | Prometheus collector, Azure archival with local fallback, host/Nginx metrics. |

## Monitoring flow

1. The scheduler picks websites whose `next_check_at` is due and that are not paused. Each one is pushed forward by its interval before it is checked, so a slow check is never scheduled twice.
2. `run_check` performs the HTTP check. The TLS certificate is re-inspected only if the stored one is more than an hour old, or when the check is forced.
3. `apply_outcome` stores a `MonitoringResult` and then evaluates three categories:
   - **availability:** CRITICAL on failure or an unexpected status.
   - **latency:** WARNING/CRITICAL against the configured thresholds.
   - **ssl:** INFO/WARNING/CRITICAL by days left; CRITICAL when the certificate is untrusted or expired.
4. Each category state goes to `alerts.process_state`. A changed state creates an alert; an unchanged state is suppressed; a return to OK creates a recovery alert.
5. **Opening incidents:**
   - Availability CRITICAL opens one after `failures_before_incident` consecutive failures.
   - SSL CRITICAL opens one if enabled.
   - Latency CRITICAL opens one if enabled.

   Only one incident can be active per (website, category).
6. When a category recovers, its active incident is auto-resolved. Duration runs from `started_at` to `resolved_at`.
7. Every step emits a structured event, for example `check.completed`, `check.failed`, `alert.raised`, `incident.opened` or `incident.resolved`.

## Frontend

React 18 + React Router, Tailwind CSS v4 design tokens (`src/index.css`), Recharts, Lucide icons.

- `src/lib/api.ts` is the single typed client for every endpoint.
- `useApi` polls each page (15–30 s) for live data.
- Status is always shown as icon + label + colour, never colour alone.
- Chart series colours come from a validated colour-blind-safe categorical palette.
