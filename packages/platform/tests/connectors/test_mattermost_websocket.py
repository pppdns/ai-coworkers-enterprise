"""Which Mattermost posts start a run (M19, D15): a person mentioning the bot in a channel, or
writing to it in a DM. Never the bot itself, other bots, integrations or system messages."""

import json
from typing import Any

import pytest

from coworkers_platform.connectors.mattermost.websocket import incoming

BOT, BOT_ID, LENA = "gateway-triage", "bot1", "lena1"


def _event(
    message: str = "@gateway-triage any ticket about VPN?",
    *,
    channel_type: str = "O",
    mentions: list[str] | None = None,
    **post: Any,
) -> dict[str, Any]:
    body = {"id": "p1", "channel_id": "c1", "user_id": LENA, "message": message, "create_at": 1}
    data = {"post": json.dumps(body | post), "channel_type": channel_type}
    if mentions is not None:
        data["mentions"] = json.dumps(mentions)
    return {"event": "posted", "data": data}


@pytest.mark.parametrize(
    ("event", "starts"),
    [
        (_event(mentions=[BOT_ID]), True),
        (_event("any ticket about VPN?", channel_type="D"), True),  # a DM needs no mention
        (_event("@someone-else look", mentions=["u9"]), False),
        (_event("no mention at all"), False),
        (_event(mentions=[BOT_ID], user_id=BOT_ID), False),  # its own post
        (_event(mentions=[BOT_ID], props={"from_bot": "true"}), False),
        (_event(mentions=[BOT_ID], props={"from_webhook": "true"}), False),
        (_event(mentions=[BOT_ID], type="system_add_to_channel"), False),
        (_event("@gateway-triage", mentions=[BOT_ID]), False),  # nothing asked
        ({"event": "typing", "data": {}}, False),
    ],
)
def test_which_posts_start_a_run(event: dict[str, Any], starts: bool) -> None:
    assert (incoming(event, BOT, BOT_ID) is not None) is starts


def test_a_reply_in_a_thread_keeps_its_thread_and_loses_the_mention() -> None:
    found = incoming(_event(mentions=[BOT_ID], root_id="root7"), BOT, BOT_ID)
    assert found is not None
    assert (found.reply_to["root_id"], found.message_id, found.text) == (
        "root7",
        "p1",
        "any ticket about VPN?",
    )
    started = incoming(_event(mentions=[BOT_ID]), BOT, BOT_ID)
    assert started is not None and started.reply_to["root_id"] == "p1"  # a new thread from it
