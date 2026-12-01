# Gitea (git)

Repos, files, pull requests, reviews and team members, read and written as the requester's own Gitea account ([S4](../ASSUMPTIONS.md#simplifications)). Code: `connectors/gitea.py` in the core package and [packages/mcp-gitea](../../packages/mcp-gitea/AGENTS.md).

## Accounts

- **The tool's admin** (`ADMIN_LOGIN`, `ADMIN_PASSWORD`): a site admin who can use HTTP basic auth with a password (no 2FA on that account). Only the bootstrap uses it.
- **The shared account** (`ACCOUNT_LOGIN`, default `coworkers`): a Gitea **site admin**, because only an admin's token may act as another user with the `Sudo` header. Gitea then applies that user's own permissions.

## What the bootstrap creates or changes

When no stored token works, as the tool's admin:
1. Finds the shared account, or creates it with `ACCOUNT_EMAIL`, `ACCOUNT_NAME` and a random password.
2. Makes it an active site admin that may sign in, and gives it a **new random password**, which isn't kept: Gitea makes tokens only for a user signed in as themselves.
3. Signs in as the account and makes a token named `coworkers-platform-<random>`. Its scopes: `write:repository`, `write:issue`, `read:organization`, `read:user`, `write:admin`.
4. Stores it. Older tokens aren't revoked.

## Settings

| Setting | |
|---|---|
| `COWORKERS_GITEA__ENABLED` | `true` to turn it on |
| `__URL`, `__PUBLIC_URL` | where the platform reaches Gitea; where people do |
| `__ACCOUNT_LOGIN`, `__ACCOUNT_NAME` | the shared account (defaults `coworkers`, `Coworkers`) |
| `__ACCOUNT_EMAIL` | needed to create it |
| `__MATCH_BY`, `__ACCOUNTS` | how a person's account is found: by email (only a primary, verified one counts), by login, or by override |
| `__ADMIN_LOGIN`, `__ADMIN_PASSWORD` | in `.env`; the bootstrap's only |

## Known limits

- **Its password is replaced.** Don't use `ACCOUNT_LOGIN` for anything else: each time the bootstrap replaces the token, it replaces the account's password too.
