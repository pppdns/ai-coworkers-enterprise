# Wiki.js (docs)

Wiki search and pages, and comments for the requester, in Wiki.js 2.5. Wiki.js's API keys act as its first admin and can't act as another user, so the platform's Wiki.js server applies Wiki.js's own access rule for the requester on every call: their groups' permissions and page rules ([M11](../ASSUMPTIONS.md#identity-and-policy), [S4](../ASSUMPTIONS.md#simplifications)). Its tools have BookStack's names and arguments, so the built-in agents work with either ([D31](../ASSUMPTIONS.md#decided)). Code: `connectors/wikijs.py` in the core package and [packages/mcp-wikijs](../../packages/mcp-wikijs/AGENTS.md).

## Accounts

- **The tool's admin** (`ADMIN_LOGIN`, **an email**, and `ADMIN_PASSWORD`): an administrator who signs in with Wiki.js's local strategy (no SSO-only or 2FA account). Only the bootstrap uses it.
- **No shared account.** Every call comes through a full-access API key, which Wiki.js runs as its first admin, whoever made it ([S12](../ASSUMPTIONS.md#simplifications)). It has full access because the server must see every page to check the requester's rights on it. Writes go as the agent's bot instead ([below](#bots-own-accounts)); the text of each names the requester and the agent.
- **A person's account** is the one active user with their chat account's email. Wiki.js signs people in by email.

## What the bootstrap creates or changes

When no stored key works, as the tool's admin:
1. Turns the API on (**Administration → API Access**; Wiki.js ships with it off).
2. Makes a full-access API key named `coworkers-platform`, valid for three years, and stores it. A key that stops working is replaced on the next start; older keys aren't revoked.

It changes no group, page rule or user ([D39](../ASSUMPTIONS.md#decided)).

## The tool must have

- **Wiki.js 2.5.** 3.0 has another API and isn't supported.
- **A group every employee is in** (`PUBLIC_GROUP`). A page that group may read counts as public. Without one, every page counts as restricted, and every answer citing one carries the restricted-source note ([D27](../ASSUMPTIONS.md#decided)).
- **Comments on,** with `write:comments` in people's own groups, for agents to comment for them.
- **The PostgreSQL search engine** (or another that searches page text): Wiki.js's default engine matches titles only, and search only finds published pages.
- **Guests with no read rights,** if the wiki isn't public. Wiki.js's own Guests group may read every page until an admin changes it.

## Bots' own accounts

A run nobody asked for, such as a scheduled digest, acts as its bot's own account here ([D40](../ASSUMPTIONS.md#decided)). On every start the bootstrap, as the shared account, makes a non-admin account for each bot `BOT_GROUPS` names (its login is the bot's name, its email that name at `ACCOUNT_EMAIL`'s domain; `ACCOUNTS` can name another), puts it in exactly its Wiki.js groups, and disables a bot dropped from the setting. It takes over no account it didn't make. Grant a level, such as read-only, through a group the tool grants that way.

**Every write here is a bot's** (R15c): Wiki.js's API keys act as its first admin, so the server checks the requester's rights, then signs in as the agent's bot with a password the bootstrap sets and keeps in the secrets store, and writes in that session. Wiki.js checks the bot's rights too and records it as the author; the text names the requester. So give each bot that writes (`help-bot`, `support-bot`, `triage-bot` among the built-in agents) an account in `BOT_GROUPS`, in groups that may write where it should. A bot with no account here can't write. The server signs in at a bot's first write and keeps the session until shortly before it ends, since Wiki.js allows five sign-ins a minute per address; for the same reason the bootstrap keeps a bot's password without trying it. If someone changes a bot's password in Wiki.js, its writes are refused: delete its account in Wiki.js and restart the platform, which makes it again with a new one.

## Settings

| Setting | |
|---|---|
| `COWORKERS_WIKIJS__ENABLED` | `true` to turn it on |
| `__URL`, `__PUBLIC_URL` | where the platform reaches Wiki.js; where people do |
| `__PUBLIC_GROUP` | the group every employee is in (no default) |
| `__ACCOUNTS` | an override from chat login to Wiki.js **email** |
| `__BOT_GROUPS` | each bot's groups here, as JSON from bot to Wiki.js groups: `{"standup-it": ["it"]}` ([D40](../ASSUMPTIONS.md#decided)) |
| `__MATCH_BY` | leave it `email`: Wiki.js has no logins, so `login` finds no one |
| `__ADMIN_LOGIN`, `__ADMIN_PASSWORD` | in `.env`; the bootstrap's only |

## Known limits

- **Authorship:** pages and comments are written by the agent's bot (R15c). Wiki.js keeps no change summary, so `update_page`'s summary and the credit go in an HTML comment at the end of the page's text; a comment's credit is its last line.
- **Comments are limited to one per 15 seconds** per address by Wiki.js, and its comment settings set a minimum delay between one user's comments, so a bot's comments can be refused under load ("try again shortly", or Wiki.js's own "time limit" message).
- **Pages live at paths,** not in books: `create_page` takes a `path` (`engineering/new-runbook`) where BookStack's takes a book.
- **Page rules on locales and tags** are applied as Wiki.js does (an edit, like Wiki.js's own, ignores tag rules); the server reads them on every call, so a change in Wiki.js applies at once.
- **An edit keeps what Wiki.js would clear:** the page's tags, description, publishing window and custom CSS and JS are sent back as they were.
- **Unpublished pages,** and pages outside their publishing window, are hidden unless the requester may edit them, as in Wiki.js's page view. Search never finds them.
