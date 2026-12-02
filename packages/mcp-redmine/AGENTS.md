# Redmine MCP server: `coworkers-mcp-redmine`

Instructions for coding agents working on the platform's Redmine MCP server. The repo-wide rules are in the [root AGENTS.md](../../AGENTS.md); the design is in [M4](../../docs/ASSUMPTIONS.md#composition), [S4](../../docs/ASSUMPTIONS.md#simplifications) and [Tools and integrations](../../docs/ARCHITECTURE.md#tools-and-integrations).

## What it is

- **Package:** import name `coworkers_mcp_redmine`, code in `src/`.
  - `build_server(base_url, api_key, …)` returns a FastMCP server.
  - The platform's worker builds it in-process with the shared agent account's key from the secrets store ([S21](../../docs/ASSUMPTIONS.md#simplifications), [M12](../../docs/ASSUMPTIONS.md#identity-and-policy)): `coworkers_platform.connectors.build_servers`.
- **Tools and their risk classes** (`meta.risk`, [M10](../../docs/ASSUMPTIONS.md#identity-and-policy)):
  - read: `search_issues`, `get_issue` (with its comments, and the related tickets the requester can see)
  - write: `create_issue`, `add_comment`, `link_issues` (a relation, `relates` or `duplicates`; R14)
  - hard_write: `close_issue`, `update_issue` (subject, description, status, assignee, priority; MS4)
- **Acting as the requester:**
  - Every call acts as `_meta.act_as` through `X-Redmine-Switch-User`, so Redmine applies its own permissions.
  - A call with no requester is refused, so the admin key never acts as itself. Writes name the acting agent (`_meta.agent`, [S12](../../docs/ASSUMPTIONS.md#simplifications)).
  - **A bot's own account** (`_meta.as_bot`, a run nobody asked for, [D40](../../docs/ASSUMPTIONS.md#decided)) writes only in projects it's a member of, read from `/users/current.json?include=memberships` as the bot; a public project's open filing doesn't count.
- **Who may read a result** ([M23](../../docs/ASSUMPTIONS.md#guardrails)): every ticket in a result carries `audience`, `public` for a non-private ticket without private notes in a public project, else `restricted`. The platform keeps an answer built on a restricted result out of wider channels, and treats an unmarked result as restricted.
- **Stdio entry point:** `coworkers-mcp-redmine` serves it read-only, as the key's own account. It's the coding agents' `redmine` server ([.agents/AGENTS.md](../../.agents/AGENTS.md#installed)); the platform never uses that mode.

## Rules for this package

- **Never import `coworkers_platform`** ([M40](../../docs/ASSUMPTIONS.md#delivery)). It talks to the platform only through MCP. Two checks enforce this: an import-linter `forbidden` contract, and `scripts/check` running the tests in `.venv-mcp-redmine`, an environment with only this package installed.
- **Every tool declares its risk class.** The platform denies one that doesn't.
- **Errors are `ToolError`s with a reason the model can act on.** 403 and 404 give the same answer, so a refusal doesn't reveal whether a ticket exists. `mask_error_details` hides anything else.
- **Redmine ignores a status change its workflow forbids, without an error.** Read the ticket back after a change that matters, as `close_issue` and `update_issue` do.
- **Only admins can list users,** so `update_issue` looks an assignee's login up with the key's own account; the change itself is made as the requester.
- **Pin dependencies exactly,** like the core: `uv add --package coworkers-mcp-redmine <pkg>==<version>`.

## Verify

| Tier | Command | Pass |
|---|---|---|
| Module | `scripts/check mcp-redmine` | `all checks passed`, including `mcp-redmine alone`. The tests stub Redmine's HTTP with `httpx.MockTransport` |
| Layer | `scripts/test-layer mcp-redmine` | `layer check passed: mcp-redmine` |
| Coding-agent mode | `.agents/mcp/run.sh redmine`, driven by an MCP client over stdio | lists `search_issues` and `get_issue`; a search returns tickets |

- **The layer check** runs on the development seed's Redmine (`localhost:13080`, `scripts/up` first; R8c). It first creates the private project `platform-tests` if it's missing, with the seed's `tobias.brandt` (Ingest) as a Developer, looking roles and trackers up by name.
- **It then runs the contract tests** ([tests/test_contract.py](tests/test_contract.py)):
  - Tobias files, comments on, reads, finds, changes and closes a ticket.
  - Tobias links two of his tickets and reads the link back from the other side; `julia.becker` can't link them, and Tobias can't link to a `people` ticket he can't see.
  - `julia.becker` (Sales, in neither `platform-tests` nor the private `people` project) can't see, file, close or find it.
  - A call naming nobody, or an unknown login, is refused.
  - A ticket in `platform-tests` is marked `restricted`; tickets in the public project `it` are marked `public`.
- **It also runs the repeat proof** from the core ([test_redmine_repeat.py](../platform/tests/tool_gateway/test_redmine_repeat.py)): a run whose step repeats, and whose model asks twice, files one ticket.
- **What it leaves behind:** closed tickets in `platform-tests`, and nowhere else. It needs the seed's tools, the shared stack's Postgres and its dev-only `db-port`, which it starts. `scripts/seed verify` leaves `platform-tests` out.

**Pitfalls**
- **Quote Redmine filter URLs and pass `-g` to curl:** `f[]=…` is a curl glob otherwise.
- **Redmine 6 answers 422 to `users.json?status=`.** Use `status=*` for every status.
- **A stale `REDMINE_API_KEY` in `.agents/mcp/.env`** makes the coding-agent server answer "Redmine refused the platform's credential". Rerun `.agents/mcp/tokens.sh`.
