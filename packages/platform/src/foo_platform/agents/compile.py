"""``build``: one spec, one run, one Pydantic AI agent with the checks attached."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from psycopg_pool import AsyncConnectionPool
from pydantic_ai import Agent, DeferredToolRequests
from pydantic_ai.capabilities import AbstractCapability

from foo_platform.agents.limits import LimitError, RunLimits, merge_limits
from foo_platform.agents.state import SaveState, SaveStateFn
from foo_platform.audit import AuditCapability
from foo_platform.identity import Principal
from foo_platform.management import LoadedSpec
from foo_platform.model_gateway import ModelGateway
from foo_platform.tool_gateway import RepeatCheck, ToolGateway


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
    outer: Sequence[AbstractCapability[Any]] = (),
) -> CompiledAgent:
    """``outer`` holds the capabilities that wrap all the others, tracing first. MS2 puts the
    policy check there, so it decides before any other check sees a tool call (M32)."""
    spec = loaded.spec
    try:
        limits = merge_limits(defaults, spec.limits)
    except LimitError as e:
        raise CompileError(f"{loaded.team}/{loaded.agent}: {e}") from e
    capabilities: list[AbstractCapability[Any]] = [
        *outer,
        AuditCapability(pool, run_id, principal),
        RepeatCheck(pool, run_id, principal, ToolGateway.spec_names(spec.tools)),
        SaveState(save_state),  # innermost: it saves what the others let through
    ]
    agent: Agent[None, str | DeferredToolRequests] = Agent(
        models.resolve(spec.model),
        name=f"{loaded.team}/{loaded.agent}",
        instructions=spec.instructions,
        toolsets=tools.toolsets(spec.tools, principal=principal, run_id=run_id),
        capabilities=capabilities,
        output_type=[str, DeferredToolRequests],
    )
    return CompiledAgent(agent, limits)
