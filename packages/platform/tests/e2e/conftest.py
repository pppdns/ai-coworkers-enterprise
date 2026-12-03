"""One platform of the tests' own, against the real Mattermost and Redmine (M36 full gate).

The api role (intake and the approval callback) and a worker run in this process, on a
throwaway database, with a scripted model (M37), so the tests are deterministic and free. The
agent has a bot of its own, ``platform-e2e``, made by the real bootstrap part, so the stack's
own platform never hears these posts. Each session makes a throwaway public channel in the
development seed's team ``meterwise`` with tobias.brandt (in eng-ingest, a member of the private
Redmine project ``platform-tests``) and julia.becker (neither), and archives it afterwards. The
team file and the team's policy are the test's own, under the real company policy, so the agents
in ``agents/`` can change freely. Mattermost calls
the approval callback on ``host.docker.internal``, which the bootstrap part adds to its allowed
internal hosts.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import socket
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
import uvicorn
import yaml
from e2e.driver import Person, sign_in
from psycopg_pool import AsyncConnectionPool
from pydantic import SecretStr
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from coworkers_platform import connectors
from coworkers_platform.agents import RunLimits
from coworkers_platform.api import create_app
from coworkers_platform.connectors.mattermost import (
    MattermostChat,
    MattermostSettings,
    bot_secret,
    ensure_mattermost_bots,
)
from coworkers_platform.connectors.mattermost.signin import CONSOLE_CLIENT_SECRET
from coworkers_platform.connectors.redmine import RedmineSettings
from coworkers_platform.identity import TeamFileDirectory
from coworkers_platform.model_gateway import ModelGateway
from coworkers_platform.runs import Runtime, run_worker
from coworkers_platform.secrets import SecretsStore
from coworkers_platform.settings import Settings
from coworkers_platform.tool_gateway import ToolGateway

TEAM, AGENT, BOT = "eng-ingest", "e2e", "platform-e2e"
MM_TEAM = "meterwise"  # the seed's Mattermost team
MEMBER, OUTSIDER = "tobias.brandt", "julia.becker"  # the seed's people (dev/seed/people.yaml)
ADMIN_LOGIN, ADMIN_PASSWORD = "sysadmin", "Seed-Admin-2026!"  # the seed's (dev/devseed)
REPO_CONFIG = Path(__file__).parents[4] / "agents"
# The test's own team file and team policy, under the real company layer: a team that lets its
# own people use every tool and anyone else only read (M9).
CONFIG = {
    "company/teams.yaml": {
        "version": 1,
        "teams": {
            TEAM: {"name": "Ingest", "department": "Engineering", "members": [MEMBER]},
            "sales": {"name": "Sales", "department": "Sales", "members": [OUTSIDER]},
        },
    },
    f"teams/{TEAM}/policy.yaml": {
        "version": 1,
        "rules": [
            {"tools": ["redmine.*"], "requester": "member", "effect": "allow"},
            {"tools": ["redmine.search_issues", "redmine.get_issue"], "effect": "allow"},
        ],
    },
}

Script = Callable[[list[ModelMessage]], ModelResponse]


def answer(text: str) -> Script:
    return lambda _messages: ModelResponse(parts=[TextPart(text)])


def last_result(messages: list[ModelMessage]) -> str | None:
    """What the latest tool call returned, or its error; ``None`` before any call."""
    request = messages[-1]
    assert isinstance(request, ModelRequest)
    for part in request.parts:
        if isinstance(part, ToolReturnPart):  # a failed call too, with its error
            return str(part.content)
    return None


def call_then_answer(tool: str, args: dict[str, Any], reply: Callable[[str], str]) -> Script:
    """Call one tool, then answer from what it returned: a model that repeats everything it
    read, the worst case for leaks."""

    def respond(messages: list[ModelMessage]) -> ModelResponse:
        result = last_result(messages)
        if result is None:
            return ModelResponse(parts=[ToolCallPart(tool, args)])
        return ModelResponse(parts=[TextPart(reply(result))])

    return respond


@dataclass
class Director:
    """The scripted model: each test sets ``script``; every run's first prompt, and the
    instructions it came with, are kept."""

    script: Script = field(default_factory=lambda: answer("Hello."))
    prompts: list[str] = field(default_factory=list)
    instructions: list[str | None] = field(default_factory=list)

    def respond(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if len(messages) == 1:
            [part] = [p for p in messages[0].parts if isinstance(p, UserPromptPart)]
            self.prompts.append(str(part.content))
            self.instructions.append(info.instructions)
        return self.script(messages)


@dataclass
class Platform:
    director: Director
    pool: AsyncConnectionPool
    channel_id: str
    bot_id: str
    member: Person
    outsider: Person
    redmine: httpx.AsyncClient  # the admin's key; act as someone with X-Redmine-Switch-User
    # What a schedule fires with (F41): the worker's chat, config and connectors, and the
    # throwaway channel's name.
    chat: MattermostChat
    config_dir: Path
    catalog: Any
    channel: str
    api_url: str  # the tests' own api, whose web console (R16) admits ADMIN_LOGIN


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _config(root: Path) -> None:
    rel = "company/policy.yaml"  # the real company layer: the approval test relies on it
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(REPO_CONFIG / rel, root / rel)
    for rel, content in CONFIG.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(yaml.safe_dump(content))
    spec = {
        "version": 2,
        "description": "The platform's end-to-end test agent.",
        "model": "default",
        "bot": BOT,
        "instructions": "Help with tickets.",
        "needs": ["tickets"],
        "tools": {"redmine": ["search_issues", "get_issue", "close_issue"]},
    }
    path = root / "teams" / TEAM / "agents" / f"{AGENT}.yaml"
    path.parent.mkdir(parents=True)
    path.write_text(yaml.safe_dump(spec))


@pytest_asyncio.fixture(loop_scope="session", scope="session")
async def platform(
    session_db_url: str, tmp_path_factory: pytest.TempPathFactory
) -> AsyncIterator[Platform]:
    mm_url = os.environ["COWORKERS_TEST_MATTERMOST_URL"]
    root = tmp_path_factory.mktemp("config")
    _config(root)
    port = _free_port()
    secrets_key = os.urandom(32).hex()
    api_url = f"http://127.0.0.1:{port}"
    settings = Settings(
        database_url=SecretStr(session_db_url),
        config_dir=root,
        team_file=root / "company" / "teams.yaml",
        secrets_key=SecretStr(secrets_key),
        # The web console (R16): the bootstrap part registers an OAuth app for it, the test's
        # own, deleted afterwards.
        console_url=api_url,
        console_key=SecretStr(os.urandom(32).hex()),
        platform_admins=[ADMIN_LOGIN],
    )
    mattermost = MattermostSettings(
        enabled=True,
        url=mm_url,
        public_url=mm_url,
        team=MM_TEAM,
        actions_url=f"http://host.docker.internal:{port}/mattermost/actions",
        admin_login=ADMIN_LOGIN,
        admin_password=SecretStr(ADMIN_PASSWORD),
    )
    enabled = {
        "mattermost": mattermost,
        "redmine": RedmineSettings(enabled=True, url=os.environ["COWORKERS_TEST_REDMINE_URL"]),
    }
    catalog = connectors.catalog(enabled)
    setup = connectors.Setup(settings, catalog)
    store = SecretsStore(secrets_key)
    pool = AsyncConnectionPool(session_db_url, open=False, max_size=8)
    await pool.open()
    try:  # a setup error closes the pool; left open, it retries the dropped database forever
        # The real bootstrap part, twice: the second run keeps what the first made (M41).
        await ensure_mattermost_bots(setup, mattermost)
        async with pool.connection() as conn:
            token = await store.get(conn, bot_secret(BOT), kind="api_key")
            console_app = await store.get(conn, CONSOLE_CLIENT_SECRET, kind="secret")
        assert console_app is not None
        await ensure_mattermost_bots(setup, mattermost)
        async with pool.connection() as conn:
            assert await store.get(conn, bot_secret(BOT), kind="api_key") == token
            assert await store.get(conn, CONSOLE_CLIENT_SECRET, kind="secret") == console_app
            await store.put(
                conn,
                connectors.BY_NAME["redmine"].secret,
                os.environ["COWORKERS_TEST_REDMINE_API_KEY"],
                kind="api_key",
            )
            credentials = await connectors.ready(conn, store, enabled)
            # The registry's pick, as the api and worker make it (R10).
            chat = await connectors.load_chat(conn, store, enabled, setup)
        assert isinstance(chat, MattermostChat)
        assert chat.bots == [BOT]
        bot_id = await chat.bot_id(BOT)

        # A throwaway channel with the bot, the member and the outsider.
        admin = await sign_in(mm_url, ADMIN_LOGIN, ADMIN_PASSWORD)
        member, outsider = await sign_in(mm_url, MEMBER), await sign_in(mm_url, OUTSIDER)
        team = await admin._call("GET", f"/teams/name/{MM_TEAM}")
        # A new bot joins its team's channel (H3); the test bot leaves the seeded one again.
        seeded = await admin.client.get(f"/teams/{team['id']}/channels/name/team-{TEAM}")
        if seeded.status_code == 200:
            gone = await admin.client.delete(f"/channels/{seeded.json()['id']}/members/{bot_id}")
            assert gone.status_code in (200, 404), gone.text
        name = f"e2e-{uuid.uuid4().hex[:8]}"
        channel = await admin._call(
            "POST",
            "/channels",
            json={
                "team_id": team["id"],
                "name": name,
                "display_name": f"Platform e2e {name}",
                "type": "O",
            },
        )
        for person in (bot_id, member.id, outsider.id):
            await admin._call(
                "POST",
                f"/teams/{team['id']}/members",
                json={"team_id": team["id"], "user_id": person},
            )
            await admin._call(
                "POST", f"/channels/{channel['id']}/members", json={"user_id": person}
            )

        director = Director()
        rt = Runtime(
            pool=pool,
            config_dir=root,
            catalog=catalog,
            models=ModelGateway(
                {"default": "scripted"}, build=lambda _id: FunctionModel(director.respond)
            ),
            tools=ToolGateway(
                connectors.build_servers(enabled, credentials, {}),
                connectors.accounts(enabled, credentials),
            ),
            chat=chat,
            limits=RunLimits(steps=10, tokens=100_000, cost_usd=5.0, seconds=60),
            max_attempts=2,
            # The test's own team file is its directory (no COWORKERS_DIRECTORY).
            directory=TeamFileDirectory(settings.team_file),
        )
        stop = asyncio.Event()
        worker = asyncio.create_task(
            run_worker(
                rt,
                database_url=session_db_url,
                concurrency=2,
                lease_seconds=30,
                poll_seconds=1,
                stop=stop,
            )
        )
        # On Docker Desktop, containers reach the host's 127.0.0.1 as host.docker.internal.
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(settings, enabled), host="127.0.0.1", port=port, log_level="warning"
            )
        )
        api = asyncio.create_task(server.serve())
        while not server.started:
            if api.done():  # it failed to start: its error, not a hang
                api.result()
                raise RuntimeError("the api stopped before it started")
            await asyncio.sleep(0.1)
        await asyncio.sleep(1)  # the WebSocket connects in the lifespan's background

        redmine = httpx.AsyncClient(
            base_url=os.environ["COWORKERS_TEST_REDMINE_URL"],
            headers={"X-Redmine-API-Key": os.environ["COWORKERS_TEST_REDMINE_API_KEY"]},
            timeout=20,
        )
    except BaseException:
        # The bootstrap part may have registered the console's OAuth app: don't leave it behind.
        async with pool.connection() as conn:
            made = await store.get(conn, CONSOLE_CLIENT_SECRET, kind="secret")
        if made is not None:
            cleanup = await sign_in(mm_url, ADMIN_LOGIN, ADMIN_PASSWORD)
            await cleanup.client.delete(f"/oauth/apps/{made}")
            await cleanup.client.aclose()
        await pool.close()
        raise
    try:
        yield Platform(
            director,
            pool,
            channel["id"],
            bot_id,
            member,
            outsider,
            redmine,
            chat,
            root,
            catalog,
            name,
            api_url,
        )
    finally:
        server.should_exit = True
        stop.set()
        await asyncio.gather(api, worker, return_exceptions=True)
        await admin._call("DELETE", f"/channels/{channel['id']}")  # archives it
        await admin.client.delete(f"/oauth/apps/{console_app}")
        await chat.aclose()
        await pool.close()
        await redmine.aclose()
        for person in (admin, member, outsider):
            await person.client.aclose()
