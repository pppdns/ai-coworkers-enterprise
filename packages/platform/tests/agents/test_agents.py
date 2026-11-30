"""Resuming from saved state repeats nothing that had finished (M14), and a spec's limits can
only lower the platform's (M17)."""

import uuid
from dataclasses import dataclass, field

import pytest
from fakes.redmine import FakeRedmine
from pydantic_ai import Agent, Conversation
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from coworkers_platform.agents import RunLimits, SaveState, merge_limits
from coworkers_platform.agents.limits import LimitError
from coworkers_platform.identity import Principal
from coworkers_platform.management import Limits
from coworkers_platform.tool_gateway import ToolGateway

DEFAULTS = RunLimits(steps=30, tokens=1000, cost_usd=5.0, seconds=600)


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        (Limits(), DEFAULTS),
        (Limits(steps=5, seconds=60), RunLimits(5, 1000, 5.0, 60)),
        (Limits(steps=30), DEFAULTS),  # equal is fine
    ],
)
def test_spec_limits_only_lower_the_defaults(spec: Limits, expected: RunLimits) -> None:
    assert merge_limits(DEFAULTS, spec) == expected


@pytest.mark.parametrize("spec", [Limits(steps=31), Limits(tokens=2000), Limits(cost_usd=6)])
def test_spec_limits_above_the_defaults_are_refused(spec: Limits) -> None:
    with pytest.raises(LimitError):
        merge_limits(DEFAULTS, spec)


def script(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    """Search, then file a ticket, then answer: decided by the results so far, like a model."""
    done = {p.tool_name for m in messages for p in m.parts if isinstance(p, ToolReturnPart)}
    if "redmine_search_issues" not in done:
        return ModelResponse(parts=[ToolCallPart("redmine_search_issues", {"query": "deploy"})])
    if "redmine_create_issue" not in done:
        return ModelResponse(parts=[ToolCallPart("redmine_create_issue", {"subject": "Fix it"})])
    return ModelResponse(parts=[TextPart("Ticket filed.")])


@dataclass
class Counted:
    model_calls: int = 0
    fake: FakeRedmine = field(default_factory=FakeRedmine)

    def agent(self, save: SaveState) -> Agent:
        def counting(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
            self.model_calls += 1
            return script(messages, info)

        tools = ToolGateway({"redmine": self.fake.server}).toolsets(
            ["redmine.search_issues", "redmine.create_issue"],
            principal=Principal("carol.wu", "triage", "eng-api-gateway"),
            run_id=uuid.uuid7(),
        )
        return Agent(FunctionModel(counting), toolsets=tools, capabilities=[save])


async def test_resuming_from_any_saved_step_repeats_nothing_finished() -> None:
    original = Counted()
    snapshots: list[tuple[Conversation, int, int]] = []

    async def save(conversation: Conversation) -> None:
        snapshots.append((conversation, original.model_calls, len(original.fake.calls)))

    result = await original.agent(SaveState(save)).run("File a ticket about the Friday deploys")
    assert result.output == "Ticket filed."
    total_model, total_tools = original.model_calls, len(original.fake.calls)
    assert (total_model, total_tools) == (3, 2)

    # Every save but the last (the run's end, which runs stores itself) is a crash point.
    for conversation, model_so_far, tools_so_far in snapshots[:-1]:
        resumed = Counted()

        async def ignore(_: Conversation) -> None:
            return None

        again = await resumed.agent(SaveState(ignore)).run(conversation=conversation)
        assert again.output == "Ticket filed."
        assert resumed.model_calls == total_model - model_so_far
        assert len(resumed.fake.calls) == total_tools - tools_so_far
        # Usage carries over, so run limits cover the whole run (M17).
        assert again.usage.requests == total_model
