"""The bootstrap's Mattermost part, against a stubbed Mattermost: it turns on the settings the
platform needs, creates each agent's bot once and joins it to its team, keeps a token that
works, and replaces one Mattermost rejects without adding the bot back where a team removed it
(H3, M41). A bot is in the channels its setting names, added again on every start (R14)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from psycopg_pool import AsyncConnectionPool
from pydantic import SecretStr

from coworkers_platform.connectors import Setup, catalog
from coworkers_platform.connectors.mattermost import MattermostSettings, ensure_mattermost_bots
from coworkers_platform.secrets import SecretsStore
from coworkers_platform.settings import Settings

pytestmark = pytest.mark.db


@dataclass
class StubMattermost:
    config: dict[str, Any] = field(
        default_factory=lambda: {
            "EnableBotAccountCreation": False,
            "EnableUserAccessTokens": False,
            "AllowedUntrustedInternalConnections": "localhost",
        }
    )
    users: dict[str, dict[str, Any]] = field(default_factory=dict)  # by username
    tokens: dict[str, str] = field(default_factory=dict)  # token → username
    joined: list[str] = field(default_factory=list)
    members: set[tuple[str, str]] = field(default_factory=set)  # (team or channel, user)
    requests: list[str] = field(default_factory=list)

    def handle(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path.removeprefix("/api/v4"), request.method
        self.requests.append(f"{method} {path}")
        body = json.loads(request.content) if request.content else {}
        if path == "/system/ping":
            return httpx.Response(200, json={"status": "OK"})
        if path == "/users/login":
            ok = body == {"login_id": "sysadmin", "password": "admin-pass"}
            return (
                httpx.Response(200, headers={"Token": "admin"}, json={})
                if ok
                else httpx.Response(401)
            )
        auth = request.headers.get("Authorization", "").removeprefix("Bearer ")
        if path == "/users/me":
            name = self.tokens.get(auth)
            return httpx.Response(200, json=self.users[name]) if name else httpx.Response(401)
        assert auth == "admin", f"{method} {path} needs the admin"
        if path == "/config":
            return httpx.Response(200, json={"ServiceSettings": self.config})
        if path == "/config/patch":
            self.config |= body["ServiceSettings"]
            return httpx.Response(200, json={})
        if path.startswith("/users/username/"):
            user = self.users.get(path.rsplit("/", 1)[1])
            return httpx.Response(200, json=user) if user else httpx.Response(404)
        if path == "/bots":
            uid = f"u{len(self.users)}"
            self.users[body["username"]] = {"id": uid, "username": body["username"], "is_bot": True}
            return httpx.Response(201, json={"user_id": uid})
        if path.endswith("/roles") and method == "PUT":
            uid = path.split("/")[2]
            for user in self.users.values():
                if user["id"] == uid:
                    user["roles"] = body["roles"]
            return httpx.Response(200, json={})
        if path.endswith("/tokens"):
            uid = path.split("/")[2]
            [name] = [n for n, u in self.users.items() if u["id"] == uid]
            token = os.urandom(8).hex()
            self.tokens[token] = name
            return httpx.Response(200, json={"token": token})
        if path == "/teams/name/team":
            return httpx.Response(200, json={"id": "team-1"})
        if path == "/teams/team-1/channels/name/team-eng-platform":
            return httpx.Response(200, json={"id": "ch-platform"})
        if path == "/teams/team-1/channels/name/escalations":
            return httpx.Response(200, json={"id": "ch-esc"})
        if "/members/" in path and method == "GET":
            _, _, where, _, user = path.split("/")
            return httpx.Response(200 if (where, user) in self.members else 404, json={})
        if path.endswith("/members"):
            self.joined.append(path.split("/")[2])
            self.members.add((path.split("/")[2], body["user_id"]))
            return httpx.Response(201, json={})
        return httpx.Response(404)


def _setup(db_url: str, tmp_path: Path, **cfg: Any) -> tuple[Setup, MattermostSettings, str]:
    """One agent, platform-triage's bot, and the settings: the setup, the connector's settings
    and the secrets key."""
    spec = {"version": 2, "description": "d", "model": "default", "instructions": "i"}
    agents = tmp_path / "teams" / "eng-platform" / "agents"
    agents.mkdir(parents=True)
    (agents / "triage.yaml").write_text(yaml.safe_dump(spec | {"bot": "platform-triage"}))
    secrets_key = os.urandom(32).hex()
    settings = Settings(
        database_url=SecretStr(db_url), config_dir=tmp_path, secrets_key=SecretStr(secrets_key)
    )
    return (
        Setup(settings, catalog(["mattermost"])),
        MattermostSettings(
            enabled=True,
            url="http://mattermost:8065",
            team="team",
            actions_url="http://platform-api:8000/mattermost/actions",
            admin_login="sysadmin",
            admin_password=SecretStr("admin-pass"),
            account_login="svc-agents",
            **cfg,
        ),
        secrets_key,
    )


async def test_bots_are_made_once_their_tokens_kept_and_opt_outs_respected(
    db_url: str, tmp_path: Path
) -> None:
    setup, cfg, secrets_key = _setup(db_url, tmp_path)
    mm = StubMattermost()
    transport = httpx.MockTransport(mm.handle)

    async def stored(name: str) -> str | None:
        async with AsyncConnectionPool(db_url, open=False) as pool, pool.connection() as conn:
            return await SecretsStore(secrets_key).get(conn, name, kind="api_key")

    await ensure_mattermost_bots(setup, cfg, transport=transport)  # first start: creates it
    assert mm.config == {
        "EnableBotAccountCreation": True,
        "EnableUserAccessTokens": True,
        "AllowedUntrustedInternalConnections": "localhost platform-api",
    }
    assert mm.joined == ["team-1", "ch-platform"]  # the reader joins nothing
    token = await stored("mattermost.bot.platform-triage")
    assert token is not None and mm.tokens[token] == "platform-triage"
    actions_key = await stored("mattermost.actions_key")
    assert actions_key
    reader = await stored("mattermost.reader")  # the MCP server's reads (MS4)
    assert reader is not None and mm.tokens[reader] == "svc-agents"
    assert mm.users["svc-agents"]["roles"] == "system_user system_admin"

    mm.requests.clear()
    await ensure_mattermost_bots(setup, cfg, transport=transport)  # next start: nothing to make
    assert not [r for r in mm.requests if r.startswith(("POST /bots", "PUT"))]
    assert "POST /users/u0/tokens" not in mm.requests

    mm.tokens.clear()  # the token was revoked by hand; the team also removed the bot (opt-out)
    mm.joined.clear()
    await ensure_mattermost_bots(setup, cfg, transport=transport)
    new = await stored("mattermost.bot.platform-triage")
    assert new is not None and new != token and mm.tokens[new] == "platform-triage"
    assert mm.joined == []  # found, not created: it isn't added back
    assert await stored("mattermost.actions_key") == actions_key


async def test_a_bot_is_kept_in_the_channels_its_setting_names(
    db_url: str, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    channels = {"platform-triage": ["escalations", "nope"], "ghost-bot": ["escalations"]}
    setup, cfg, _ = _setup(db_url, tmp_path, bot_channels=channels)
    mm = StubMattermost()
    transport = httpx.MockTransport(mm.handle)

    await ensure_mattermost_bots(setup, cfg, transport=transport)
    # Created: the team and its team's channel, then the channel the setting names, once.
    assert mm.joined == ["team-1", "ch-platform", "ch-esc"]
    assert "no such channel for a bot" in caplog.text  # "nope"
    assert "bot channels name a bot no agent that's on has" in caplog.text  # ghost-bot

    mm.joined.clear()
    await ensure_mattermost_bots(setup, cfg, transport=transport)
    assert mm.joined == []  # a rerun adds nothing

    bot = mm.users["platform-triage"]["id"]
    mm.members.discard(("ch-esc", bot))  # removed by hand: the setting puts it back
    mm.members.discard(("ch-platform", bot))  # the team's own channel stays an opt-out (H3)
    await ensure_mattermost_bots(setup, cfg, transport=transport)
    assert mm.joined == ["ch-esc"]
