"""Runtime monitoring configuration persisted in the monitoring_configurations table."""
from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app.db.models import MonitoringConfiguration


class MonitoringSettings(BaseModel):
    default_interval_seconds: int = Field(60, ge=10, le=86400, description="Default check interval for new websites")
    default_timeout_seconds: float = Field(10.0, ge=1, le=120, description="Default request timeout for new websites")
    latency_warning_ms: int = Field(1000, ge=10, le=120000, description="Response time that raises a WARNING")
    latency_critical_ms: int = Field(3000, ge=10, le=120000, description="Response time that raises a CRITICAL")
    ssl_info_days: int = Field(30, ge=1, le=365, description="Days before expiry that raise INFO")
    ssl_warning_days: int = Field(15, ge=1, le=365, description="Days before expiry that raise WARNING")
    ssl_critical_days: int = Field(7, ge=0, le=365, description="Days before expiry that raise CRITICAL")
    failures_before_incident: int = Field(1, ge=1, le=20, description="Consecutive failed checks before an outage incident is opened")
    incident_on_ssl_critical: bool = Field(True, description="Open an incident for expired/invalid/critical certificates")
    incident_on_latency_critical: bool = Field(False, description="Open an incident when latency is CRITICAL")
    alert_on_recovery: bool = Field(True, description="Emit recovery notifications when a check returns to OK")
    scheduler_paused: bool = Field(False, description="Pause all automatic background checks")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field("INFO", description="Application log level")
    log_check_events: bool = Field(True, description="Store a structured log entry for every check")
    retention_days: int = Field(30, ge=1, le=3650, description="Days of monitoring results and logs to keep")

    @model_validator(mode="after")
    def _ordering(self) -> MonitoringSettings:
        if self.latency_warning_ms >= self.latency_critical_ms:
            raise ValueError("latency_warning_ms must be lower than latency_critical_ms")
        if not (self.ssl_info_days > self.ssl_warning_days > self.ssl_critical_days):
            raise ValueError("SSL thresholds must satisfy info_days > warning_days > critical_days")
        return self


DEFAULTS = MonitoringSettings()


def get_settings_model(db: Session) -> MonitoringSettings:
    data: dict[str, Any] = DEFAULTS.model_dump()
    for row in db.query(MonitoringConfiguration).all():
        if row.key in data:
            try:
                data[row.key] = json.loads(row.value)
            except json.JSONDecodeError:
                continue
    try:
        return MonitoringSettings(**data)
    except ValueError:
        return DEFAULTS


def update_settings(db: Session, changes: dict[str, Any]) -> MonitoringSettings:
    current = get_settings_model(db).model_dump()
    unknown = set(changes) - set(current)
    if unknown:
        raise ValueError(f"Unknown setting(s): {', '.join(sorted(unknown))}")
    current.update(changes)
    validated = MonitoringSettings(**current)  # raises ValidationError on bad input
    fields = MonitoringSettings.model_fields
    for key in changes:
        row = db.get(MonitoringConfiguration, key)
        value = json.dumps(getattr(validated, key))
        if row is None:
            db.add(MonitoringConfiguration(key=key, value=value, description=fields[key].description))
        else:
            row.value = value
    db.flush()
    return validated


def ensure_defaults(db: Session) -> None:
    fields = MonitoringSettings.model_fields
    for key, value in DEFAULTS.model_dump().items():
        if db.get(MonitoringConfiguration, key) is None:
            db.add(MonitoringConfiguration(key=key, value=json.dumps(value), description=fields[key].description))
