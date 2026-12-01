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
import html
import logging
import shutil
import tempfile
import uuid
from collections.abc import AsyncGenerator, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import httpx
import yaml
from psycopg_pool import AsyncConnectionPool
from pydantic_evals import Case, Dataset

from coworkers_platform import connectors
from coworkers_platform.agents import RunLimits
from coworkers_platform.audit import AuditRow, for_run
from coworkers_platform.chat import FakeChat, PendingCall, ThreadPost
from coworkers_platform.connectors import ToolAccounts
from coworkers_platform.db import migrate
from coworkers_platform.evals.cases import CaseSpec, EvalError, Expect, Suite
from coworkers_platform.evals.checks import Outcome, evaluators
from coworkers_platform.events import Event
from coworkers_platform.identity import AccountError, Accounts, Directory
from coworkers_platform.management import Catalog
from coworkers_platform.model_gateway import ModelGateway
from coworkers_platform.runs import Runtime, load_run, run_worker, submit
from coworkers_platform.secrets import SecretsStore
from coworkers_platform.settings import Settings
from coworkers_platform.tool_gateway import ToolGateway

log = logging.getLogger(__name__)

# The tools whose writes are comments; undone by deleting the newest one the call matches.
COMMENTS = ("redmine.add_comment", "gitea.comment", "bookstack.comment_on_page")
# How long before its call is logged a comment may have been made, and the clocks' skew.
WINDOW, SKEW = timedelta(minutes=10), timedelta(minutes=1)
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
    catalog: Catalog  # every connector, all on: suites load against the same (load_suites)
    pool: AsyncConnectionPool
    chat: FakeChat
    models: ModelGateway
    tools: ToolGateway
    config_dir: Path  # a copy of agents/, with a model override when asked
    data: Threads
    admin: dict[str, httpx.AsyncClient]  # the shared accounts, to undo a case's writes
    accounts: Accounts  # each requester's account per tool, as the runs used (D38)
    directory: Directory | None = None  # people's teams (D33); None: the team file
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
    ) -> AsyncGenerator[EvalEnv]:
        """``settings`` names a throwaway database; ``enabled``, the connectors with their
        admins; ``data``, the threads the cases run on. ``model`` replaces every spec's
        model-list entry, to compare models (R17)."""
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
                    # Suites load with every connector on, so a missing one fails here, not
                    # halfway through a suite.
                    if missing := sorted(connectors.BY_NAME.keys() - credentials.keys()):
                        raise EvalError(f"evals need every connector; not ready: {missing}")
                    for name in ("redmine", "gitea", "bookstack"):
                        admin[name] = httpx.AsyncClient(
                            base_url=enabled[name].base_url,
                            headers=connectors.BY_NAME[name].headers(credentials[name]),
                            timeout=30,
                        )
                accounts = connectors.accounts(enabled, credentials)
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
                    tools=ToolGateway(connectors.build_servers(enabled, credentials), accounts),
                    config_dir=config,
                    data=data,
                    admin=admin,
                    accounts=accounts,
                    directory=directory,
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
            args: dict[str, Any] = e.body.get("args") or {}
            result = e.body.get("result")
            try:
                if e.tool == "redmine.create_issue" and isinstance(result, dict) and "id" in result:
                    gone = await self.admin["redmine"].delete(f"/issues/{result['id']}.json")
                    gone.raise_for_status()
                elif e.tool in COMMENTS and isinstance(result, dict):
                    # Cases run on the company data's objects. Deleting takes the comment
                    # back, but not the object's "updated" time: a case there forbids writes.
                    if not await self._uncomment(e):
                        log.warning(
                            "found no comment of the case's to delete; check it by hand",
                            extra={"tool": e.tool, "run_id": str(run_id)},
                        )
                elif (
                    e.tool == "gitea.create_issue"
                    and isinstance(result, dict)
                    and "number" in result
                ):
                    closed = await self.admin["gitea"].patch(
                        f"/api/v1/repos/{args['repo']}/issues/{result['number']}",
                        json={"state": "closed"},
                    )
                    closed.raise_for_status()
                elif e.tool == "gitea.request_review" and e.requester:
                    # Gitea lets only whoever asked (or the reviewer, or a repo owner) take a
                    # request back, so it's withdrawn as the requester, as it was made (S4).
                    who = await self.accounts.account("gitea", e.requester)
                    if who is None:
                        raise KeyError(e.requester)  # no Gitea account: nothing they could ask
                    withdrawn = await self.admin["gitea"].request(
                        "DELETE",
                        f"/api/v1/repos/{args['repo']}/pulls/{args['number']}/requested_reviewers",
                        headers={"Sudo": who},
                        json={
                            "reviewers": args.get("reviewers") or [],
                            "team_reviewers": args.get("teams") or [],
                        },
                    )
                    withdrawn.raise_for_status()
                self.undone.add(e.id)
            except httpx.HTTPError, KeyError, AccountError:
                log.warning(
                    "couldn't undo an eval write", extra={"tool": e.tool, "run_id": str(run_id)}
                )

    async def _uncomment(self, e: AuditRow) -> bool:
        """Delete the comment the call wrote: on its ticket, issue or page, the newest that is
        exactly what the server wrote (the text and its footer naming the agent) and was made
        in the minutes before the call was logged. False when there's none."""
        args: dict[str, Any] = e.body.get("args") or {}
        text, signed = str(args["text"]), f"(via the agent {e.agent})"

        def near(stamp: str | None) -> bool:
            made = datetime.fromisoformat(stamp) if stamp else None
            return made is not None and e.created_at - WINDOW <= made <= e.created_at + SKEW

        ids: list[int] = []
        if e.tool == "redmine.add_comment":
            client = self.admin["redmine"]
            resp = await client.get(
                f"/issues/{int(args['issue_id'])}.json", params={"include": "journals"}
            )
            for j in resp.raise_for_status().json()["issue"].get("journals") or []:
                if j.get("notes") == f"{text}\n\n{signed}" and near(j.get("created_on")):
                    ids.append(j["id"])
            if ids:
                # Redmine deletes a journal entry whose notes are emptied, if it changed
                # nothing else, as a plain comment doesn't.
                done = await client.put(
                    f"/journals/{max(ids)}.json", json={"journal": {"notes": ""}}
                )
                done.raise_for_status()
        elif e.tool == "gitea.comment":
            client, repo = self.admin["gitea"], args["repo"]
            who = await self.accounts.account("gitea", e.requester) if e.requester else None
            resp = await client.get(f"/api/v1/repos/{repo}/issues/{int(args['number'])}/comments")
            for c in resp.raise_for_status().json():
                mine = who is not None and (c.get("user") or {}).get("login") == who
                if mine and c.get("body") == f"{text}\n\n{signed}" and near(c.get("created_at")):
                    ids.append(c["id"])
            if ids:
                done = await client.delete(f"/api/v1/repos/{repo}/issues/comments/{max(ids)}")
                done.raise_for_status()
        else:  # bookstack.comment_on_page: HTML paragraphs, the last naming the requester
            client = self.admin["bookstack"]
            body = "".join(f"<p>{html.escape(p)}</p>" for p in text.split("\n\n") if p.strip())
            credit = f"for @{e.requester} via the agent {e.agent}"
            body += f"<p><em>({html.escape(credit)})</em></p>"
            filters = {
                "filter[commentable_type]": "page",
                "filter[commentable_id]": args["page_id"],
            }
            resp = await client.get("/api/comments", params=filters | {"count": 500})
            for c in resp.raise_for_status().json()["data"]:
                if not near(c.get("created_at")):
                    continue
                got = (await client.get(f"/api/comments/{c['id']}")).raise_for_status().json()
                if got.get("html") == body:
                    ids.append(c["id"])
            if ids:
                (await client.delete(f"/api/comments/{max(ids)}")).raise_for_status()
        return bool(ids)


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

    async def task(inputs: dict[str, str]) -> Outcome:
        return await env.run_case(suite, cases[inputs["case"]])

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
