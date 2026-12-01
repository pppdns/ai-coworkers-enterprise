"""Where an answer goes on Mattermost (D27, S22): in the thread it was asked in, with a note
when it drew on a restricted source, except in the requester's own DM with the bot."""

import pytest

from coworkers_platform.chat import SOURCE_NOTE
from coworkers_platform.connectors.mattermost import with_source_note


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
