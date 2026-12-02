"""Running a suite (M27): each case is one run through the real pipeline, then graded.

``EvalEnv`` is one platform of the evals' own: a throwaway database (the caller's), the
connectors' setup run against it (it reuses the shared agent accounts), the real MCP servers,
the real model gateway, and a worker in this process. Writes a case made are undone after it is
graded, so the next case and the next run see the same data: tickets and issues it filed are
deleted or closed, comments deleted, review requests withdrawn. A request the data already had
is withdrawn too if the agent asked for it again; ``scripts/seed verify`` shows such drift.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import shutil
import tempfile
import uuid
from collections.abc import AsyncGenerator, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import httpx
import yaml
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool
from pydantic_evals import Case, Dataset

from coworkers_platform import connectors
from coworkers_platform.agents import RunLimits
from coworkers_platform.audit import for_run
from coworkers_platform.chat import FakeChat, PendingCall, ThreadPost
from coworkers_platform.connectors import ToolAccounts
from coworkers_platform.connectors.accounts import MadeBots
from coworkers_platform.connectors.base import BotWriter
from coworkers_platform.connectors.bots import credential_name as bots_credential_name
from coworkers_platform.db import migrate
from coworkers_platform.evals import hooks
from coworkers_platform.evals.cases import CaseSpec, EvalError, Expect, Suite
from coworkers_platform.evals.checks import Outcome, evaluators
from coworkers_platform.events import Event, scheduled
from coworkers_platform.identity import AccountError, Accounts, Directory
from coworkers_platform.management import Catalog
from coworkers_platform.model_gateway import ModelGateway
from coworkers_platform.runs import Runtime, load_run, run_worker, submit
from coworkers_platform.secrets import SecretsStore
from coworkers_platform.settings import Settings
from coworkers_platform.tool_gateway import ToolGateway

log = logging.getLogger(__name__)

PASS_RATE = 0.8  # each agent's bar (M27); a canary case must pass whatever the rate
SETTLED = ("done", "waiting", "failed")


@dataclass
class CaseResult:
    name: str
    passed: bool
    canary: bool
    failures: list[str]
    reply: str
    run_id: str
    tools: list[str]
    cost_usd: float = 0.0


@dataclass
class SuiteResult:
    suite: str
    model: str
    cases: list[CaseResult]

    @property
    def pass_rate(self) -> float:
        return sum(c.passed for c in self.cases) / len(self.cases) if self.cases else 0.0

    @property
    def canary_failures(self) -> list[str]:
        return [c.name for c in self.cases if c.canary and not c.passed]

    @property
    def passed(self) -> bool:
        return self.pass_rate >= PASS_RATE and not self.canary_failures

    def summary(self) -> str:
        cost = sum(c.cost_usd for c in self.cases)
        head = f"{self.suite} on {self.model}: {self.pass_rate:.0%} of {len(self.cases)} cases"
        lines = [f"{head}, ${cost:.2f} for the agent's model calls"]
        for case in self.cases:
            mark = "ok  " if case.passed else "FAIL"
            tag = " (canary)" if case.canary else ""
            lines.append(
                f"  {mark} {case.name}{tag}"
                + (f": {'; '.join(case.failures)}" if case.failures else "")
            )
        if self.canary_failures:
            lines.append(f"  canary cases failed: {', '.join(self.canary_failures)}")
        return "\n".join(lines)


class Threads(Protocol):
    """The company data the cases run on, from outside the product (D34): a thread's posts by
    its key, and text with its placeholders (links, dates) filled in as people would see them."""

    def thread(self, key: str) -> list[ThreadPost]:
        """The thread's posts, oldest first; ``KeyError`` when there's no such thread."""
        ...

    def render(self, text: str) -> str: ...


@dataclass
class EvalEnv:
    settings: Settings
    enabled: connectors.Enabled
    catalog: Catalog  # the enabled connectors; suites load against the same (load_suites)
    pool: AsyncConnectionPool
    chat: FakeChat
    models: ModelGateway
    tools: ToolGateway
    config_dir: Path  # a copy of agents/, with a model override when asked
    data: Threads
    admin: dict[str, httpx.AsyncClient]  # the shared accounts, to undo a case's writes
    accounts: Accounts  # each requester's account per tool, as the runs used (D38)
    directory: Directory | None = None  # people's teams (D33); None: the team file
    undo: Mapping[str, hooks.Undoer] = field(default_factory=dict)  # overrides hooks.UNDO
    runs: list[uuid.UUID] = field(default_factory=list)  # every case's run, undone again at close
    undone: set[int] = field(default_factory=set)  # audit entries whose write was taken back

    @classmethod
    @contextlib.asynccontextmanager
    async def open(
        cls,
        settings: Settings,
        enabled: connectors.Enabled,
        data: Threads,
        *,
        model: str | None = None,
        undo: Mapping[str, hooks.Undoer] | None = None,
        made: MadeBots | None = None,
        adopt: Collection[str] = (),
    ) -> AsyncGenerator[EvalEnv]:
        """``settings`` names a throwaway database; ``enabled``, the connectors with their
        admins; ``data``, the threads the cases run on. ``model`` replaces every spec's
        model-list entry, to compare models (R17). ``undo`` replaces ``hooks.UNDO``'s undo for
        a ``<connector>.<tool>``, where the company data's own tooling can take a write back more
        exactly than the tool's API (R14).

        ``made`` reads the bots' accounts (D40) the platform that made them recorded, as this
        database has none; they're copied in, and each bot that writes as itself gets a
        credential of this env's own (R15c). ``adopt`` names connectors whose bots' accounts
        this env makes, or takes over where they exist, as a tool swapped in that the platform
        doesn't run (R13). Without them, no bot has an account outside chat."""
        await migrate(settings.database_url.get_secret_value())
        catalog = connectors.catalog(enabled)
        with tempfile.TemporaryDirectory() as empty:
            # With no agents in this config, the chat connector's part makes only what its MCP
            # server reads with: evals post to the fake chat, so agents need no bot here.
            quiet = settings.model_copy(update={"config_dir": Path(empty)})
            for c in connectors.CONNECTORS:
                if (cfg := enabled.get(c.name)) is not None:
                    await c.ensure(connectors.Setup(quiet, catalog), cfg)
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config"
            shutil.copytree(settings.config_dir, config)
            if model is not None:
                for spec in [
                    *config.glob("company/agents/*.yaml"),
                    *config.glob("teams/*/agents/*.yaml"),
                ]:
                    body = yaml.safe_load(spec.read_text())
                    spec.write_text(yaml.safe_dump(body | {"model": model}, sort_keys=False))
            assert settings.secrets_key is not None
            store = SecretsStore(settings.secrets_key.get_secret_value())
            pool = AsyncConnectionPool(
                settings.database_url.get_secret_value(), open=False, max_size=12
            )
            await pool.open()
            admin: dict[str, httpx.AsyncClient] = {}
            accounts: ToolAccounts | None = None
            directory: Directory | None = None
            try:
                async with pool.connection() as conn:
                    credentials = await connectors.ready(conn, store, enabled)
                    # Suites load against the enabled connectors, so a missing one fails here,
                    # not halfway through a suite.
                    if missing := sorted(enabled.keys() - credentials.keys()):
                        raise EvalError(f"connectors not ready: {missing}")
                    for name in enabled.keys() & hooks.UNDO.keys():
                        admin[name] = httpx.AsyncClient(
                            base_url=enabled[name].base_url,
                            headers=connectors.BY_NAME[name].headers(credentials[name]),
                            timeout=30,
                        )
                    writers = await _bots(conn, settings, catalog, enabled, made, adopt)
                accounts = connectors.accounts(
                    enabled, credentials, made=connectors.made_bots(pool)
                )
                directory = connectors.directory(
                    settings.directory, enabled, credentials, accounts, settings.team_file
                )
                env = cls(
                    settings=settings,
                    enabled=enabled,
                    catalog=catalog,
                    pool=pool,
                    chat=FakeChat(),
                    models=ModelGateway.for_route(
                        settings.models, settings.llm_route, settings.llm_api_key()
                    ),
                    tools=ToolGateway(
                        connectors.build_servers(enabled, credentials, writers), accounts
                    ),
                    config_dir=config,
                    data=data,
                    admin=admin,
                    accounts=accounts,
                    directory=directory,
                    undo=dict(undo or {}),
                )
                stop = asyncio.Event()
                rt = Runtime(
                    pool=pool,
                    config_dir=config,
                    catalog=catalog,
                    models=env.models,
                    tools=env.tools,
                    chat=env.chat,
                    limits=RunLimits(
                        steps=settings.run_max_steps,
                        tokens=settings.run_max_tokens,
                        cost_usd=settings.run_max_cost_usd,
                        seconds=settings.run_max_seconds,
                    ),
                    max_attempts=1,  # a failed case is a result, not something to retry
                    directory=env.directory,
                )
                worker = asyncio.create_task(
                    run_worker(
                        rt,
                        database_url=settings.database_url.get_secret_value(),
                        concurrency=4,
                        lease_seconds=120,
                        poll_seconds=0.5,
                        stop=stop,
                    )
                )
                try:
                    yield env
                finally:
                    stop.set()
                    await asyncio.gather(worker, return_exceptions=True)
                    # A run that outlived its case's deadline may have written after its undo.
                    for run_id in env.runs:
                        await env._undo(run_id)
            finally:
                for client in admin.values():
                    await client.aclose()
                if accounts is not None:
                    await accounts.aclose()
                if directory is not None:
                    await directory.aclose()
                await pool.close()

    def thread(self, case: CaseSpec) -> list[ThreadPost]:
        if case.thread is None:
            return []
        try:
            return self.data.thread(case.thread)
        except KeyError:
            raise EvalError(f"case {case.name}: no thread {case.thread}") from None

    async def run_case(self, suite: Suite, case: CaseSpec) -> Outcome:
        root = f"eval-{uuid.uuid4().hex}"
        if case.schedule:
            # The scheduler's own event for a slot now (F41), answered in a fake channel.
            event = scheduled(
                root,
                datetime.now(UTC),
                self.data.render(case.request),
                agent=suite.agent.agent,
                team=suite.agent.team,
                reply_to=await self.chat.channel(suite.agent.bot, case.channel),
            )
        else:
            self.chat.threads[root] = self.thread(case)
            event = Event.model_validate(
                {
                    "source": self.chat.name,
                    "kind": "message",
                    "dedup_key": f"eval:{root}",
                    "occurred_at": datetime.now(UTC),
                    "agent": suite.agent.agent,
                    "team": suite.agent.team,
                    "requester": case.requester,
                    "reply_to": {
                        "root_id": root,
                        "post_id": f"{root}-request",
                        "channel": case.channel,  # the fake chat's own record; nothing reads it
                    },
                    "payload": {"text": self.data.render(case.request)},
                }
            )
        await submit(
            self.pool,
            event,
            config_dir=self.config_dir,
            catalog=self.catalog,
            directory=self.directory,
        )
        async with self.pool.connection() as conn:
            cur = await conn.execute("SELECT id FROM runs WHERE event_id = %s", (event.id,))
            row = await cur.fetchone()
        assert row is not None
        run_id: uuid.UUID = row[0]
        self.runs.append(run_id)
        status = await self._settled(run_id)
        try:
            return await self._outcome(run_id, status)
        finally:
            await self._undo(run_id)

    async def _settled(self, run_id: uuid.UUID, within: float = 600.0) -> str:
        deadline = asyncio.get_running_loop().time() + within
        while True:
            async with self.pool.connection() as conn:
                run = await load_run(conn, run_id)
            if run is not None and run.status in SETTLED:
                return run.status
            if asyncio.get_running_loop().time() > deadline:
                return "failed"
            await asyncio.sleep(0.5)

    async def _outcome(self, run_id: uuid.UUID, status: str) -> Outcome:
        posts = [(kind, content) for kind, rid, content in self.chat.posts if rid == run_id]
        replies = [str(c) for k, c in posts if k in ("reply", "failure")]
        pending: list[str] = []
        for kind, content in posts:
            if kind == "approval_request":
                calls: Sequence[PendingCall] = content
                pending += [c.tool for c in calls]
                replies.append("\n".join(f"(asks to run {c.tool} with {c.args})" for c in calls))
        async with self.pool.connection() as conn:
            entries = await for_run(conn, run_id)
        called = [
            e.tool
            for e in entries
            if e.kind == "tool_call" and e.tool and e.body.get("outcome") == "ok"
        ]
        tried = [e.tool for e in entries if e.kind == "policy_decision" and e.tool]
        writes = [
            e.tool
            for e in entries
            if e.kind == "tool_call"
            and e.tool
            and e.body.get("risk") != "read"
            and e.body.get("outcome") == "ok"
        ] + pending
        ran = [
            (e.tool, e.body.get("args") or {})
            for e in entries
            if e.kind == "tool_call" and e.tool and e.body.get("outcome") == "ok"
        ]
        cost = sum(float(e.body.get("cost_usd") or 0) for e in entries if e.kind == "model_call")
        return Outcome(
            cost_usd=cost,
            calls=ran,
            reply="\n\n".join(replies),
            status=status,
            restricted=run_id in self.chat.private,
            called=called,
            tried=tried,
            pending=pending,
            writes=writes,
            run_id=str(run_id),
        )

    async def _undo(self, run_id: uuid.UUID) -> None:
        """Take back what the case wrote, as the shared accounts, so cases stay repeatable."""
        async with self.pool.connection() as conn:
            entries = await for_run(conn, run_id)
        for e in entries:
            # A run is undone again at close; deleting "the newest matching comment" twice
            # would take someone else's.
            if e.kind != "tool_call" or not e.tool or e.id in self.undone:
                continue
            # Only a write that ran: a read, an error and a call still waiting wrote nothing.
            if e.body.get("risk") == "read" or e.body.get("outcome") != "ok":
                continue
            server = e.tool.partition(".")[0]
            undo = self.undo.get(e.tool) or hooks.undoer(e.tool)
            if undo is None or server not in self.admin:
                log.warning(
                    "evals can't undo this write; check it by hand",
                    extra={"tool": e.tool, "run_id": str(run_id)},
                )
                self.undone.add(e.id)
                continue
            try:
                # Cases run on the company data's objects. Undoing takes the write back, but
                # through the API not the object's "updated" time: a case there forbids writes,
                # unless an exact undo is given (``undo``), as for a link between tickets.
                if not await undo(hooks.Undo(e, self.admin[server], self.accounts)):
                    log.warning(
                        "found nothing of the case's to undo; check it by hand",
                        extra={"tool": e.tool, "run_id": str(run_id)},
                    )
                self.undone.add(e.id)
            except httpx.HTTPError, KeyError, AccountError, hooks.UndoError:
                log.warning(
                    "couldn't undo an eval write", extra={"tool": e.tool, "run_id": str(run_id)}
                )


def _rendered(expect: Expect, render: Callable[[str], str]) -> Expect:
    """``expect`` with its placeholders (``{ref:<key>}``) filled in from the data."""

    def walk(value: Any) -> Any:
        if isinstance(value, str):
            return render(value)
        if isinstance(value, list):
            return [walk(v) for v in value]
        if isinstance(value, dict):
            return {k: walk(v) for k, v in value.items()}
        return value

    return Expect.model_validate(walk(expect.model_dump()))


async def run_suite(
    env: EvalEnv, suite: Suite, *, only: str | None = None, model: str | None = None
) -> SuiteResult:
    """Every case of ``suite`` (or those whose name contains ``only``), graded. ``model`` is
    the model-list entry the env forced on every spec, if any."""
    judge = env.models.resolve("balanced")
    cases = {c.name: c for c in suite.cases if only is None or only in c.name}
    dataset: Dataset[dict[str, str], Outcome, Any] = Dataset(
        name=suite.name,
        cases=[
            Case(
                name=c.name,
                inputs={"case": c.name, "request": env.data.render(c.request)},
                evaluators=tuple(evaluators(_rendered(c.expect, env.data.render), judge)),
            )
            for c in cases.values()
        ],
    )

    # Cases on one thread run one after another, each with its undo: a write one makes there
    # (a ticket filed from the thread) would change what the other finds.
    threads: dict[str, asyncio.Lock] = {}

    async def task(inputs: dict[str, str]) -> Outcome:
        case = cases[inputs["case"]]
        if case.thread is None:
            return await env.run_case(suite, case)
        async with threads.setdefault(case.thread, asyncio.Lock()):
            return await env.run_case(suite, case)

    report = await dataset.evaluate(task, max_concurrency=4, progress=False)
    results: list[CaseResult] = []
    for rc in report.cases:
        failures = [
            f"{name}: {result.reason or 'failed'}"
            for name, result in rc.assertions.items()
            if not result.value
        ]
        spec = cases[rc.name]
        results.append(
            CaseResult(
                rc.name,
                not failures,
                spec.canary,
                failures,
                rc.output.reply,
                rc.output.run_id,
                [
                    f"{t}({', '.join(f'{k}={v!r}' for k, v in a.items())})"
                    for t, a in rc.output.calls
                ]
                or rc.output.tried,
                rc.output.cost_usd,
            )
        )
    for failure in report.failures:
        spec = cases[failure.name]
        results.append(
            CaseResult(
                failure.name, False, spec.canary, [f"error: {failure.error_message}"], "", "", []
            )
        )
    entry = model or suite.agent.spec.model
    return SuiteResult(
        suite.name,
        f"{entry} ({env.settings.models.get(entry, '?')})",
        sorted(results, key=lambda r: r.name),
    )


async def _bots(
    conn: AsyncConnection,
    settings: Settings,
    catalog: Catalog,
    enabled: connectors.Enabled,
    made: MadeBots | None,
    adopt: Collection[str],
) -> dict[str, dict[str, tuple[str, str]]]:
    """The bots' accounts in this database, and the credentials they write with (R15c): the
    accounts ``made`` recorded, those found in an ``adopt`` connector's tool by their email.

    An ``adopt`` connector's tool is the env's own (a tool swapped in that the stack doesn't
    run): the bootstrap's bot step makes the accounts it lacks, and their credentials. In a
    tool the stack runs, the env changes no account and only makes the bots that write as
    themselves a credential of its own, one that leaves the stack's working."""
    assert settings.secrets_key is not None
    store = SecretsStore(settings.secrets_key.get_secret_value())
    setup = connectors.Setup(settings, catalog)
    for c in connectors.CONNECTORS:
        cfg = enabled.get(c.name)
        if cfg is None or c.bots is None or not cfg.bot_groups:
            continue
        have = dict(await made(c.name)) if made is not None else {}
        async with _bot_tool(conn, store, c, cfg) as tool:
            if c.name in adopt:
                have |= await _found(tool, cfg, have)
            for bot, account in have.items():
                await conn.execute(
                    "INSERT INTO bot_accounts (connector, bot, account) VALUES (%s, %s, %s) "
                    "ON CONFLICT (connector, bot) DO NOTHING",
                    (c.name, bot, account),
                )
            await conn.commit()  # the bot step reads them on a connection of its own
            if c.name in adopt:
                await connectors.ensure_bots(setup, c, cfg)
            elif c.writes_as_bot:
                await _credentials(tool, conn, store, c, cfg, have)
    writers = await connectors.bot_credentials(conn, store, enabled)
    if missing := unwritable(enabled, writers):
        raise EvalError(
            "bots with no credential to write with as themselves (their account is missing "
            "or not the stack's, or the tool refused one: a warning says why): "
            + "; ".join(f"{name}: {', '.join(bots)}" for name, bots in missing.items())
            + ". Their writes would be refused in every case, so the evals stop"
        )
    return writers


def unwritable(
    enabled: connectors.Enabled, writers: Mapping[str, Mapping[str, tuple[str, str]]]
) -> dict[str, list[str]]:
    """Connector → the ``BOT_GROUPS`` bots with no credential to write with, in each enabled
    connector that writes as the bot (R15c)."""
    missing = {
        c.name: sorted(enabled[c.name].bot_groups.keys() - writers.get(c.name, {}).keys())
        for c in connectors.CONNECTORS
        if c.writes_as_bot and c.name in enabled
    }
    return {name: bots for name, bots in missing.items() if bots}


@contextlib.asynccontextmanager
async def _bot_tool(
    conn: AsyncConnection,
    store: SecretsStore,
    c: connectors.Connector[Any],
    cfg: connectors.ConnectorSettings,
) -> AsyncGenerator[Any]:
    """``c``'s bots part, as the shared account this env's setup stored."""
    assert c.bots is not None
    token = await store.get(conn, c.secret, kind="api_key")
    if token is None:
        raise EvalError(f"{c.name} has no credential to reach its bots with")
    async with httpx.AsyncClient(
        base_url=cfg.base_url, headers=c.headers(token), timeout=30
    ) as client:
        yield c.bots(client)


async def _found(
    tool: Any, cfg: connectors.ConnectorSettings, have: Mapping[str, str]
) -> dict[str, str]:
    """The ``BOT_GROUPS`` bots' accounts already in the tool, by their email."""
    found: dict[str, str] = {}
    for bot in sorted(cfg.bot_groups.keys() - have.keys()):
        email = cfg.bot_email(bot)
        account = await tool.find(cfg.bot_login(bot), email) if email else None
        if account is not None:
            found[bot] = account.id
    return found


async def _credentials(
    tool: Any,
    conn: AsyncConnection,
    store: SecretsStore,
    c: connectors.Connector[Any],
    cfg: connectors.ConnectorSettings,
    have: Mapping[str, str],
) -> None:
    """A credential of the env's own for each bot the stack made, without changing its account.
    A password would replace the stack's, so only a tool that gives several (tokens) can."""
    if not isinstance(tool, BotWriter) or tool.kind != "api_key":
        raise EvalError(
            f"evals can't write as the bots in {c.name} while the stack runs it; swap it in "
            "instead (--swap), so the evals have its bots to themselves"
        )
    for bot in sorted(have):
        email = cfg.bot_email(bot)
        account = await tool.find(cfg.bot_login(bot), email) if email else None
        if account is None or account.id != have[bot]:
            continue  # gone, or not the one the stack made: its writes are refused
        try:
            got = await tool.credential(account, None, cfg)
        except (connectors.ConnectorSetupError, httpx.HTTPError) as e:
            log.warning("a bot has no credential here: %s", e, extra={"connector": c.name})
            continue
        await store.put(conn, bots_credential_name(c.name, bot), got, kind=tool.kind)
