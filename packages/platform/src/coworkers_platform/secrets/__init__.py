"""The secrets store (M12): credentials the tool gateway gives the MCP servers it builds, so
they never reach a prompt, a log or a trace (D13). An encrypted Postgres table for this build;
a dedicated vault comes later (F8).

The key is made by the stack, not a person: ``platform-init`` writes it to the
``platform-secrets`` volume, so ``down -v`` resets it together with the data it protects (D18).
Every value read is registered with the redactor, so it's masked if anything ever logs it.
"""

from __future__ import annotations

import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from psycopg import AsyncConnection

from coworkers_platform.telemetry import register_secrets

_NONCE = 12


class SecretsError(Exception):
    pass


class SecretsStore:
    def __init__(self, key: str) -> None:
        """``key``: 32 bytes as 64 hex characters, as ``platform-init`` writes it."""
        try:
            raw = bytes.fromhex(key)
        except ValueError:
            raise SecretsError("the secrets key isn't hex") from None
        if len(raw) != 32:
            raise SecretsError("the secrets key must be 32 bytes")
        self._aead = AESGCM(raw)

    def seal(self, name: str, value: str) -> bytes:
        nonce = os.urandom(_NONCE)
        return nonce + self._aead.encrypt(nonce, value.encode(), name.encode())

    def open(self, name: str, sealed: bytes) -> str:
        try:
            if len(sealed) <= _NONCE:
                raise InvalidTag
            plain = self._aead.decrypt(sealed[:_NONCE], sealed[_NONCE:], name.encode())
        except InvalidTag:
            raise SecretsError(f"secret {name!r} doesn't decrypt with this key") from None
        return plain.decode()

    async def put(self, conn: AsyncConnection, name: str, value: str, *, kind: str) -> None:
        """Store or replace one secret. ``kind`` names it for the redactor (``api_key``…)."""
        register_secrets([(value, kind)])
        await conn.execute(
            "INSERT INTO secrets (name, ciphertext) VALUES (%s, %s) ON CONFLICT (name)"
            " DO UPDATE SET ciphertext = excluded.ciphertext, updated_at = now()",
            (name, self.seal(name, value)),
        )

    async def get(self, conn: AsyncConnection, name: str, *, kind: str) -> str | None:
        """The secret, or ``None`` if there's none. Raises ``SecretsError`` if it doesn't
        decrypt, for example after the key was replaced."""
        cur = await conn.execute("SELECT ciphertext FROM secrets WHERE name = %s", (name,))
        row = await cur.fetchone()
        if row is None:
            return None
        value = self.open(name, bytes(row[0]))
        register_secrets([(value, kind)])
        return value

    async def delete(self, conn: AsyncConnection, name: str) -> None:
        """Remove one secret, if it's there."""
        await conn.execute("DELETE FROM secrets WHERE name = %s", (name,))


__all__ = ["SecretsError", "SecretsStore"]
