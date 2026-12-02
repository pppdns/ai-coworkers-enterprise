"""The tool gateway: identity travels in each call's metadata, and a finished write isn't made
again in the same run (M4, M15)."""

import uuid

import pytest
from fakes.redmine import FakeRedmine
from psycopg_pool import AsyncConnectionPool
from pydantic_ai import Agent
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from coworkers_platform.audit import for_run
from coworkers_platform.identity import AccountError, Principal
from coworkers_platform.tool_gateway import RepeatCheck, ToolGateway, write_key

CAROL = Principal("carol.wu", "triage", "eng-platform")
TOOLS = ["redmine.search_issues", "redmine.create_issue"]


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


def _agent(
    fake: FakeRedmine, model: FunctionModel, run_id: uuid.UUID, caps: list, accounts=None
) -> Agent:
    gateway = ToolGateway({"redmine": fake.server}, accounts)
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
            "requester": "carol.wu",
            "run": str(run_id),
        }
    ]


class Mapped:
    """Carol's Redmine account is ``cwu``; Dan has none; Erin's can't be looked up."""

    async def account(self, connector: str, login: str) -> str | None:
        assert connector == "redmine"
        if login == "erin":
            raise AccountError("Redmine didn't answer")
        return {"carol.wu": "cwu", "fay": "fay@corp.example"}.get(login)

    async def bot_account(self, connector: str, bot: str) -> str | None:
        return None


@pytest.mark.parametrize(
    ("requester", "act_as", "failure"),
    [
        ("carol.wu", "cwu", None),  # the tool's own account, not the chat login (D38)
        ("dan", None, "the requester has no account in redmine"),  # never "dan" instead
        ("erin", None, "couldn't look up the requester's account"),
    ],
)
async def test_each_tool_gets_the_requesters_own_account(
    requester: str, act_as: str | None, failure: str | None
) -> None:
    fake, run_id = FakeRedmine(), uuid.uuid7()
    seen: list[str] = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if sum(isinstance(m, ModelResponse) for m in messages) == 0:
            return ModelResponse(parts=[ToolCallPart("redmine_search_issues", {"query": "x"})])
        seen.extend(
            str(p.content) for m in messages for p in m.parts if isinstance(p, ToolReturnPart)
        )
        return ModelResponse(parts=[TextPart("done")])

    principal = Principal(requester, "triage", "eng-platform")
    gateway = ToolGateway({"redmine": fake.server}, Mapped())
    toolsets = gateway.toolsets(TOOLS, principal=principal, run_id=run_id)
    await Agent(FunctionModel(respond), toolsets=toolsets).run("hi")
    if failure is None:
        assert [(c["act_as"], c["requester"]) for c in fake.calls] == [(act_as, requester)]
    else:
        assert fake.calls == []  # the tool was never called
        assert any(failure in text for text in seen)


class Bots(Mapped):
    """The ``standup`` bot's Redmine account is ``standup-it``; ``lonely`` has none (D40)."""

    async def bot_account(self, connector: str, bot: str) -> str | None:
        return {"standup": "standup-it"}.get(bot)


@pytest.mark.parametrize(
    ("requester", "bot", "act_as", "as_bot", "failure"),
    [
        # Someone asked: the call is theirs, whatever the bot (D4).
        ("carol.wu", "standup", "cwu", False, None),
        # Nobody asked (a schedule): the bot's own account, marked so (D40).
        (None, "standup", "standup-it", True, None),
        (None, "lonely", None, False, "the bot lonely has no account in redmine"),
        # No bot to act as: no account is named, and the real servers refuse (M4).
        (None, None, None, False, None),
    ],
)
async def test_a_run_nobody_asked_for_acts_as_its_bot(
    requester: str | None, bot: str | None, act_as: str | None, as_bot: bool, failure: str | None
) -> None:
    fake, run_id = FakeRedmine(), uuid.uuid7()
    seen: list[str] = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if sum(isinstance(m, ModelResponse) for m in messages) == 0:
            return ModelResponse(parts=[ToolCallPart("redmine_search_issues", {"query": "x"})])
        seen.extend(
            str(p.content) for m in messages for p in m.parts if isinstance(p, ToolReturnPart)
        )
        return ModelResponse(parts=[TextPart("done")])

    principal = Principal(requester, "standup", "it")
    gateway = ToolGateway({"redmine": fake.server}, Bots())
    toolsets = gateway.toolsets(TOOLS, principal=principal, run_id=run_id, bot=bot)
    await Agent(FunctionModel(respond), toolsets=toolsets).run("hi")
    if failure is None:
        [call] = fake.calls
        assert (call["act_as"], call.get("as_bot", False)) == (act_as, as_bot)
    else:
        assert fake.calls == []  # the tool was never called
        assert any(failure in text for text in seen)


@pytest.mark.parametrize(
    ("requester", "named"),
    # None, no answer, or an email (BookStack's accounts, for everyone): unnamed.
    [("carol.wu", {"redmine": "cwu"}), ("dan", {}), ("erin", {}), ("fay", {})],
)
async def test_the_first_prompt_names_only_accounts_other_than_the_login(
    requester: str, named: dict[str, str]
) -> None:
    gateway = ToolGateway({"redmine": FakeRedmine().server}, Mapped())
    assert await gateway.other_accounts(requester, TOOLS) == named
    assert (
        await ToolGateway({"redmine": FakeRedmine().server}).other_accounts(requester, TOOLS) == {}
    )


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
