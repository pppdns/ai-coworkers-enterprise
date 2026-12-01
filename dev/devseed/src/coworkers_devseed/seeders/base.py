"""What every connector's seeder shares (R6c): the tally of what it changed, and probes."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

import httpx

from coworkers_devseed.stack import StackError


@dataclass
class Changes:
    """What a run created, changed or found right, per kind of object. In a dry run nothing is
    written: ``apply`` returns False and the change is only counted and listed."""

    dry_run: bool = False
    created: Counter[str] = field(default_factory=Counter)
    changed: Counter[str] = field(default_factory=Counter)
    same: Counter[str] = field(default_factory=Counter)
    diff: list[str] = field(default_factory=list)

    def create(self, kind: str, what: str) -> bool:
        self.created[kind] += 1
        self.diff.append(f"+ {kind} {what}")
        return not self.dry_run

    def change(self, kind: str, what: str) -> bool:
        self.changed[kind] += 1
        self.diff.append(f"~ {kind} {what}")
        return not self.dry_run

    def ok(self, kind: str) -> None:
        self.same[kind] += 1

    @property
    def any(self) -> bool:
        return bool(self.diff)

    def summary(self) -> str:
        kinds = sorted(set(self.created) | set(self.changed) | set(self.same))
        parts = []
        for k in kinds:
            c, ch, s = self.created[k], self.changed[k], self.same[k]
            bits = [
                f"{c} created" if c else "",
                f"{ch} changed" if ch else "",
                f"{s} ok" if s else "",
            ]
            parts.append(f"{k}: " + ", ".join(b for b in bits if b))
        return "; ".join(parts)


# The platform's contract tests' own places (scripts/test-layer): the Redmine project, the Gitea
# repo and the BookStack book's slug. ``verify`` leaves them out; everything else is checked.
THROWAWAY = "platform-tests"


@dataclass(frozen=True)
class Probe:
    """One permission check against the live tool: ``who`` should (or shouldn't) see ``what``."""

    what: str
    who: str
    expect: bool
    saw: bool

    @property
    def passed(self) -> bool:
        return self.expect == self.saw

    def __str__(self) -> str:
        verb = "sees" if self.saw else "doesn't see"
        mark = "ok  " if self.passed else "FAIL"
        return f"{mark} {self.who} {verb} {self.what}"


def check(resp: httpx.Response, what: str) -> httpx.Response:
    """The response, or ``StackError`` naming the call and the tool's answer."""
    if resp.is_error:
        raise StackError(f"{what}: HTTP {resp.status_code} {resp.text[:300]}")
    return resp
