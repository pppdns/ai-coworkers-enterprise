"""The Mattermost connector's settings, from ``COWORKERS_MATTERMOST__*`` (D30)."""

from __future__ import annotations

import re
from typing import Any

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from coworkers_platform.connectors.base import ConnectorSettings

# Mattermost's rule for usernames, bots included: a letter, then 2 to 21 of [a-z0-9._-].
BOT_RULE = (
    re.compile(r"^[a-z][a-z0-9._-]{2,21}$"),
    "a Mattermost username (a letter, then 2 to 21 of a-z, 0-9, '.', '_', '-')",
)


class MattermostSettings(ConnectorSettings):
    model_config = SettingsConfigDict(env_prefix="COWORKERS_MATTERMOST__")
    REQUIRED = ("url", "team")

    team: str | None = None  # the Mattermost team bots join (H3)
    actions_url: str | None = None  # where Mattermost calls when someone clicks an approval button
    # More channels a bot is in than its owning team's (D30, R14), as JSON from bot to channel
    # names: `{"support-bot": ["support-escalations"]}`. The bootstrap adds it on every start.
    bot_channels: dict[str, list[str]] = Field(default_factory=dict)

    def server_options(self) -> dict[str, Any]:
        return {"team": self.team}
