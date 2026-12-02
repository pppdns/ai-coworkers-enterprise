"""Everything a run needs, with fakes at the interfaces (M37): a scripted model, the fake
Redmine server, a gate in the outer slot, config files, and a runtime to run jobs with.

Shared by the in-process tests in ``tests/runs`` and the worker process they start
(``tests/runs/worker_proc.py``), which counts model calls in a file so a test can count them
across processes.
"""

from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from psycopg_pool import AsyncConnectionPool
from pydantic_ai import CallDeferred, RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models import ModelRequestContext
from pydantic_ai.models.function import AgentInfo, FunctionModel

from coworkers_platform import connectors, jobs
from coworkers_platform.agents import RunLimits
from coworkers_platform.chat import FakeChat
from coworkers_platform.events import Event
from coworkers_platform.identity import TeamFileDirectory
from coworkers_platform.model_gateway import ModelGateway
from coworkers_platform.runs import Runtime, execute
from coworkers_platform.runs.execute import give_up_or_retry
from coworkers_platform.tool_gateway import ToolGateway
from fakes.redmine import FakeRedmine

TEAM, AGENT, REQUESTER = "eng-platform", "triage", "carol.wu"
OUTSIDER = "dan.ng"  # in another team: the team's policy lets him read only
# A person of the development seed, a Developer in its throwaway Redmine project platform-tests
# (scripts/test-layer): the live tests act as them.
SEED_MEMBER = "tobias.brandt"
TOOLS = [
    "redmine.search_issues",
    "redmine.create_issue",
    "redmine.close_issue",
    "redmine.slow_lookup",
    "redmine.unclassified",
]
# Every connector enabled, as in the dev stack; specs resolve against it (D32).
CATALOG = connectors.catalog(connectors.BY_NAME)
DEFAULTS = RunLimits(steps=30, tokens=100_000, cost_usd=5.0, seconds=60)

Call = tuple[str, dict[str, Any]]
# Each plan is the tool calls the model makes, one per step, before it answers.
PLANS: dict[str, list[Call] | None] = {
    "file": [
        ("redmine_search_issues", {"query": "deploy"}),
        ("redmine_create_issue", {"subject": "Fix Friday deploys"}),
    ],
    "approval": [
        ("redmine_search_issues", {"query": "deploy"}),
        ("redmine_close_issue", {"issue_id": 101}),
    ],
    "late": [("redmine_create_issue", {"subject": "Fix Friday deploys"})],
    "read": [("redmine_search_issues", {"query": "deploy"})],
    "carry": [
        ("redmine_search_issues", {"query": "q1"}),
        ("redmine_search_issues", {"query": "q2"}),
        ("redmine_close_issue", {"issue_id": 101}),
        ("redmine_search_issues", {"query": "q4"}),
        ("redmine_search_issues", {"query": "q5"}),
    ],
    "slow": [("redmine_slow_lookup", {})],
    "unclassified": [("redmine_unclassified", {})],
    "loop": None,  # never answers
    "broken": [],  # every model call fails, like a provider that's down
    "leaky": [],  # fails with a secret in its error message
    "refuse": [],  # declines, as Anthropic's stop_reason "refusal"
}
LEAKED_SECRET = "fake-provider-token-7f3a9c2e"  # registered with the redactor by the test


def scripted_model(
    plan: str, count_file: Path | None = None, calls: list[Call] | None = None
) -> FunctionModel:
    """The plan's calls, or ``calls`` when given (for plans with run-time arguments)."""
    calls = calls if calls is not None else PLANS[plan]

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if count_file is not None:
            with count_file.open("a") as f:
                f.write("x")
        if plan == "broken":
            raise RuntimeError("provider down")
        if plan == "leaky":
            raise RuntimeError(f"provider refused token {LEAKED_SECRET}")
        if plan == "refuse":
            return ModelResponse(parts=[], finish_reason="content_filter")
        returns = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        if calls is None:
            return ModelResponse(
                parts=[ToolCallPart("redmine_search_issues", {"query": f"q{len(returns)}"})]
            )
        if len(returns) < len(calls):
            name, args = calls[len(returns)]
            return ModelResponse(parts=[ToolCallPart(name, args)])
        return ModelResponse(parts=[TextPart(f"Done: {returns[-1].content}")])

    return FunctionModel(respond)


def count(path: Path) -> int:
    return len(path.read_text()) if path.exists() else 0


@dataclass
class Gate(AbstractCapability[Any]):
    """In the outer slot, outside the policy check: defers some tools for a late result,
    standing in for a backend that answers later (D23), and can kill the process at a chosen
    point. Approvals come from the real policy check: ``close_issue`` is a hard write."""

    defer: frozenset[str] = frozenset()
    # "before_request:N": exit as model request N is about to start (step N-1 saved).
    # "after_write": exit right after a create_issue call returned and was audited.
    # "before_approved_close": exit as an approved close_issue is about to run, after the
    # continuation's first save.
    crash: str | None = None

    async def wrap_tool_execute(
        self, ctx: RunContext[Any], *, call: ToolCallPart, tool_def: Any, args: Any, handler: Any
    ) -> Any:
        if (
            self.crash == "before_approved_close"
            and call.tool_name == "redmine_close_issue"
            and ctx.tool_call_approved
        ):
            os._exit(9)
        if call.tool_name in self.defer:
            raise CallDeferred()
        result = await handler(args)
        if self.crash == "after_write" and call.tool_name == "redmine_create_issue":
            os._exit(9)
        return result

    async def before_model_request(
        self, ctx: RunContext[Any], request_context: ModelRequestContext
    ) -> ModelRequestContext:
        crash = self.crash or ""
        if crash.startswith("before_request:") and ctx.usage.requests + 1 == int(crash[15:]):
            os._exit(9)
        return request_context


COMPANY_POLICY = {
    "version": 1,
    "rules": [
        {"tools": ["*"], "risk": ["read", "write"], "effect": "allow"},
        {"tools": ["*"], "risk": ["hard_write", "external"], "effect": "ask"},
    ],
}
TEAM_POLICY = {
    "version": 1,
    "rules": [
        {"tools": ["redmine.*"], "requester": "member", "effect": "allow"},
        {"tools": ["redmine.search_issues"], "effect": "allow"},
    ],
}
TEAM_FILE = {
    "version": 1,
    "teams": {
        TEAM: {
            "name": "Eng Api Gateway",
            "department": "Engineering",
            "members": [REQUESTER, SEED_MEMBER],
        },
        "sales-na": {"name": "Sales NA", "department": "Sales", "members": [OUTSIDER]},
    },
}


def team_file(config_dir: Path) -> Path:
    """Where ``write_spec`` puts the test's team file."""
    return config_dir / "company" / "teams.yaml"


def write_spec(config_dir: Path, limits: dict[str, Any] | None = None) -> None:
    """The agent's spec, with the company and team policy files and the team file."""
    for rel, body in (
        ("company/policy.yaml", COMPANY_POLICY),
        ("company/teams.yaml", TEAM_FILE),
        (f"teams/{TEAM}/policy.yaml", TEAM_POLICY),
    ):
        (config_dir / rel).parent.mkdir(parents=True, exist_ok=True)
        (config_dir / rel).write_text(yaml.safe_dump(body))
    path = config_dir / "teams" / TEAM / "agents" / f"{AGENT}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    spec: dict[str, Any] = {
        "version": 2,
        "description": "Test agent.",
        "model": "default",
        "instructions": "Help with tickets.",
        "needs": ["tickets"],
        "tools": {"redmine": [t.split(".", 1)[1] for t in TOOLS]},
    }
    if limits:
        spec["limits"] = limits
    path.write_text(yaml.safe_dump(spec))


def message(
    text: str = "File a ticket about the Friday deploys",
    key: str = "p1",
    by: str | None = REQUESTER,
) -> Event:
    return Event.model_validate(
        {
            "source": "mattermost",
            "kind": "message",
            "dedup_key": f"mattermost:post:{key}",
            "occurred_at": datetime.now(UTC),
            "agent": AGENT,
            "team": TEAM,
            "requester": by,
            "reply_to": {"channel": "c1", "post": key},
            "payload": {"text": text},
        }
    )


def approval(
    run_id: Any, tool_call_id: str, *, approved: bool = True, by: str = REQUESTER
) -> Event:
    return Event.model_validate(
        {
            "source": "mattermost",
            "kind": "approval",
            "dedup_key": f"approval:{run_id}:{tool_call_id}:{by}",
            "occurred_at": datetime.now(UTC),
            "agent": AGENT,
            "team": TEAM,
            "requester": by,
            "payload": {"run_id": str(run_id), "tool_call_id": tool_call_id, "approved": approved},
        }
    )


@dataclass
class Harness:
    pool: AsyncConnectionPool
    config_dir: Path
    plan: str
    gate: AbstractCapability[Any] = field(default_factory=Gate)  # the outer slot
    fake: FakeRedmine = field(default_factory=FakeRedmine)
    chat: FakeChat = field(default_factory=FakeChat)
    model_count: Path | None = None
    script: list[Call] | None = None  # instead of the plan's calls
    tools: ToolGateway | None = None  # instead of the fake Redmine
    limits: RunLimits = DEFAULTS
    max_attempts: int = 3
    lease: float = 30.0
    directory: Any = None  # people's teams; None: the config's team file (write_spec)

    def runtime(self) -> Runtime:
        model = scripted_model(self.plan, self.model_count, self.script)
        return Runtime(
            pool=self.pool,
            config_dir=self.config_dir,
            catalog=CATALOG,
            models=ModelGateway({"default": "scripted"}, build=lambda _id: model),
            tools=self.tools or ToolGateway({"redmine": self.fake.server}),
            chat=self.chat,
            limits=self.limits,
            max_attempts=self.max_attempts,
            outer=[self.gate],
            lease_seconds=self.lease,
            directory=self.directory or TeamFileDirectory(team_file(self.config_dir)),
        )

    async def drain(
        self, *, lease: float = 30.0, wait_for_leases: float = 0.0, skip_backoff: bool = False
    ) -> int:
        """Run jobs one at a time until none is left, as the worker does (errors are retried
        later); return how many ran. With ``wait_for_leases``, also wait that long for jobs a
        dead worker still holds. ``skip_backoff`` makes a retried job ready at once."""
        self.lease = lease
        rt, ran = self.runtime(), 0
        deadline = time.monotonic() + wait_for_leases
        while True:
            async with self.pool.connection() as conn:
                if skip_backoff:
                    await conn.execute(
                        "UPDATE jobs SET available_at = now() WHERE status = 'queued'"
                    )
                job = await jobs.claim(conn, "test-worker", lease)
            if job is not None:
                try:
                    await execute(rt, job, "test-worker")
                except Exception as e:  # noqa: BLE001 - what the worker does too
                    await give_up_or_retry(rt, job, "test-worker", e)
                ran += 1
                continue
            if time.monotonic() >= deadline or not await self._held():
                return ran
            await asyncio.sleep(0.2)

    async def _held(self) -> bool:
        async with self.pool.connection() as conn:
            cur = await conn.execute("SELECT count(*) FROM jobs WHERE status = 'running'")
            row = await cur.fetchone()
        return bool(row and row[0])


def pending_call_id(conversation: dict[str, Any]) -> str:
    """The one tool call a waiting run's saved conversation waits on."""
    pending = conversation["deferred_tool_requests"]
    [call] = pending["approvals"] + pending["calls"]
    return call["tool_call_id"]
