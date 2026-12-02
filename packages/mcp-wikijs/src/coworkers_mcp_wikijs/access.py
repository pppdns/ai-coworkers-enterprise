"""Wiki.js 2.5's access rule (``server/core/auth.js``, ``checkAccess``), ported so the server can
ask it for the requester before every read and write (M11). The platform calls Wiki.js with an
API key, which acts as its first admin, so Wiki.js itself can't apply the requester's rights.

A user's global permissions are the union of their groups' permissions. With ``manage:system``
they may do anything. Without one of the asked permissions they may do nothing. For a page, every
page rule of every group they're in that names one of the asked permissions and matches the
page's path takes part, and one decides:

- the rule with the longest ``path`` text wins;
- at equal length, by match kind: EXACT, then TAG, then REGEX, then END, then START;
- at equal length and kind, a deny that came first stays, and a deny that comes later replaces
  an allow;
- no matching rule is no access.

Unlike Wiki.js, which throws on a rule whose regex doesn't compile, this refuses access.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

# What each match kind yields to at equal length, as in Wiki.js.
YIELDS = {
    "START": ("END", "REGEX", "EXACT", "TAG"),
    "END": ("REGEX", "EXACT", "TAG"),
    "REGEX": ("EXACT", "TAG"),
    "TAG": ("EXACT",),
    "EXACT": (),
}


@dataclass(frozen=True)
class Rule:
    deny: bool
    match: str  # START, END, REGEX, TAG or EXACT
    roles: tuple[str, ...]  # the permissions it's about
    path: str
    locales: tuple[str, ...] = ()  # none: every locale


@dataclass(frozen=True)
class Group:
    permissions: frozenset[str]
    rules: tuple[Rule, ...] = ()


@dataclass(frozen=True)
class Page:
    path: str  # without a leading slash: ``engineering/runbook``
    locale: str = "en"
    tags: tuple[str, ...] = field(default_factory=tuple)


class _BadRule(Exception):
    pass


def may(groups: Iterable[Group], permissions: Sequence[str], page: Page | None) -> bool:
    """Whether a member of ``groups`` has one of ``permissions``, on ``page`` if one is given."""
    groups = list(groups)
    held = set().union(*(g.permissions for g in groups)) if groups else set()
    if "manage:system" in held:
        return True
    if not held.intersection(permissions):
        return False
    if page is None:
        return True
    state: tuple[bool, str | None, str] = (False, None, "")  # deny, match, the rule's path
    try:
        for group in groups:
            for rule in group.rules:
                if rule.locales and page.locale not in rule.locales:
                    continue
                if not set(rule.roles).intersection(permissions):
                    continue
                for _ in range(_matches(rule, page)):
                    state = _specific(rule, state)
    except _BadRule:
        return False
    deny, match, _path = state
    return match is not None and not deny


def _matches(rule: Rule, page: Page) -> int:
    """How many times the rule applies to the page: once, or once per matching tag."""
    match rule.match:
        case "START":
            return int(f"/{page.path}".startswith(f"/{rule.path}"))
        case "END":
            return int(page.path.endswith(rule.path))
        case "REGEX":
            try:
                return int(re.search(rule.path, page.path) is not None)
            except re.error as e:
                raise _BadRule(rule.path) from e
        case "TAG":
            return sum(1 for tag in page.tags if tag == rule.path)
        case "EXACT":
            return int(f"/{page.path}" == f"/{rule.path}")
        case _:
            return 0


def _specific(rule: Rule, state: tuple[bool, str | None, str]) -> tuple[bool, str | None, str]:
    """Wiki.js's ``_applyPageRuleSpecificity``: whether the rule replaces the current state."""
    deny, match, path = state
    if len(rule.path) == len(path):
        if match in YIELDS[rule.match]:
            return state
        if rule.match == match and deny and not rule.deny:
            return state
    elif len(rule.path) < len(path):
        return state
    return (rule.deny, rule.match, rule.path)
