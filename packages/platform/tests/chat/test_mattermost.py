"""Where an answer may go (M23, H8), and approval buttons nobody can forge (S13)."""

import os
import uuid
from collections.abc import Callable

import pytest

from foo_platform.chat import Action, goes_to_dm, sign_action, verify_action


@pytest.mark.parametrize(
    ("channel_type", "private", "dm"),
    [
        ("O", False, False),  # public channel, public sources: in the thread
        ("O", True, True),  # public channel, a restricted source: to the requester's DM
        ("P", True, True),  # private channels too: the coarse check (S22)
        ("G", True, True),
        ("D", True, False),  # already the requester's DM with the bot
    ],
)
def test_an_answer_from_a_restricted_source_goes_to_the_dm(
    channel_type: str, private: bool, dm: bool
) -> None:
    assert goes_to_dm(channel_type, private) is dm


KEY = os.urandom(32).hex()
ACTION = Action("gateway-triage", uuid.uuid4(), "call-1", approved=True)


def test_a_signed_button_is_accepted() -> None:
    assert verify_action(KEY, sign_action(KEY, ACTION)) == ACTION


@pytest.mark.parametrize(
    "forge",
    [
        lambda c: c | {"approved": False},  # a decline turned into an approval, or back
        lambda c: c | {"run_id": str(uuid.uuid4())},  # another run's call
        lambda c: c | {"bot": "other-bot"},
        lambda c: c | {"sig": sign_action(os.urandom(32).hex(), ACTION)["sig"]},  # another key
        lambda c: {k: v for k, v in c.items() if k != "sig"},
        lambda c: c | {"run_id": "not-a-uuid"},
    ],
)
def test_a_forged_button_is_refused(forge: Callable[[dict], dict]) -> None:
    assert verify_action(KEY, forge(sign_action(KEY, ACTION))) is None
