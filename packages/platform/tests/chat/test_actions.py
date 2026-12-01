"""Approval buttons nobody can forge (S13)."""

import os
import uuid
from collections.abc import Callable

import pytest

from coworkers_platform.chat import Action, sign_action, verify_action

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
