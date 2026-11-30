"""Where an answer goes (D27, S22), and approval buttons nobody can forge (S13)."""

import os
import uuid
from collections.abc import Callable

import pytest

from coworkers_platform.chat import Action, sign_action, verify_action, with_source_note
from coworkers_platform.chat.mattermost import SOURCE_NOTE


@pytest.mark.parametrize(
    ("channel_type", "restricted", "noted"),
    [
        ("O", False, False),  # public sources: just the answer
        ("O", True, True),  # a restricted source: still in the thread (D27), with the note
        ("P", True, True),
        ("D", True, False),  # the requester's own DM with the bot: nobody else reads it
    ],
)
def test_an_answer_stays_where_it_was_asked_and_says_when_its_source_is_restricted(
    channel_type: str, restricted: bool, noted: bool
) -> None:
    text = with_source_note("The answer.", channel_type, restricted)
    assert text.startswith("The answer.")
    assert (SOURCE_NOTE in text) is noted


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
