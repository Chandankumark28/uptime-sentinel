# API reference

The interactive docs are generated from the code and are the source of truth:

- Swagger UI: `http://localhost:8020/docs`
- ReDoc: `http://localhost:8020/redoc`
- OpenAPI schema: `http://localhost:8020/openapi.json`

All endpoints are JSON under `/api`, except `/metrics`.

**Errors** use FastAPI's `{"detail": ...}` shape:

| Status | Meaning |
|---|---|
| `404` | Not found |
| `409` | Conflict, e.g. duplicate URL or an invalid incident transition |
| `422` | Validation error |
| `401` / `403` | Probe authentication failure |

## Websites

| Method | Path | Description |
|---|---|---|
| GET | `/api/websites` | List. Query: `q` (name/URL search), `status`, `active`. |
| POST | `/api/websites` | Register. Body: `name`, `url`, `interval_seconds` (10–86400), `timeout_seconds` (1–120), `expected_status`, `check_ssl`, `is_active`, `latency_warning_ms`, `latency_critical_ms`, `tags`. |
| GET / PATCH / DELETE | `/api/websites/{id}` | Read, update (incl. `is_active` to pause/resume) or delete (cascades history). |
| POST | `/api/websites/{id}/check` | Run a check now (includes SSL), returns the evaluated outcome. |
| GET | `/api/websites/{id}/results` | History. Query: `hours`, `failures_only`, `limit`, `offset`. |
| GET | `/api/websites/{id}/timeseries` | Uptime and latency buckets. Query: `hours`. |

## Incidents

| Method | Path | Description |
|---|---|---|
| GET | `/api/incidents` | Filters: `status`, `severity`, `category`, `website_id`, `q`, `limit`, `offset`. |
| POST | `/api/incidents` | Manual incident. |
| GET | `/api/incidents/{id}` | Detail with timeline events and linked alerts. |
| PATCH | `/api/incidents/{id}` | `status` (guarded transitions → 409), `title`, `description`, `severity`, `root_cause`, `corrective_actions`, `resolution_notes`, `author`. |
| POST | `/api/incidents/{id}/notes` | `{ "message", "author" }`. |
| DELETE | `/api/incidents/{id}` | Allowed only for closed incidents. |

Allowed status transitions:

| From | To |
|---|---|
| open | investigating, resolved, closed |
| investigating | open, resolved, closed |
| resolved | investigating, open, closed |
| closed | open (reopen) |

## Alerts and SSL

| Method | Path | Description |
|---|---|---|
| GET | `/api/alerts` | Filters: `severity`, `category`, `website_id`, `acknowledged`, `recovery`, `include_silent`, `limit`, `offset`. |
| GET | `/api/alerts/summary` | Unacknowledged counts by severity. |
| GET | `/api/alerts/conditions` | Active alert rules derived from settings. |
| POST | `/api/alerts/{id}/acknowledge` · `/api/alerts/acknowledge-all` | Acknowledge one or all alerts. |
| GET | `/api/ssl/certificates` | Latest certificate per monitored site. |
| POST | `/api/ssl/inspect` | `{ "hostname", "port" }`: inspect any host. |
| POST | `/api/ssl/certificates/{website_id}/refresh` | Re-inspect now. |

## Logs and analytics

| Method | Path | Description |
|---|---|---|
| GET | `/api/logs` | Search: `q`, `level`, `event` (prefix), `severity`, `website_id`, `hours`, `limit`, `offset`. |
| GET | `/api/logs/events` | Distinct event names. |
| GET | `/api/logs/export` | JSON Lines download for the same filters. |
| GET | `/api/analytics/overview` | KPIs. |
| GET | `/api/analytics/timeseries` | Uptime and latency over `hours`, optionally for one `website_id`. |
| GET | `/api/analytics/latency-by-website` | Per-site latency series. |
| GET | `/api/analytics/incidents` | Daily counts by category, downtime, MTTR. |
| GET | `/api/analytics/report` · `/report.csv` | Per-site availability report. |

## System

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | Database and scheduler health. |
| GET / PUT | `/api/settings` | Monitoring configuration. Validated: warning < critical; SSL info > warning > critical; unknown keys rejected. |
| GET | `/api/integrations` | Which optional integrations are configured. |
| GET | `/api/system/info` | Version, DB dialect, scheduler stats. |
| POST | `/api/system/scheduler/run` | Run one scheduler tick now. |
| GET | `/metrics` | Prometheus exposition. |

## Cloud and infrastructure

Endpoints marked 🔒 require an `X-Probe-Token` header matching `PROBE_TOKEN`. If `PROBE_TOKEN` is not set, they accept requests from loopback clients only.

| Method | Path | Description |
|---|---|---|
| GET 🔒 | `/api/probes/targets` | Active targets for external probes. |
| POST 🔒 | `/api/probes/ingest` | `{ probe_id, region, results: [{url, website_id, is_up, status_code, latency_ms, error, checked_at}] }`. |
| POST | `/api/probes/run-local` | Run the probe logic in-process (region `local-simulation`). |
| GET | `/api/probes/results` · `/api/probes/summary` | Probe history and the latest result per region. |
| POST 🔒 | `/api/infrastructure/report` | Host agent report: CPU, memory, disk, load, Nginx. |
| GET | `/api/infrastructure/hosts` · `/hosts/{hostname}/history` · `/local` | Host health. |
| POST | `/api/integrations/archive` | Archive logs (`hours`) to Azure Blob, or to the local fallback. |
| GET | `/api/integrations/archives` | Archive history. |

## Demo

| Method | Path | Description |
|---|---|---|
| GET | `/api/demo/target` | Responds according to the current mode: `up` 200, `slow` (1.6 s delay, then 200), `error` 500, `down` 503. |
| GET / POST | `/api/demo/target/mode` | Read or set the mode: `{ "mode": "up" \| "down" \| "slow" \| "error" }`. |
