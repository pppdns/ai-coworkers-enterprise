"""``coworkers-platform whois <login>``: a person's account in each enabled tool, found as runs
find it (D38), how that tool applies their permissions (S4, M11), and their teams from the
directory (D33)."""

from __future__ import annotations

import sys

import psycopg

from coworkers_platform import connectors
from coworkers_platform.identity import AccountError, DirectoryError, TeamFileDirectory
from coworkers_platform.management import SpecError
from coworkers_platform.secrets import SecretsStore
from coworkers_platform.settings import Settings


async def whois(settings: Settings, enabled: connectors.Enabled, login: str) -> int:
    if settings.secrets_key is None:
        sys.stderr.write("no secrets key: the tools' credentials can't be read\n")
        return 1
    store = SecretsStore(settings.secrets_key.get_secret_value())
    url = settings.database_url.get_secret_value()
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
        credentials = await connectors.ready(conn, store, enabled)
    accounts = connectors.accounts(enabled, credentials)
    failed = False
    try:
        for name in sorted(enabled):
            try:
                found = await accounts.account(name, login) or "no account"
            except AccountError as e:
                found, failed = f"couldn't look up: {e}", True
            print(f"{name:<12}{connectors.BY_NAME[name].access:<10}{found}")  # noqa: T201
        found_in = connectors.directory(settings.directory, enabled, credentials, accounts)
        directory = found_in or TeamFileDirectory(settings.config_dir)
        source = settings.directory or "the team file"
        try:
            teams = await directory.teams_of(login)
            print(f"teams       {', '.join(sorted(teams)) or 'none'} (from {source})")  # noqa: T201
        except (DirectoryError, SpecError) as e:
            print(f"teams       couldn't read {source}: {e}")  # noqa: T201
            failed = True
        finally:
            await directory.aclose()
    finally:
        await accounts.aclose()
    return 1 if failed else 0
