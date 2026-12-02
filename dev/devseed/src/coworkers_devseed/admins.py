"""Each tool's first admin on a fresh install (R6b), made with the tool's own CLI.

The steps are each tool's, in its seeder module (``SEEDERS[name]``), so a tool's setup is part of
its own snapshot's hash: ``admin_ready(tool)`` signs in through its API as the admin,
``ensure_admin(tool, email)`` sets it up, and ``SETUP_RERUNS`` says whether a working admin still
reruns that setup with ``again`` (it does more than make the admin, and every step only makes
what's missing). Everything after the first admin goes through the APIs.
"""

from __future__ import annotations

from coworkers_devseed.seeders import SEEDERS
from coworkers_devseed.stack import ADMIN_LOGIN, TOOLS, StackError, Tool


def admin_email(domain: str) -> str:
    return f"{ADMIN_LOGIN}@{domain}"


def admin_login(tool: Tool, domain: str) -> str:
    """What the tool's admin signs in with."""
    return admin_email(domain) if tool.admin_by_email else ADMIN_LOGIN


def ready(tool: Tool) -> bool:
    """Whether the admin can use the tool's API."""
    return bool(SEEDERS[tool.connector].admin_ready(tool))


def ensure(tool: Tool, domain: str, *, again: bool = False) -> bool:
    """Set the tool up unless the admin already works (or always, with ``again``, for a tool
    whose setup reruns); True if the setup ran."""
    seeder = SEEDERS[tool.connector]
    if ready(tool) and (not again or not seeder.SETUP_RERUNS):
        return False
    seeder.ensure_admin(tool, admin_email(domain))
    if not ready(tool):
        raise StackError(f"{tool.connector}: set up, but the admin can't sign in")
    return True


__all__ = ["TOOLS", "admin_email", "admin_login", "ensure", "ready"]
