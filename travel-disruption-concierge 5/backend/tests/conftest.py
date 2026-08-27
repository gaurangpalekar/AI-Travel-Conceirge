from __future__ import annotations

import os
import tempfile

import pytest

# Point the app at a throwaway SQLite file and a redis URL that will not resolve,
# which exercises the in-memory event-bus fallback. Must happen before imports.
_TMP = tempfile.mkdtemp(prefix="tdc-tests-")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_TMP}/test.db")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6399/0")
os.environ.setdefault("STEP_PAUSE_SECONDS", "0")
os.environ.setdefault("SEED_ON_STARTUP", "false")
os.environ.setdefault("DEMO_BASE_DATE", "2026-07-26")

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.providers import mock_flight, mock_hotel, notifications  # noqa: E402
from app.seed import seed  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _schema():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    mock_flight.reset_ledger()
    mock_hotel.reset_ledger()
    notifications.reset_outbox()
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def trip(db):
    return seed(db)


@pytest.fixture
def client(db):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client
