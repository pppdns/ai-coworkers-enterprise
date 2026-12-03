"""What a person may do in GitHub, from what GitHub says about them (D42).

GitHub can't act as another user, so the server asks GitHub for the requester's permission on a
repo (``GET /repos/{owner}/{repo}/collaborators/{user}/permission``: the highest role from every
grant, the repo's, its teams', the org's and the enterprise's) and decides here what that
permission lets them do. Team visibility is GitHub's rule ported: a secret team shows only to
its members and the org's owners.

R19b: from GitHub's docs, not yet tried live:
- the endpoint's ``permission`` is the legacy role (maintain counted as write, triage as read)
  and ``role_name`` the real one, custom roles included; an outsider gets 404 or ``none``;
- what each role may do (https://docs.github.com/en/organizations/managing-user-access-to-your-
  organizations-repositories/managing-repository-roles/repository-roles-for-an-organization).
"""

from __future__ import annotations

from typing import Literal

LEVELS = ("none", "read", "triage", "write", "maintain", "admin")

# The least role each tool needs. Reading covers opening issues and commenting, as GitHub allows
# anyone who can read a repo to; requesting a review and closing need triage, or for closing,
# having opened it; merging needs write (branch protection still applies, as the bot).
NEEDS = {
    "read": "read",
    "create_issue": "read",
    "comment": "read",
    "request_review": "triage",
    "close_issue": "triage",
    "merge_pr": "write",
}

TeamPrivacy = Literal["closed", "secret"]


def level(permission: str | None, role_name: str | None) -> str:
    """The person's role, as one of ``LEVELS``. A custom role counts as its base role, which
    ``permission`` gives; anything unknown counts as none."""
    if role_name in LEVELS:
        return role_name
    return permission if permission in LEVELS else "none"


def may(role: str, action: str, *, author: bool = False) -> bool:
    """Whether ``role`` may do ``action``; closing your own issue needs only read."""
    have = LEVELS.index(role) if role in LEVELS else 0
    if action == "close_issue" and author and have >= LEVELS.index("read"):
        return True
    return have >= LEVELS.index(NEEDS[action])


def may_see_team(privacy: str | None, org_role: str | None, team_member: bool) -> bool:
    """Whether someone sees a team and its members: the org's owners always; its members a
    visible (``closed``) team; a secret team only its own members.

    R19b: from GitHub's docs on team visibility (https://docs.github.com/en/organizations/
    organizing-members-into-teams/changing-team-visibility), not yet tried live."""
    if org_role == "admin":
        return True
    if org_role != "member":
        return False
    return privacy == "closed" or team_member
