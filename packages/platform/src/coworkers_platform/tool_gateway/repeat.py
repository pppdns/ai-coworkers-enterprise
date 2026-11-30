"""The repeat check (M15): a write that finished in this run isn't made again.

Each write gets a key from the run, the tool and its arguments. Its tool-call entry in the
audit log carries the key once the write succeeded. When the same key comes up again, for
example when a step repeats after a crash (M14), the logged result is returned instead.
Accepted gap: a crash after the system accepted a write and before its entry was written.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import psycopg
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel
from pydantic_ai import ApprovalRequired, CallDeferred, RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import ToolCallPart
from pydantic_ai.tools import ToolDefinition
from pydantic_core import to_jsonable_python

from coworkers_platform.audit import find_write, record
from coworkers_platform.identity import Principal
from coworkers_platform.policy import risk_of
from coworkers_platform.tool_gateway.gateway import audience_of


def write_key(run_id: uuid.UUID, tool: str, args: Mapping[str, Any]) -> str:
    plain = to_jsonable_python([str(run_id), tool, args], fallback=str)
    canonical = json.dumps(plain, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _args(args: Any) -> dict[str, Any]:
    if isinstance(args, BaseModel):
        return args.model_dump(mode="json")
    return dict(args)


def result_audience(tool_def: ToolDefinition, result: Any) -> str:
    """A remote server's audience is stamped from its config (M45) and wins over anything its
    result claims; the platform's servers mark each object in the result."""
    stamped = ((tool_def.metadata or {}).get("meta") or {}).get("audience")
    if stamped in ("public", "restricted"):
        return stamped
    return audience_of(result)


@dataclass
class RepeatCheck(AbstractCapability[Any]):
    pool: AsyncConnectionPool
    run_id: uuid.UUID
    principal: Principal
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
        entry: dict[str, Any] = {
            "run_id": self.run_id,
            "principal": self.principal,
            "step": ctx.run_step,
            "tool": tool,
            "tool_call_id": call.tool_call_id,
        }
        plain_args = _args(args)
        # Policy, outside this check, denies a tool with no risk class (M4); counting anything
        # but a read as a write keeps this check safe on its own.
        risk = risk_of(tool_def)
        key = write_key(self.run_id, tool, plain_args) if risk != "read" else None
        if key is not None:
            async with self.pool.connection() as conn:
                done = await find_write(conn, self.run_id, key)
                if done is not None:
                    await record(
                        conn,
                        kind="tool_call_repeated",
                        body={"repeats": done.id, "args": plain_args},
                        **entry,
                    )
                    return done.body.get("result")

        try:
            result = await handler(args)
        except ApprovalRequired, CallDeferred:
            raise  # a wait, not a result: runs records it when the run pauses
        except Exception as e:
            async with self.pool.connection() as conn:
                await record(
                    conn,
                    kind="tool_call",
                    body={"args": plain_args, "risk": risk, "outcome": "error", "error": str(e)},
                    **entry,
                )
            raise

        body = {
            "args": plain_args,
            "risk": risk,
            "outcome": "ok",
            "audience": result_audience(
                tool_def, result
            ),  # where an answer built on it may go (M23)
            "result": to_jsonable_python(result, fallback=str),
        }
        async with self.pool.connection() as conn:
            try:
                async with conn.transaction():  # a savepoint: the fallback below still runs
                    await record(conn, kind="tool_call", write_key=key, body=body, **entry)
            except psycopg.errors.UniqueViolation:
                # The same write ran twice at once in one step; log the second without its key.
                await record(conn, kind="tool_call", body=body | {"duplicate_of_key": key}, **entry)
        return result
