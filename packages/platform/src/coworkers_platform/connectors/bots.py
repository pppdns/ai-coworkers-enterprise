"""Each bot's own account in a connector's tool (D40): made by the bootstrap and kept to the
groups the connector's ``BOT_GROUPS`` setting names, on every start.

A run nobody asked for, such as a scheduled one, acts as its agent's bot. Its access is the
tool's own groups (Redmine groups, Gitea teams, BookStack roles, Wiki.js groups): the platform
keeps no permissions of its own (M11), so a level such as read-only is a group the tool grants
that way. The work goes through the tool as the shared account (S12), an admin there.

Only accounts the platform made are touched: ``bot_accounts`` records each one's id in the tool,
and an account with the bot's login or email that the platform didn't make is never taken over,
even with the email the platform gives bots: whoever made it could still sign in, or hold a
token, and would get the bot's groups. Runs act only as the recorded account too. A bot
dropped from the setting loses its groups and is disabled.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping

import httpx
from psycopg import AsyncConnection

from coworkers_platform.connectors.base import (
    BotTool,
    BotWriter,
    ConnectorSettings,
    ConnectorSetupError,
    Found,
)
from coworkers_platform.secrets import SecretsError, SecretsStore

log = logging.getLogger(__name__)


async def made(conn: AsyncConnection, connector: str) -> dict[str, str]:
    """Bot → the id of the account the platform made for it in ``connector``'s tool."""
    cur = await conn.execute(
        "SELECT bot, account FROM bot_accounts WHERE connector = %s", (connector,)
    )
    return {bot: account for bot, account in await cur.fetchall()}


def credential_name(connector: str, bot: str) -> str:
    """Where the secrets store keeps the credential a bot writes with in a tool (R15c)."""
    return f"{connector}.bot.{bot}"


async def sync(
    tool: BotTool,
    cfg: ConnectorSettings,
    connector: str,
    conn: AsyncConnection,
    store: SecretsStore | None = None,
) -> list[str]:
    """Bring each bot in ``cfg.bot_groups`` to its groups, and disable the ones dropped from it;
    where the tool is a ``BotWriter``, keep a working credential for each in ``store``. Returns
    what changed, for the log. Safe to rerun: a second run changes nothing."""
    changes: list[str] = []
    before = await made(conn, connector)
    for bot, names in sorted(cfg.bot_groups.items()):
        login, email = cfg.bot_login(bot), cfg.bot_email(bot)
        if email is None:
            raise ConnectorSetupError(cfg.unset("account_email") + " of bots (BOT_GROUPS)")
        want = set(names)
        found = await tool.find(login, email)
        made_now = found is None
        if found is None:
            found = await tool.create(login, email, bot, want)
            changes.append(f"{bot}: created in {sorted(want)}")
            # Made now: a row left from an account since removed in the tool points here.
            await conn.execute(
                "INSERT INTO bot_accounts (connector, bot, account) VALUES (%s, %s, %s) "
                "ON CONFLICT (connector, bot) DO UPDATE SET account = EXCLUDED.account",
                (connector, bot, found.id),
            )
        elif before.get(bot) != found.id:
            raise ConnectorSetupError(
                f"{connector} already has an account {login} ({email}) the platform didn't make; "
                f"remove it, or name another account for the bot {bot} in ACCOUNTS"
            )
        if not found.active:
            await tool.set_active(found, True)
            changes.append(f"{bot}: enabled")
        have = await tool.groups(found)
        if have != want:
            await tool.set_groups(found, want)
            changes.append(f"{bot}: groups {sorted(have)} → {sorted(want)}")
        if (
            store is not None
            and isinstance(tool, BotWriter)
            and await _keep_credential(tool, cfg, connector, bot, found, conn, store, made_now)
        ):
            changes.append(f"{bot}: a new credential to write with")
    for bot in sorted(before.keys() - cfg.bot_groups.keys()):
        found = await tool.find(cfg.bot_login(bot), cfg.bot_email(bot) or "")
        # Only the account it made; one already disabled lost its groups first.
        if found is not None and found.id == before[bot] and found.active:
            await tool.set_groups(found, set())
            await tool.set_active(found, False)
            changes.append(f"{bot}: dropped from BOT_GROUPS, so disabled with no groups")
    if changes:
        log.info("bot accounts changed", extra={"connector": connector, "changes": changes})
    return changes


async def _keep_credential(
    tool: BotWriter,
    cfg: ConnectorSettings,
    connector: str,
    bot: str,
    found: Found,
    conn: AsyncConnection,
    store: SecretsStore,
    made_now: bool,
) -> bool:
    """Whether the bot's credential was replaced. One the tool won't give is logged: the bot
    can still read through the platform, and its writes there are refused. An account made
    just now has nothing a kept one would work with."""
    name = credential_name(connector, bot)
    try:
        have = None if made_now else await store.get(conn, name, kind=tool.kind)
    except SecretsError:
        have = None
    try:
        got = await tool.credential(found, have, cfg)
    except (ConnectorSetupError, httpx.HTTPError) as e:  # the next start tries again
        log.warning(
            "a bot has no credential to write with; its writes here are refused",
            extra={"connector": connector, "bot": bot, "error": str(e)},
        )
        return False
    if got == have:
        return False
    await store.put(conn, name, got, kind=tool.kind)
    return True


async def credentials(
    conn: AsyncConnection, store: SecretsStore, connector: str, cfg: ConnectorSettings
) -> dict[str, tuple[str, str]]:
    """Bot → its account (the email the platform gives it) and the credential it writes with,
    for each bot in ``BOT_GROUPS`` that has one."""
    out: dict[str, tuple[str, str]] = {}
    for bot in sorted(cfg.bot_groups):
        email = cfg.bot_email(bot)
        try:
            secret = await store.get(conn, credential_name(connector, bot), kind="secret")
        except SecretsError:
            secret = None
        if email is not None and secret is not None:
            out[bot] = (email, secret)
    return out


def group_ids(names: set[str], have: Mapping[str, str], connector: str) -> list[str]:
    """The tool's ids for group ``names``; a name it doesn't have is an error, never skipped."""
    missing = sorted(names - have.keys())
    if missing:
        raise ConnectorSetupError(f"{connector} has no group {', '.join(missing)} (BOT_GROUPS)")
    return [have[n] for n in sorted(names)]
