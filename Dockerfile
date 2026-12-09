# syntax=docker/dockerfile:1
# Multi-stage build: compile the React dashboard, then serve it from the FastAPI backend.

FROM node:20-alpine AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN useradd --create-home --uid 10001 sentinel
COPY backend/requirements.txt backend/requirements-cloud.txt backend/
RUN pip install -r backend/requirements.txt -r backend/requirements-cloud.txt
COPY backend/ backend/
COPY nagios_plugins/ nagios_plugins/
COPY --from=frontend /build/frontend/dist frontend/dist
RUN mkdir -p backend/data backend/logs backend/archives && chown -R sentinel:sentinel /app
USER sentinel
EXPOSE 8020
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8020/api/health', timeout=4).status == 200 else 1)"
CMD ["uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8020", "--proxy-headers"]
