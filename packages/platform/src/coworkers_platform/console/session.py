"""The console's signed cookies: the session (who signed in, until when) and the sign-in's
``state``. HMAC-SHA256 with the console key (``console_key``, made by the stack), like the
approval buttons' signatures (``chat.actions``); nothing is kept on the server, so a restart or a
second api keeps people signed in, and changing the key signs everyone out."""

from __future__ import annotations

import hashlib
import hmac
import time

SESSION_COOKIE = "coworkers_console"
STATE_COOKIE = "coworkers_console_state"
SESSION_SECONDS = 8 * 3600
STATE_SECONDS = 600  # long enough to sign in at the chat tool


def _sig(key: str, plain: str) -> str:
    return hmac.new(key.encode(), plain.encode(), hashlib.sha256).hexdigest()


def seal(key: str, kind: str, value: str, seconds: int, now: float | None = None) -> str:
    """A cookie value carrying ``value`` (a login or a state, without ``|``) for ``seconds``;
    ``kind`` keeps a state from passing as a session."""
    if "|" in value:
        raise ValueError("a sealed value can't hold '|'")
    expires = int((time.time() if now is None else now) + seconds)
    plain = f"{kind}|{value}|{expires}"
    return f"{plain}|{_sig(key, plain)}"


def unseal(key: str, kind: str, sealed: str | None, now: float | None = None) -> str | None:
    """The value, if ``sealed`` is a ``kind`` cookie signed with ``key`` and not expired."""
    if not sealed:
        return None
    parts = sealed.split("|")
    if len(parts) != 4:
        return None
    got_kind, value, expires, sig = parts
    if not hmac.compare_digest(sig, _sig(key, f"{got_kind}|{value}|{expires}")):
        return None
    if got_kind != kind or not expires.isdigit():
        return None
    if int(expires) <= (time.time() if now is None else now):
        return None
    return value or None
