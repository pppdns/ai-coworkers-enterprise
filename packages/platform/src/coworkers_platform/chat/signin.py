"""Signing a person in to the platform's own pages (the web console, R16) through the chat tool,
and its fake (M37). A person is their chat login (D38), so the chat connector says who someone
is: the browser goes to the chat tool's sign-in page, comes back with a code, and the code gives
the login. The platform keeps nothing of the chat tool's: the token behind the code is ended as
soon as it has given the login.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlencode


class SignIn(Protocol):
    """A chat connector's sign-in, for the web console (R16, D41)."""

    def authorize_url(self, state: str, redirect_uri: str) -> str:
        """Where to send the browser: the chat tool's sign-in, which comes back to
        ``redirect_uri`` with a code and ``state``."""
        ...

    async def login(self, code: str, redirect_uri: str) -> str | None:
        """The login of the person the code was given to, or ``None`` when the chat tool
        refuses the code or it belongs to a bot. ``ChatUnavailable`` when the tool doesn't
        answer."""
        ...


@dataclass
class FakeSignIn:
    """Sign-in in memory (M37): ``codes`` maps a code to the login it signs in (``None``: a bot's).
    Each code works once, as a real one does."""

    codes: dict[str, str | None] = field(default_factory=dict)
    base: str = "https://chat.test/oauth/authorize"

    def authorize_url(self, state: str, redirect_uri: str) -> str:
        return f"{self.base}?{urlencode({'state': state, 'redirect_uri': redirect_uri})}"

    async def login(self, code: str, redirect_uri: str) -> str | None:
        return self.codes.pop(code, None)


CALLBACK_PATH = "/console/auth/callback"


def callback_url(console_url: str) -> str:
    """Where the chat tool sends the browser back to after sign-in, under the console's URL."""
    return console_url.rstrip("/") + CALLBACK_PATH
