"""``build``: one spec, one run, one Pydantic AI agent with the checks attached."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from psycopg_pool import AsyncConnectionPool
from pydantic_ai import Agent, DeferredToolRequests
from pydantic_ai.capabilities import AbstractCapability

from coworkers_platform.agents.limits import LimitError, RunLimits, merge_limits
from coworkers_platform.agents.progress import Progress, ReportFn
from coworkers_platform.agents.state import SaveState, SaveStateFn
from coworkers_platform.audit import AuditCapability
from coworkers_platform.identity import Principal
from coworkers_platform.management import LoadedSpec, PolicyLayers, RemoteServer
from coworkers_platform.model_gateway import ModelGateway
from coworkers_platform.policy import PolicyCheck
from coworkers_platform.tool_gateway import RepeatCheck, ToolGateway


class CompileError(Exception):
    pass


@dataclass(frozen=True)
class CompiledAgent:
    agent: Agent[None, str | DeferredToolRequests]
    limits: RunLimits


def build(
    loaded: LoadedSpec,
    *,
    run_id: uuid.UUID,
    principal: Principal,
    pool: AsyncConnectionPool,
    models: ModelGateway,
    tools: ToolGateway,
    defaults: RunLimits,
    save_state: SaveStateFn,
    policy: PolicyLayers,
    member: bool,
    remote: Mapping[str, RemoteServer] | None = None,
    outer: Sequence[AbstractCapability[Any]] = (),
    progress: ReportFn | None = None,
) -> CompiledAgent:
    """``policy`` holds the company and team layers, and ``member`` says whether the requester
    counts as a member of the agent's team (M9). ``remote`` holds the team's remote MCP servers
    the spec's tools name (M45). ``outer`` holds what wraps the platform's
    checks: tracing, and in tests the fakes that stand in for later wait sources. ``progress``
    hears the name of each tool call the policy check lets through (D9)."""
    spec = loaded.spec
    try:
        limits = merge_limits(defaults, spec.limits)
    except LimitError as e:
        raise CompileError(f"{loaded.team}/{loaded.agent}: {e}") from e
    names = ToolGateway.spec_names(spec.tools)
    capabilities: list[AbstractCapability[Any]] = [
        *outer,
        # The outermost check: it decides before any other check sees a tool call (M32).
        PolicyCheck(pool, run_id, principal, policy, spec.tools, member, names),
        *([Progress(progress, names)] if progress is not None else []),  # allowed calls only
        AuditCapability(pool, run_id, principal),
        RepeatCheck(pool, run_id, principal, names),
        SaveState(save_state),  # innermost: it saves what the others let through
    ]
    agent: Agent[None, str | DeferredToolRequests] = Agent(
        models.resolve(spec.model),
        name=f"{loaded.team}/{loaded.agent}",
        instructions=spec.instructions,
        toolsets=tools.toolsets(spec.tools, principal=principal, run_id=run_id, remote=remote),
        capabilities=capabilities,
        output_type=[str, DeferredToolRequests],
    )
    return CompiledAgent(agent, limits)
