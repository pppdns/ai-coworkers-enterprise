"""First-start setup, run as a one-shot service before the api and worker (M41).

It only creates what's missing, so it runs on every start. Parts arrive with their
milestones. MS0's: apply migrations, give the app a Phoenix API key, and let people sign in
to Phoenix with the documented password without a forced change. MS2's: the shared Redmine
agent account and its API key in the secrets store (``redmine``). MS3's: each agent's
Mattermost bot and its token, and the key that signs approval buttons (``mattermost``).
MS4's: the shared Gitea and BookStack agent accounts and their tokens (``gitea``,
``bookstack``), and the scenario seed (``scenarios``, D19).
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path

import httpx

from coworkers_platform.bootstrap.bookstack import BookStackSetupError, ensure_bookstack_account
from coworkers_platform.bootstrap.gitea import GiteaSetupError, ensure_gitea_account
from coworkers_platform.bootstrap.mattermost import MattermostSetupError, ensure_mattermost_bots
from coworkers_platform.bootstrap.redmine import RedmineSetupError, ensure_redmine_account
from coworkers_platform.bootstrap.scenarios import (
    ScenarioError,
    ensure_scenarios,
    ledger,
    load_scenarios,
    render,
)
from coworkers_platform.db import migrate
from coworkers_platform.settings import Settings
from coworkers_platform.telemetry import register_secrets

log = logging.getLogger(__name__)

PHOENIX_KEY_FILE = "phoenix_api_key"


class BootstrapError(Exception):
    pass


async def run(settings: Settings) -> None:
    applied = await migrate(settings.database_url.get_secret_value())
    log.info("migrations applied", extra={"applied": applied})
    ensure_phoenix_key(settings)
    ensure_phoenix_admin_login(settings)
    try:
        await ensure_redmine_account(settings)
    except RedmineSetupError, httpx.HTTPError:
        # Not a reason to keep the platform down: the worker starts without the Redmine server,
        # and runs that need its tools fail with a clear reason until the next start fixes it.
        log.exception("couldn't set up the Redmine credential; the worker runs without Redmine")
    try:
        await ensure_gitea_account(settings)
    except GiteaSetupError, httpx.HTTPError:
        log.exception("couldn't set up the Gitea credential; the worker runs without Gitea")
    try:
        await ensure_bookstack_account(settings)
    except BookStackSetupError, httpx.HTTPError:
        log.exception("couldn't set up the BookStack credential; the worker runs without it")
    try:
        await ensure_mattermost_bots(settings)
    except MattermostSetupError, httpx.HTTPError:
        # The same: the platform starts, and agents whose bot isn't set up aren't reachable.
        log.exception("couldn't set up the Mattermost bots; agents without one aren't reachable")
    try:
        await ensure_scenarios(settings)
    except ScenarioError, httpx.HTTPError:
        # The platform works without it; only the demo and evals need it.
        log.exception("couldn't write the whole scenario seed; the demo and evals need it")


def _wait_ready(client: httpx.Client, timeout: float = 120.0) -> None:
    deadline = time.monotonic() + timeout
    while True:
        try:
            if client.get("/healthz").status_code == 200:
                return
        except httpx.TransportError:
            pass
        if time.monotonic() > deadline:
            raise BootstrapError("Phoenix didn't become ready")
        time.sleep(2)


def ensure_phoenix_key(settings: Settings) -> None:
    """Create a Phoenix system API key for the app unless a working one is on file.

    The admin secret is used only here; the api and worker get the key alone
    (docs/decisions/tracing-ui.md). A key on file that Phoenix rejects, for example after
    Phoenix's data was reset, is replaced.
    """
    if not settings.phoenix_url:
        log.info("no Phoenix configured; skipping its API key")
        return
    if settings.secrets_dir is None:
        raise BootstrapError("COWORKERS_SECRETS_DIR is needed to keep the Phoenix API key")
    key_file = settings.secrets_dir / PHOENIX_KEY_FILE
    with httpx.Client(base_url=settings.phoenix_url, timeout=10) as client:
        _wait_ready(client)
        if settings.phoenix_api_key is not None:
            key = settings.phoenix_api_key.get_secret_value()
            check = client.get("/v1/projects", headers={"authorization": f"Bearer {key}"})
            if check.status_code == 200:
                log.info("Phoenix API key on file works")
                return
            if check.status_code not in (401, 403):
                # Not a verdict on the key: don't mint another one on a hiccup.
                raise BootstrapError(f"Phoenix couldn't check the API key: {check.status_code}")
            log.warning("Phoenix rejected the key on file; creating a new one")
        if settings.phoenix_admin_secret is None:
            raise BootstrapError("the Phoenix admin secret is needed to create the API key")
        admin = settings.phoenix_admin_secret.get_secret_value()
        resp = client.post(
            "/v1/system/api_keys",
            headers={"authorization": f"Bearer {admin}"},
            json={
                "data": {
                    "name": "coworkers-platform",
                    "description": "Traces from the platform app",
                }
            },
        )
        if resp.status_code != 201:
            raise BootstrapError(f"Phoenix refused to create the API key: {resp.status_code}")
        key = resp.json()["data"]["key"]
        register_secrets([(key, "api_key")])  # masked if anything ever logs it
        _write_secret(key_file, key)
        log.info("created the Phoenix API key")


_PATCH_VIEWER = (
    "mutation($p: String!) {"
    " patchViewer(input: {currentPassword: $p, newPassword: $p}) { __typename } }"
)


def ensure_phoenix_admin_login(settings: Settings) -> None:
    """Clear the forced password change on Phoenix's built-in admin.

    Phoenix makes every new local user change their password at first sign-in, a preset one
    included (``PHOENIX_DEFAULT_ADMIN_INITIAL_PASSWORD``). Its browser form refuses the same
    password, but the server doesn't, so re-setting it keeps the documented dev login working
    after every reset (D18). Best effort: on failure people get Phoenix's own change form.
    """
    if not (settings.phoenix_url and settings.phoenix_admin_password):
        return
    password = settings.phoenix_admin_password.get_secret_value()
    with httpx.Client(base_url=settings.phoenix_url, timeout=10) as client:
        login = client.post("/auth/login", json={"email": "admin@localhost", "password": password})
        if login.status_code != 204:
            log.warning("can't sign in to Phoenix as admin; its password was changed by hand?")
            return
        me = client.get("/v1/user")
        if me.status_code == 200 and not me.json()["data"].get("password_needs_reset", True):
            log.info("Phoenix admin sign-in needs no password change")
            return
        resp = client.post("/graphql", json={"query": _PATCH_VIEWER, "variables": {"p": password}})
        if resp.status_code != 200 or "errors" in resp.json():
            log.warning("couldn't clear Phoenix's forced password change")
            return
        log.info("cleared Phoenix's forced password change for the admin")


def _write_secret(path: Path, value: str) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)  # a leftover is read-only, so it can't be reopened
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o400)
    with os.fdopen(fd, "w") as f:
        f.write(value)
    tmp.replace(path)


__all__ = [
    "BookStackSetupError",
    "BootstrapError",
    "GiteaSetupError",
    "MattermostSetupError",
    "RedmineSetupError",
    "ScenarioError",
    "ensure_bookstack_account",
    "ensure_gitea_account",
    "ensure_mattermost_bots",
    "ensure_phoenix_admin_login",
    "ensure_phoenix_key",
    "ensure_redmine_account",
    "ensure_scenarios",
    "ledger",
    "load_scenarios",
    "render",
    "run",
]
