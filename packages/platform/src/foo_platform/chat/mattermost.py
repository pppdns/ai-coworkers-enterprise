"""The Mattermost adapter (MS3): posts, reactions and approval cards as each agent's own bot
(H3, AQ11). Its credentials are in the secrets store, put there by the bootstrap (M12)."""

from __future__ import annotations

ACTIONS_KEY_SECRET = "mattermost.actions_key"  # noqa: S105 - the name; the bootstrap makes it


def bot_secret(username: str) -> str:
    """The secrets-store name of a bot's access token."""
    return f"mattermost.bot.{username}"
