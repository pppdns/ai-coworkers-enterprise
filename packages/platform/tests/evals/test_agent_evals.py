"""The platform-agent evals (M27), one test per agent's suite, from ``scripts/eval``: the real
model, the real MCP servers against the development seed's tools (``scripts/seed up``), on a
throwaway database.
Each suite passes at ``PASS_RATE`` with every canary case passing; the report is printed and
written as JSON to ``COWORKERS_EVAL_OUT`` (a folder) when it's set, for comparing models.

``COWORKERS_EVAL_AGENT`` picks one suite, ``COWORKERS_EVAL_CASE`` the cases whose name contains it,
``COWORKERS_EVAL_MODEL`` forces one model-list entry on every agent, and ``COWORKERS_EVAL_SWAP``
(``docs=wikijs,…``) runs with another seeded tool of a type in place of its primary one (R13).

A schedule's case acts as its agent's bot (D40), with the groups ``dev/platform.env`` gives it
(``BOT_GROUPS``) and the account the dev stack's bootstrap made: this database records none, and
making them here would leave the stack's bootstrap refusing accounts it didn't make. So
``scripts/up`` must have run with those settings first."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import os
from collections.abc import AsyncIterator
from pathlib import Path

import psycopg
import pytest
import pytest_asyncio
from pydantic import SecretStr

from coworkers_devseed import admins as admins_
from coworkers_devseed import content, stack, structure
from coworkers_devseed.writers import redmine as seed_redmine
from coworkers_platform.chat import ThreadPost
from coworkers_platform.connectors import BY_NAME
from coworkers_platform.connectors.mattermost import MattermostSettings
from coworkers_platform.evals import EvalEnv, EvalError, Suite, load_suites, run_suite
from coworkers_platform.evals.hooks import WINDOW, Undo, UndoError
from coworkers_platform.settings import Settings

pytestmark = [pytest.mark.evals, pytest.mark.asyncio(loop_scope="session")]

ROOT = Path(__file__).parents[4]
SEED = structure.load(ROOT / "dev" / "seed")
ADMIN_PASSWORD = SecretStr(stack.ADMIN_PASSWORD)


def _tools() -> dict[str, str]:
    """The connector each type runs on: the primary tools, with COWORKERS_EVAL_SWAP's."""
    tools = dict(content.TOOL_OF_TYPE)
    for pair in filter(None, os.environ.get("COWORKERS_EVAL_SWAP", "").split(",")):
        kind, _, name = pair.partition("=")
        if kind == "chat":  # the chat connector also carries the evals' threads
            raise EvalError(f"--swap {pair}: evals run on the seed's chat tool only")
        if name not in stack.TOOLS or stack.TOOLS[name].kind != kind:
            raise EvalError(f"--swap {pair}: no seeded {kind} tool {name!r}")
        tools[kind] = name
    return tools


TOOLS = _tools()
# The dev stack's settings, for the bots' groups (BOT_GROUPS).
DEV_ENV = dict(
    line.split("=", 1)
    for line in (ROOT / "dev" / "platform.env").read_text().splitlines()
    if line and not line.startswith("#")
)


def _bot_groups(name: str) -> dict[str, list[str]]:
    return json.loads(DEV_ENV.get(f"COWORKERS_{name.upper()}__BOT_GROUPS", "{}"))


async def _stack_bots() -> dict[str, dict[str, str]]:
    """Connector → bot → the account the dev stack's bootstrap made, for the bots of the suites'
    schedule cases; an ``EvalError`` names one it hasn't made."""
    async with await psycopg.AsyncConnection.connect(
        os.environ["COWORKERS_TEST_DATABASE_URL"]
    ) as c:
        cur = await c.execute("SELECT connector, bot, account FROM bot_accounts")
        rows = await cur.fetchall()
    made: dict[str, dict[str, str]] = {}
    for connector, bot, account in rows:
        made.setdefault(connector, {})[bot] = account
    for suite in SUITES.values():
        if not any(case.schedule for case in suite.cases):
            continue
        bot = suite.agent.bot
        for name in sorted(TOOLS.values()):
            if bot in _bot_groups(name) and bot not in made.get(name, {}):
                raise EvalError(
                    f"{suite.name}: the dev stack has no account for {bot} in {name}; "
                    "run scripts/up, whose bootstrap makes it (BOT_GROUPS)"
                )
    return made


SUITES = {
    s.name: s
    for s in load_suites(
        ROOT / "agents", os.environ.get("COWORKERS_EVAL_AGENT") or None, enabled=TOOLS.values()
    )
}


class SeedData:
    """The development seed's threads and links, as its tools show them: the data the cases
    run on, from outside the product (D34). The seed's tools must hold this week's content
    (``scripts/seed up``), or dates and links won't match."""

    def __init__(self) -> None:
        self.content = content.load(ROOT / "dev" / "seed", SEED.org)
        self.urls = {name: tool.url for name, tool in stack.TOOLS.items()}
        self.threads = {t.key: t for f in self.content.chat for t in f.threads}

    def thread(self, key: str) -> list[ThreadPost]:
        return [ThreadPost(p.by, self.render(p.text), False) for p in self.threads[key].posts]

    def render(self, text: str) -> str:
        return self.content.render(text, "chat", self.urls)


def _overrides(kind: str) -> dict[str, str]:
    """The seed's people whose account in this tool type has another email than their chat
    one, so only an ACCOUNTS override finds it (D38), as docker-compose.yml sets."""
    return {
        p.login: p.login_in(kind)
        for p in SEED.people
        if kind not in p.no_access and p.email_in(kind) != p.email
    }


async def _unlink(u: Undo) -> bool:
    """A link between the seed's tickets, taken back with its journal entries and "updated"
    times, which the tracker's API can't restore (R14)."""
    if not (isinstance(u.result, dict) and "relation_id" in u.result):
        return False
    since = (u.entry.created_at - WINDOW).isoformat()
    try:
        return await asyncio.to_thread(seed_redmine.unlink, int(u.result["relation_id"]), since)
    except stack.StackError as e:
        raise UndoError(str(e)) from e


@pytest_asyncio.fixture(loop_scope="session", scope="session")
async def env(session_db_url: str) -> AsyncIterator[EvalEnv]:
    # Teams from Redmine's groups, as dev/platform.env says (D33), while Redmine runs; else
    # the seed's team file.
    settings = Settings(
        database_url=SecretStr(session_db_url),
        secrets_key=SecretStr(os.urandom(32).hex()),
        config_dir=ROOT / "agents",
        team_file=ROOT / "dev" / "team-file.yaml",
        directory="redmine" if "redmine" in TOOLS.values() else None,
    )
    # The seed's tools and their admin; the shared account and the rest as dev/platform.env
    # names them.
    account = {"account_email": f"coworkers@{SEED.domain}"}
    extra = {"wikijs": {"public_group": "Staff"}}
    enabled = {
        name: BY_NAME[name].settings(
            enabled=True,
            url=stack.TOOLS[name].url,
            admin_login=admins_.admin_login(stack.TOOLS[name], SEED.domain),
            admin_password=ADMIN_PASSWORD,
            accounts=_overrides(stack.TOOLS[name].kind),
            bot_groups=_bot_groups(name),
            **account,
            **extra.get(name, {}),
        )
        for name in TOOLS.values()
        if name != "mattermost"
    } | {
        "mattermost": MattermostSettings(
            enabled=True,
            url=stack.TOOLS["mattermost"].url,
            team=SEED.org,
            admin_login=stack.ADMIN_LOGIN,
            admin_password=ADMIN_PASSWORD,
        )
    }
    made = await _stack_bots()

    async def stack_bots(connector: str) -> dict[str, str]:
        return made.get(connector, {})

    async with EvalEnv.open(
        settings,
        enabled,
        SeedData(),
        model=os.environ.get("COWORKERS_EVAL_MODEL") or None,
        undo={"redmine.link_issues": _unlink},
        made=stack_bots,
    ) as opened:
        yield opened


SWAPPED = set(TOOLS.values()) - set(content.TOOL_OF_TYPE.values())


def _runnable(suite: Suite) -> Suite:
    """Without a schedule's cases whose agent uses a tool swapped in: the stack made its bots'
    accounts only in its enabled tools, so the bot would have none there (D40)."""
    if not {t.partition(".")[0] for t in suite.agent.tools} & SWAPPED:
        return suite
    return dataclasses.replace(suite, cases=[c for c in suite.cases if not c.schedule])


@pytest.mark.parametrize("suite", sorted(SUITES))
async def test_the_agent_meets_its_bar(env: EvalEnv, suite: str) -> None:
    only = os.environ.get("COWORKERS_EVAL_CASE") or None
    runnable = _runnable(SUITES[suite])
    if not any(only is None or only in c.name for c in runnable.cases):
        # An agent in several teams, or a schedule's cases on a swapped-in tool.
        pytest.skip(f"no case of {suite} to run here")
    result = await run_suite(
        env,
        runnable,
        only=only,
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
