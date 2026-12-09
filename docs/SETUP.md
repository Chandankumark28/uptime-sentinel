# Setup

## Prerequisites

- Python 3.11+ (developed and tested on 3.12)
- Node.js 20+ and npm
- Optional: PostgreSQL 14+ and Docker / Docker Compose

## Local development (SQLite)

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r backend\requirements-dev.txt
Copy-Item .env.example .env        # optional – defaults work without it
cd frontend; npm install; npm run build; cd ..
.\.venv\Scripts\uvicorn app.main:app --app-dir backend --port 8020 --reload
```

On Linux or macOS, use `.venv/bin/...` instead of `.\.venv\Scripts\...`.

| URL | What |
|---|---|
| http://localhost:8020 | Dashboard (built SPA served by FastAPI) |
| http://localhost:8020/docs | Swagger UI |
| http://localhost:5190 | Vite dev server with hot reload (`cd frontend; npm run dev`) |

On first start the backend:

1. creates `backend/data/uptime.db`;
2. runs the Alembic migrations;
3. writes default settings;
4. seeds the demo websites (only if the database is empty and `SEED_DEMO_DATA=true`);
5. starts the scheduler.

Logs go to the console and to `backend/logs/events.jsonl`.

## Using PostgreSQL

```powershell
# example: local Postgres
$env:DATABASE_URL = "postgresql+psycopg://sentinel:<password>@localhost:5432/uptime"
.\.venv\Scripts\uvicorn app.main:app --app-dir backend --port 8020
```

Migrations run automatically (`AUTO_MIGRATE=true`). To run them by hand:

```powershell
cd backend; ..\.venv\Scripts\alembic upgrade head
```

## Trying the incident workflow

1. Open **Websites**. The *Outage simulator* card controls the built-in `/api/demo/target` endpoint.
2. Choose **Outage (503)**, then press the refresh icon on *Demo Target (simulated)*. The check fails, a CRITICAL alert is raised and an incident opens.
3. Open the incident. Move it to *Investigating*, add a note and fill in the RCA.
4. Choose **Healthy** and check again. A recovery alert is raised and the incident resolves automatically, with its duration.
5. Look at **Logs**: filter by event `incident.` to see the structured trail.

## Configuration

Every setting is an environment variable; see [.env.example](../.env.example). The thresholds and alert behaviour can be changed at runtime on the **Settings** page or through `PUT /api/settings`:

- check interval and timeout defaults;
- latency and SSL thresholds;
- the failure confirmation count;
- recovery notifications;
- SSL and latency incidents;
- retention;
- log level.
