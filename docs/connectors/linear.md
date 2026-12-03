# Linear (tickets)

Platform agents search and read issues in a Linear workspace, and file, comment, link, change and close them there. Linear can't act as another user, so the server decides what each requester may see from their teams, reading with the platform's own OAuth app, and every write is the agent's bot's own app ([D42](../ASSUMPTIONS.md#decided), [D40](../ASSUMPTIONS.md#decided)). Code: `connectors/linear.py` in the core package and [packages/mcp-linear](../../packages/mcp-linear/AGENTS.md).

> **Built offline (R19a), not yet tried against Linear.** Everything here is from Linear's GraphQL schema and developer docs; [R19b](../MILESTONES.md#r19-popular-connectors) checks it live. What it must check is listed under [Not yet checked live](#not-yet-checked-live).

## Accounts

Linear has no shared account or admin login for the platform. A workspace admin makes these OAuth apps in Linear's settings, each with **client credentials** turned on, so it signs in as itself (`actor=app`):
- **The platform's app** (`CLIENT_ID`, `CLIENT_SECRET`): reads for every run, and looks people up. It asks for the `read` scope only. Give it access to every team agents may reach, private ones included.
- **A bot's app** per bot that writes (`BOT_APPS`): its writes, and everything in its own runs nobody asked for ([D40](../ASSUMPTIONS.md#decided)). It asks for `read,write`. Give it the teams that bot may write in. App users aren't billed as members.
- **People:** a person's Linear account is the one with their chat account's email (`MATCH_BY=email`, the default), or the Linear email `ACCOUNTS` names for them. `MATCH_BY=login` is refused: Linear has no logins ([D38](../ASSUMPTIONS.md#decided)).

Each app always asks for the same scopes: Linear revokes an app's tokens in a workspace when it asks for others. Don't use one app as both the platform's and a bot's; the bootstrap refuses a bot's app with the platform's `CLIENT_ID`.

## What the bootstrap creates or changes

Nothing in Linear ([D39](../ASSUMPTIONS.md#decided)). On every start it:
1. Gets a token with the platform app's client id and secret and checks that it acts as an app. It keeps them in the secrets store (`linear.app`). Without `CLIENT_ID` and `CLIENT_SECRET` it keeps the ones on file while they still give tokens, so the operator can remove the secret from the environment after the first start.
2. Does the same for each bot's app in `BOT_APPS`, recording the app's user as that bot's account. A bot left out of `BOT_APPS` has its record and secret deleted. An app Linear refuses is logged and skipped.

A secret never appears in a log or an error.

## Settings

| Setting | |
|---|---|
| `COWORKERS_LINEAR__ENABLED` | `true` to turn it on |
| `__URL`, `__PUBLIC_URL` | the API and the site; defaults `https://api.linear.app`, `https://linear.app` |
| `__MATCH_BY`, `__ACCOUNTS` | `email` (the default), or a Linear email per chat login; `login` is refused |
| `__CLIENT_ID`, `__CLIENT_SECRET` | the platform's OAuth app; the secret in `.env`, the bootstrap's only |
| `__BOT_APPS` | JSON, bot → `{"client_id": "…", "client_secret": "…"}`; in `.env`, the bootstrap's only |

`BOT_GROUPS` doesn't apply: a bot's access is its app's team access.

## Known limits

- **The tickets tools, Redmine's names:** a `project` is a team's key (`ENG`), an `issue_id` an identifier (`ENG-12`). Linear has no trackers: `create_issue` leaves `tracker` out and says so. Priorities are Linear's (Urgent, High, Medium, Low, No priority; Normal counts as Medium). An assignee is named by email or Linear name.
- **Who sees what is Linear's team rule, ported** ([access.py](../../packages/mcp-linear/src/coworkers_mcp_linear/access.py)): a public team's issues for every member but guests; a private team's for its members only. Whoever sees a team's issues may write there too, through the bot.
- **Refused where Linear might allow,** the safe side ([D4](../ASSUMPTIONS.md#decided)): a team inside a private team (`restricted`) counts as private, seen by its own members only; an issue shared with someone outside its team isn't reached through an agent; workspace admins get no more than their teams.
- **Writes are the bot's,** with "(for *person* via the agent *agent*)" at the end, without an `@`. Closing and changing an issue also add a comment once the change is made, so the person is credited there too.
- **Closing** moves an issue to its team's first `completed` status, then comments.
- **Links are `relates` only:** in Linear a duplicate link closes the issue, which needs `close_issue` and its approval; and a link that would replace another relation between the two issues (Linear keeps one per pair) is refused. Only the first 50 relations each way are read for that.
- **Audience:** a public team's issues are `public`; others are `restricted`.
- **Search** uses Linear's `searchIssues`, limited to 30 calls a minute.
- **One workspace** per platform: the one the apps were made in.

## Not yet checked live

R19b checks each of these against a test workspace; each is marked `R19b:` in the code (`grep -rn "R19b:" packages`).

**Signing in**
- The client-credentials request (form-encoded, Basic auth, scopes `read` and `read,write`), its answer (`access_token`, `expires_in`), that tokens from the same app and scopes coexist, and the 401 for an ended one.
- That a client-credentials token's `viewer` is the app's user, and which workspace a token belongs to.
- How an admin gives an app access to a private team, that an app user sees people's emails, and that app users aren't billed as members.

**The access check**
- That private teams' issues are hidden from admins who aren't members, as the schema says private teams are visible only to members.
- Who sees a `restricted` team: its own members, or also the enclosing private team's; and that `Team.states` includes a sub-team's inherited statuses.
- That whoever sees a team's issues may file, comment, change and close them; and what guests may do in their teams.

**Reading and writing**
- The error for an issue the caller can't see (any error on a read is treated as "not found").
- That `issues` ordered by `updatedAt` lists the latest first.
- That an issue filed by a bot's app shows the app as its creator, that a duplicate relation closes the source issue, and that a new relation replaces another between the same pair.
- Rate limits: 429 with `RATELIMITED`, and the complexity of the server's queries.
