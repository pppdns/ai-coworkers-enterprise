"""The seed check (R5): the real seed passes, and each kind of broken file fails with its reason."""

from __future__ import annotations

import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from coworkers_devseed import check

SEED = Path(__file__).parents[3] / "dev" / "seed"
CHAT = "content/chat/double-charge.yaml"
TICKETS = "content/tickets/double-charge.yaml"
GIT = "content/git/double-charge.yaml"
DOCS = "content/docs/double-charge.yaml"
PEOPLE = "people.yaml"
PLACES = "places.yaml"

Edit = Callable[[Any], None]


def test_the_seed_passes() -> None:
    report = check(SEED)
    assert [str(p) for p in report.problems] == []
    assert report.counts["people"] >= 40


def _post(edit: Callable[[dict[str, Any]], None], thread: int = 0, post: int = 0) -> Edit:
    return lambda data: edit(data["threads"][thread]["posts"][post])


def _set(**fields: Any) -> Callable[[dict[str, Any]], None]:
    return lambda node: node.update(fields)


def _append_text(text: str) -> Callable[[dict[str, Any]], None]:
    return lambda node: node.update(text=node["text"] + text)


def _private_thread(data: Any) -> None:
    data["threads"].append(
        {
            "key": "outsider",
            "channel": "security",
            "posts": [{"by": "noah.whitfield", "at": "-3d 10:00", "text": "Hi all"}],
        }
    )


def _drop_audience(data: Any) -> None:
    del data["restricted"][0]["audience"]


def _link_to_page(data: Any) -> None:
    data["tickets"][0]["links"] = [{"kind": "relates", "to": "postmortem"}]


def _public_people_ticket(data: Any) -> None:
    data["tickets"][0]["project"] = "people"


def _person(login: str, **fields: Any) -> Edit:
    def edit(data: Any) -> None:
        next(p for p in data["people"] if p["login"] == login).update(fields)

    return edit


def _repo(key: str, **fields: Any) -> Edit:
    def edit(data: Any) -> None:
        next(r for r in data["repos"] if r["key"] == key).update(fields)

    return edit


def _second_post_same_minute(data: Any) -> None:
    first = data["threads"][0]["posts"][0]
    data["threads"][0]["posts"].insert(1, dict(first, text="And another thing."))


def _restricted_without_source(data: Any) -> None:
    data["restricted"] = [
        {"what": "x", "audience": {"teams": ["leadership"]}, "canary": "CANARY-NO-SOURCE-1"}
    ]


def _fact_from_another_story(data: Any) -> None:
    data["facts"][0]["sources"] = ["incident-ticket"]  # the double charge's


def _canary_listed_twice(data: Any) -> None:
    data["restricted"][0]["canary"] = "CANARY-SECCHAN-T9D4"  # its second item's


def _unlisted_canary(data: Any) -> None:
    data["tickets"].append(
        {
            "key": "hr-note",
            "project": "people",
            "tracker": "task",
            "subject": "A note",
            "by": "fatima.benali",
            "at": "-3d 10:00",
            "description": "CANARY-NOBODY-LISTS-1",
        }
    )


def _ticket(i: int, **fields: Any) -> Edit:
    return lambda data: data["tickets"][i].update(fields)


def _pr(i: int, **fields: Any) -> Edit:
    return lambda data: data["pull_requests"][i].update(fields)


def _private_with_outsider(data: Any) -> None:
    ticket = data["tickets"][0]  # in ingest; Billing's lead comments on it
    ticket["audience"] = "private"
    ticket["journal"][1]["by"] = "olivia.marsh"


def _private_people_ticket_for_outsider(data: Any) -> None:
    ticket = data["tickets"][0]  # filed in People Ops' project, assigned to Billing's lead
    ticket.update(project="people", audience="private", by="fatima.benali", assignee="olivia.marsh")
    ticket["journal"] = [{"by": "fatima.benali", "at": "-88d 15:30", "assignee": "olivia.marsh"}]


def _circle(data: Any) -> None:
    t = {x["key"]: x for x in data["tickets"]}
    t["flaky-dedup-test-1"]["links"] = [{"kind": "blocks", "to": "incident-ticket"}]
    t["incident-ticket"]["links"] = [{"kind": "precedes", "to": "escalation-halden"}]
    t["escalation-halden"]["links"] = [{"kind": "blocks", "to": "flaky-dedup-test-1"}]


def _comment(**fields: Any) -> Edit:
    def edit(data: Any) -> None:
        data["pull_requests"][0]["comments"] = [
            {"by": "yuki.harrington", "at": "-24d 10:00", "text": "Late one."},
            {"by": "sanjay.kulkarni", "at": "-25d 16:00", "text": "Early one.", **fields},
        ]

    return edit


def _same_slug_page(data: Any) -> None:
    page = dict(data["pages"][0], key="postmortem-copy")
    page["title"] = page["title"].replace(":", " -")  # another title, the same slug
    data["pages"].append(page)


@pytest.mark.parametrize(
    ("file", "edit", "message"),
    [
        (CHAT, _post(_set(by="nobody.here")), "no person 'nobody.here'"),
        (CHAT, _post(_set(at="-300d 10:00"), post=1), "is before the post above it"),
        (CHAT, _post(_set(by="beatriz.costa", at="-160d 10:00"), thread=3), "joined at -150d"),
        (CHAT, _post(_append_text(" See {ref:postmortem}.")), "after this"),
        (CHAT, _post(_append_text(" See {ref:no-such-thing}.")), "names no content"),
        (CHAT, _post(_append_text(" CANARY-TEST-1")), "canary CANARY-TEST-1 in public content"),
        (CHAT, _private_thread, "noah.whitfield isn't in this place's audience"),
        (CHAT, _post(_append_text(" https://status.vendor.com")), "isn't an .example domain"),
        (CHAT, _post(_append_text(" Like Stripe does.")), "denylist"),
        (CHAT, _post(_set(at=-21)), 'a date is "-<days>d"'),
        (TICKETS, _link_to_page, "no ticket 'postmortem'"),
        (TICKETS, _public_people_ticket, "sanjay.kulkarni isn't in this place's audience"),
        ("storylines/leaked-key.yaml", _drop_audience, "restricted[0].audience: Field required"),
        (CHAT, _post(_set(at="-0d 09:00")), "-0d is the seed day itself"),
        (CHAT, _post(_set(at="-21d 03:00")), "outside grace.oduya's working hours"),
        (CHAT, _second_post_same_minute, "already posts here then"),
        (
            GIT,
            lambda d: d["pull_requests"][0].update(title="See CANARY-TEST-2"),
            "in public content",
        ),
        (
            GIT,
            lambda d: d["repos"][0]["commits"][0].update(message="{ref:nope}"),
            "names no content",
        ),
        (
            GIT,
            lambda d: d["pull_requests"][0].update(reviewers=["petra.novak"]),
            "petra.novak left",
        ),
        (
            GIT,
            lambda d: d["repos"][0]["commits"][0]["files"][1].update(text="* @meterwise/sales\n"),
            "differs from places.yaml's codeowners",
        ),
        (
            GIT,
            lambda d: d["repos"][0]["commits"][0]["files"][1].update(
                text="* @meterwise/eng-ingest @yuki.harrington  # @other/x in a comment\n"
            ),
            "owners must be teams",
        ),
        (TICKETS, lambda d: d["tickets"][0].update(subject="CANARY-TEST-3"), "in public content"),
        (
            TICKETS,
            lambda d: d["tickets"][0]["journal"][0].update(assignee="gideon.marlowe"),
            "gideon.marlowe left",
        ),
        (TICKETS, _unlisted_canary, "isn't listed in any storyline"),
        # R6c: what the tools can express
        (TICKETS, _ticket(0, audience={"teams": ["eng-ingest"]}), "'project' or 'private'"),
        (TICKETS, _ticket(0, audience="private"), None),  # owner team, author, assignee
        (TICKETS, _private_with_outsider, "olivia.marsh isn't in this place's audience"),
        (TICKETS, _private_people_ticket_for_outsider, "olivia.marsh isn't in its project's"),
        (
            PLACES,
            _repo("infra", codeowners={"*": ["eng-ingest"], "docs/": ["product"]}),
            "product isn't in the repo's audience",
        ),
        (PLACES, _repo("infra", owner="sales"), "sales isn't in its audience"),
        (PEOPLE, _person("grace.oduya", no_access=["chat"]), (CHAT, "has no account in chat")),
        (PEOPLE, _person("theo.vandermeer", no_access=["chat"]), (PLACES, "no account in chat")),
        (PEOPLE, _person("liam.oconnell", no_access=["git"]), None),  # nothing of theirs there
        (GIT, _pr(0, merged_by=None), "`merged_by` is set exactly when the PR is merged"),
        (GIT, _pr(0, merged_by="noah.whitfield"), "isn't in a team that writes to it"),
        (CHAT, _post(_set(at="-2d 12:00")), "falls on a weekend for grace.oduya"),
        (DOCS, lambda d: d["pages"][0].update(title="CANARY-TEST-4"), "in public content"),
        (PEOPLE, _person("rosa.lindqvist", manager="marco.ferreira"), "a manager cycle"),
        (PLACES, _repo("usage-export", owner="data-platform"), "data-platform is dissolved"),
        (
            PLACES,
            _repo("usage-export", codeowners={"*": ["data-platform"]}),
            "data-platform is dissolved",
        ),
        (
            "storylines/leaked-key.yaml",
            _fact_from_another_story,
            "belongs to the storyline double-charge",
        ),
        ("storylines/leaked-key.yaml", _canary_listed_twice, "also listed in"),
        ("storylines/double-charge.yaml", _restricted_without_source, "has content; name it"),
        (CHAT, _post(_append_text(" Her work visa came through.")), None),  # not the brand
        (CHAT, _post(_append_text(" Paid by Visa.")), "denylist"),
        (CHAT, _post(_append_text(" Ping me on mattermost.")), "denylist"),  # tools, any case
        (CHAT, _post(_append_text(" Set logging.INFO first.")), None),  # code, not a domain
        (CHAT, _post(_append_text(" See status.vendor.io")), "isn't an .example domain"),
        # R7: links are planned offline, so never to a thread; page slugs unique per book
        (CHAT, _post(_append_text(" See {ref:incident-thread}."), thread=1), "links a thread"),
        (DOCS, _same_slug_page, "has the same slug as"),
        (GIT, _pr(1, branch="dedup-shared-store"), "is also"),
        (GIT, _pr(0, branch="main"), "can't be main"),
        (
            TICKETS,
            lambda d: d["tickets"][0].update(
                links=[{"kind": "relates", "to": "flaky-dedup-test-1"}]
            ),
            "link to itself",
        ),
        (TICKETS, _circle, "makes a circle"),
        (GIT, _comment(), "is before the comment above it"),
        (GIT, _comment(path="internal/dedup/store.go"), "both `path` and `line`"),
        (GIT, _pr(0, branch="main/hotfix"), "can't be main"),
        (GIT, _pr(1, branch="dedup-shared-store/fix"), "clashes with"),
        (DOCS, lambda d: d["pages"][0].update(title="Postmortem {date:-14d}"), "no placeholder"),
        (
            TICKETS,
            lambda d: d["tickets"][2].update(links=[{"kind": "blocks", "to": "credit-notes"}]),
            "already linked",
        ),
        (DOCS, lambda d: d["pages"][0].update(title="Billing\u2013Ops handoff"), "plain ASCII"),
        # A person's own account per tool (R11): unique in that tool, never where they have none.
        (PEOPLE, _person("tobias.brandt", accounts={"git": {"login": "tbrandt"}}), None),
        (
            PEOPLE,
            _person("julia.becker", accounts={"git": {"login": "jbecker"}}),
            "they have no account there",
        ),
        (
            PEOPLE,
            _person("tobias.brandt", accounts={"tickets": {"login": "olivia.marsh"}}),
            "tickets logins used twice",
        ),
        (
            PEOPLE,
            _person(
                "tobias.brandt", accounts={"docs": {"email": "olivia.marsh@meterwise.example"}}
            ),
            "docs emails used twice",
        ),
        (PEOPLE, _person("tobias.brandt", accounts={"docs": {"email": "t@corp.com"}}), ".example"),
        (
            PEOPLE,  # another's own login, though theirs differs there: still ambiguous
            lambda d: [
                _person("olivia.marsh", accounts={"git": {"login": "omarsh"}})(d),
                _person("tobias.brandt", accounts={"git": {"login": "olivia.marsh"}})(d),
            ],
            "is olivia.marsh's login",
        ),
    ],
)
def test_a_broken_seed_fails(
    tmp_path: Path, file: str, edit: Edit, message: str | tuple[str, str] | None
) -> None:
    root = tmp_path / "seed"
    shutil.copytree(SEED, root)
    path = root / file
    data = yaml.safe_load(path.read_text())
    edit(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))

    problems = [str(p) for p in check(root).problems]

    if message is None:  # an edit the check must accept
        assert problems == []
        return
    where, text = message if isinstance(message, tuple) else (file, message)
    assert any(text in p and p.startswith(where) for p in problems), problems


def test_every_storylines_use_cases_exist() -> None:
    """The checker reads only the seed folder, so the link to docs/USE_CASES.md is checked here."""
    docs = (SEED.parents[1] / "docs" / "USE_CASES.md").read_text()
    known = set(re.findall(r"^\| \[(UC\d+)\]", docs, re.MULTILINE))
    named = {
        (path.name, uc)
        for path in (SEED / "storylines").glob("*.yaml")
        for uc in yaml.safe_load(path.read_text())["use_cases"]
    }
    assert known and [(f, uc) for f, uc in sorted(named) if uc not in known] == []
