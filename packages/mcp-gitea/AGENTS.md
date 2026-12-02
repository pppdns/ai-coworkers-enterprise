# Gitea MCP server: `coworkers-mcp-gitea`

Instructions for coding agents working on the platform's Gitea MCP server. The repo-wide rules are in the [root AGENTS.md](../../AGENTS.md); the pattern is the Redmine server's ([packages/mcp-redmine/AGENTS.md](../mcp-redmine/AGENTS.md)), and the design is in [M4](../../docs/ASSUMPTIONS.md#composition), [S4](../../docs/ASSUMPTIONS.md#simplifications) and [D28](../../docs/ASSUMPTIONS.md#decided).

## What it is

- **Package:** import name `coworkers_mcp_gitea`, code in `src/`. `build_server(base_url, token, …)` returns a FastMCP server; the worker builds it in-process with the shared agent account's token from the secrets store (`gitea.token`, made by the `gitea` connector's setup, `coworkers_platform.connectors.gitea`): `coworkers_platform.connectors.build_servers`.
- **Tools and their risk classes** (`meta.risk`, [M10](../../docs/ASSUMPTIONS.md#identity-and-policy)):
  - read: `search_repos`, `get_file`, `list_dir`, `list_pull_requests`, `get_pull_request` (with `age_days`, reviews, requested reviewers and teams), `team_members`
  - write: `create_issue`, `comment` (issues and PRs), `request_review` (people or teams)
  - hard_write: `close_issue`, `approve_pr`, `merge_pr` ([D28](../../docs/ASSUMPTIONS.md#decided))
- **Acting as the requester:** every call sends `Sudo: <_meta.act_as>` with the admin token, so Gitea applies its own rules: repo access, branch protection, required approvals, no self-approval. A call naming no requester is refused. Gitea answers 404 to a `Sudo` for an unknown login, the same as for a missing object; on a 404 the server asks Gitea (as admin) whether the login exists, and says "the requester has no Gitea account" if not. Writes end with `(via the agent <agent>)` ([S12](../../docs/ASSUMPTIONS.md#simplifications)).
- **Audience** ([S22](../../docs/ASSUMPTIONS.md#simplifications)): `public` only for a repo that's neither private nor internal. All 40 seed repos are private, so Gitea results are `restricted`; team membership always is.
- **Stdio entry point:** `coworkers-mcp-gitea`, read-only, as the token's own account (`GITEA_URL`, `GITEA_TOKEN`), for coding agents.

## Rules for this package

The Redmine server's rules apply: never import `coworkers_platform`; every tool declares its risk class; errors are `ToolError`s, with 403 and 404 giving one answer; pin dependencies exactly.

- **A bot's own account** (`_meta.as_bot`, [D40](../../docs/ASSUMPTIONS.md#decided)) writes only to repos it can push to (`permissions.push`, asked as the bot), since any org member may comment on a readable repo.

## Verify

| Tier | Command | Pass |
|---|---|---|
| Module | `scripts/check mcp-gitea` | `all checks passed`, including `mcp-gitea alone`; Gitea's HTTP stubbed with `httpx.MockTransport` |
| Layer | `scripts/test-layer mcp-gitea` | `layer check passed: mcp-gitea` (about 30 s) |

- **The layer check** runs on the development seed's Gitea (`localhost:13000`, `scripts/up` first; R8c). It makes an admin token `layer-check` for the seed's admin `sysadmin` (replaced each run), creates the private repo `meterwise/platform-tests` if it's missing, and makes `tobias.brandt` and `felix.amoah` (Ingest) writers and `victor.lindgren` (Sales) a reader there.
- **The contract tests** ([tests/test_gitea_contract.py](tests/test_gitea_contract.py)): Felix opens a PR and requests Tobias's review; Gitea refuses Felix's own approval; Tobias approves, comments and merges; an issue is opened and closed; Tobias reads `event-pipeline`'s CODEOWNERS (`@meterwise/eng-ingest`), finds repos and lists their team, which Victor, outside it, can't; Victor (a reader) can't merge; `julia.becker` has no Gitea account (`no_access: [git]` in the seed).
- **What it leaves behind:** merged and closed PRs, branches and issues in `meterwise/platform-tests` only.

**Pitfalls**
- **Gitea requires sign-in for the whole API here:** `/api/v1/version` answers 403 without a token. Wait for readiness on `/api/healthz`.
- **Only team members (and org owners) can see a team's members.** In the seed, a team writes to its own repos; people read the others as the org's members, and a restricted repo only its audience reads.
