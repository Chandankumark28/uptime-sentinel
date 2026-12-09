#!/bin/bash
# EC2 user-data bootstrap for UptimeSentinel (Amazon Linux 2023 or Ubuntu 22.04+).
# Expects the project to be reachable at REPO_URL (set below) or copied to /opt/uptime-sentinel beforehand.
# Secrets (POSTGRES/AZURE/PROBE_TOKEN) belong in /opt/uptime-sentinel/.env – never in user-data.
set -euo pipefail

APP_DIR=/opt/uptime-sentinel
REPO_URL="${REPO_URL:-}"

if command -v dnf >/dev/null; then
  dnf install -y python3.12 python3.12-pip nginx git nodejs npm
  PY=python3.12
else
  apt-get update -y
  apt-get install -y python3 python3-venv python3-pip nginx git nodejs npm
  PY=python3
fi

id sentinel >/dev/null 2>&1 || useradd --system --create-home --shell /usr/sbin/nologin sentinel

if [ ! -d "$APP_DIR/backend" ]; then
  if [ -z "$REPO_URL" ]; then
    echo "Copy the project to $APP_DIR or set REPO_URL" >&2
    exit 1
  fi
  git clone "$REPO_URL" "$APP_DIR"
fi

cd "$APP_DIR"
$PY -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r backend/requirements.txt -r backend/requirements-cloud.txt
(cd frontend && npm ci && npm run build)

if [ ! -f .env ]; then
  cp .env.example .env
  chmod 600 .env
fi
chown -R sentinel:sentinel "$APP_DIR"

cp deploy/aws/nginx.conf /etc/nginx/conf.d/uptime-sentinel.conf
rm -f /etc/nginx/sites-enabled/default 2>/dev/null || true
nginx -t
cp deploy/aws/sentinel-backend.service deploy/aws/sentinel-agent.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now nginx sentinel-backend sentinel-agent
