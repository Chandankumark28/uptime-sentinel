"""Application configuration loaded from environment variables / .env file.

Every integration is optional: an unset variable simply disables that integration
and the application falls back to a local implementation.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(PROJECT_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "UptimeSentinel Uptime Monitor"
    environment: str = "development"
    api_prefix: str = "/api"

    # Database: PostgreSQL in Docker/production, SQLite fallback for local dev.
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'uptime.db').as_posix()}"
    auto_migrate: bool = True

    # CORS
    cors_origins: str = "http://localhost:5190,http://127.0.0.1:5190"

    # Scheduler
    scheduler_enabled: bool = True
    scheduler_tick_seconds: float = 5.0
    max_concurrent_checks: int = 20

    # Seed demo websites on first start (empty database only)
    seed_demo_data: bool = True
    # Built-in controllable demo target (/api/demo/target) used to simulate outages
    demo_mode: bool = True
    public_base_url: str = "http://127.0.0.1:8020"

    # TLS trust store used when verifying monitored certificates: "certifi" or "system"
    ssl_trust_store: str = "certifi"

    # Logging
    log_level: str = "INFO"
    log_dir: Path = BACKEND_DIR / "logs"
    log_file_name: str = "events.jsonl"

    # ELK (optional)
    elasticsearch_url: str | None = None
    elasticsearch_index: str = "uptime-events"
    elasticsearch_api_key: str | None = None
    logstash_host: str | None = None
    logstash_port: int = 5000

    # Grafana (optional, informational link only)
    grafana_url: str | None = None
    kibana_url: str | None = None

    # Azure Blob Storage log archival (optional)
    azure_storage_connection_string: str | None = None
    azure_storage_container: str = "uptime-logs"
    archive_dir: Path = BACKEND_DIR / "archives"
    archive_interval_hours: float = 24.0

    # External probes (GCP Cloud Function / Cloud Run) and host agents (AWS EC2)
    probe_token: str | None = Field(default=None, description="Shared secret for probe/agent ingestion")
    gcp_project_id: str | None = None

    # Retention
    result_retention_days: int = 30

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()
