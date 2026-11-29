"""The tool gateway: identity travels in each call's metadata, a tool without a risk class
never runs, and a finished write isn't made again in the same run (M4, M10, M15)."""

import uuid

import pytest
from fakes.redmine import FakeRedmine
from psycopg_pool import AsyncConnectionPool
from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from foo_platform.audit import for_run
from foo_platform.identity import Principal
from foo_platform.tool_gateway import RepeatCheck, ToolGateway, write_key

CAROL = Principal("carol.wu", "triage", "eng-api-gateway")
TOOLS = ["redmine.search_issues", "redmine.create_issue", "redmine.unclassified"]


def test_a_write_key_names_the_run_the_tool_and_the_arguments() -> None:
    run, other = uuid.uuid7(), uuid.uuid7()
    key = write_key(run, "redmine.create_issue", {"subject": "a", "project": "p"})
    assert key == write_key(run, "redmine.create_issue", {"project": "p", "subject": "a"})
    assert key != write_key(other, "redmine.create_issue", {"subject": "a", "project": "p"})
    assert key != write_key(run, "redmine.create_issue", {"subject": "b", "project": "p"})
    assert key != write_key(run, "redmine.close_issue", {"subject": "a", "project": "p"})


def _calls(*calls: tuple[str, dict]) -> FunctionModel:
    """A model that makes each call in turn, one per step, then answers."""
    script = list(calls)

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        steps = sum(isinstance(m, ModelResponse) for m in messages)
        if steps < len(script):
            name, args = script[steps]
            return ModelResponse(parts=[ToolCallPart(name, args)])
        return ModelResponse(parts=[TextPart("done")])

    return FunctionModel(respond)


def _agent(fake: FakeRedmine, model: FunctionModel, run_id: uuid.UUID, caps: list) -> Agent:
    gateway = ToolGateway({"redmine": fake.server})
    toolsets = gateway.toolsets(TOOLS, principal=CAROL, run_id=run_id)
    return Agent(model, toolsets=toolsets, capabilities=caps)


async def test_the_requester_travels_in_the_call_metadata() -> None:
    fake, run_id = FakeRedmine(), uuid.uuid7()
    agent = _agent(fake, _calls(("redmine_search_issues", {"query": "deploy"})), run_id, [])
    await agent.run("hi")
    assert fake.calls == [
        {
            "tool": "search_issues",
            "args": {"query": "deploy"},
            "act_as": "carol.wu",
            "run": str(run_id),
        }
    ]


@pytest.mark.db
async def test_a_tool_without_a_risk_class_never_runs(db_url: str) -> None:
    from fakes.rows import insert_run

    async with AsyncConnectionPool(db_url, open=False) as pool:
        async with pool.connection() as conn:
            run_id = await insert_run(conn)
        fake = FakeRedmine()
        check = RepeatCheck(pool, run_id, CAROL, ToolGateway.spec_names(TOOLS))
        await _agent(fake, _calls(("redmine_unclassified", {})), run_id, [check]).run("hi")
        assert fake.calls == []
        async with pool.connection() as conn:
            [entry] = await for_run(conn, run_id)
        assert (entry.kind, entry.body["outcome"]) == ("tool_call", "refused")


@pytest.mark.db
async def test_a_finished_write_is_not_made_again(db_url: str) -> None:
    from fakes.rows import insert_run

    create = ("redmine_create_issue", {"subject": "Fix Friday deploys"})
    async with AsyncConnectionPool(db_url, open=False) as pool:
        async with pool.connection() as conn:
            run_id = await insert_run(conn)
        fake = FakeRedmine()
        check = RepeatCheck(pool, run_id, CAROL, ToolGateway.spec_names(TOOLS))
        other = ("redmine_create_issue", {"subject": "Another ticket"})
        await _agent(fake, _calls(create, create, other), run_id, [check]).run("hi")
        assert [c["args"]["subject"] for c in fake.calls] == [
            "Fix Friday deploys",
            "Another ticket",
        ]
        async with pool.connection() as conn:
            entries = await for_run(conn, run_id)
        assert [e.kind for e in entries] == ["tool_call", "tool_call_repeated", "tool_call"]
        assert entries[0].write_key and entries[2].write_key
