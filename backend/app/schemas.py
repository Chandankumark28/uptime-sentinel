"""Pydantic request/response schemas."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.monitoring.checks import validate_url


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --------------------------------------------------------------------------- websites
class WebsiteBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    url: str = Field(..., min_length=8, max_length=2048, examples=["https://example.com"])
    interval_seconds: int | None = Field(None, ge=10, le=86400)
    timeout_seconds: float | None = Field(None, ge=1, le=120)
    expected_status: int | None = Field(None, ge=100, le=599)
    check_ssl: bool = True
    is_active: bool = True
    latency_warning_ms: int | None = Field(None, ge=10, le=120000)
    latency_critical_ms: int | None = Field(None, ge=10, le=120000)
    tags: str | None = Field(None, max_length=255)

    @field_validator("url")
    @classmethod
    def _valid_url(cls, v: str) -> str:
        v = v.strip()
        problem = validate_url(v)
        if problem:
            raise ValueError(problem)
        return v

    @field_validator("name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name must not be blank")
        return v

    @model_validator(mode="after")
    def _latency_order(self):
        if self.latency_warning_ms and self.latency_critical_ms and self.latency_warning_ms >= self.latency_critical_ms:
            raise ValueError("latency_warning_ms must be lower than latency_critical_ms")
        return self


class WebsiteCreate(WebsiteBase):
    pass


class WebsiteUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    url: str | None = Field(None, min_length=8, max_length=2048)
    interval_seconds: int | None = Field(None, ge=10, le=86400)
    timeout_seconds: float | None = Field(None, ge=1, le=120)
    expected_status: int | None = Field(None, ge=100, le=599)
    check_ssl: bool | None = None
    is_active: bool | None = None
    latency_warning_ms: int | None = Field(None, ge=10, le=120000)
    latency_critical_ms: int | None = Field(None, ge=10, le=120000)
    tags: str | None = Field(None, max_length=255)

    @field_validator("url")
    @classmethod
    def _valid_url(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        problem = validate_url(v)
        if problem:
            raise ValueError(problem)
        return v


class SSLCertificateOut(ORM):
    id: int
    website_id: int
    website_name: str | None = None
    website_url: str | None = None
    hostname: str
    port: int
    issuer: str | None
    subject: str | None
    serial_number: str | None
    fingerprint_sha256: str | None
    san: list[str] = []
    not_before: datetime | None
    not_after: datetime | None
    days_remaining: int | None
    is_trusted: bool
    is_expired: bool
    status: str
    error: str | None
    checked_at: datetime

    @field_validator("san", mode="before")
    @classmethod
    def _san(cls, v: Any) -> list[str]:
        if v is None:
            return []
        if isinstance(v, str):
            try:
                return json.loads(v)
            except json.JSONDecodeError:
                return [v]
        return list(v)


class WebsiteOut(ORM):
    id: int
    name: str
    url: str
    interval_seconds: int
    timeout_seconds: float
    expected_status: int | None
    check_ssl: bool
    is_active: bool
    latency_warning_ms: int | None
    latency_critical_ms: int | None
    tags: str | None
    status: str
    last_checked_at: datetime | None
    last_success_at: datetime | None
    last_status_code: int | None
    last_latency_ms: float | None
    last_error: str | None
    consecutive_failures: int
    next_check_at: datetime | None
    created_at: datetime
    updated_at: datetime
    uptime_24h: float | None = None
    uptime_7d: float | None = None
    avg_latency_24h: float | None = None
    ssl_days_remaining: int | None = None
    ssl_status: str | None = None
    active_incidents: int = 0


class MonitoringResultOut(ORM):
    id: int
    website_id: int
    checked_at: datetime
    is_up: bool
    status_code: int | None
    latency_ms: float | None
    error_type: str | None
    error_message: str | None
    severity: str
    ssl_days_remaining: int | None
    source: str


class CheckNowResponse(BaseModel):
    website: WebsiteOut
    result: MonitoringResultOut
    ssl: SSLCertificateOut | None = None


class Page(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[Any]


# --------------------------------------------------------------------------- SSL
class SSLInspectRequest(BaseModel):
    hostname: str = Field(..., min_length=1, max_length=255, examples=["example.com"])
    port: int = Field(443, ge=1, le=65535)

    @field_validator("hostname")
    @classmethod
    def _host(cls, v: str) -> str:
        v = v.strip().lower()
        if "://" in v:
            from urllib.parse import urlparse

            v = urlparse(v).hostname or ""
        if not v or any(c in v for c in " /\\"):
            raise ValueError("Provide a bare hostname such as example.com")
        return v


class SSLInspectResponse(BaseModel):
    hostname: str
    port: int
    issuer: str | None
    subject: str | None
    serial_number: str | None
    fingerprint_sha256: str | None
    san: list[str]
    not_before: datetime | None
    not_after: datetime | None
    days_remaining: int | None
    is_trusted: bool
    is_expired: bool
    status: str
    error: str | None


# --------------------------------------------------------------------------- incidents
IncidentStatus = Literal["open", "investigating", "resolved", "closed"]
IncidentSeverity = Literal["critical", "high", "medium", "low"]


class IncidentEventOut(ORM):
    id: int
    created_at: datetime
    event_type: str
    message: str
    author: str


class IncidentOut(ORM):
    id: int
    website_id: int | None
    website_name: str | None = None
    website_url: str | None = None
    title: str
    description: str | None
    category: str
    severity: str
    status: str
    started_at: datetime
    acknowledged_at: datetime | None
    resolved_at: datetime | None
    closed_at: datetime | None
    duration_seconds: float
    root_cause: str | None
    corrective_actions: str | None
    resolution_notes: str | None
    auto_created: bool
    created_at: datetime
    updated_at: datetime


class IncidentDetail(IncidentOut):
    events: list[IncidentEventOut] = []
    alerts: list[AlertOut] = []


class IncidentCreate(BaseModel):
    website_id: int | None = None
    title: str = Field(..., min_length=3, max_length=255)
    description: str | None = Field(None, max_length=5000)
    category: Literal["availability", "ssl", "latency", "infrastructure", "other"] = "other"
    severity: IncidentSeverity = "medium"
    author: str = Field("operator", max_length=120)


class IncidentUpdate(BaseModel):
    title: str | None = Field(None, min_length=3, max_length=255)
    description: str | None = Field(None, max_length=5000)
    severity: IncidentSeverity | None = None
    status: IncidentStatus | None = None
    root_cause: str | None = Field(None, max_length=10000)
    corrective_actions: str | None = Field(None, max_length=10000)
    resolution_notes: str | None = Field(None, max_length=10000)
    author: str = Field("operator", max_length=120)


class IncidentNoteCreate(BaseModel):
    message: str = Field(..., min_length=1, max_length=5000)
    author: str = Field("operator", min_length=1, max_length=120)


# --------------------------------------------------------------------------- alerts
class AlertOut(ORM):
    id: int
    website_id: int | None
    website_name: str | None = None
    incident_id: int | None
    category: str
    severity: str
    previous_severity: str | None
    message: str
    is_recovery: bool
    acknowledged: bool
    acknowledged_at: datetime | None
    created_at: datetime


IncidentDetail.model_rebuild()


# --------------------------------------------------------------------------- logs
class LogOut(ORM):
    id: int
    timestamp: datetime
    level: str
    event: str
    message: str
    website_id: int | None
    website_url: str | None
    http_status: int | None
    latency_ms: float | None
    ssl_status: str | None
    severity: str | None
    error: str | None
    incident_id: int | None
    extra: dict | None = None

    @field_validator("extra", mode="before")
    @classmethod
    def _extra(cls, v: Any) -> dict | None:
        if v is None or isinstance(v, dict):
            return v
        try:
            return json.loads(v)
        except (TypeError, json.JSONDecodeError):
            return {"raw": str(v)}


# --------------------------------------------------------------------------- cloud / infra
class ProbeResultIn(BaseModel):
    url: str = Field(..., max_length=2048)
    website_id: int | None = None
    is_up: bool
    status_code: int | None = None
    latency_ms: float | None = Field(None, ge=0)
    error: str | None = Field(None, max_length=2000)
    checked_at: datetime | None = None


class ProbeIngest(BaseModel):
    probe_id: str = Field(..., min_length=1, max_length=128)
    region: str = Field(..., min_length=1, max_length=64)
    results: list[ProbeResultIn] = Field(..., min_length=1, max_length=500)


class ProbeResultOut(ORM):
    id: int
    probe_id: str
    region: str
    website_id: int | None
    url: str
    checked_at: datetime
    is_up: bool
    status_code: int | None
    latency_ms: float | None
    error: str | None


class HostReport(BaseModel):
    hostname: str = Field(..., min_length=1, max_length=255)
    platform: str | None = Field(None, max_length=128)
    cpu_percent: float | None = Field(None, ge=0, le=100)
    memory_percent: float | None = Field(None, ge=0, le=100)
    disk_percent: float | None = Field(None, ge=0, le=100)
    load_1m: float | None = Field(None, ge=0)
    uptime_seconds: float | None = Field(None, ge=0)
    nginx_status: str | None = Field(None, max_length=32)
    nginx_active_connections: int | None = Field(None, ge=0)
    extra: dict | None = None


class HostMetricOut(ORM):
    id: int
    hostname: str
    source: str
    platform: str | None
    reported_at: datetime
    cpu_percent: float | None
    memory_percent: float | None
    disk_percent: float | None
    load_1m: float | None
    uptime_seconds: float | None
    nginx_status: str | None
    nginx_active_connections: int | None


class LogArchiveOut(ORM):
    id: int
    created_at: datetime
    target: str
    location: str | None
    record_count: int
    size_bytes: int
    status: str
    error: str | None


class ArchiveRequest(BaseModel):
    hours: float = Field(24, gt=0, le=24 * 31)


class DemoMode(BaseModel):
    mode: Literal["up", "down", "slow", "error"]
