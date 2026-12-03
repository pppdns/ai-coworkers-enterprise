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

In a hosted tool (R19) a bot is an app the operator made and installed, and granted its access
there (``BOT_APPS``, ``sync_apps``): the bootstrap checks and records it, and grants nothing.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping

import httpx
from psycopg import AsyncConnection

from coworkers_platform.connectors.base import (
    BotApps,
    BotTool,
    BotWriter,
    ConnectorSettings,
    ConnectorSetupError,
    Found,
    HostedSettings,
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


async def sync_apps(
    apps: BotApps,
    cfg: HostedSettings,
    connector: str,
    conn: AsyncConnection,
    store: SecretsStore,
) -> list[str]:
    """Each bot's app from ``BOT_APPS`` in a hosted tool (D40, R19): check it, record it, and
    keep its credential in ``store``; forget the ones dropped from the setting. The apps' access
    is the tool's to set, so nothing is granted here. Returns what changed; a second run changes
    nothing. An app the tool refuses is logged and left as it was: its writes fail until the
    next start finds it working."""
    changes: list[str] = []
    before = await made(conn, connector)
    given = cfg.apps()
    for bot, fields in sorted(given.items()):
        try:
            found, credential = await apps.check(bot, fields, cfg)
        except (ConnectorSetupError, httpx.HTTPError) as e:
            log.warning(
                "a bot's app was refused; its writes here fail until it works",
                extra={"connector": connector, "bot": bot, "error": str(e)},
            )
            continue
        if before.get(bot) != found.id:
            await conn.execute(
                "INSERT INTO bot_accounts (connector, bot, account) VALUES (%s, %s, %s) "
                "ON CONFLICT (connector, bot) DO UPDATE SET account = EXCLUDED.account",
                (connector, bot, found.id),
            )
            changes.append(f"{bot}: its app {found.login or found.id}")
        name = credential_name(connector, bot)
        try:
            have = await store.get(conn, name, kind=apps.kind)
        except SecretsError:
            have = None
        if have != credential:
            await store.put(conn, name, credential, kind=apps.kind)
            changes.append(f"{bot}: a new credential to write with")
    for bot in sorted(before.keys() - given.keys()):
        await conn.execute(
            "DELETE FROM bot_accounts WHERE connector = %s AND bot = %s", (connector, bot)
        )
        await store.delete(conn, credential_name(connector, bot))
        changes.append(f"{bot}: dropped from BOT_APPS, so forgotten")
    if changes:
        log.info("bot apps changed", extra={"connector": connector, "changes": changes})
    return changes


async def credentials(
    conn: AsyncConnection,
    store: SecretsStore,
    connector: str,
    cfg: ConnectorSettings,
    *,
    apps: bool = False,
) -> dict[str, tuple[str, str]]:
    """Bot → its account (the email the platform gives it) and the credential it writes with,
    for each bot in ``BOT_GROUPS`` that has one. With ``apps``, a hosted tool's (R19): each bot
    whose app the bootstrap recorded, known by its own name, since the app's token says who it
    is."""
    out: dict[str, tuple[str, str]] = {}
    if apps:
        for bot in sorted(await made(conn, connector)):
            try:
                secret = await store.get(conn, credential_name(connector, bot), kind="secret")
            except SecretsError:
                secret = None
            if secret is not None:
                out[bot] = (bot, secret)
        return out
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
