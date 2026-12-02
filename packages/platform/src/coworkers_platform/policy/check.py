"""The policy check around every tool call (M9, M32): the outermost of the platform's checks,
so no tool runs without a decision, and every decision is audit-logged with the layer and the
rule that made it (S3). *Ask* pauses the run for the requester's approval (M10, S13); a run
without a requester, such as a scheduled one, has nobody to ask, so there *ask* is a refusal
(D40)."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from psycopg_pool import AsyncConnectionPool
from pydantic_ai import ApprovalRequired, RunContext, ToolFailed
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import ToolCallPart
from pydantic_ai.tools import ToolDefinition

from coworkers_platform.audit import record
from coworkers_platform.identity import Principal
from coworkers_platform.management import PolicyLayers
from coworkers_platform.policy.engine import RISKS, decide


def risk_of(tool_def: ToolDefinition) -> str | None:
    """The risk class a tool declares in its MCP metadata (``meta.risk``, M10), if a known one."""
    meta = (tool_def.metadata or {}).get("meta") or {}
    risk = meta.get("risk")
    return risk if risk in RISKS else None


@dataclass
class PolicyCheck(AbstractCapability[Any]):
    pool: AsyncConnectionPool
    run_id: uuid.UUID
    principal: Principal
    layers: PolicyLayers
    agent_tools: Sequence[str]  # the spec's tools list: the agent's layer
    member: bool  # whether the requester counts as a member of the run's team
    names: Mapping[str, str]  # the model's tool name → the spec's

    async def wrap_tool_execute(
        self,
        ctx: RunContext[Any],
        *,
        call: ToolCallPart,
        tool_def: ToolDefinition,
        args: Any,
        handler: Any,
    ) -> Any:
        tool = self.names.get(call.tool_name, call.tool_name)
        risk = risk_of(tool_def)
        decision = decide(self.layers, self.agent_tools, tool, risk, self.member)
        approved = bool(ctx.tool_call_approved)
        # Nobody can approve a call in a run nobody asked for: the ask is a refusal.
        unanswerable = decision.effect == "ask" and self.principal.requester is None
        effect = "deny" if unanswerable else decision.effect
        async with self.pool.connection() as conn:
            await record(
                conn,
                run_id=self.run_id,
                principal=self.principal,
                kind="policy_decision",
                step=ctx.run_step,
                tool=tool,
                tool_call_id=call.tool_call_id,
                body={
                    "effect": effect,
                    "asked": unanswerable,
                    "layer": decision.layer,
                    "rule": decision.rule,
                    "answers": [
                        {"layer": a.layer, "effect": a.effect, "rule": a.rule}
                        for a in decision.answers
                    ],
                    "risk": risk,
                    "member": self.member,
                    "approved": approved,
                },
            )
        if unanswerable:
            raise ToolFailed(f"{tool} needs a person's approval, and nobody asked for this run")
        if decision.effect == "deny":
            raise ToolFailed(f"{tool} is denied by policy (the {decision.layer} layer)")
        if decision.effect == "ask" and not approved:
            raise ApprovalRequired()
        return await handler(args)
