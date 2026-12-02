# Redmine (tickets)

Tickets: search, read, file, comment, link, assign, close. Each call runs as the requester's own Redmine account ([S4](../ASSUMPTIONS.md#simplifications)). Redmine can also be the directory, people's teams from its groups ([D33](../ASSUMPTIONS.md#decided)). Code: `connectors/redmine.py` in the core package and [packages/mcp-redmine](../../packages/mcp-redmine/AGENTS.md).

## Accounts

- **The tool's admin** (`ADMIN_LOGIN`, `ADMIN_PASSWORD`): an administrator who can use HTTP basic auth with a password. Only the bootstrap uses it.
- **The shared account** (`ACCOUNT_LOGIN`, default `coworkers`): a Redmine **administrator**, because only an admin's API key may act as another user (`X-Redmine-Switch-User`). Redmine then applies that user's own permissions.

## What the bootstrap creates or changes

When no stored key works, as the tool's admin:
1. Finds the shared account (in any status) and makes it an active administrator, or creates one with `ACCOUNT_EMAIL`, a first and last name from `ACCOUNT_NAME`, and a random password.
2. Reads its API key (Redmine makes one if it has none) and stores it.

## The tool must have

- **The REST API on:** Administration → Settings → API → *Enable REST web service*.
- **To link tickets in different projects** (`link_issues`, such as a support escalation to a bug in an engineering project): Administration → Settings → Issue tracking → *Allow cross-project issue relations*. Without it Redmine refuses such a link, and the agent says so.

## Bots' own accounts

A run nobody asked for, such as a scheduled digest, acts as its bot's own account here ([D40](../ASSUMPTIONS.md#decided)). On every start the bootstrap, as the shared account, makes a non-admin account for each bot `BOT_GROUPS` names (its login is the bot's name, its email that name at `ACCOUNT_EMAIL`'s domain; `ACCOUNTS` can name another), puts it in exactly its Redmine groups, and disables a bot dropped from the setting. It takes over no account it didn't make. Grant a level, such as read-only, through a group the tool grants that way. Its writes go only to projects it's a member of (through its groups): Redmine's non-member role would let it file in any public project. Membership counts only as Redmine lists it for the bot: a subproject that inherits its parent's members gives the bot no writes there, so add the group to it.

## Settings

| Setting | |
|---|---|
| `COWORKERS_REDMINE__ENABLED` | `true` to turn it on |
| `__URL`, `__PUBLIC_URL` | where the platform reaches Redmine; where people do |
| `__ACCOUNT_LOGIN`, `__ACCOUNT_NAME` | the shared account (defaults `coworkers`, `Coworkers`) |
| `__ACCOUNT_EMAIL` | needed to create it |
| `__MATCH_BY`, `__ACCOUNTS` | how a person's account is found: the one active user with their email, their login, or an override |
| `__BOT_GROUPS` | each bot's groups here, as JSON from bot to Redmine groups: `{"standup-it": ["it"]}` ([D40](../ASSUMPTIONS.md#decided)) |
| `__ADMIN_LOGIN`, `__ADMIN_PASSWORD` | in `.env`; the bootstrap's only |
| `COWORKERS_DIRECTORY=redmine` | people's teams are their Redmine groups. A group's name must be a team id the agents use (`it`, `eng-billing`, `sales`, `support`). Read on every job; if it can't be read, the requester counts as in no team (fails closed) |

## Known limits

- **Project names come from the development seed.** `help-bot`'s instructions name the development seed's Redmine projects.
