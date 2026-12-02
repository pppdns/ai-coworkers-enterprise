# Wiki.js MCP server: `coworkers-mcp-wikijs`

Instructions for coding agents working on the platform's Wiki.js MCP server. The repo-wide rules are in the [root AGENTS.md](../../AGENTS.md); the pattern is the BookStack server's ([packages/mcp-bookstack/AGENTS.md](../mcp-bookstack/AGENTS.md)); how it was added is in [docs/connectors/adding.md](../../docs/connectors/adding.md); its setup guide is [docs/connectors/wikijs.md](../../docs/connectors/wikijs.md).

## What it is

- **Package:** import name `coworkers_mcp_wikijs`. `build_server(base_url, token, …)`, where `token` is a full-access API key, from the secrets store (`wikijs.token`, made by the `wikijs` connector's setup, `coworkers_platform.connectors.wikijs`).
- **Tools and risk classes,** with BookStack's names and arguments ([D31](../../docs/ASSUMPTIONS.md#decided)): read `search`, `get_page`; write `comment_on_page`; hard_write `create_page` (takes a `path`, not a book), `update_page`.
- **Wiki.js 2.5's API keys act as its first admin** and it can't act as another user, so the server checks the requester's own rights before every read and write (M11), with Wiki.js's rule ported in `access.py` (`server/core/auth.js`, `checkAccess`):
  - the requester is the active Wiki.js user whose email is `_meta.act_as` (compared without case; the platform finds it, [D38](../../docs/ASSUMPTIONS.md#decided)), with their groups' permissions and page rules, read on every call; `_meta.requester` names them in credits;
  - global permissions are the union of their groups'; `manage:system` may do anything;
  - for a page, the matching rule with the longest path wins; at equal length, EXACT, then TAG, REGEX, END, START; at equal length and kind, deny;
  - reads need `read:pages` (the markdown source needs `read:source`, else the rendered text is returned); an unpublished page, or one outside its publishing window, also needs `write:pages`, as in Wiki.js's page view; edits and new pages need `write:pages`; comments need `write:comments`;
  - search results they may not see are left out, unnamed; a failed requester lookup is an error, never "no results".
- **Writes go as the agent's bot** (R15c, [D40](../../docs/ASSUMPTIONS.md#decided)), after the requester's check: signed in as `_meta.bot` with its email and password from `bot_credentials`, so Wiki.js checks the bot's own rights too and records it as the author. The session is kept per bot until two minutes before it ends. A bot without a password can't write, and a refusal by Wiki.js names the bot. Writes name the requester and agent: an HTML comment at the end of a page's text (with `update_page`'s summary), or a last line on a comment (`*(for @<login> via the agent …)*`, or `*(via <agent>)*` in a bot's own run). An edit sends back what Wiki.js's update would otherwise clear or fail on: the published state, tags, description, publishing window and custom CSS and JS. Its write check ignores tag rules, as Wiki.js's update does.
- **Audience:** `public` when the group every employee is in (`public_group`, `COWORKERS_WIKIJS__PUBLIC_GROUP`; none by default) may read the published page; else `restricted`.
- **Stdio entry point:** `coworkers-mcp-wikijs`, read-only, as the key's own account (`WIKIJS_URL`, `WIKIJS_TOKEN`).

## Rules for this package

The BookStack server's rules apply: never return something before its access check passed. Also: **a change to `access.py` follows Wiki.js's code, not a guess,** and the permission canary must pass after it.

## Verify

| Tier | Command | Pass |
|---|---|---|
| Module | `scripts/check mcp-wikijs` | `all checks passed`; the access rule as a table test (`test_access.py`, which also checks the answer doesn't depend on rule order), the server against a stubbed GraphQL |
| Layer | `scripts/test-layer mcp-wikijs` | `layer check passed: mcp-wikijs` (about 30 s) |

- **The layer check** runs on the development seed's Wiki.js (`localhost:13030`, seeded by `scripts/up` with the other tools). It signs in as the seed's admin, turns the API on, makes a full-access key `layer-check` (revoking the last run's), makes the group `Platform testers` with `tobias.brandt` in it, and limits the path `platform-tests/` to that group (Staff is denied it). Then, with the platform's own `WikijsBots`, it keeps two test bots, `contract-bot` in Staff and `Platform testers` and `contract-outsider-bot` in Staff alone, with a new password each run.
- **The contract tests:** Tobias creates, reads and edits a page there, and comments on it, and the page and the comment are `contract-bot`'s; Wiki.js refuses `contract-outsider-bot`'s comment for Tobias; `julia.becker` can't read, comment on or add to it; Julia finds the public page `it-help/vpn-setup-and-troubleshooting`, also with words that aren't all on it; Julia is refused a page of the People Ops – Confidential book; an unknown login has no account.
- **The permission canary:** for one member of each restricted audience group, someone in Staff alone, and Julia, it signs in to Wiki.js as each and opens every seed page in its page view (200 or 403), and the server's `get_page` must give the same answer for every page. It fails if it saw only one kind of answer.
- **What it leaves behind:** pages and comments under `platform-tests/`, the group on Tobias, the `platform-tests` rule in Staff, a `layer-check` key, the two test bots; `scripts/seed verify` checks none of them.

**Pitfalls**
- **Sign-ins are limited to five a minute per address** ("Too many requests"). The seed's Wiki.js trusts `X-Forwarded-For`, and the seeder, the layer check, the contract test's server and the canary send a random one per sign-in (dev only); the layer check's own bot setup doesn't, so two runs within a minute of each other can fail there.
- **One user's comments need a minimum delay** between them (Wiki.js's comment settings): a contract run right after another can be refused its bot comment ("a time limit before you can post another comment").
- **`pages.single` needs `manage:pages`,** which people don't have: to ask Wiki.js what a person may see, open the page's path with their `jwt` cookie.
- **`users.search` can't return `isActive`** (Wiki.js doesn't select it): read it from `users.single`.
- **Mutations answer with `responseResult`,** even `DefaultResponse`'s (`setApiState`, `revokeApiKey`): `{responseResult{succeeded message}}`.
