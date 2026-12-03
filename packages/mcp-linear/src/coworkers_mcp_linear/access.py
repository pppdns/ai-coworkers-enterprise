"""What a person may do in Linear (D42): Linear's team rule, ported.

Linear has no API that answers "may this person see this", and an app can't act as a person, so
the server reads with the platform's app and decides here from what Linear says about the
person and the team. Linear's access is by team: whoever sees a team's issues may also file,
comment on, change and close them.

- A **public** team is seen by every member of the workspace; a guest sees only the teams
  they're in (``canAccessAnyPublicTeam`` says which a person is).
- A **private** team is seen only by its members.
- A **restricted** team (a team inside a private team) counts as private here: only its own
  members. Linear may also show it to the enclosing private team's members, whom this refuses.
- An issue shared with someone outside its team isn't reached through an agent.

Refusing what Linear would allow is the safe side (D4); allowing more never is.

R19b: from Linear's GraphQL schema descriptions (``Team.visibility``, ``Team.private``,
``User.guest``, ``User.canAccessAnyPublicTeam``, ``IssueSharedAccess``), not yet tried live:
whether workspace admins see private teams' issues (counted as no), whether a restricted team
shows to the private team's members, and whether every member who sees a team may change and
close its issues.
"""

from __future__ import annotations

from typing import Literal

Visibility = Literal["public", "private", "restricted"]


def may_see(visibility: str | None, *, member: bool, sees_public: bool) -> bool:
    """Whether someone sees a team and its issues: its members always; a public team also
    everyone who sees public teams (not guests). Anything unknown counts as private."""
    if member:
        return True
    return visibility == "public" and sees_public


def audience(visibility: str | None) -> Literal["public", "restricted"]:
    """``public`` only for a public team's issues, which every member reads (S22); a guest
    doesn't, which ``public`` allows for."""
    return "public" if visibility == "public" else "restricted"
