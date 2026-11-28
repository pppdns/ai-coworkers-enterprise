"""First-start setup, run as a one-shot service before the api and worker (M41).

It only creates what's missing, so it runs on every start. Parts arrive with their
milestones; MS0 has two: apply migrations, and give the app a Phoenix API key.
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path

import httpx

from foo_platform.db import migrate
from foo_platform.settings import Settings

log = logging.getLogger(__name__)

PHOENIX_KEY_FILE = "phoenix_api_key"


class BootstrapError(Exception):
    pass


async def run(settings: Settings) -> None:
    applied = await migrate(settings.database_url.get_secret_value())
    log.info("migrations applied", extra={"applied": applied})
    ensure_phoenix_key(settings)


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
        raise BootstrapError("FOO_SECRETS_DIR is needed to keep the Phoenix API key")
    key_file = settings.secrets_dir / PHOENIX_KEY_FILE
    with httpx.Client(base_url=settings.phoenix_url, timeout=10) as client:
        _wait_ready(client)
        if settings.phoenix_api_key is not None:
            key = settings.phoenix_api_key.get_secret_value()
            check = client.get("/v1/projects", headers={"authorization": f"Bearer {key}"})
            if check.status_code == 200:
                log.info("Phoenix API key on file works")
                return
            log.warning("Phoenix rejected the key on file; creating a new one")
        if settings.phoenix_admin_secret is None:
            raise BootstrapError("the Phoenix admin secret is needed to create the API key")
        admin = settings.phoenix_admin_secret.get_secret_value()
        resp = client.post(
            "/v1/system/api_keys",
            headers={"authorization": f"Bearer {admin}"},
            json={"data": {"name": "foo-platform", "description": "Traces from the platform app"}},
        )
        if resp.status_code != 201:
            raise BootstrapError(f"Phoenix refused to create the API key: {resp.status_code}")
        _write_secret(key_file, resp.json()["data"]["key"])
        log.info("created the Phoenix API key")


def _write_secret(path: Path, value: str) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)  # a leftover is read-only, so it can't be reopened
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o400)
    with os.fdopen(fd, "w") as f:
        f.write(value)
    tmp.replace(path)


__all__ = ["BootstrapError", "ensure_phoenix_key", "run"]
