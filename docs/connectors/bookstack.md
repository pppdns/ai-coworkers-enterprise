# BookStack (docs)

Wiki search and pages, and comments for the requester. BookStack can't act as another user, so the platform's BookStack server checks the requester's own roles against each page's permissions on every call ([M11](../ASSUMPTIONS.md#identity-and-policy), [S4](../ASSUMPTIONS.md#simplifications)). Code: `connectors/bookstack.py` in the core package and [packages/mcp-bookstack](../../packages/mcp-bookstack/AGENTS.md).

## Accounts

- **The tool's admin** (`ADMIN_LOGIN`, **an email**, and `ADMIN_PASSWORD`): an admin who signs in through BookStack's login form (no SSO-only or MFA account). BookStack has no API for making tokens, so the bootstrap uses its web forms. Only the bootstrap uses it.
- **The shared account,** known to BookStack by `ACCOUNT_EMAIL`. It has the **Admin** role, because the server must see every page to check the requester's permissions on it. Writes go as the agent's bot instead ([below](#bots-own-accounts)).
- **A person's account** is the one with their chat account's email. BookStack has no usernames.

## What the bootstrap creates or changes

When no stored token works, as the tool's admin:
1. Finds the shared account by email, or creates it with the role named `Admin` and a random password.
2. Makes an API token for it through the web form and stores it. Older tokens aren't revoked.

It changes no role (R12).

## The tool must have

- **A role named `Admin`.**
- **A role every employee has** (`PUBLIC_ROLE`, default `Editor`). A page that role may view counts as public. An answer that cites any other page carries the restricted-source note ([D27](../ASSUMPTIONS.md#decided)).
- **Comment permissions on people's own roles,** for agents to comment for them. BookStack's default Editor role has them.
- **API rate limit:** each call makes several permission reads. The development stack raises BookStack's `API_REQUESTS_PER_MIN`; a busy deployment may need to as well.

## Bots' own accounts

A run nobody asked for, such as a scheduled digest, acts as its bot's own account here ([D40](../ASSUMPTIONS.md#decided)). On every start the bootstrap, as the shared account, makes a non-admin account for each bot `BOT_GROUPS` names (its login is the bot's name, its email that name at `ACCOUNT_EMAIL`'s domain; `ACCOUNTS` can name another), puts it in exactly its BookStack roles (display names), and disables a bot dropped from the setting. It takes over no account it didn't make. Grant a level, such as read-only, through a group the tool grants that way. It has no password, so nobody signs in as it. BookStack can't disable a user, so a bot dropped from the setting is deleted; its comments stay under its name.

**Every write here is a bot's** (R15c): BookStack can't act as the requester, so the server checks the requester's permission, then comments or writes the page with the agent's bot's own API token. BookStack checks the bot's permissions too and shows it as the author; the text names the requester. So give each bot that writes (`help-bot`, `support-bot`, `triage-bot` among the built-in agents) an account in `BOT_GROUPS`, with:

- **API access:** make a role with only the system permission "Access system API" (the development seed's is `API access`) and list it in each such bot's roles. BookStack gives API tokens only to such roles, and the platform changes no role. The bootstrap then makes the bot a token, kept in the secrets store and replaced when it stops working.
- **Where it may write:** its other roles. A requester's comment on a page the bot's roles can't see, or in a role-less book, is refused.

A bot without API access gets no token, and the bootstrap logs a warning on each start: it still reads through the platform, and its writes here are refused with the reason.

## Settings

| Setting | |
|---|---|
| `COWORKERS_BOOKSTACK__ENABLED` | `true` to turn it on |
| `__URL`, `__PUBLIC_URL` | where the platform reaches BookStack; where people do |
| `__ACCOUNT_EMAIL` | **required to set it up:** the shared account's email |
| `__ACCOUNT_NAME` | its display name (default `Coworkers`) |
| `__PUBLIC_ROLE` | the role every employee has (default `Editor`) |
| `__ACCOUNTS` | an override from chat login to BookStack email |
| `__BOT_GROUPS` | each bot's groups here, as JSON from bot to BookStack roles (display names): `{"standup-it": ["it"]}` ([D40](../ASSUMPTIONS.md#decided)) |
| `__ADMIN_LOGIN`, `__ADMIN_PASSWORD` | in `.env`; the bootstrap's only |
