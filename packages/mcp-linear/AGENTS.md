# Linear MCP server: `coworkers-mcp-linear`

Instructions for coding agents working on the platform's Linear MCP server. The repo-wide rules are in the [root AGENTS.md](../../AGENTS.md); the pattern is the GitHub server's ([packages/mcp-github/AGENTS.md](../mcp-github/AGENTS.md)), with the Redmine server's tools ([packages/mcp-redmine/AGENTS.md](../mcp-redmine/AGENTS.md)); the setup guide is [docs/connectors/linear.md](../../docs/connectors/linear.md).

**Built offline (R19a) from Linear's schema and docs, never yet run against Linear.** Every claim R19b must check live is marked `R19b:` in the code.

## What it is

- **Package:** import name `coworkers_mcp_linear`. `build_server(base_url, token, *, bot_credentials, …)`, where `token` is the platform app's credential (`linear.app` in the secrets store, kept by `coworkers_platform.connectors.linear`) and `bot_credentials` maps each bot to its own app's.
- **Signing in** (`auth.py`): a stored credential is JSON (`client_id`, `client_secret`); `AppAuth` swaps it for a client-credentials token, which acts as the app, kept until a day before it ends and got again after a 401. The platform's app asks for `read`, a bot's for `read,write`, always the same. Anything else is a personal API key used as it is.
- **GraphQL** (`queries.py`): every document the server and the connector send, with values only in variables.
- **Tools and risk classes:** the tickets type's, Redmine's names: reads `search_issues`, `get_issue`; writes `create_issue`, `add_comment`, `link_issues`; hard writes `close_issue`, `update_issue`.
- **Acting as the requester (`checked`, [D42](../../docs/ASSUMPTIONS.md#decided)):** the requester is their Linear email (`act_as`). The server reads as the platform's app, asks Linear once per call which teams they're in and whether they see public teams, and decides in `access.py` what they may see; whoever sees a team may write there. Writes go through the bot's app with the requester credited. A run nobody asked for (`as_bot`) uses the bot's app for everything, with no check of its own.
- **Audience:** `public` only for a public team's issues.
- **Stdio entry point:** `coworkers-mcp-linear`, read-only, as a personal API key's own account (`LINEAR_API_KEY`, optional `LINEAR_URL`).

## Rules for this package

- The Gitea and GitHub servers' rules apply: one refusal for forbidden and missing, nothing about an issue or team the requester can't see, the repeat check in the platform.
- **Every document must be one Linear accepts.** `tests/api/schema.graphql` is Linear's schema from a pinned `@linear/sdk` release, checked by its hash; the tests validate every document in `queries.py` against it, and the fake Linear in `test_linear_server.py` executes each request against it with graphql-core, so a stubbed answer missing a field Linear always gives fails too. A new document goes in `queries.py`; moving the pin means downloading the schema again from the new release (the test module's docstring says where).
- **Refuse rather than guess:** where Linear's rule isn't known, `access.py` refuses (a restricted team counts as private).
- **Mark every claim you take from Linear's docs** with an `R19b:` comment, and list it in the setup guide's "Not yet checked live".

## Verify

| Tier | Command | Pass |
|---|---|---|
| Module | `scripts/check mcp-linear` | `all checks passed` |
| Layer | `scripts/test-layer mcp-linear` | `layer check passed: mcp-linear`; until R19b, `skip` (exit 3), which `scripts/verify` lists as outstanding |

- **The module tests** run against the fake Linear: the team rule as a table, who reads which issue (a member, an outsider, a guest, a sub-team), search and related issues filtered, refusals that reveal nothing, bot writes and the credit, scopes per app, closing to the first completed status, an ignored change noticed, and every document used. Break a rule in `access.py`, a field in `queries.py` or a field in the fake's issues to see them fail. The sign-in tests (`test_linear_auth.py`) cover the token's renewal.
- **The layer check (R19b)** needs a Linear test workspace, named by `COWORKERS_TEST_LINEAR_APP` and `_BOT_APP` (the apps' credentials as JSON, each with client credentials on and access to the team), `_TEAM` (a private team's key), `_MEMBER` (the email of a member of it) and `_OUTSIDER` (the email of a member of the workspace who isn't), and optionally `_URL`. It files and closes one issue in the team as the bot's app.
- **Still to write in R19b:** the permission canary, which needs each test person's own API key to ask Linear as them.
