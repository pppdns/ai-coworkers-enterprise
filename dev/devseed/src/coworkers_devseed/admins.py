"""Each tool's first admin on a fresh install (R6b), made with the tool's own CLI.

``ready`` signs in through the tool's API as the admin. ``ensure`` sets the tool up when that
fails, or always with ``again``: every step only makes what's missing, so a half-finished setup
is completed and a rerun changes nothing. Everything after the first admin goes through the APIs.
"""

from __future__ import annotations

from importlib import resources

import httpx

from coworkers_devseed.stack import (
    ADMIN_LOGIN,
    ADMIN_NAME,
    ADMIN_PASSWORD,
    TOOLS,
    StackError,
    Tool,
    exec_in,
)

# Redmine's trackers beyond its default data (Bug, Feature, Support): the seed's `tracker`s.
EXTRA_TRACKERS = ("Task", "Request")

# BookStack makes API tokens only in its UI, so the admin's is a fixed development token,
# written with tinker. Like the passwords, it's a dev constant, not a secret.
BOOKSTACK_TOKEN_ID = "seedadmintokenid0000000000000001"  # noqa: S105 - dev constant
BOOKSTACK_TOKEN_SECRET = "seedadmintokensecret000000000001"  # noqa: S105 - dev constant


def bookstack_auth() -> dict[str, str]:
    return {"Authorization": f"Token {BOOKSTACK_TOKEN_ID}:{BOOKSTACK_TOKEN_SECRET}"}


def admin_email(domain: str) -> str:
    return f"{ADMIN_LOGIN}@{domain}"


def ready(tool: Tool) -> bool:
    """Whether the admin can use the tool's API."""
    auth = (ADMIN_LOGIN, ADMIN_PASSWORD)
    with httpx.Client(base_url=tool.url, timeout=30) as http:
        match tool.connector:
            case "redmine":
                return http.get("/users/current.json", auth=auth).status_code == 200
            case "gitea":
                return http.get("/api/v1/user", auth=auth).status_code == 200
            case "bookstack":
                return http.get("/api/users", headers=bookstack_auth()).status_code == 200
            case "mattermost":
                body = {"login_id": ADMIN_LOGIN, "password": ADMIN_PASSWORD}
                return http.post("/api/v4/users/login", json=body).status_code == 200
            case other:
                raise ValueError(f"no such tool: {other}")


def ensure(tool: Tool, domain: str, *, again: bool = False) -> bool:
    """Set the tool up unless the admin already works (or always, with ``again``); True if
    the setup ran. Gitea's and Mattermost's setup is only the admin, so a working admin skips
    it; Redmine's script and BookStack's token step are safe to rerun."""
    was_ready = ready(tool)
    if was_ready and (not again or tool.connector in ("gitea", "mattermost")):
        return False
    email = admin_email(domain)
    match tool.connector:
        case "redmine":
            first, last = ADMIN_NAME.split(" ", 1)
            script = resources.files(__package__).joinpath("redmine_setup.rb").read_text()
            env = {
                "SEED_ADMIN_LOGIN": ADMIN_LOGIN,
                "SEED_ADMIN_PASSWORD": ADMIN_PASSWORD,
                "SEED_ADMIN_FIRSTNAME": first,
                "SEED_ADMIN_LASTNAME": last,
                "SEED_ADMIN_MAIL": email,
                "SEED_TRACKERS": " ".join(EXTRA_TRACKERS),
            }
            exec_in(tool.app, "bundle", "exec", "rails", "runner", "-", env=env, input=script)
        case "gitea":
            try:
                exec_in(
                    tool.app,
                    "gitea", "admin", "user", "create", "--admin",
                    "--username", ADMIN_LOGIN, "--fullname", ADMIN_NAME, "--email", email,
                    "--password", ADMIN_PASSWORD, "--must-change-password=false",
                    user="git",
                )  # fmt: skip
            except StackError as e:  # the admin exists but its password was changed
                if "already exists" not in str(e):
                    raise
                exec_in(
                    tool.app,
                    "gitea", "admin", "user", "change-password", "--username", ADMIN_LOGIN,
                    "--password", ADMIN_PASSWORD, "--must-change-password=false",
                    user="git",
                )  # fmt: skip
        case "bookstack":
            artisan = ("php", "/app/www/artisan")
            # --initial takes over BookStack's default admin@admin.com instead of adding one. It
            # exits 2 when another admin exists already: ours, from a run that stopped before
            # the token step below.
            try:
                exec_in(
                    tool.app,
                    *artisan, "bookstack:create-admin", "--initial", "--no-interaction",
                    "--email", email, "--name", ADMIN_NAME, "--password", ADMIN_PASSWORD,
                    user="abc",
                )  # fmt: skip
            except StackError as e:
                if "already exists" not in str(e):
                    raise
            php = (
                "$u = \\BookStack\\Users\\Models\\User::where('email', getenv('SEED_EMAIL'))"
                "->firstOrFail();"
                "$t = \\BookStack\\Api\\ApiToken::where('token_id', getenv('SEED_TOKEN_ID'))"
                "->first() ?? new \\BookStack\\Api\\ApiToken();"
                "$t->token_id = getenv('SEED_TOKEN_ID'); $t->user_id = $u->id;"
                "$t->name = 'seed admin';"
                "$t->secret = \\Illuminate\\Support\\Facades\\Hash::make(getenv('SEED_TOKEN_SECRET'));"
                "$t->expires_at = '2099-12-31'; $t->save(); echo 'token ok';"
            )
            env = {
                "HOME": "/tmp",  # noqa: S108 - inside the container; tinker writes its config there
                "SEED_EMAIL": email,
                "SEED_TOKEN_ID": BOOKSTACK_TOKEN_ID,
                "SEED_TOKEN_SECRET": BOOKSTACK_TOKEN_SECRET,
            }
            exec_in(tool.app, *artisan, "tinker", "--execute", php, user="abc", env=env)
        case "mattermost":
            mmctl = ("/mattermost/bin/mmctl", "--local", "user")
            try:
                exec_in(
                    tool.app,
                    *mmctl, "create", "--system-admin", "--email-verified",
                    "--username", ADMIN_LOGIN, "--email", email, "--password", ADMIN_PASSWORD,
                )  # fmt: skip
            except StackError as e:  # the admin exists but its password was changed
                if "already exists" not in str(e) and "already taken" not in str(e):
                    raise
                exec_in(
                    tool.app, *mmctl, "change-password", ADMIN_LOGIN, "--password", ADMIN_PASSWORD
                )
        case other:
            raise ValueError(f"no such tool: {other}")
    if not ready(tool):
        raise StackError(f"{tool.connector}: set up, but the admin can't sign in")
    return True


__all__ = ["TOOLS", "admin_email", "bookstack_auth", "ensure", "ready"]
