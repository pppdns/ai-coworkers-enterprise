"""The secrets store (M12): a value only comes back under its own name with the right key, and
what it reads is masked in logs (D13)."""

import os

import pytest
from psycopg_pool import AsyncConnectionPool

from coworkers_platform.secrets import SecretsError, SecretsStore
from coworkers_platform.telemetry import get_redactor

KEY, OTHER_KEY = os.urandom(32).hex(), os.urandom(32).hex()


def test_a_sealed_value_opens_only_with_its_key_and_name() -> None:
    store = SecretsStore(KEY)
    sealed = store.seal("redmine.api_key", "value-1")
    assert store.open("redmine.api_key", sealed) == "value-1"
    with pytest.raises(SecretsError):
        SecretsStore(OTHER_KEY).open("redmine.api_key", sealed)
    with pytest.raises(SecretsError):
        store.open("gitea.token", sealed)  # a row copied under another name
    with pytest.raises(SecretsError):
        store.open("redmine.api_key", sealed[:5])  # a truncated row


@pytest.mark.parametrize("key", ["not hex", os.urandom(16).hex()])
def test_a_bad_key_is_refused(key: str) -> None:
    with pytest.raises(SecretsError):
        SecretsStore(key)


@pytest.mark.db
async def test_secrets_are_stored_encrypted_and_masked_when_read(db_url: str) -> None:
    store = SecretsStore(KEY)
    value = "rm-" + os.urandom(16).hex()
    async with AsyncConnectionPool(db_url, open=False) as pool, pool.connection() as conn:
        assert await store.get(conn, "redmine.api_key", kind="api_key") is None
        await store.put(conn, "redmine.api_key", "old", kind="api_key")
        await store.put(conn, "redmine.api_key", value, kind="api_key")  # replaces
        cur = await conn.execute(
            "SELECT count(*), bool_and(position(%s in ciphertext) = 0) FROM secrets",
            (value.encode(),),
        )
        assert await cur.fetchone() == (1, True)
        assert await store.get(conn, "redmine.api_key", kind="api_key") == value
        with pytest.raises(SecretsError):
            await SecretsStore(OTHER_KEY).get(conn, "redmine.api_key", kind="api_key")
    assert value not in get_redactor().redact_text(f"key is {value}")
