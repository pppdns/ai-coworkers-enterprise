"""The HTTP API role. MS0: health only; Mattermost callbacks arrive in MS3."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from foo_platform.db import create_pool, ping
from foo_platform.settings import Settings

HEALTH_PATH = "/healthz"


def create_app(settings: Settings) -> FastAPI:
    pool = create_pool(settings.database_url.get_secret_value())

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        await pool.open(wait=False)
        try:
            yield
        finally:
            await pool.close()

    app = FastAPI(
        title="Foo agent platform",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        # FastAPI traces every request into the global tracer provider. Health checks run every
        # few seconds and would bury real traces in Phoenix.
        telemetry={"exclude": lambda scope: scope.get("path") == HEALTH_PATH},
    )

    @app.get(HEALTH_PATH)
    async def healthz() -> JSONResponse:
        db_ok = await ping(pool)
        return JSONResponse(
            {"status": "ok" if db_ok else "degraded", "db": "ok" if db_ok else "unreachable"},
            status_code=200 if db_ok else 503,
        )

    return app


__all__ = ["HEALTH_PATH", "create_app"]
