"""Fixtures des tests backend-core : base SQLite temporaire, stockage temporaire, client HTTP."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
CORE_TESTS = Path(__file__).resolve().parent
for p in (BACKEND, CORE_TESTS):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services import integrations  # noqa: E402
from fakes_core import FakeTestEngine, fake_process_file  # noqa: E402
from helpers_core import auth  # noqa: E402


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None, APP_ENV="test", DATABASE_URL=f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        SECRET_KEY="k" * 48, STORAGE_DIR=tmp_path / "storage", MAX_UPLOAD_MB=1, MAX_MEDIA_UPLOAD_MB=1, LOG_LEVEL="WARNING",
        CORS_ORIGINS="http://localhost:3000",
    )


@pytest.fixture
def app(settings):
    application = create_app(settings, create_tables=True)
    yield application
    application.state.engine.dispose()


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def fake_processing(monkeypatch):
    """Remplace le pipeline documentaire par un faux (tests uniquement)."""
    monkeypatch.setattr(integrations, "process_file", fake_process_file)


@pytest.fixture
def fake_engine(monkeypatch):
    """Remplace le registre des moteurs par le FAUX MOTEUR de test."""
    engine = FakeTestEngine()
    monkeypatch.setattr(integrations, "get_engine", lambda name: engine)
    return engine


@pytest.fixture
def alice(client):
    return auth(client, "alice@example.com")


@pytest.fixture
def bob(client):
    return auth(client, "bob@example.com")
