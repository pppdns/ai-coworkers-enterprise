# Wiki.js MCP server: `coworkers-mcp-wikijs`

Instructions for coding agents working on the platform's Wiki.js MCP server. The repo-wide rules are in the [root AGENTS.md](../../AGENTS.md); the pattern is the Redmine server's ([packages/mcp-redmine/AGENTS.md](../mcp-redmine/AGENTS.md)); how it was added is in [docs/connectors/adding.md](../../docs/connectors/adding.md).

## What it is

- **Package:** import name `coworkers_mcp_wikijs`. `build_server(base_url, token, …)`, where `token` is the shared account's credential, from the secrets store (`wikijs.token`, made by the `wikijs` connector's setup, `coworkers_platform.connectors.wikijs`).
- **Tools and risk classes:** KIT: each tool and its class.
- **Acting as the requester:** KIT: how (`as_user` or `checked`), and what decides a refusal.
- **Audience:** KIT: when a result is `public`, else `restricted`.
- **Stdio entry point:** `coworkers-mcp-wikijs`, read-only, as the token's own account (`WIKIJS_URL`, `WIKIJS_TOKEN`).

## Rules for this package

The Redmine server's rules apply.

## Verify

| Tier | Command | Pass |
|---|---|---|
| Module | `scripts/check mcp-wikijs` | `all checks passed` |
| Layer | `scripts/test-layer mcp-wikijs` | `layer check passed: mcp-wikijs` |

- **The layer check:** KIT: what it makes in the seed's Wiki.js and as whom the contract tests act.
- **What it leaves behind:** KIT.
