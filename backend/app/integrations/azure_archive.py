"""Archive structured monitoring logs to Azure Blob Storage, with a local fallback.

When ``AZURE_STORAGE_CONNECTION_STRING`` is set and ``azure-storage-blob`` is installed,
archives are uploaded as gzipped JSON-lines blobs. Otherwise they are written to the
local ``archives/`` directory. The outcome (success or real error) is always recorded
in the ``log_archives`` table - a failed upload is never reported as a success.
"""
from __future__ import annotations

import gzip
import json
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.logging import log_event
from app.db.models import ApplicationLog, LogArchive, utcnow


def azure_available(settings: Settings | None = None) -> tuple[bool, str]:
    settings = settings or get_settings()
    if not settings.azure_storage_connection_string:
        return False, "AZURE_STORAGE_CONNECTION_STRING not set - using local archive directory"
    try:
        import azure.storage.blob  # noqa: F401
    except ImportError:
        return False, "azure-storage-blob not installed (pip install -r requirements-cloud.txt)"
    return True, f"Azure Blob container '{settings.azure_storage_container}'"


def _serialise(logs: list[ApplicationLog]) -> bytes:
    lines = []
    for log in logs:
        lines.append(json.dumps({
            "@timestamp": log.timestamp.isoformat(),
            "level": log.level,
            "event": log.event,
            "message": log.message,
            "website_id": log.website_id,
            "website": log.website_url,
            "http_status": log.http_status,
            "latency_ms": log.latency_ms,
            "ssl_status": log.ssl_status,
            "severity": log.severity,
            "error": log.error,
            "incident_id": log.incident_id,
            "extra": json.loads(log.extra) if log.extra else None,
        }))
    return gzip.compress(("\n".join(lines) + "\n").encode("utf-8"))


def archive_logs(db: Session, hours: float = 24.0, settings: Settings | None = None) -> LogArchive:
    settings = settings or get_settings()
    end: datetime = utcnow()
    start = end - timedelta(hours=hours)
    logs = list(db.scalars(
        select(ApplicationLog).where(ApplicationLog.timestamp >= start, ApplicationLog.timestamp <= end)
        .order_by(ApplicationLog.timestamp)
    ))
    payload = _serialise(logs)
    name = f"sentinel-logs/{end:%Y/%m/%d}/events-{end:%Y%m%dT%H%M%SZ}.jsonl.gz"
    use_azure, _reason = azure_available(settings)
    record = LogArchive(target="azure" if use_azure else "local", record_count=len(logs), size_bytes=len(payload))
    try:
        if use_azure:
            from azure.storage.blob import BlobServiceClient, ContentSettings

            service = BlobServiceClient.from_connection_string(settings.azure_storage_connection_string)
            container = service.get_container_client(settings.azure_storage_container)
            if not container.exists():
                container.create_container()
            blob = container.upload_blob(
                name, payload, overwrite=True,
                content_settings=ContentSettings(content_type="application/x-ndjson", content_encoding="gzip"),
            )
            record.location = blob.url
        else:
            path = settings.archive_dir / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
            record.location = str(path)
        record.status = "success"
    except Exception as exc:  # report the real failure
        record.status = "failed"
        record.error = f"{exc.__class__.__name__}: {exc}"
    db.add(record)
    db.flush()
    log_event(
        db,
        "archive.completed" if record.status == "success" else "archive.failed",
        f"Log archive to {record.target}: {record.status} ({record.record_count} records)",
        "INFO" if record.status == "success" else "ERROR",
        error=record.error,
        extra={"location": record.location, "size_bytes": record.size_bytes, "target": record.target},
    )
    return record
