# GitHub MCP server: `coworkers-mcp-github`

Instructions for coding agents working on the platform's GitHub MCP server. The repo-wide rules are in the [root AGENTS.md](../../AGENTS.md); the pattern is the Gitea server's ([packages/mcp-gitea/AGENTS.md](../mcp-gitea/AGENTS.md)); the setup guide is [docs/connectors/github.md](../../docs/connectors/github.md).

**Built offline (R19a) from GitHub's docs, never yet run against GitHub.** Every claim R19b must check live is marked `R19b:` in the code.

## What it is

- **Package:** import name `coworkers_mcp_github`. `build_server(base_url, token, *, org, bot_credentials, …)`, where `token` is the platform app's credential (`github.app` in the secrets store, kept by `coworkers_platform.connectors.github`) and `bot_credentials` maps each bot to its own app's.
- **Signing in** (`auth.py`): a stored credential is JSON (`app_id`, `private_key`, `installation_id`); `AppAuth` signs a JWT and swaps it for an installation token, kept until 5 minutes before it ends and got again after a 401. Anything else is a token used as it is.
- **Tools and risk classes:** reads `search_repos`, `get_file`, `list_dir`, `list_pull_requests`, `get_pull_request`, `team_members`; writes `create_issue`, `comment`, `request_review`; hard writes `close_issue`, `merge_pr`. No `approve_pr` ([D28](../../docs/ASSUMPTIONS.md#decided)).
- **Acting as the requester (`checked`, [D42](../../docs/ASSUMPTIONS.md#decided)):** it reads as the platform's app, asks GitHub for the requester's role on each repo (cached per call), and decides in `access.py` what that role lets them do. Writes go through the bot's app with the requester credited. A run nobody asked for (`as_bot`) uses the bot's app for everything, with no check of its own.
- **Audience:** `public` only for a public repo.
- **Stdio entry point:** `coworkers-mcp-github`, read-only, as a personal access token's own account (`GITHUB_TOKEN`, optional `GITHUB_URL`, `GITHUB_ORG`).

## Rules for this package

- The Gitea server's rules apply: one refusal for forbidden and missing, nothing about a repo the requester can't read, the repeat check in the platform.
- **Every request a stub serves must be GitHub's own.** `tests/api/operations.json` is a subset of GitHub's OpenAPI description at a pinned commit; the stub in `test_github_server.py` refuses a path, query or body key, or answer field, that isn't in it. A new call means a new operation in `tests/api/make_subset.py` and a rerun on the pinned description, about 10 MB, downloaded as its docstring shows.
- **Mark every claim you take from GitHub's docs** with an `R19b:` comment and its source, and list it in the setup guide's "Not yet checked live".

## Verify

| Tier | Command | Pass |
|---|---|---|
| Module | `scripts/check mcp-github` | `all checks passed` |
| Layer | `scripts/test-layer mcp-github` | `layer check passed: mcp-github`; until R19b, `skip` (exit 3), which `scripts/verify` lists as outstanding |

- **The module tests** stub GitHub with `httpx.MockTransport`: the role table, team visibility, filtering, refusals that reveal nothing, bot writes and the credit, the app token's renewal, and the fidelity check above. Break a rule in `access.py` or a route in the stub to see them fail.
- **The layer check (R19b)** needs a GitHub test org, named by `COWORKERS_TEST_GITHUB_ORG`, `_APP` and `_BOT_APP` (the apps' credentials as JSON, each installed on the org), `_REPO` (a private repo, `org/name`), `_MEMBER` (a login with write on it) and `_OUTSIDER` (an org member without access), and optionally `_URL`. It opens and closes one issue in the repo as the bot's app.
- **Still to write in R19b:** the permission canary, which needs each test person's own token to ask GitHub as them.
