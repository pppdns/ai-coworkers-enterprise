"""The evals stop when a bot can't write as itself (R15c): a bot left without a credential
only logs a warning in setup, and every write it's asked for in a case would be refused."""

from __future__ import annotations

from typing import Any

import pytest

from coworkers_platform import connectors
from coworkers_platform.evals.runner import unwritable

GROUPS = {"help-bot": ["Editor"], "standup-it": ["Editor"]}


@pytest.mark.parametrize(
    ("writers", "missing"),
    [
        (  # every bot has one
            {
                "bookstack": {"help-bot": ("h@x", "t"), "standup-it": ("s@x", "t")},
                "wikijs": {"help-bot": ("h@x", "p")},
            },
            {},
        ),
        (  # one bot without, and a tool none of whose bots has one
            {"bookstack": {"help-bot": ("h@x", "t")}},
            {"bookstack": ["standup-it"], "wikijs": ["help-bot"]},
        ),
    ],
)
def test_the_bots_without_a_credential_to_write_with(
    writers: dict[str, Any], missing: dict[str, list[str]]
) -> None:
    def cfg(name: str, groups: dict[str, list[str]]) -> Any:
        return connectors.BY_NAME[name].settings(
            enabled=True, url=f"http://{name}", account_email="c@x", bot_groups=groups
        )

    enabled = {
        "bookstack": cfg("bookstack", GROUPS),
        "wikijs": cfg("wikijs", {"help-bot": ["Staff"]}),
        "redmine": cfg("redmine", GROUPS),  # it impersonates: its bots need none
    }
    assert unwritable(enabled, writers) == missing
