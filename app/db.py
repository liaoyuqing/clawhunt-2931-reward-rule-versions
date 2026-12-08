"""Engine / session wiring (lazy, so a missing DATABASE_URL fails loudly at first use)."""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    url = get_settings().database_url.strip()
    if not url:
        raise RuntimeError(
            "DATABASE_URL is not configured; export it before starting the service "
            "(see README, section \"Environment\")."
        )
    return create_engine(url, pool_pre_ping=True, future=True)


@lru_cache(maxsize=1)
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False, future=True)


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed."""
    factory = get_sessionmaker()
    session = factory()
    try:
        yield session
    finally:
        session.close()


def reset_engine_cache() -> None:
    """Testing hook: dispose and forget the cached engine."""
    try:
        engine = get_engine()
    except RuntimeError:
        engine = None
    if engine is not None:
        engine.dispose()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
