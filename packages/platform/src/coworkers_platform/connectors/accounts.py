"""A person's account in each connector's tool (D38).

The platform knows a person by their chat login. Their account in another tool is, in order:
the connector's ``ACCOUNTS`` entry for them; the same login, where the connector matches by
login (and always in the chat tool); else the one account there with their chat account's email.
No match means no account there: never the login instead, which in that tool may be someone
else's, and never an account an override names for someone. Matching by email trusts the chat
tool's emails: they must be ones people can't set themselves (D38). Lookups go through each tool as the shared account (S12), and their answers are kept a
short while, so a run doesn't ask again on every call.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

import httpx

from coworkers_platform.connectors.base import Connector, ConnectorSettings, Lookup
from coworkers_platform.identity import AccountError

TTL = 60.0  # seconds an answer is kept, a found account or none

# A connector's bots → the id of the account the bootstrap made for each there (D40).
MadeBots = Callable[[str], Awaitable[Mapping[str, str]]]


class ToolAccounts:
    """``identity.Accounts`` over the enabled connectors' tools."""

    def __init__(
        self,
        connectors: Mapping[str, Connector[Any]],
        enabled: Mapping[str, ConnectorSettings],
        clients: Mapping[str, httpx.AsyncClient],
        *,
        ttl: float = TTL,
        clock: Callable[[], float] = time.monotonic,
        made: MadeBots | None = None,
    ) -> None:
        """``clients`` holds a client per enabled connector, with its base URL and the shared
        account's credential; one without a client counts as unreachable. ``made`` reads the
        accounts the bootstrap made for bots; without it, no bot has an account outside chat."""
        self._made = made
        self._connectors = connectors
        self._enabled = enabled
        self._clients = clients
        self._ttl, self._clock = ttl, clock
        self._kept: dict[tuple[str, str, str], tuple[float, str | None]] = {}
        chats = [n for n in enabled if connectors[n].type == "chat"]
        self._chat = chats[0] if chats else None

    async def account(self, connector: str, login: str) -> str | None:
        cfg = self._enabled.get(connector)
        if cfg is None:
            raise AccountError(f"{connector} isn't enabled")
        c = self._connectors[connector]
        if c.type == "chat":
            return login  # the chat login is the person: no override may change it (D38)
        if login in cfg.accounts:
            return cfg.accounts[login]
        if cfg.match_by == "login":
            return login
        email = await self._email(login)
        if email is None or c.find_account is None:
            return None
        found = await self._ask(connector, "account", c.find_account, email)
        if found is not None and found in cfg.accounts.values():
            return None  # an override's account is only that person's, never found by email
        return found

    async def _made_in(self, connector: str) -> Mapping[str, str]:
        """The bots' accounts the bootstrap recorded in ``connector``'s tool (none without
        ``made``)."""
        if self._made is None:
            return {}
        try:
            return await self._made(connector)
        except Exception as e:  # the database, not the tool: the call fails, it isn't "none"
            raise AccountError(f"couldn't read the bots' accounts: {type(e).__name__}") from e

    async def bot_account(self, connector: str, bot: str) -> str | None:
        """A bot's own account (D40): the chat tool's bot itself, or the account ``BOT_GROUPS``
        gives it, only while the tool's account with its login is the one the bootstrap made
        (``made``) and active. Never the setting alone: until the bootstrap makes it, or when it
        refused an account it didn't make, the login may be someone else's (as in D38)."""
        cfg = self._enabled.get(connector)
        if cfg is None:
            raise AccountError(f"{connector} isn't enabled")
        c = self._connectors[connector]
        if c.type == "chat":
            return bot
        if c.bot_apps is not None:  # a hosted tool's app (R19): recorded by the bootstrap
            return bot if bot in await self._made_in(connector) else None
        account, email = cfg.bot_account(bot), cfg.bot_email(bot)
        if account is None or email is None or c.bots is None:
            return None
        made = (await self._made_in(connector)).get(bot)
        if made is None:
            return None
        make = c.bots

        async def kept(client: httpx.AsyncClient, login: str) -> str | None:
            found = await make(client).find(login, email)
            return account if found is not None and found.id == made and found.active else None

        return await self._ask(connector, f"bot:{made}", kept, cfg.bot_login(bot))

    async def _email(self, login: str) -> str | None:
        """The email of the person's chat account, which finds them elsewhere."""
        if self._chat is None:
            return None  # no chat tool to ask: nobody can be found by email
        lookup = self._connectors[self._chat].email_of
        if lookup is None:
            return None
        return await self._ask(self._chat, "email", lookup, login)

    async def _ask(self, connector: str, what: str, lookup: Lookup, key: str) -> str | None:
        now = self._clock()
        kept = self._kept.get((connector, what, key))
        if kept is not None and now - kept[0] < self._ttl:
            return kept[1]
        client = self._clients.get(connector)
        if client is None:
            raise AccountError(f"{connector} has no credential yet")
        try:
            found = await lookup(client, key)
        # Not kept: the next call asks again. A body that isn't the expected JSON is an error
        # too, never "no account" or a crash in the run.
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            raise AccountError(f"{connector} didn't answer: {type(e).__name__}") from e
        self._kept[(connector, what, key)] = (now, found)
        return found

    async def aclose(self) -> None:
        for client in self._clients.values():
            await client.aclose()
