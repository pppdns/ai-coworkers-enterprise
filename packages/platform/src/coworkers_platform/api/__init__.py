"""The HTTP API role: health, and the chat connector's intake (MS3, R10): each agent's bot,
listened to through the chat interface, and ``POST /<connector>/actions``, which the chat tool
calls when someone clicks an approval button. With ``COWORKERS_CONSOLE_URL`` set, it also serves
the web console at ``/console`` (R16), for platform admins, signed in through the chat tool."""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from coworkers_platform import connectors
from coworkers_platform.api.intake import ChatIntake
from coworkers_platform.chat import SignIn
from coworkers_platform.console import BASE as CONSOLE_PATH
from coworkers_platform.console import create_console
from coworkers_platform.db import create_pool, ping
from coworkers_platform.management import SpecError, list_specs
from coworkers_platform.secrets import SecretsError, SecretsStore
from coworkers_platform.settings import Settings

log = logging.getLogger(__name__)

HEALTH_PATH = "/healthz"


def actions_path(connector: str) -> str:
    """Where a chat connector's approval buttons call back."""
    return f"/{connector}/actions"


def create_app(settings: Settings, enabled: connectors.Enabled) -> FastAPI:
    """``enabled`` holds the enabled connectors' settings (``connectors.load``)."""
    pool = create_pool(settings.database_url.get_secret_value())
    intake: ChatIntake | None = None
    chat = connectors.chat_connector(enabled)

    async def start_intake() -> ChatIntake | None:
        if chat is None or settings.secrets_key is None:
            log.info("no chat connector or no secrets key; no intake")
            return None
        try:
            store = SecretsStore(settings.secrets_key.get_secret_value())
            async with pool.connection() as conn:
                # The same connectors the worker builds servers for, so both agree on what's on.
                credentials = await connectors.ready(conn, store, enabled)
                catalog = connectors.catalog(credentials)
                agents = {
                    s.bot: s for s in list_specs(settings.config_dir, catalog) if s.off is None
                }
                setup = connectors.Setup(settings, catalog)
                adapter = await connectors.load_chat(conn, store, enabled, setup)
        except SpecError, SecretsError:
            log.exception("can't start the chat intake")
            return None
        if adapter is None:
            return None
        accounts = connectors.accounts(enabled, credentials)
        directory = connectors.directory(
            settings.directory, enabled, credentials, accounts, settings.team_file
        )
        found = ChatIntake(pool, settings.config_dir, catalog, adapter, agents, directory=directory)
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

    async def chat_action(request: Request) -> JSONResponse:
        if intake is None:
            return JSONResponse({"error": {"message": "not taking answers yet"}}, status_code=503)
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse({"error": {"message": "not JSON"}}, status_code=400)
        return JSONResponse(await intake.on_action(body if isinstance(body, dict) else {}))

    if chat is not None:
        app.add_api_route(actions_path(chat.name), chat_action, methods=["POST"])

    if settings.console_url and settings.console_key and settings.secrets_key and chat:
        secrets_key = settings.secrets_key.get_secret_value()

        async def load_sign_in() -> SignIn | None:
            async with pool.connection() as conn:
                return await connectors.load_sign_in(conn, SecretsStore(secrets_key), enabled)

        app.mount(CONSOLE_PATH, create_console(settings, pool, load_sign_in, enabled))
    elif settings.console_url:
        log.warning(
            "no web console: it needs a chat connector to sign people in and the stack's"
            " console and secrets keys"
        )

    return app


__all__ = ["HEALTH_PATH", "actions_path", "create_app"]
