"""The structure the seeders write (R6c): who is in each restricted place, from the real seed.

A permission table: a wrong member here becomes a person who can read what they shouldn't in
every tool, so each row names who must be in and who must stay out.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from coworkers_devseed.structure import Structure, load

SEED = Path(__file__).parents[3] / "dev" / "seed"


@pytest.fixture(scope="module")
def s() -> Structure:
    return load(SEED)


def _members(s: Structure, kind: str, key: str) -> frozenset[str]:
    match kind:
        case "channel":
            return next(c.members for c in s.channels if c.key == key)
        case "repo-reader":
            return next(r.readers for r in s.repos if r.key == key)
        case "role":
            return next(r.members for r in s.roles if r.name == key)
        case "team":
            return next(t.members for t in s.teams if t.key == key)
    raise ValueError(kind)


@pytest.mark.parametrize(
    ("kind", "key", "inside", "outside"),
    [
        ("channel", "hr-cases", ["fatima.benali"], ["rosa.lindqvist", "theo.vandermeer"]),
        ("channel", "leadership", ["marco.ferreira", "priya.raman"], ["noah.whitfield"]),
        ("channel", "payroll", ["theo.vandermeer", "naomi.fischer"], ["olivia.marsh"]),
        ("channel", "security", ["kwame.adeyemi", "henrik.aalto"], ["julia.becker"]),
        ("channel", "team-eng-billing", ["olivia.marsh", "noah.whitfield"], ["julia.becker"]),
        ("channel", "town-square", ["julia.becker", "rosa.lindqvist"], ["petra.novak"]),
        ("repo-reader", "infra", ["olivia.marsh"], ["marco.ferreira", "julia.becker"]),
        ("repo-reader", "it-tools", [], ["olivia.marsh", "marco.ferreira"]),
        (
            "role",
            "audience-book-finance-ops",
            ["theo.vandermeer", "rosa.lindqvist"],
            ["julia.becker"],
        ),
        ("role", "audience-book-people-confidential", ["fatima.benali"], ["rosa.lindqvist"]),
        ("team", "eng-ingest", ["tobias.brandt", "marco.ferreira"], ["petra.novak"]),
    ],
)
def test_restricted_places_hold_their_audience(
    s: Structure, kind: str, key: str, inside: list[str], outside: list[str]
) -> None:
    members = _members(s, kind, key)
    assert set(inside) <= members
    assert not set(outside) & members


def test_who_exists_and_where(s: Structure) -> None:
    infra = next(r for r in s.repos if r.key == "infra")
    assert infra.private and infra.writers == {"eng-ingest", "it"}
    people = next(p for p in s.projects if p.key == "people")
    assert people.private and people.owner == "people-ops" and not people.reporter_teams
    assert "data-platform" not in {t.key for t in s.teams}  # dissolved
    assert not s.person("petra.novak").active  # left: an account, no memberships
    assert "julia.becker" not in {p.login for p in s.accounts("git")}  # no_access: [git]
    assert "julia.becker" in {p.login for p in s.accounts("chat")}


@pytest.mark.parametrize(
    ("kind", "login", "email"),
    [
        ("git", "dalvarez", "diego.alvarez@meterwise.example"),  # another login only
        ("tickets", "diego", "diego@ledger.meterwise.example"),  # another login and email
        ("docs", "diego.alvarez", "diego.alvarez@meterwise.example"),
        ("chat", "diego.alvarez", "diego.alvarez@meterwise.example"),
    ],
)
def test_a_tool_knows_a_person_by_their_account_there(
    s: Structure, kind: str, login: str, email: str
) -> None:
    """R11: each tool's view names him by his account there, in its memberships too, and
    content, which names him by his own login, maps to it."""
    tool = s.for_tool(kind)
    me = tool.person("diego.alvarez")
    assert (me.login, me.email) == (login, email)
    assert tool.login("diego.alvarez") == login
    assert login in next(t.members for t in tool.teams if t.key == "eng-billing")
    assert sum(p.login == login for p in tool.people) == 1
