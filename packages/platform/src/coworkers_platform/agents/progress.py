"""The run's progress, shown to the requester as it goes (D9, M35): each tool call the policy
check let through adds its name to the progress post. Names only, never arguments or results,
so the post is safe in any channel. A failed post never fails the run."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic_ai import RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import ToolCallPart
from pydantic_ai.tools import ToolDefinition

log = logging.getLogger(__name__)

ReportFn = Callable[[str], Awaitable[None]]


@dataclass
class Progress(AbstractCapability[Any]):
    report: ReportFn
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
        try:
            await self.report(self.names.get(call.tool_name, call.tool_name))
        except Exception:
            log.warning("couldn't update the progress post", exc_info=True)
        return await handler(args)
