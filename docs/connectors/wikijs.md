# Wiki.js (docs)

KIT: one line on what agents read and write in Wiki.js, and how a call acts as the requester. Code: `connectors/wikijs.py` in the core package and [packages/mcp-wikijs](../../packages/mcp-wikijs/AGENTS.md).

## Accounts

- **The tool's admin** (`ADMIN_LOGIN`, `ADMIN_PASSWORD`): KIT: what kind of account, and how it must be able to sign in. Only the bootstrap uses it.
- **The shared account** (`ACCOUNT_LOGIN`, default `coworkers`): KIT: the rights it needs, and why.

## What the bootstrap creates or changes

When no stored credential works, as the tool's admin:
1. KIT: each step, in order.

## Settings

| Setting | |
|---|---|
| `COWORKERS_WIKIJS__ENABLED` | `true` to turn it on |
| `__URL`, `__PUBLIC_URL` | where the platform reaches Wiki.js; where people do |
| `__ACCOUNT_LOGIN`, `__ACCOUNT_NAME` | the shared account (defaults `coworkers`, `Coworkers`) |
| `__ACCOUNT_EMAIL` | needed to create it |
| `__MATCH_BY`, `__ACCOUNTS` | how a person's account is found: by email, by login, or by override |
| `__ADMIN_LOGIN`, `__ADMIN_PASSWORD` | in `.env`; the bootstrap's only |

## Known limits

- KIT: what it can't do, or does differently from the type's other connectors.
