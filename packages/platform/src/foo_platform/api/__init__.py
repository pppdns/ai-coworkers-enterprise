"""The HTTP API role: health, and Mattermost (MS3): each agent bot's WebSocket intake, and the
callback Mattermost calls when someone clicks an approval button."""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from foo_platform.api.mattermost import MattermostIntake
from foo_platform.chat import ACTIONS_KEY_SECRET, load_mattermost
from foo_platform.db import create_pool, ping
from foo_platform.management import SpecError, list_specs
from foo_platform.secrets import SecretsError, SecretsStore
from foo_platform.settings import Settings

log = logging.getLogger(__name__)

HEALTH_PATH = "/healthz"
ACTIONS_PATH = "/mattermost/actions"


def create_app(settings: Settings) -> FastAPI:
    pool = create_pool(settings.database_url.get_secret_value())
    intake: MattermostIntake | None = None

    async def start_intake() -> MattermostIntake | None:
        if not settings.mattermost_url or settings.secrets_key is None:
            log.info("no Mattermost or no secrets key; no intake")
            return None
        try:
            agents = {s.bot: s for s in list_specs(settings.config_dir)}
            store = SecretsStore(settings.secrets_key.get_secret_value())
            async with pool.connection() as conn:
                chat = await load_mattermost(conn, store, settings)
                key = await store.get(conn, ACTIONS_KEY_SECRET, kind="secret")
        except SpecError, SecretsError:
            log.exception("can't start the Mattermost intake")
            return None
        if chat is None:
            return None
        found = MattermostIntake(pool, settings, chat, agents, key)
        found.start()
        return found

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        nonlocal intake
        await pool.open(wait=False)
        intake = await start_intake()
        try:
            yield
        finally:
            if intake is not None:
                await intake.stop()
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

    @app.post(ACTIONS_PATH)
    async def mattermost_action(request: Request) -> JSONResponse:
        if intake is None:
            return JSONResponse({"ephemeral_text": "The platform isn't taking answers yet."})
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse({"error": {"message": "not JSON"}}, status_code=400)
        return JSONResponse(await intake.on_action(body if isinstance(body, dict) else {}))

    return app


__all__ = ["ACTIONS_PATH", "HEALTH_PATH", "create_app"]
