"""Each tool's first admin on a fresh install (R6b), made with the tool's own CLI.

``ready`` signs in through the tool's API as the admin; ``ensure`` runs the CLI only when that
fails, so a rerun changes nothing. Everything after the first admin goes through the APIs.
"""

from __future__ import annotations

from importlib import resources

import httpx

from coworkers_devseed.stack import (
    ADMIN_LOGIN,
    ADMIN_NAME,
    ADMIN_PASSWORD,
    TOOLS,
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


def ensure(tool: Tool, domain: str) -> bool:
    """Make the admin unless it already works; True if it was made."""
    if ready(tool):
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
            exec_in(
                tool.app,
                "gitea", "admin", "user", "create", "--admin",
                "--username", ADMIN_LOGIN, "--fullname", ADMIN_NAME, "--email", email,
                "--password", ADMIN_PASSWORD, "--must-change-password=false",
                user="git",
            )  # fmt: skip
        case "bookstack":
            artisan = ("php", "/app/www/artisan")
            # --initial takes over BookStack's default admin@admin.com instead of adding one.
            exec_in(
                tool.app,
                *artisan, "bookstack:create-admin", "--initial", "--no-interaction",
                "--email", email, "--name", ADMIN_NAME, "--password", ADMIN_PASSWORD,
                user="abc",
            )  # fmt: skip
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
            exec_in(
                tool.app,
                "/mattermost/bin/mmctl", "--local", "user", "create", "--system-admin",
                "--email-verified", "--username", ADMIN_LOGIN, "--email", email,
                "--password", ADMIN_PASSWORD,
            )  # fmt: skip
        case other:
            raise ValueError(f"no such tool: {other}")
    if not ready(tool):
        raise RuntimeError(f"{tool.connector}: made the admin, but it can't sign in")
    return True


__all__ = ["TOOLS", "admin_email", "bookstack_auth", "ensure", "ready"]
