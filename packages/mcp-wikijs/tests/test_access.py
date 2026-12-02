"""Wiki.js's access rule as the server ports it (``access.may``): the permission a requester
needs, and which page rule decides when several match. The seed's audiences rely on these
precedences (a longer rule wins; at equal length, EXACT over REGEX over START; deny over allow),
and a wrong one shows a page to someone Wiki.js would refuse (D4)."""

from __future__ import annotations

import pytest
from coworkers_mcp_wikijs.access import Group, Page, Rule, may

READ = frozenset({"read:pages"})
R = ("read:pages",)


def allow(match: str, path: str, roles: tuple[str, ...] = R, locales: tuple = ()) -> Rule:
    return Rule(False, match, roles, path, locales)


def deny(match: str, path: str) -> Rule:
    return Rule(True, match, R, path)


# Everyone, with a restricted book and, in an open book, one narrower page; as the seed has them.
STAFF = Group(READ, (allow("START", ""), deny("START", "fin/"), deny("EXACT", "eng/salaries")))
FINANCE = Group(READ, (allow("REGEX", "^fin/"),))
LEADS = Group(READ, (allow("REGEX", "^eng/salaries$"),))


@pytest.mark.parametrize(
    ("groups", "page", "expected"),
    [
        ([STAFF], "eng/runbook", True),  # the root rule
        ([STAFF], "fin/budget", False),  # a restricted book: the longer deny wins
        ([STAFF, FINANCE], "fin/budget", True),  # its audience: the longer allow wins
        ([STAFF], "eng/salaries", False),  # a narrower page
        ([STAFF, FINANCE], "eng/salaries", False),  # another audience doesn't open it
        ([STAFF, LEADS], "eng/salaries", True),
        ([STAFF], "finance-faq", True),  # START matches on the text, so fin/ needs its slash
        ([Group(READ, (allow("START", "a/b"), deny("REGEX", "a/b")))], "a/b/c", False),
        ([Group(READ, (deny("START", "a/b"), allow("EXACT", "a/b")))], "a/b", True),
        ([Group(READ, (deny("REGEX", "abc"), allow("EXACT", "abc")))], "abc", True),
        ([Group(READ, (allow("END", "x/y"), deny("START", "x/y")))], "x/y", True),
        ([Group(READ, (allow("START", "a"),)), Group(READ, (deny("START", "a"),))], "a/b", False),
        ([Group(READ, (deny("START", "a"),)), Group(READ, (allow("START", "a"),))], "a/b", False),
        ([Group(READ, ())], "a", False),  # no rule matches
        ([Group(READ, (allow("START", "", roles=("write:pages",)),))], "a", False),
        ([Group(READ, (allow("START", "", locales=("de",)),))], "a", False),
        ([Group(READ, (allow("REGEX", "("),))], "a", False),  # a broken rule refuses
        ([Group(frozenset(), (allow("START", ""),))], "a", False),  # no global permission
        ([Group(frozenset({"manage:system"}))], "a", True),
        ([], "a", False),
    ],
)
def test_which_rule_decides(groups: list[Group], page: str, expected: bool) -> None:
    assert may(groups, ["read:pages"], Page(page)) is expected
    # Wiki.js's precedence doesn't depend on the order of the groups or their rules.
    backwards = [Group(g.permissions, g.rules[::-1]) for g in groups[::-1]]
    assert may(backwards, ["read:pages"], Page(page)) is expected


def test_a_tag_rule_matches_the_pages_tags() -> None:
    staff = Group(READ, (allow("START", ""), deny("TAG", "hr")))
    assert may([staff], ["read:pages"], Page("people/review", tags=("hr",))) is False
    assert may([staff], ["read:pages"], Page("people/review", tags=("ops",))) is True


def test_without_a_page_only_the_global_permission_counts() -> None:
    assert may([Group(READ)], ["read:pages"], None) is True
    assert may([Group(READ)], ["write:pages"], None) is False
