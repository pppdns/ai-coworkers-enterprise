"""The HTTP API role: health, and Mattermost (MS3): each agent bot's WebSocket intake, and the
callback Mattermost calls when someone clicks an approval button. Also stable links to the
scenario seed's threads, for trying the agents (README)."""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI, Path, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from coworkers_platform import connectors
from coworkers_platform.api.mattermost import MattermostIntake
from coworkers_platform.bootstrap.scenarios import thread_post
from coworkers_platform.chat import ACTIONS_KEY_SECRET
from coworkers_platform.db import create_pool, ping
from coworkers_platform.management import SpecError, list_specs
from coworkers_platform.secrets import SecretsError, SecretsStore
from coworkers_platform.settings import Settings

log = logging.getLogger(__name__)

HEALTH_PATH = "/healthz"
ACTIONS_PATH = "/mattermost/actions"
TRY_PATH = "/try/{scenario}"


def create_app(settings: Settings, enabled: connectors.Enabled) -> FastAPI:
    """``enabled`` holds the enabled connectors' settings (``connectors.load``)."""
    pool = create_pool(settings.database_url.get_secret_value())
    intake: MattermostIntake | None = None
    mattermost = enabled.get("mattermost")
    assert mattermost is None or isinstance(mattermost, connectors.MattermostSettings)

    async def start_intake() -> MattermostIntake | None:
        if mattermost is None or settings.secrets_key is None:
            log.info("no Mattermost or no secrets key; no intake")
            return None
        try:
            store = SecretsStore(settings.secrets_key.get_secret_value())
            async with pool.connection() as conn:
                # The same connectors the worker builds servers for, so both agree on what's on.
                catalog = connectors.catalog(await connectors.ready(conn, store, enabled))
                agents = {
                    s.bot: s for s in list_specs(settings.config_dir, catalog) if s.off is None
                }
                setup = connectors.Setup(settings, catalog)
                chat = await connectors.load_mattermost(conn, store, mattermost, setup)
                key = await store.get(conn, ACTIONS_KEY_SECRET, kind="secret")
        except SpecError, SecretsError:
            log.exception("can't start the Mattermost intake")
            return None
        found = MattermostIntake(pool, settings, catalog, mattermost.base_url, chat, agents, key)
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
        title="Agent platform",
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

    @app.get(TRY_PATH)
    async def try_scenario(
        scenario: Annotated[str, Path(pattern=r"^UC\d+-\d+$")],
    ) -> Response:
        """A scenario's thread in Mattermost. Its post IDs differ on every fresh stack, so the
        README links here; Mattermost still checks that the reader may see the thread."""
        async with pool.connection() as conn:
            post = await thread_post(conn, scenario)
        if post is None or mattermost is None or not mattermost.public_url:
            return JSONResponse({"error": f"no thread for {scenario}"}, status_code=404)
        base = mattermost.public_url.rstrip("/")
        return RedirectResponse(f"{base}/{mattermost.team}/pl/{post}", status_code=302)

    return app


__all__ = ["ACTIONS_PATH", "HEALTH_PATH", "TRY_PATH", "create_app"]
