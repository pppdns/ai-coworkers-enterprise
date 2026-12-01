"""The open checks of D20 and M28, against the real upstreams (paid, a few cents a route).

A two-turn conversation with a tool call in each turn, through the model gateway's default
entry. It passes when the second turn, which sends the first turn's thinking blocks back,
is accepted; when the later requests read from the prompt cache; and when Pydantic AI can
price the run, which the cost limit needs (M17). Run with ``scripts/test-layer model``.
"""

from __future__ import annotations

import os

import pytest
from pydantic_ai import Agent
from pydantic_ai.messages import ModelResponse, ThinkingPart, ToolCallPart

from coworkers_platform.model_gateway import ModelGateway, Route
from coworkers_platform.settings import Settings

pytestmark = pytest.mark.live

KEYS = {"vercel": "AI_GATEWAY_API_KEY", "anthropic": "COWORKERS_ANTHROPIC_API_KEY"}

# Long enough to be cached: the models' minimum cacheable prompt is a few thousand tokens.
CATALOG = "\n".join(
    f"- svc-{i}: owned by team-{i % 37}, on call {['Mon', 'Tue', 'Wed', 'Thu', 'Fri'][i % 5]}, "
    f"tier {i % 3 + 1}, runbook https://wiki.example/runbooks/svc-{i}, depends on svc-{(i * 7) % 400}"
    for i in range(400)
)
INSTRUCTIONS = (
    "You answer questions about the company's services. Always call the owner tool before answering, "
    "and answer in one short sentence.\n\nThe service catalog:\n" + CATALOG
)


@pytest.mark.parametrize("route", ["vercel", "anthropic"])
async def test_a_multi_turn_run_with_tools_keeps_thinking_and_caching(route: Route) -> None:
    key = os.environ.get(KEYS[route])
    if not key:
        pytest.skip(f"no key for the {route} route: set {KEYS[route]}")
    models = Settings.model_fields["models"].default
    agent = Agent(
        ModelGateway.for_route(models, route, key).resolve("default"), instructions=INSTRUCTIONS
    )

    @agent.tool_plain
    def current_owner(service: str) -> str:
        """The team that owns a service now; the catalog may be out of date."""
        return f"{service} is owned by team-platform-{len(service)}"

    # A question that takes some reasoning, so the model thinks before its tool call: Opus 5.5
    # skips thinking on trivial steps (adaptive), and then there's no block to send back.
    first = await agent.run(
        "svc-7's catalog entry may be stale. Work out which service svc-7 depends on, then "
        "check who owns both now, and say whether it's the same team."
    )
    second = await agent.run("Same question for svc-12.", message_history=first.all_messages())

    responses = [m for m in second.all_messages() if isinstance(m, ModelResponse)]
    calls = [p for r in responses for p in r.parts if isinstance(p, ToolCallPart)]
    thinking = [p for r in responses for p in r.parts if isinstance(p, ThinkingPart)]
    report = [f"{route}: {len(calls)} tool calls, {len(thinking)} thinking parts"]
    report += [
        f"  {r.model_name} in={r.usage.input_tokens} cache_read={r.usage.cache_read_tokens}"
        for r in responses
    ]
    print("\n" + "\n".join([*report, f"  cost: ${second.usage.cost}"]))  # noqa: T201 - the layer's report

    assert len(calls) >= 2, "each turn should call the tool"
    assert any(p.signature for p in thinking), "no signed thinking block came back"
    assert all(r.usage.cache_read_tokens > 0 for r in responses[1:]), (
        "a later request missed the cache"
    )
    assert second.usage.cost is not None, (
        "the run couldn't be priced, so the cost limit can't apply"
    )
