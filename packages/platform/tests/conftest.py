"""Throwaway databases for tests marked ``db`` (layer checks, run by ``scripts/test-layer runs``),
and the seeded Redmine for tests marked ``redmine`` (``scripts/test-layer mcp-redmine``).

The migrations are applied once into a template database; each test gets its own copy, owned
by the platform's role, and it's dropped afterwards. Without ``COWORKERS_TEST_ADMIN_DATABASE_URL``
(an admin on the shared server) and ``COWORKERS_TEST_DATABASE_URL`` (the platform's role), the
``db`` tests are skipped, so the module checks stay offline (M36); without
``COWORKERS_TEST_REDMINE_URL`` and ``COWORKERS_TEST_REDMINE_API_KEY`` (an admin's), the ``redmine`` ones;
without ``COWORKERS_TEST_LIVE_MODELS=1``, the ``live`` ones, which call a real model and cost money;
without ``COWORKERS_TEST_MATTERMOST_URL`` (and the database and Redmine), the ``mattermost`` ones,
the end-to-end tests against the real Mattermost; without ``COWORKERS_TEST_EVALS=1`` (and the
database), the ``evals``, which call a real model and cost money (``scripts/eval``); without
``COWORKERS_TEST_GITEA_TOKEN`` and ``COWORKERS_TEST_MM_ADMIN_TOKEN`` (and Redmine), the
``identity`` ones, against every seeded tool (``scripts/test-layer identity``).
"""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import Iterator
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest

ADMIN_URL = os.environ.get("COWORKERS_TEST_ADMIN_DATABASE_URL")
APP_URL = os.environ.get("COWORKERS_TEST_DATABASE_URL")
REDMINE_URL = os.environ.get("COWORKERS_TEST_REDMINE_URL")
REDMINE_KEY = os.environ.get("COWORKERS_TEST_REDMINE_API_KEY")
LIVE_MODELS = os.environ.get("COWORKERS_TEST_LIVE_MODELS") == "1"
MATTERMOST_URL = os.environ.get("COWORKERS_TEST_MATTERMOST_URL")
EVALS = os.environ.get("COWORKERS_TEST_EVALS") == "1"
SEED_TOOLS = all(
    os.environ.get(f"COWORKERS_TEST_{name}")
    for name in ("REDMINE_API_KEY", "GITEA_TOKEN", "BOOKSTACK_TOKEN", "MM_ADMIN_TOKEN")
)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    no_db = pytest.mark.skip(reason="needs a database: run scripts/test-layer runs")
    no_redmine = pytest.mark.skip(reason="needs Redmine: run scripts/test-layer mcp-redmine")
    no_live = pytest.mark.skip(reason="calls a real model, paid: run scripts/test-layer model")
    no_mattermost = pytest.mark.skip(reason="needs the stack: run scripts/test-layer mattermost")
    for item in items:
        # Markers, not keywords: a keyword also matches a folder's name, so tests/db/ would skip.
        if item.get_closest_marker("db") and not (ADMIN_URL and APP_URL):
            item.add_marker(no_db)
        if item.get_closest_marker("redmine") and not (REDMINE_URL and REDMINE_KEY):
            item.add_marker(no_redmine)
        if item.get_closest_marker("live") and not LIVE_MODELS:
            item.add_marker(no_live)
        e2e_ready = MATTERMOST_URL and REDMINE_URL and REDMINE_KEY and ADMIN_URL and APP_URL
        if item.get_closest_marker("mattermost") and not e2e_ready:
            item.add_marker(no_mattermost)
        if item.get_closest_marker("identity") and not SEED_TOOLS:
            item.add_marker(
                pytest.mark.skip(reason="needs every tool: scripts/test-layer identity")
            )
        if item.get_closest_marker("evals") and not (EVALS and ADMIN_URL and APP_URL):
            item.add_marker(pytest.mark.skip(reason="calls a real model, paid: run scripts/eval"))


def _with_db(url: str, name: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path=f"/{name}"))


def _admin(sql: str) -> None:
    assert ADMIN_URL
    with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
        conn.execute(sql.encode())


def _app_role() -> str:
    assert APP_URL
    return urlsplit(APP_URL).username or "coworkers_platform"


@pytest.fixture(scope="session")
def _template_db() -> Iterator[str]:
    from coworkers_platform.db import migrate

    assert APP_URL
    name = f"coworkers_platform_test_tpl_{os.getpid()}"
    _admin(f"DROP DATABASE IF EXISTS {name}")
    _admin(f"CREATE DATABASE {name} OWNER {_app_role()}")
    try:
        asyncio.run(migrate(_with_db(APP_URL, name)))
        yield name
    finally:
        _admin(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


@pytest.fixture
def db_url(_template_db: str) -> Iterator[str]:
    """A migrated database of this test's own, as the platform's role."""
    assert APP_URL
    name = f"coworkers_platform_test_{uuid.uuid4().hex[:12]}"
    _admin(f"CREATE DATABASE {name} TEMPLATE {_template_db} OWNER {_app_role()}")
    try:
        yield _with_db(APP_URL, name)
    finally:
        _admin(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


@pytest.fixture(scope="session")
def session_db_url(_template_db: str) -> Iterator[str]:
    """Like ``db_url``, for a whole session: the end-to-end tests share one platform."""
    assert APP_URL
    name = f"coworkers_platform_e2e_{uuid.uuid4().hex[:12]}"
    _admin(f"CREATE DATABASE {name} TEMPLATE {_template_db} OWNER {_app_role()}")
    try:
        yield _with_db(APP_URL, name)
    finally:
        _admin(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
