# Deployment

> **Verification status:** the Docker, AWS, GCP and Azure artifacts below were written and syntax-checked (YAML, JSON, `bash -n`). They were **not** executed in the development environment, which had no Docker engine and no cloud credentials. The application itself was run and verified locally on SQLite.

## 1. Docker Compose (single host)

```bash
cp .env.example .env            # set POSTGRES_PASSWORD, PROBE_TOKEN, GRAFANA_ADMIN_PASSWORD
docker compose up -d --build
```

- `Dockerfile` is a multi-stage build. Node 20 builds the dashboard, then Python 3.12-slim runs uvicorn as a non-root user, with a healthcheck on `/api/health`.
- `docker-compose.yml` runs `postgres:16` and the backend.
  - `DATABASE_URL` points at Postgres, and migrations run automatically on start.
  - Logs and archives are kept on named volumes.
- Add the observability stack:

  ```bash
  docker compose -f docker-compose.yml -f docker-compose.observability.yml up -d --build
  ```

  - **Elasticsearch 8 + Logstash + Kibana.** The backend ships events live to Logstash TCP `:5000`. Logstash also tails `events.jsonl` from the shared volume and de-duplicates with a fingerprint. Index: `uptime-events-YYYY.MM.dd`.
  - **Prometheus** scrapes `backend:8020/metrics`.
  - **Grafana** comes provisioned with Prometheus and Elasticsearch datasources and the *UptimeSentinel Overview* dashboard (`observability/grafana/dashboards/uptime-sentinel.json`).

  Elasticsearch security is disabled in this compose file for local use. Enable `xpack.security` and set credentials before exposing it.

## 2. AWS EC2 + Nginx

Files are in `deploy/aws/`.

1. Launch an EC2 instance (Amazon Linux 2023 or Ubuntu 22.04+). Allow ports 80/443 in its security group; keep 8020 closed.
2. Copy the project to `/opt/uptime-sentinel`, or set `REPO_URL`, then run `ec2-user-data.sh` as user-data or with `sudo`. The script:
   1. installs Python, Nginx and Node;
   2. creates the `sentinel` user and the virtualenv;
   3. builds the dashboard;
   4. installs `nginx.conf` and the systemd units;
   5. starts the services.
3. Edit `/opt/uptime-sentinel/.env` (mode 600):
   - `DATABASE_URL`: RDS PostgreSQL is recommended;
   - `PROBE_TOKEN`;
   - `CORS_ORIGINS`;
   - optional ELK and Azure settings.

   Then run `sudo systemctl restart sentinel-backend sentinel-agent`.
4. Add TLS, for example with `sudo certbot --nginx -d monitor.example.com`.

The two services:

| Service | What it does |
|---|---|
| `sentinel-backend.service` | Runs uvicorn on 127.0.0.1:8020 behind Nginx, with `--proxy-headers` so client IPs come from `X-Forwarded-For`. |
| `sentinel-agent.service` | Runs `agent/host_agent.py` every 60 s and reports CPU, memory, disk, load and Nginx `stub_status` (from `/nginx_status`, which is loopback-only). |

The agent reads the EC2 instance ID through IMDSv2; it is shown on the **Infrastructure** page.

## 3. GCP external probe

`cloud/gcp_probe/` contains `main.py` and `requirements.txt`.

```bash
gcloud secrets create sentinel-probe-token --data-file=-   # paste the same value as PROBE_TOKEN
cd cloud/gcp_probe
gcloud functions deploy sentinel-probe --gen2 --runtime=python312 --region=europe-west1 \
  --source=. --entry-point=probe_http --trigger-http --no-allow-unauthenticated \
  --set-env-vars=SENTINEL_URL=https://monitor.example.com,PROBE_REGION=europe-west1 \
  --set-secrets=PROBE_TOKEN=sentinel-probe-token:latest
gcloud scheduler jobs create http sentinel-probe-5m --schedule="*/5 * * * *" \
  --uri="$(gcloud functions describe sentinel-probe --region=europe-west1 --format='value(serviceConfig.uri)')" \
  --oidc-service-account-email=<scheduler-sa>@<project>.iam.gserviceaccount.com --location=europe-west1
```

Each run does three things:

1. `GET /api/probes/targets`
2. checks every target from the GCP region;
3. `POST /api/probes/ingest`.

Results appear on **Infrastructure → External probes**, grouped by region.

## 4. Azure Blob log archival

```bash
pip install -r backend/requirements-cloud.txt     # azure-storage-blob (already in the Docker image)
```

Set `AZURE_STORAGE_CONNECTION_STRING`, and optionally `AZURE_STORAGE_CONTAINER` (default `uptime-logs`).

- **When it runs:** every `ARCHIVE_INTERVAL_HOURS` (default 24), or on demand with **Infrastructure → Archive last 24h** or `POST /api/integrations/archive`.
- **What it uploads:** structured logs as `sentinel-logs/YYYY/MM/DD/events-<timestamp>.jsonl.gz`. The container is created if it does not exist.
- **If the upload fails:** the archive is written to `backend/archives/` and the error is recorded in the archive history. A failed upload is never reported as a success.

## Production checklist

- [ ] PostgreSQL instead of SQLite (`DATABASE_URL`).
- [ ] `PROBE_TOKEN` set: without it, only loopback clients may submit probe and agent data.
- [ ] `SEED_DEMO_DATA=false` and `DEMO_MODE=false`.
- [ ] TLS on Nginx; `/metrics` restricted to the monitoring network.
- [ ] Elasticsearch and Grafana secured; secrets in `.env` or a secret manager, never in git.
