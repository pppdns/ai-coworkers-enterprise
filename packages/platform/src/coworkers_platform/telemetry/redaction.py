"""Masks secrets in logs and spans before anything leaves the process (D13).

Three detectors:
- by field name: a value under a key such as ``password`` or ``authorization`` is masked whole
  (except the span attribute ``session.id``, a chat thread's ID);
- by format: known secret shapes inside any string (API key prefixes, auth headers, JWTs,
  private keys, passwords in URLs, payment card numbers, IBANs, US social security numbers);
- by exact value: every value registered with :meth:`Redactor.register`, such as the secrets
  the app loads at startup.

Each secret becomes ``[REDACTED:<kind>:<hash>]``. The hash is a keyed HMAC, cut to 8 hex
characters, so one value can be followed across spans and logs without being revealed, and
a guess can't be checked by hashing it without the key.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from collections.abc import Callable, Iterable, Mapping
from typing import Any

# Field names whose value is always masked, compared after lowercasing and dropping
# everything but letters and digits ("X-Api-Key" -> "xapikey").
_KEY_EXACT = {"authorization", "cookie", "setcookie", "dsn", "sessionid", "proxyauthorization"}
_KEY_SUFFIXES = (
    "password",
    "passwd",
    "secret",
    "token",
    "apikey",
    "privatekey",
    "credential",
    "credentials",
    "connectionstring",
    "databaseurl",
    "authorization",
    "cookie",
    "sessionid",
)
_KEY_NORMALIZE = re.compile(r"[^a-z0-9]")
# Span attributes that look sensitive by name but aren't, compared as written, at the top
# level only: the same name inside a tool result or a log entry is still masked. OpenInference's
# ``session.id`` holds the chat thread a run answers in, which Phoenix groups runs by: an ID
# people see in the thread's link, not a credential. Its value still goes through the format
# and registered-value detectors.
_SPAN_KEYS_KEPT = {"session.id"}


def is_sensitive_key(key: str) -> bool:
    k = _KEY_NORMALIZE.sub("", key.lower())
    return k in _KEY_EXACT or k.endswith(_KEY_SUFFIXES)


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def _iban_ok(text: str) -> bool:
    s = text.replace(" ", "")
    s = s[4:] + s[:4]
    return int("".join(str(int(c, 36)) for c in s)) % 97 == 1


# (kind, pattern, group to mask, extra check). Group 0 masks the whole match.
_Check = Callable[[str], bool] | None
_FORMATS: list[tuple[str, re.Pattern[str], int, _Check]] = [
    (
        "private_key",
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
        0,
        None,
    ),
    # user:password@ in any URL, such as a Postgres connection string; only the password goes.
    ("password", re.compile(r"\b[a-z][a-z0-9+.\-]*://[^\s:/@]+:([^\s@/]+)@"), 1, None),
    (
        "jwt",
        re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"),
        0,
        None,
    ),
    (
        "api_key",
        re.compile(
            r"\b(?:sk-ant-[A-Za-z0-9_\-]{20,}"  # Anthropic
            r"|sk-(?:proj-|svcacct-)?[A-Za-z0-9_\-]{20,}"  # OpenAI
            r"|vck_[A-Za-z0-9]{20,}"  # Vercel AI Gateway
            r"|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"  # GitHub
            r"|glpat-[A-Za-z0-9_\-]{20,}"  # GitLab
            r"|lin_(?:api|oauth)_[A-Za-z0-9]{20,}"  # Linear
            r"|xox[abposr]-[A-Za-z0-9\-]{10,}"  # Slack
            r"|AKIA[0-9A-Z]{16})"  # AWS access key ID
        ),
        0,
        None,
    ),
    # The credential in an Authorization header written out as text. Header dicts are caught
    # by field name; prose like "a basic overview" or "the token expired" must stay readable.
    (
        "auth",
        re.compile(
            r"(?i)\bauthorization[\"']?\s*[:=]\s*[\"']?(?:bearer|basic|token)\s+"
            r"([A-Za-z0-9._~+/=:\-]{8,})"
        ),
        1,
        None,
    ),
    # A bare "Bearer <credential>", when the credential looks like one: 16+ characters, a digit.
    (
        "auth",
        re.compile(r"\b[Bb]earer\s+(?=[A-Za-z0-9._~+/=\-]*\d)([A-Za-z0-9._~+/=\-]{16,})"),
        1,
        None,
    ),
    # An OAuth code or token in a URL's query, such as the web console's sign-in callback in an
    # access log line (R16): a code not yet redeemed can be.
    (
        "auth",
        re.compile(r"[?&](?:code|access_token|refresh_token|client_secret)=([^&\s\"'#]+)"),
        1,
        None,
    ),
    # 13 to 19 digits, optionally grouped, starting like a card brand (3-6), passing Luhn.
    (
        "card_number",
        re.compile(r"(?<![\d.])[3-6]\d{3}(?:[ \-]?\d){9,15}(?![\d.])"),
        0,
        lambda m: _luhn_ok(re.sub(r"\D", "", m)) and 13 <= len(re.sub(r"\D", "", m)) <= 19,
    ),
    (
        "iban",
        re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?\b"),
        0,
        _iban_ok,
    ),
    ("government_id", re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), 0, None),
]

# Registered values shorter than this are ignored: masking them would hit ordinary text.
MIN_REGISTERED_LENGTH = 8


class Redactor:
    """Replaces secrets in strings and in nested JSON-like data."""

    def __init__(self, key: bytes | None = None) -> None:
        self._key = key or secrets.token_bytes(32)
        self._values: dict[str, str] = {}
        self._values_re: re.Pattern[str] | None = None

    def set_key(self, key: bytes) -> None:
        self._key = key

    def register(self, value: str, kind: str = "secret") -> None:
        """Mask this exact value wherever it appears from now on."""
        if len(value) < MIN_REGISTERED_LENGTH or value in self._values:
            return
        self._values[value] = kind
        # Longest first, so a value that contains another is masked whole.
        alternatives = sorted(self._values, key=len, reverse=True)
        self._values_re = re.compile("|".join(re.escape(v) for v in alternatives))

    def marker(self, kind: str, value: str) -> str:
        digest = hmac.new(self._key, value.encode(), hashlib.sha256).hexdigest()[:8]
        return f"[REDACTED:{kind}:{digest}]"

    def redact_text(self, text: str) -> str:
        if self._values_re is not None:
            values_re = self._values_re
            text = values_re.sub(lambda m: self.marker(self._values[m.group(0)], m.group(0)), text)
        for kind, pattern, group, check in _FORMATS:
            text = pattern.sub(lambda m, k=kind, g=group, c=check: self._mask(m, k, g, c), text)
        return text

    def _mask(self, m: re.Match[str], kind: str, group: int, check: _Check) -> str:
        if check is not None and not check(m.group(0)):
            return m.group(0)
        secret = m.group(group)
        start, end = m.start(group) - m.start(0), m.end(group) - m.start(0)
        whole = m.group(0)
        return whole[:start] + self.marker(kind, secret) + whole[end:]

    def redact_string(self, text: str) -> str:
        """Like :meth:`redact_text`, but a string holding a JSON object or array is parsed,
        so field names inside it count too (span attributes often carry JSON)."""
        stripped = text.lstrip()
        if stripped[:1] in ("{", "["):
            try:
                parsed = json.loads(text)
            except ValueError:
                pass
            else:
                cleaned = self.redact(parsed)
                if cleaned != parsed:
                    return json.dumps(cleaned, ensure_ascii=False, default=str)
                return text
        return self.redact_text(text)

    def redact(self, value: Any, key: str | None = None) -> Any:
        """Redact a value; ``key`` is the field name it sits under, if any."""
        if key is not None and is_sensitive_key(key):
            return self._mask_all(value, _kind_for_key(key))
        if isinstance(value, str):
            return self.redact_string(value)
        if isinstance(value, Mapping):
            return {k: self.redact(v, str(k)) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return type(value)(self.redact(v) for v in value)
        return value

    def redact_attribute(self, key: str, value: Any) -> Any:
        """Redact a span attribute: like :meth:`redact`, except that a kept name such as
        ``session.id`` isn't masked for its name alone."""
        return self.redact(value, None if key in _SPAN_KEYS_KEPT else key)

    def _mask_all(self, value: Any, kind: str) -> Any:
        if value is None or isinstance(value, bool):
            return value
        if isinstance(value, Mapping):
            return {k: self._mask_all(v, kind) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return type(value)(self._mask_all(v, kind) for v in value)
        return self.marker(kind, str(value))


def _kind_for_key(key: str) -> str:
    k = _KEY_NORMALIZE.sub("", key.lower())
    for kind, suffixes in (
        ("password", ("password", "passwd")),
        ("api_key", ("apikey",)),
        ("token", ("token",)),
        ("private_key", ("privatekey",)),
        ("cookie", ("cookie", "sessionid")),
        ("auth", ("authorization",)),
        ("connection_string", ("connectionstring", "databaseurl", "dsn")),
    ):
        if k.endswith(suffixes):
            return kind
    return "secret"


# The process-wide redactor that the log formatter and the span exporter use.
_default = Redactor()


def get_redactor() -> Redactor:
    return _default


def register_secrets(values: Iterable[tuple[str, str]]) -> None:
    """Register ``(value, kind)`` pairs with the process-wide redactor."""
    for value, kind in values:
        _default.register(value, kind)
