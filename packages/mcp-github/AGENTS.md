# GitHub MCP server: `coworkers-mcp-github`

Instructions for coding agents working on the platform's GitHub MCP server. The repo-wide rules are in the [root AGENTS.md](../../AGENTS.md); the pattern is the Redmine server's ([packages/mcp-redmine/AGENTS.md](../mcp-redmine/AGENTS.md)); how it was added is in [docs/connectors/adding.md](../../docs/connectors/adding.md).

## What it is

- **Package:** import name `coworkers_mcp_github`. `build_server(base_url, token, …)`, where `token` is the shared account's credential, from the secrets store (`github.token`, made by the `github` connector's setup, `coworkers_platform.connectors.github`).
- **Tools and risk classes:** KIT: each tool and its class.
- **Acting as the requester:** KIT: how (`as_user` or `checked`), and what decides a refusal.
- **Audience:** KIT: when a result is `public`, else `restricted`.
- **Stdio entry point:** `coworkers-mcp-github`, read-only, as the token's own account (`GITHUB_URL`, `GITHUB_TOKEN`).

## Rules for this package

The Redmine server's rules apply.

## Verify

| Tier | Command | Pass |
|---|---|---|
| Module | `scripts/check mcp-github` | `all checks passed` |
| Layer | `scripts/test-layer mcp-github` | `layer check passed: mcp-github` |

- **The layer check:** KIT: what it makes in the seed's GitHub and as whom the contract tests act.
- **What it leaves behind:** KIT.
