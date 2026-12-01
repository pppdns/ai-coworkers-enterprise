"""The platform-agent evals (M27), one test per agent's suite, from ``scripts/eval``: the real
model, the real MCP servers against the stack and the scenario seed, on a throwaway database.
Each suite passes at ``PASS_RATE`` with every canary case passing; the report is printed and
written as JSON to ``COWORKERS_EVAL_OUT`` (a folder) when it's set, for comparing models.

``COWORKERS_EVAL_AGENT`` picks one suite, ``COWORKERS_EVAL_CASE`` the cases whose name contains it, and
``COWORKERS_EVAL_MODEL`` forces one model-list entry on every agent."""

from __future__ import annotations

import dataclasses
import json
import os
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
from pydantic import SecretStr

from coworkers_platform.connectors import BY_NAME, MattermostSettings
from coworkers_platform.evals import EvalEnv, load_suites, run_suite
from coworkers_platform.settings import Settings

pytestmark = [pytest.mark.evals, pytest.mark.asyncio(loop_scope="session")]

ROOT = Path(__file__).parents[4]
SUITES = {
    s.name: s for s in load_suites(ROOT / "agents", os.environ.get("COWORKERS_EVAL_AGENT") or None)
}
ADMIN_PASSWORD = SecretStr("Foo-Admin-2026!")  # the seed's (README)


@pytest_asyncio.fixture(loop_scope="session", scope="session")
async def env(session_db_url: str) -> AsyncIterator[EvalEnv]:
    settings = Settings(
        database_url=SecretStr(session_db_url),
        secrets_key=SecretStr(os.urandom(32).hex()),
        config_dir=ROOT / "agents",
        scenario_dir=ROOT / "scenario-seed",
    )
    # Each tool's URL and admin login; the shared account is the interview seed's (compose).
    tools = {
        "redmine": ("http://localhost:3080", "admin"),
        "gitea": ("http://localhost:3000", "foo-admin"),
        "bookstack": ("http://localhost:6875", "admin@foo.example"),
    }
    account = {
        "account_login": "foo-agents",
        "account_name": "Foo Agents",
        "account_email": "foo-agents@foo.example",
    }
    enabled = {
        name: BY_NAME[name].settings(
            enabled=True,
            url=url,
            admin_login=admin,
            admin_password=ADMIN_PASSWORD,
            email_domain="foo.example",
            **account,
        )
        for name, (url, admin) in tools.items()
    } | {
        "mattermost": MattermostSettings(
            enabled=True,
            url="http://localhost:8065",
            team="foo",
            admin_login="admin",
            admin_password=ADMIN_PASSWORD,
            account_login="foo-agents",
        )
    }
    async with EvalEnv.open(
        settings, enabled, model=os.environ.get("COWORKERS_EVAL_MODEL") or None
    ) as opened:
        yield opened


@pytest.mark.parametrize("suite", sorted(SUITES))
async def test_the_agent_meets_its_bar(env: EvalEnv, suite: str) -> None:
    result = await run_suite(
        env,
        SUITES[suite],
        only=os.environ.get("COWORKERS_EVAL_CASE") or None,
        model=os.environ.get("COWORKERS_EVAL_MODEL") or None,
    )
    print("\n" + result.summary())  # noqa: T201 - the report is the output
    if out := os.environ.get("COWORKERS_EVAL_OUT"):
        path = Path(out) / f"{suite.replace('/', '__')}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(dataclasses.asdict(result) | {"pass_rate": result.pass_rate}, indent=2)
        )
    assert result.passed, result.summary()
