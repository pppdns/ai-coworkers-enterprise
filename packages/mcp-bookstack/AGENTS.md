# BookStack MCP server: `coworkers-mcp-bookstack`

Instructions for coding agents working on the platform's BookStack MCP server. The repo-wide rules are in the [root AGENTS.md](../../AGENTS.md); the pattern is the Redmine server's ([packages/mcp-redmine/AGENTS.md](../mcp-redmine/AGENTS.md)); the design is in [M4](../../docs/ASSUMPTIONS.md#composition), [M11](../../docs/ASSUMPTIONS.md#identity-and-policy) and [S4](../../docs/ASSUMPTIONS.md#simplifications).

## What it is

- **Package:** import name `coworkers_mcp_bookstack`. `build_server(base_url, token, …)`, where `token` is `<id>:<secret>` of the shared account (Admin role), from the secrets store (`bookstack.token`, made by the `bookstack` connector's setup, `coworkers_platform.connectors.bookstack`).
- **Tools and risk classes:** read `search`, `get_page`; write `comment_on_page`; hard_write `create_page`, `update_page` (the card shows the new text).
- **BookStack can't act as another user,** so the server checks the requester's own permission before every read and write (M11):
  - the requester is the BookStack user whose email is `_meta.act_as` (compared without case; the platform finds that email for them, [D38](../../docs/ASSUMPTIONS.md#decided)), and their roles; `_meta.requester`, their chat login, names them in credits (`for @<login> via the agent …`); without `act_as`, only `own_account` reads work;
  - for each role, the nearest level with an answer decides: the entity's permission for that role, else its "everyone else" permissions when they don't inherit, going page → chapter → book; else the role's own `page-<action>-all` (or `-own` for the owner);
  - the requester may act if any of their roles may. Search results they may not see are left out, unnamed.
- **A comment needs the requester's own role permission** (`comment-create-all`); BookStack has none per page. The seed gives it only to Admin; the bootstrap adds it to Editor, every employee's role, so a requester whose roles still lack it is refused.
- **Writes go through the shared account** and name the requester and agent: the revision's changelog (`… (for @tobias.brandt via the agent help-bot)`), or a line at the end of a comment. A created page is then owned by the requester.
- **Audience:** `public` when the role every employee has (`public_role`, `COWORKERS_BOOKSTACK__PUBLIC_ROLE`, default `Editor`) may view the page; else `restricted`.
- **Stdio entry point:** `coworkers-mcp-bookstack`, read-only, as the token's own account (`BOOKSTACK_URL`, `BOOKSTACK_TOKEN`).

## Rules for this package

The Redmine server's rules apply. Also: **never return something before its permission check passed**, and never let a requester lookup failure look like "no results" (a past bug: `search` swallowed "no BookStack account").

## Verify

| Tier | Command | Pass |
|---|---|---|
| Module | `scripts/check mcp-bookstack` | `all checks passed`; the permission rule as a table test against a stubbed BookStack |
| Layer | `scripts/test-layer mcp-bookstack` | `layer check passed: mcp-bookstack` (about 20 s) |

- **The layer check** runs on the development seed's BookStack (`localhost:16875`, `scripts/up` first; R8c) with its admin's fixed dev token (dev/devseed, `admins.py`). It makes the role `Platform testers` and gives it to `tobias.brandt`, and makes the book `Platform tests` that only that role may see.
- **The contract tests:** Tobias creates, reads and edits a page there, and owns it, and comments on it (Editors may: the layer check grants the comment permissions the platform's bootstrap would, since a restored seed hasn't had one); `julia.becker` can't read, comment on or add to it; Julia reads the public page "VPN setup and troubleshooting" in `it-help`; Julia is refused a page of the People Ops – Confidential book (only the refusal is checked, nothing is read); an unknown login has no account.
- **What it leaves behind:** pages and comments in the `Platform tests` book, the `Platform testers` role on Tobias; `scripts/seed verify` checks none of them.

**Pitfalls**
- **BookStack prefers a session cookie to an API token,** even a guest's from `/login`: a client that has fetched a web page must drop its cookies before a token call.
- **BookStack's API accepts only reads with a session cookie;** the bootstrap uses the web forms for writes (user, token).
- **Redirects name the public URL** (`APP_URL`, for example `http://localhost:16875`), which the stack's network can't reach: inside Compose, take the path from `Location` instead of following it.
