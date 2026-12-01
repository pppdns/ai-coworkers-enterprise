"""Chat in, events out, through any chat connector (M19, R10): only people start runs (D15),
an answer is submitted as whoever clicked, never as the requester (S13), and a forged or stale
button changes nothing."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from coworkers_platform.api.intake import BAD_BUTTON, NOT_STARTED, NOT_YOURS, TRY_AGAIN, ChatIntake
from coworkers_platform.chat import Action, FakeChat, Incoming
from coworkers_platform.events import Event
from coworkers_platform.management import Catalog, LoadedSpec, Spec
from coworkers_platform.runs import IntakeError

SPEC = Spec(version=2, description="d", model="default", instructions="Help.")
AGENT = LoadedSpec("t", "helper", "v1", SPEC)
REPLY_TO = {"root_id": "r1"}
PERSON, BOT_USER = "u-person", "u-bot"


def _intake(outcome: str | Exception) -> tuple[ChatIntake, FakeChat, list[Event]]:
    chat = FakeChat(users={PERSON: "lena", BOT_USER: None}, bot_names=["helper"])
    submitted: list[Event] = []

    async def submit(_pool: Any, event: Event, **_: Any) -> str:
        submitted.append(event)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    catalog = Catalog({}, frozenset())
    intake = ChatIntake(cast(Any, None), Path(), catalog, chat, {"helper": AGENT}, submit)
    return intake, chat, submitted


@pytest.mark.parametrize(
    ("sender", "outcome", "submits", "acknowledged", "notice"),
    [
        (PERSON, "started", True, True, None),
        (PERSON, "duplicate", True, False, None),  # the same message twice: nothing new
        (PERSON, IntakeError("the agent is off"), True, False, "the agent is off"),
        (BOT_USER, "started", False, False, None),  # bots never start runs (D15)
    ],
)
async def test_a_message_becomes_an_event_from_the_chat_connector(
    sender: str,
    outcome: str | Exception,
    submits: bool,
    acknowledged: bool,
    notice: str | None,
) -> None:
    intake, chat, submitted = _intake(outcome)
    msg = Incoming("helper", "m1", sender, "any ticket?", datetime.now(UTC), REPLY_TO)
    await intake.on_message(msg)
    assert bool(submitted) is submits
    if submits:
        [event] = submitted
        assert (event.source, event.requester, event.reply_to) == ("fake", "lena", REPLY_TO)
        assert event.dedup_key == "fake:post:m1:t/helper"
    assert bool(chat.acknowledged) is acknowledged
    if notice is None:
        assert chat.notices == []
    else:
        assert chat.notices == [(REPLY_TO, NOT_STARTED.format(reason=notice))]


ACTION = Action("helper", uuid.uuid4(), "call-1", approved=True)


@pytest.mark.parametrize(
    ("click", "outcome", "response", "submits"),
    [
        ({"key": None, "user": PERSON}, "answered", {"verdict": "Approved by @lena"}, True),
        ({"key": None, "user": PERSON}, "refused", {"refused": NOT_YOURS}, True),  # not theirs
        ({"key": "00" * 32, "user": PERSON}, "answered", {"refused": BAD_BUTTON}, False),
        ({"key": None, "user": "u-gone"}, "answered", {"refused": TRY_AGAIN}, False),
        ({"key": None, "user": BOT_USER}, "answered", {"refused": NOT_YOURS}, False),
        ({"key": None, "user": PERSON, "bot": "other"}, "answered", {"refused": BAD_BUTTON}, False),
    ],
)
async def test_an_answer_counts_only_as_whoever_clicked(
    click: dict[str, Any], outcome: str, response: dict[str, Any], submits: bool
) -> None:
    intake, chat, submitted = _intake(outcome)
    action = Action(click.get("bot", ACTION.bot), ACTION.run_id, ACTION.tool_call_id, True)
    assert await intake.on_action(chat.click(action, click["user"], key=click["key"])) == response
    assert bool(submitted) is submits
    if submits:
        [event] = submitted
        # Submitted as the clicker: runs.submit counts it only if that's the requester (S13).
        assert (event.kind, event.source, event.requester) == ("approval", "fake", "lena")


async def test_the_intake_listens_only_for_the_bots_of_agents_that_are_on() -> None:
    intake, chat, submitted = _intake("started")
    chat.bot_names.append("off-bot")  # a bot whose agent is off keeps its token (D32)
    intake.start()
    for bot in ("helper", "off-bot"):
        await chat.send(Incoming(bot, f"m-{bot}", PERSON, "hi", datetime.now(UTC), REPLY_TO))
    await chat._queue("helper").join()
    await intake.stop()
    assert [e.dedup_key for e in submitted] == ["fake:post:m-helper:t/helper"]
    assert chat._queue("off-bot").qsize() == 1  # nobody listened
