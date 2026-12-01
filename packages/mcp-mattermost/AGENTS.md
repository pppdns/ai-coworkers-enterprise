# Mattermost MCP server: `coworkers-mcp-mattermost`

Instructions for coding agents working on the platform's Mattermost read server. The repo-wide rules are in the [root AGENTS.md](../../AGENTS.md); the pattern is the Redmine server's ([packages/mcp-redmine/AGENTS.md](../mcp-redmine/AGENTS.md)). It only reads: the chat adapter posts everything a run says ([AQ11](../../docs/ASSUMPTIONS.md#delivery)).

## What it is

- **Package:** import name `coworkers_mcp_mattermost`. `build_server(base_url, token, …)`, where `token` is the shared reader bot's (`COWORKERS_MATTERMOST__ACCOUNT_LOGIN`), a system admin, from the secrets store (`mattermost.reader`, made by the `mattermost` connector's setup, `coworkers_platform.connectors.mattermost`).
- **Tools,** all `read`: `search_posts`, `get_thread` (a post ID or a permalink), `get_user` (name, job title, status, custom status), `channel_members`.
- **Reads as the requester** ([M11](../../docs/ASSUMPTIONS.md#identity-and-policy)):
  - `search_posts` runs as them, with a short-lived access token the server makes for that one call and revokes after it, failure or not (a failed revoke is logged). Mattermost limits a search to the searcher's own channels.
  - `get_thread` and `channel_members` read as the reader bot, but only after checking that the requester is in the channel, or that it's public and they're in its team. `channel_members` looks the channel up in the team the call names, or the server's `team` (the connector's `COWORKERS_MATTERMOST__TEAM`), and refuses a call with neither.
  - `get_user` reads profiles, which every user may see.
- **Audience:** `public` for a public channel's posts and for profiles; anything else is `restricted`.
- **Stdio entry point:** `coworkers-mcp-mattermost` needs `MATTERMOST_AS`, the login to read as.

## Verify

| Tier | Command | Pass |
|---|---|---|
| Module | `scripts/check mcp-mattermost` | `all checks passed` |
| Layer | `scripts/test-layer mcp-mattermost` | `layer check passed: mcp-mattermost` (seconds) |

- **The contract tests** run on the development seed's Mattermost (`localhost:18065`, team `meterwise`; R8c). They sign in as its admin and make a private and a public channel, with `tobias.brandt` posting a unique word in each. Tobias finds theirs and reads the private thread; `julia.becker` doesn't find it and is refused the thread and its member list, but reads the public channel's; an unknown login has no account. Both channels are archived after.
- **Pitfall:** the marker is `mm_reads`, not `mattermost`, which is the end-to-end layer's.
