"""Running one job: start a run, or continue it after its answers arrived (M14).

The run continues from its last saved conversation, so the steps that finished aren't made
again; the repeat check covers a write in the step that was in flight (M15). A wait ends the
run in memory: its state is saved, and the answer starts it again later, in any process.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool
from pydantic_ai import (
    Conversation,
    DeferredToolRequests,
    DeferredToolResults,
    ToolDenied,
    UsageLimitExceeded,
)
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import ModelResponse, TextPart

from foo_platform import audit, jobs
from foo_platform.agents import CompileError, RunLimits, build
from foo_platform.chat import ChatInterface, PendingCall
from foo_platform.jobs import Job
from foo_platform.management import SpecError, load_spec
from foo_platform.model_gateway import ModelGateway, ModelGatewayError
from foo_platform.runs import store
from foo_platform.tool_gateway import ToolGateway, ToolGatewayError

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Runtime:
    """What a worker needs to run jobs. Tests build it with fakes (M37)."""

    pool: AsyncConnectionPool
    config_dir: Path
    models: ModelGateway
    tools: ToolGateway
    chat: ChatInterface
    limits: RunLimits
    max_attempts: int
    outer: Sequence[AbstractCapability[Any]] = ()


class RunFailed(Exception):
    """A failure that retrying can't fix: the run fails at once."""


def _results(pending: DeferredToolRequests, answers: dict[str, Any]) -> DeferredToolResults:
    approvals: dict[str, bool | ToolDenied] = {}
    for call in pending.approvals:
        answer = answers[call.tool_call_id]
        reason = answer.get("reason") or "The requester declined."
        approvals[call.tool_call_id] = True if answer["approved"] else ToolDenied(reason)
    calls = {c.tool_call_id: answers[c.tool_call_id]["result"] for c in pending.calls}
    return pending.build_results(approvals=approvals, calls=calls)


def _pending_calls(pending: DeferredToolRequests) -> list[PendingCall]:
    out = [
        PendingCall(c.tool_call_id, c.tool_name, c.args_as_dict(), "approval")
        for c in pending.approvals
    ]
    out += [
        PendingCall(c.tool_call_id, c.tool_name, c.args_as_dict(), "external")
        for c in pending.calls
    ]
    return out


def _last_text(conversation: Conversation | None) -> str:
    if conversation is not None:
        for message in reversed(conversation.messages):
            if isinstance(message, ModelResponse):
                return "".join(p.content for p in message.parts if isinstance(p, TextPart))
    return ""


async def _first_prompt(conn: AsyncConnection, run: store.RunRow) -> str:
    cur = await conn.execute("SELECT payload->>'text' FROM events WHERE id = %s", (run.event_id,))
    row = await cur.fetchone()
    return row[0] if row and row[0] else ""


async def execute(rt: Runtime, job: Job, owner: str) -> None:
    async with rt.pool.connection() as conn:
        run = await store.load(conn, job.run_id)
    if run is None:
        async with rt.pool.connection() as conn:
            await jobs.fail(conn, job.id, owner, "run not found")
        return
    if run.status in ("done", "waiting", "failed"):
        # The run settled but the worker stopped before its post or the job's end: finish
        # those. The post can repeat; a lost one can't happen (accepted, M14).
        await _notify(rt, run)
        async with rt.pool.connection() as conn:
            await jobs.finish(conn, job.id, owner)
        return
    if job.attempts > rt.max_attempts:
        await _fail(rt, run, job, owner, f"gave up after {rt.max_attempts} attempts")
        return
    try:
        await _run(rt, run, job, owner)
    except RunFailed as e:
        await _fail(rt, run, job, owner, str(e))


async def _run(rt: Runtime, run: store.RunRow, job: Job, owner: str) -> None:
    try:
        loaded = load_spec(rt.config_dir, run.team, run.agent)
    except SpecError as e:
        raise RunFailed(str(e)) from e
    principal = run.principal
    conversation = run.loaded_conversation()

    async def save(state: Conversation) -> None:
        async with rt.pool.connection() as conn:
            await store.save_conversation(conn, run.id, state)

    try:
        compiled = build(
            loaded,
            run_id=run.id,
            principal=principal,
            pool=rt.pool,
            models=rt.models,
            tools=rt.tools,
            defaults=rt.limits,
            save_state=save,
            outer=rt.outer,
        )
    except (CompileError, ModelGatewayError, ToolGatewayError) as e:
        raise RunFailed(str(e)) from e

    remaining = compiled.limits.seconds - run.active_seconds
    if remaining <= 0:
        raise RunFailed(f"time limit of {compiled.limits.seconds:g} s reached")

    prompt = ""
    async with rt.pool.connection() as conn:
        first = conversation is None
        await store.set_status(
            conn, run.id, "running", spec_version=loaded.version if first else None
        )
        if first:
            await audit.record(
                conn,
                run_id=run.id,
                principal=principal,
                kind="run_started",
                body={"spec_version": loaded.version, "job": job.id},
            )
            prompt = await _first_prompt(conn, run)

    agent, usage_limits = compiled.agent, compiled.limits.usage_limits()
    started = time.monotonic()
    try:
        async with asyncio.timeout(remaining):
            if conversation is None:
                result = await agent.run(prompt, usage_limits=usage_limits)
            else:
                pending = conversation.deferred_tool_requests
                answered = _results(pending, run.answers) if pending else None
                result = await agent.run(
                    conversation=conversation,
                    deferred_tool_results=answered,
                    usage_limits=usage_limits,
                )
    except UsageLimitExceeded as e:
        raise RunFailed(f"run limit reached: {e}") from e
    except TimeoutError as e:
        raise RunFailed(f"time limit of {compiled.limits.seconds:g} s reached") from e
    finally:
        async with rt.pool.connection() as conn:
            await store.add_active_seconds(conn, run.id, time.monotonic() - started)

    output = result.output
    async with rt.pool.connection() as conn, conn.transaction():
        await store.save_conversation(conn, run.id, result.conversation)
        if isinstance(output, DeferredToolRequests):
            await store.set_status(conn, run.id, "waiting", clear_answers=True)
            for call in _pending_calls(output):
                await audit.record(
                    conn,
                    run_id=run.id,
                    principal=principal,
                    kind="approval_asked" if call.kind == "approval" else "tool_call",
                    tool=call.tool,
                    tool_call_id=call.tool_call_id,
                    body={"args": call.args, "outcome": "waiting", "wait": call.kind},
                )
        else:
            await store.set_status(conn, run.id, "done")
            await audit.record(
                conn,
                run_id=run.id,
                principal=principal,
                kind="run_finished",
                body={"requests": result.usage.requests, "tokens": result.usage.total_tokens},
            )
        settled = await store.load(conn, run.id)
    assert settled is not None
    await _notify(rt, settled)
    async with rt.pool.connection() as conn:
        await jobs.finish(conn, job.id, owner)


async def _fail(rt: Runtime, run: store.RunRow, job: Job, owner: str, reason: str) -> None:
    log.warning("run failed", extra={"run_id": str(run.id), "reason": reason})
    async with rt.pool.connection() as conn, conn.transaction():
        await store.set_status(conn, run.id, "failed", error={"reason": reason})
        await audit.record(
            conn, run_id=run.id, principal=run.principal, kind="run_failed", body={"reason": reason}
        )
        await jobs.fail(conn, job.id, owner, reason)
        failed = await store.load(conn, run.id)
    assert failed is not None
    await _notify(rt, failed)


async def _notify(rt: Runtime, run: store.RunRow) -> None:
    """Tell the requester where the run stands, through the chat interface."""
    if run.status == "done":
        await rt.chat.post_reply(run.reply_to, run.id, _last_text(run.loaded_conversation()))
    elif run.status == "waiting":
        conversation = run.loaded_conversation()
        pending = conversation.deferred_tool_requests if conversation else None
        calls = [c for c in _pending_calls(pending) if c.kind == "approval"] if pending else []
        if calls:
            await rt.chat.post_approval_request(run.reply_to, run.id, calls)
    elif run.status == "failed":
        reason = (run.error or {}).get("reason", "unknown error")
        await rt.chat.post_failure(run.reply_to, run.id, reason)


async def give_up_or_retry(rt: Runtime, job: Job, owner: str, error: BaseException) -> None:
    """After an error that retrying may fix: try again later, with a growing delay, until
    the attempts are used up (M16)."""
    message = f"{type(error).__name__}: {error}"
    async with rt.pool.connection() as conn:
        run = await store.load(conn, job.run_id)
    if run is None:
        return
    if job.attempts >= rt.max_attempts:
        await _fail(rt, run, job, owner, f"gave up after {job.attempts} attempts: {message}")
        return
    delay = min(60.0, 2.0**job.attempts) * random.uniform(0.5, 1.5)  # noqa: S311 - not crypto
    async with rt.pool.connection() as conn, conn.transaction():
        await store.set_status(conn, run.id, "queued")
        await jobs.retry_later(conn, job.id, owner, delay, message)
