"""Shared pytest fixtures.

Tests run against an isolated temporary SQLite database with the scheduler, demo seed
and cloud integrations disabled. HTTP checks use httpx.MockTransport or local servers,
so the suite does not depend on the internet.

Environment variables are set at import time (before any ``app`` module is imported),
because settings are cached on first use.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

_TMP = Path(tempfile.mkdtemp(prefix="sentinel-tests-"))
os.environ.update({
    "DATABASE_URL": f"sqlite:///{(_TMP / 'test.db').as_posix()}",
    "SCHEDULER_ENABLED": "false",
    "SEED_DEMO_DATA": "false",
    "AUTO_MIGRATE": "false",
    "DEMO_MODE": "true",
    "LOG_DIR": str(_TMP / "logs"),
    "ARCHIVE_DIR": str(_TMP / "archives"),
})
for var in ("AZURE_STORAGE_CONNECTION_STRING", "ELASTICSEARCH_URL", "LOGSTASH_HOST", "PROBE_TOKEN"):
    os.environ.pop(var, None)


@pytest.fixture()
def db():
    from app.db import models  # noqa: F401  (register tables)
    from app.db import session as s

    s.Base.metadata.drop_all(s.engine)
    s.Base.metadata.create_all(s.engine)
    session = s.SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def website(db):
    from app.db.models import Website

    w = Website(name="Shop", url="https://shop.example.test", interval_seconds=60, timeout_seconds=5, check_ssl=True)
    db.add(w)
    db.commit()
    return w


@pytest.fixture()
def tmp_dir() -> Path:
    return _TMP
