# Connector setup guides

One page per connector: the account the platform uses in that tool, the admin login its setup signs in as, what the setup creates or changes, every setting, and what the tool must have on. How to run the platform against your tools: [deploy/README.md](../../deploy/README.md). How to add a connector for another tool: [adding.md](adding.md).

| Connector | Type | Acts as the requester by | Guide |
|---|---|---|---|
| Mattermost | chat | checking their channel membership, and searching with a short-lived token of theirs | [mattermost.md](mattermost.md) |
| Gitea | git | `Sudo`: Gitea applies their permissions | [gitea.md](gitea.md) |
| GitHub (R19a, not yet checked live) | git | asking GitHub for their role on each repo; writes are the bot's app's | [github.md](github.md) |
| Linear (R19a, not yet checked live) | tickets | Linear's team rule, from their teams; writes are the bot's app's | [linear.md](linear.md) |
| Redmine | tickets | `X-Redmine-Switch-User`: Redmine applies their permissions | [redmine.md](redmine.md) |
| BookStack | docs | checking their roles against each page's permissions | [bookstack.md](bookstack.md) |
| Wiki.js | docs | applying Wiki.js's page rules to their groups | [wikijs.md](wikijs.md) |

**Common to all of them:**
- **Settings** are `COWORKERS_<NAME>__<FIELD>` in `coworkers.env`. A connector is on only with `ENABLED=true` and its required settings ([D30](../ASSUMPTIONS.md#decided)).
  - `URL`: where the platform reaches the tool (required).
  - `PUBLIC_URL`: where people do, for links (default `URL`).
  - `ACCOUNT_LOGIN` (default `coworkers`), `ACCOUNT_NAME` (default `Coworkers`) and `ACCOUNT_EMAIL`: the shared account.
  - `MATCH_BY`: `email` (the default) or `login`.
  - `ACCOUNTS`: a JSON override from chat login to the tool's login.
- **Admin logins** are `COWORKERS_<NAME>__ADMIN_LOGIN` and `__ADMIN_PASSWORD` in `.env`. Only the bootstrap gets them, and only to make what's missing.
- **One shared account per tool** (Wiki.js: one API key) carries every call ([S12](../ASSUMPTIONS.md#simplifications)). It must be able to act for anyone, so it's an admin. The platform never calls as that account for a run: every call names the requester and runs as their own account ([D4](../ASSUMPTIONS.md#decided), [S4](../ASSUMPTIONS.md#simplifications)), or, in a run nobody asked for, as the agent's bot's own. In BookStack and Wiki.js, which can't act as the requester, writes are the bot's own after the requester's check ([D40](../ASSUMPTIONS.md#decided)).
- **A person** is their chat login. Their account in another tool is, in order, the `ACCOUNTS` override, the same login (`MATCH_BY=login`), or the one account with their chat account's email (`MATCH_BY=email`). With none of these, the tool's tools refuse them ([D38](../ASSUMPTIONS.md#decided)).
- **Tokens:** a credential that works is kept on every start. A replaced one isn't revoked.
