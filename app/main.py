"""ASGI entrypoint: uvicorn app.main:app --reload"""

from __future__ import annotations

from fastapi import FastAPI
from sqlalchemy import text

from . import __version__
from .config import get_settings
from .db import get_engine
from .routers import admin, public


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=(
            "Referral reward rule versioning: JSON-Schema-validated rules, "
            "a seven-day notice period before a version becomes effective, "
            "immutable published versions, and unauthenticated public reads."
        ),
    )
    application.include_router(admin.router)
    application.include_router(public.router)

    @application.get("/healthz", tags=["ops"])
    def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @application.get("/readyz", tags=["ops"])
    def readyz() -> dict[str, str]:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ready"}

    return application


app = create_app()
