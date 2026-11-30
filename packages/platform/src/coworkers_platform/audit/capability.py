"""Records each model call, with its usage, as the run makes it (S3, M28 token accounting)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from psycopg_pool import AsyncConnectionPool
from pydantic_ai import RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import ModelResponse
from pydantic_ai.models import ModelRequestContext

from coworkers_platform.audit.log import record
from coworkers_platform.identity import Principal


@dataclass
class AuditCapability(AbstractCapability[Any]):
    pool: AsyncConnectionPool
    run_id: uuid.UUID
    principal: Principal

    async def after_model_request(
        self,
        ctx: RunContext[Any],
        *,
        request_context: ModelRequestContext,
        response: ModelResponse,
    ) -> ModelResponse:
        usage = response.usage
        async with self.pool.connection() as conn:
            await record(
                conn,
                run_id=self.run_id,
                principal=self.principal,
                kind="model_call",
                step=ctx.run_step,
                body={
                    "model": response.model_name,
                    "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens,
                    "tool_calls": [p.tool_name for p in response.tool_calls],
                    "finish_reason": response.finish_reason,
                    # USD, as Pydantic AI or the model gateway priced it; None if unpriced (M25).
                    "cost_usd": None if usage.cost is None else float(usage.cost),
                },
            )
        return response
