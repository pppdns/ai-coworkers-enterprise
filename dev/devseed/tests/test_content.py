"""The content plan (R7): the seed day, planned link targets and how a link renders where."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from coworkers_devseed import content

SEED = Path(__file__).parents[3] / "dev" / "seed"
URLS = {
    "mattermost": "http://chat.example",
    "gitea": "http://git.example",
    "redmine": "http://tickets.example",
    "bookstack": "http://wiki.example",
}


@pytest.mark.parametrize(
    ("today", "monday"),
    [
        (date(2026, 12, 1), date(2026, 11, 30)),  # a Tuesday
        (date(2026, 11, 30), date(2026, 11, 30)),  # the Monday itself
        (date(2026, 12, 6), date(2026, 11, 30)),  # the Sunday after
        (date(2027, 1, 1), date(2026, 12, 28)),  # across a year
    ],
)
def test_the_seed_day_is_the_weeks_monday(today: date, monday: date) -> None:
    day = content.seed_day(today)
    assert (day.date(), day.tzinfo, day.hour) == (monday, UTC, 0)


@pytest.fixture(scope="module")
def seed() -> content.Content:
    return content.load(SEED, "meterwise", datetime(2026, 11, 30, tzinfo=UTC))


def test_tickets_are_numbered_by_creation_across_projects(seed: content.Content) -> None:
    numbers = [seed.links[t.key].number for t in seed.all_tickets()]
    assert numbers == list(range(1, len(numbers) + 1))
    # in creation order, whatever file or project each is in
    created = [t.at for t in seed.all_tickets()]
    assert created == sorted(created)
    assert seed.links["flaky-dedup-test-2"].number < seed.links["incident-ticket"].number


@pytest.mark.parametrize(
    ("text", "tool_type", "repo", "want"),
    [
        ("{ref:incident-ticket}", "tickets", "", "#{incident-ticket}"),
        ("{ref:incident-ticket}", "chat", "", "http://tickets.example/issues/{incident-ticket}"),
        ("{ref:restore-dedup-window}", "git", "event-pipeline", "#{restore-dedup-window}"),
        (
            "{ref:restore-dedup-window}",
            "git",
            "ledger",
            "meterwise/event-pipeline#{restore-dedup-window}",
        ),
        (
            "{ref:restore-dedup-window}",
            "tickets",
            "",
            "http://git.example/meterwise/event-pipeline/pulls/{restore-dedup-window}",
        ),
        (
            "{ref:postmortem}",
            "chat",
            "",
            "http://wiki.example/books/engineering/page/postmortem-duplicate-events-counted-twice-in-us-1",
        ),
        ("{ref:postmortem}", "docs", "", "<http://wiki.example/books/engineering/page/"),
        # A ticket in a page is a bare URL; only pages get the wiki's <…> form.
        ("{ref:incident-ticket}", "docs", "", "http://tickets.example/issues/{incident-ticket}"),
        ("on {date:-21d} and {date:+14d}", "chat", "", "on 2026-11-09 and 2026-12-14"),
    ],
)
def test_links_render_natively_inside_their_tool_and_as_urls_outside(
    seed: content.Content, text: str, tool_type: str, repo: str, want: str
) -> None:
    # numbers are planned from all the content, so read them from the plan
    for key in ("incident-ticket", "restore-dedup-window"):
        want = want.replace("{" + key + "}", str(seed.links[key].number))
    assert seed.render(text, tool_type, URLS, repo=repo).startswith(want)


@pytest.mark.parametrize(
    ("title", "slug"),
    [
        ("Postmortem: duplicate events counted twice in us-1", "postmortem-duplicate-events-counted-twice-in-us-1"),
        ("Who to ask @ IT", "who-to-ask-at-it"),
        ("Café  rules -- 2026", "cafe-rules-2026"),
        ("snake_case title", "snake-case-title"),
    ],
)  # fmt: skip
def test_page_slugs_follow_the_wikis_rules(title: str, slug: str) -> None:
    assert content.slug(title) == slug
