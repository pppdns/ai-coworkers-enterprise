"""The seed check (R5): the real seed passes, and each kind of broken file fails with its reason."""

from __future__ import annotations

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
        (TICKETS, _public_people_ticket, "broader than its project's audience"),
        ("storylines/leaked-key.yaml", _drop_audience, "restricted[0].audience: Field required"),
    ],
)
def test_a_broken_seed_fails(tmp_path: Path, file: str, edit: Edit, message: str) -> None:
    root = tmp_path / "seed"
    shutil.copytree(SEED, root)
    path = root / file
    data = yaml.safe_load(path.read_text())
    edit(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))

    problems = [str(p) for p in check(root).problems]

    assert any(message in p and p.startswith(file) for p in problems), problems
