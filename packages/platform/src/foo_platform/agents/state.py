"""Saves the run's conversation after every step of the loop (M14).

After a tools step, that step's tool results aren't in ``ctx.messages`` yet: Pydantic AI adds
them with the next model request. They're saved with the step anyway, or a restart would make
the step's tool calls again (spike 6, docs/research/pydantic-ai-loop/).
"""

from __future__ import annotations

import copy
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from pydantic_ai import Conversation, ModelRequestNode, RunContext
from pydantic_ai.capabilities import AbstractCapability

SaveStateFn = Callable[[Conversation], Awaitable[None]]


@dataclass
class SaveState(AbstractCapability[Any]):
    save: SaveStateFn

    async def after_node_run(self, ctx: RunContext[Any], *, node: Any, result: Any) -> Any:
        messages = list(ctx.messages)
        if isinstance(result, ModelRequestNode):
            messages.append(result.request)  # this step's tool results ride on the next request
        conversation = Conversation(messages=messages, usage=copy.copy(ctx.usage))
        if ctx.conversation_id is not None:
            conversation.conversation_id = ctx.conversation_id
        await self.save(conversation)
        return result
