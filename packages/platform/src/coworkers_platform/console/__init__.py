"""The web console (R16, F13, D41): runs, approvals, agents and connectors in a browser, for
platform admins only (``COWORKERS_PLATFORM_ADMINS``). The api role mounts it at ``/console``
when ``COWORKERS_CONSOLE_URL`` is set.

- **Sign-in** is the chat connector's (``chat.SignIn``): a person is their chat login (D38). The
  session is a signed cookie (``session``); anyone not an admin is refused at sign-in and on every
  request, so removing an admin takes effect at once.
- **Run data** is read through ``rundata``, filtered by the reader (M13): the run list is
  metadata only, and opening another person's run writes ``run_viewed`` (``via: console``).
- **Agents, connectors and policy** (R16b, ``inventory``): read-only, as the api and the worker
  resolve them; no credential reaches a page (D13).
- **Read-only:** approvals are answered in chat, by the requester (S13).
- **Pages** are server-rendered Jinja2 templates, with htmx for partial reloads. htmx is
  vendored in ``static/``: htmx.org 2.0.11 from npm (``dist/htmx.min.js``, sha256
  ``d6fdc75f204e6bdefa99b69bf1e6d4ac69b8a364f77929f45c13476b4000f717``), 0BSD
  (``static/htmx.LICENSE``). Bump it on purpose, as a pinned dependency.
"""

from __future__ import annotations

import logging
import secrets as random
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from psycopg_pool import AsyncConnectionPool

from coworkers_platform import connectors
from coworkers_platform.chat import ChatUnavailable, SignIn, callback_url
from coworkers_platform.console import inventory
from coworkers_platform.console.session import (
    SESSION_COOKIE,
    SESSION_SECONDS,
    STATE_COOKIE,
    STATE_SECONDS,
    seal,
    unseal,
)
from coworkers_platform.management import SpecError
from coworkers_platform.rundata import STATUSES, audit_view, list_runs
from coworkers_platform.secrets import SecretsError, SecretsStore
from coworkers_platform.settings import Settings

log = logging.getLogger(__name__)

HERE = Path(__file__).parent
BASE = "/console"  # where the api mounts it
PAGE_SIZE = 50
HEADERS = {
    # Only the console's own files: no inline script or style, no framing, no other origins.
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:;"
        " form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    ),
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",  # run IDs stay out of other sites' logs
    "Cache-Control": "no-store",
}

LoadSignIn = Callable[[], Awaitable[SignIn | None]]


class _SignInFirst(Exception):
    """No valid session: go and sign in."""


class _NotAdmin(Exception):
    """Signed in, but not a platform admin."""


def create_console(
    settings: Settings,
    pool: AsyncConnectionPool,
    load_sign_in: LoadSignIn,
    enabled: connectors.Enabled,
) -> FastAPI:
    """The console as an app to mount at ``/console``. ``load_sign_in`` gives the chat
    connector's sign-in, or ``None`` until the bootstrap has made what it needs. It's loaded for
    each sign-in, never kept: the bootstrap may register the app again or give it a new secret
    while the api runs. ``enabled`` holds the enabled connectors' settings."""
    assert settings.console_url is not None and settings.console_key is not None
    key = settings.console_key.get_secret_value()
    redirect_uri = callback_url(settings.console_url)
    secure = settings.console_url.startswith("https://")
    templates = Jinja2Templates(directory=HERE / "templates")

    async def ready() -> set[str]:
        """The connectors that are set up; none when the secrets store can't be read, as the
        api's intake treats it."""
        if settings.secrets_key is None:
            return set()
        try:
            store = SecretsStore(settings.secrets_key.get_secret_value())
            async with pool.connection() as conn:
                return await inventory.ready(conn, store, enabled)
        except SecretsError:
            log.exception("can't read the secrets store for the console")
            return set()

    def admin(request: Request) -> str:
        login = unseal(key, "session", request.cookies.get(SESSION_COOKIE))
        if login is None:
            raise _SignInFirst
        if login not in settings.platform_admins:
            raise _NotAdmin
        return login

    def page(
        request: Request, name: str, context: dict[str, Any], status_code: int = 200
    ) -> HTMLResponse:
        return templates.TemplateResponse(
            request, name, {"base": BASE, **context}, status_code=status_code
        )

    def message(
        request: Request, title: str, text: str, status_code: int, *, again: bool = False
    ) -> HTMLResponse:
        context = {"title": title, "text": text, "again": again}
        return page(request, "message.html", context, status_code)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def security_headers(request: Request, call_next: Any) -> Response:
        response = await call_next(request)
        for name, value in HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    @app.exception_handler(_SignInFirst)
    async def sign_in_first(request: Request, _: _SignInFirst) -> Response:
        if request.headers.get("HX-Request"):  # htmx follows this instead of swapping a page in
            return Response(status_code=204, headers={"HX-Redirect": f"{BASE}/sign-in"})
        return RedirectResponse(f"{BASE}/sign-in", status_code=303)

    @app.exception_handler(_NotAdmin)
    async def not_admin(request: Request, _: _NotAdmin) -> Response:
        return message(
            request, "Not for you", "The console is for platform admins only.", status_code=403
        )

    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

    @app.get("/sign-in")
    async def start_sign_in(request: Request) -> Response:
        found_sign_in = await load_sign_in()
        if found_sign_in is None:
            return message(
                request,
                "Sign-in isn't ready",
                "The chat tool's sign-in isn't set up yet: the platform's bootstrap makes it.",
                status_code=503,
            )
        state = random.token_urlsafe(24)
        response = RedirectResponse(
            found_sign_in.authorize_url(state, redirect_uri), status_code=303
        )
        response.set_cookie(
            STATE_COOKIE,
            seal(key, "state", state, STATE_SECONDS),
            max_age=STATE_SECONDS,
            path=BASE,
            httponly=True,
            secure=secure,
            samesite="lax",  # sent on the chat tool's redirect back, a top-level GET
        )
        return response

    @app.get("/auth/callback")
    async def finish_sign_in(request: Request, code: str = "", state: str = "") -> Response:
        expected = unseal(key, "state", request.cookies.get(STATE_COOKIE))
        if not code or not state or expected is None or not random.compare_digest(state, expected):
            return message(
                request,
                "Sign-in failed",
                "The sign-in didn't match one this browser started.",
                status_code=400,
                again=True,
            )
        found_sign_in = await load_sign_in()
        if found_sign_in is None:
            return message(request, "Sign-in isn't ready", "Try again later.", status_code=503)
        try:
            login = await found_sign_in.login(code, redirect_uri)
        except ChatUnavailable:
            log.exception("the chat tool didn't answer a console sign-in")
            return message(
                request, "Sign-in failed", "The chat tool didn't answer.", 503, again=True
            )
        if login is None:
            log.warning("console sign-in refused by the chat tool")
            return message(request, "Sign-in failed", "The chat tool refused it.", 403, again=True)
        if login not in settings.platform_admins:
            log.warning("console sign-in by someone not a platform admin", extra={"login": login})
            response: Response = message(
                request, "Not for you", "The console is for platform admins only.", 403
            )
        else:
            log.info("console sign-in", extra={"login": login})
            response = RedirectResponse(f"{BASE}/", status_code=303)
            response.set_cookie(
                SESSION_COOKIE,
                seal(key, "session", login, SESSION_SECONDS),
                max_age=SESSION_SECONDS,
                path=BASE,
                httponly=True,
                secure=secure,
                samesite="lax",
            )
        response.delete_cookie(STATE_COOKIE, path=BASE)
        return response

    @app.post("/sign-out")
    async def sign_out() -> Response:
        response = RedirectResponse(f"{BASE}/signed-out", status_code=303)
        response.delete_cookie(SESSION_COOKIE, path=BASE)
        return response

    @app.get("/signed-out")
    async def signed_out(request: Request) -> Response:
        return page(request, "signed_out.html", {})

    @app.get("/")
    async def runs(
        request: Request,
        reader: str = Depends(admin),
        status: str = "",
        agent: str = "",
        team: str = "",
        requester: str = "",
        before: str = "",
    ) -> Response:
        filters = {"status": status, "agent": agent, "team": team, "requester": requester}
        try:
            cursor = uuid.UUID(before) if before else None
        except ValueError:
            cursor = None
        async with pool.connection() as conn:
            rows = await list_runs(
                conn,
                reader,
                settings.platform_admins,
                status=status if status in STATUSES else None,
                agent=agent.strip() or None,
                team=team.strip() or None,
                requester=requester.strip() or None,
                before=cursor,
                limit=PAGE_SIZE,
            )
        query = urlencode({k: v for k, v in filters.items() if v})
        older = (
            f"{BASE}/?{urlencode({**{k: v for k, v in filters.items() if v}, 'before': rows[-1].id})}"
            if len(rows) == PAGE_SIZE
            else None
        )
        context = {
            "reader": reader,
            "runs": rows,
            "filters": filters,
            "statuses": STATUSES,
            "refresh": f"{BASE}/?{query}",
            "older": older,
            "paged": cursor is not None,
            "nav": "runs",
        }
        # htmx asks for the table alone (a filter changed, or the refresh); restoring a page from
        # history (Back) it asks with HX-Request too, but needs the whole page.
        partial = request.headers.get("HX-Request") and not request.headers.get(
            "HX-History-Restore-Request"
        )
        name = "_runs_table.html" if partial else "runs.html"
        return page(request, name, context)

    @app.get("/runs/{run_id}")
    async def run(request: Request, run_id: str, reader: str = Depends(admin)) -> Response:
        try:
            parsed = uuid.UUID(run_id)
        except ValueError:
            parsed = None
        view = None
        if parsed is not None:
            async with pool.connection() as conn:
                view = await audit_view(
                    conn, parsed, reader, settings.platform_admins, via="console"
                )
        if view is None:
            return message(request, "No such run", "There's no run with that ID.", 404)
        return page(request, "run.html", {"reader": reader, "view": view, "nav": "runs"})

    @app.get("/agents")
    async def agents(request: Request, reader: str = Depends(admin)) -> Response:
        context: dict[str, Any] = {"reader": reader, "nav": "agents", "agents": [], "error": None}
        try:
            context["agents"] = inventory.agents(settings.config_dir, await ready())
        except SpecError as e:
            context["error"] = str(e)
        return page(request, "agents.html", context)

    @app.get("/connectors")
    async def connector_list(request: Request, reader: str = Depends(admin)) -> Response:
        ready_connectors = await ready()
        async with pool.connection() as conn:
            rows = await inventory.connector_rows(conn, enabled, ready_connectors)
        context = {"reader": reader, "nav": "connectors", "connectors": rows}
        return page(request, "connectors.html", context)

    @app.get("/policy")
    async def policy(request: Request, reader: str = Depends(admin)) -> Response:
        context = {
            "reader": reader,
            "nav": "policy",
            "policies": inventory.policies(settings.config_dir),
        }
        return page(request, "policy.html", context)

    return app


__all__ = ["BASE", "create_console"]
