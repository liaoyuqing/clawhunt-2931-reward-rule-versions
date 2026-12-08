"""Clock indirection so the 7-day notice window is testable at exact boundaries."""

from __future__ import annotations

from datetime import datetime, timezone


def get_now() -> datetime:
    """Injectable \"current instant\"; always timezone-aware UTC."""
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    """Normalise naive datetimes to UTC; never silently shift aware ones."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
