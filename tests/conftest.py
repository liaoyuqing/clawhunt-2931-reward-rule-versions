"""PG16-backed test harness. Requires TEST_DATABASE_URL (see README)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
if not TEST_DATABASE_URL:
    pytest.exit(
        "TEST_DATABASE_URL is required; point it at a disposable PostgreSQL 16 database, "
        "e.g. postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB (see README).",
        returncode=2,
    )
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("ADMIN_AUTH_MODE", "stub")
os.environ["DEFAULT_ORG_ID"] = "11111111-1111-1111-1111-111111111111"

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.clock import get_now  # noqa: E402
from app.db import get_engine, get_sessionmaker  # noqa: E402
from app.main import app  # noqa: E402
from tests.support import BASE_TIME  # noqa: E402


class FrozenClock:
    """Deterministic stand-in for app.clock.get_now."""

    def __init__(self, now=BASE_TIME) -> None:
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture(scope="session", autouse=True)
def migrated_database():
    """Run the real Alembic migration chain against the test database."""
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "alembic"))
    command.upgrade(config, "head")
    yield


@pytest.fixture(autouse=True)
def clean_table(migrated_database):
    with get_engine().begin() as connection:
        connection.execute(text("TRUNCATE TABLE reward_rule_versions"))
    yield


@pytest.fixture
def clock():
    frozen = FrozenClock()
    app.dependency_overrides[get_now] = frozen
    yield frozen
    app.dependency_overrides.pop(get_now, None)


@pytest.fixture
def client(clock, clean_table):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def db_session(clean_table):
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()
