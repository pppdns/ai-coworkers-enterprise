# GitHub (git)

Platform agents read repos, files, pull requests and teams in a GitHub organisation, and open issues, comment, request reviews, close and merge there. GitHub can't act as another user, so the server checks the requester's role on each repo with the platform's own GitHub App, and every write is the agent's bot's own app ([D42](../ASSUMPTIONS.md#decided), [D40](../ASSUMPTIONS.md#decided)). Code: `connectors/github.py` in the core package and [packages/mcp-github](../../packages/mcp-github/AGENTS.md).

> **Built offline (R19a), not yet tried against GitHub.** Everything here is from GitHub's docs; [R19b](../MILESTONES.md#r19-popular-connectors) checks it live. What it must check is listed under [Not yet checked live](#not-yet-checked-live).

## Accounts

GitHub has no shared account or admin login for the platform. The operator makes these apps in GitHub, under the organisation, and installs each on it:
- **The platform's app** (`APP_ID`, `APP_KEY`): reads for every run and asks GitHub for each requester's role. Installed on all the repos agents may reach. Repository permissions: Contents, Issues, Pull requests and Metadata read; Organization permissions: Members read.
- **A bot's app** per bot that writes (`BOT_APPS`): its writes, and everything in its own runs nobody asked for ([D40](../ASSUMPTIONS.md#decided)). Installed on the repos that bot may write to, which the operator picks in GitHub. Repository permissions: Issues and Pull requests write, Contents write for bots that merge, Metadata read; Organization permissions: Members read.
- **People:** a person's GitHub login is their chat login (`MATCH_BY=login`, the default here) or an `ACCOUNTS` override. `MATCH_BY=email` is refused: GitHub hides most people's emails ([D38](../ASSUMPTIONS.md#decided)). With `MATCH_BY=login`, whoever holds a chat login acts with the GitHub account of the same name, so don't let people change their own chat usernames, or name everyone in `ACCOUNTS`.

## What the bootstrap creates or changes

Nothing in GitHub ([D39](../ASSUMPTIONS.md#decided)). On every start it:
1. Signs a short JWT with the platform app's key, finds the app's installation on `ORG`, and gets one installation token to check it. It keeps the app's ID, key and installation in the secrets store (`github.app`). Without `APP_ID` and `APP_KEY` it keeps the one on file while it still gives tokens, so the operator can remove the key from the environment after the first start.
2. Does the same for each bot's app in `BOT_APPS`, recording the app's bot user (`<slug>[bot]`) as that bot's account. A bot left out of `BOT_APPS` has its record and key deleted. An app that isn't installed, or whose key GitHub refuses, is logged and skipped.

A key never appears in a log or an error.

## Settings

| Setting | |
|---|---|
| `COWORKERS_GITHUB__ENABLED` | `true` to turn it on |
| `__ORG` | the organisation the apps are installed on (required) |
| `__URL`, `__PUBLIC_URL` | the API and the site; defaults `https://api.github.com`, `https://github.com`. GitHub Enterprise Server's API is `https://<host>/api/v3` (untested) |
| `__MATCH_BY`, `__ACCOUNTS` | `login` (the default) or an override per person; `email` is refused |
| `__APP_ID`, `__APP_KEY` | the platform's app, its PEM key on one line with `\n` for line breaks; in `.env`, the bootstrap's only |
| `__BOT_APPS` | JSON, bot → `{"app_id": "…", "private_key": "…"}`; in `.env`, the bootstrap's only |

`BOT_GROUPS` doesn't apply: a bot's access is its app's installation.

## Known limits

- **No `approve_pr`** ([D28](../ASSUMPTIONS.md#decided)): an approval is a person's judgment, and the bot's would stand in for it. `merge_pr` stays, behind its approval card.
- **Writes are the bot's,** with "(for *person* via the agent *agent*)" at the end, without an `@`, which would notify that GitHub user.
- **Audience:** a public repo's results are `public`; private and internal repos' are `restricted`, as in Gitea.
- **Search** looks in `ORG` only, by repo name.
- **Closing your own issue** with only read access counts issues you opened yourself in GitHub. An issue an agent filed for you is the bot's, so closing it needs triage.
- **One organisation** per platform.

## Not yet checked live

R19b checks each of these against a test org; each is marked `R19b:` in the code (`grep -rn "R19b:" packages`).

**Signing in**
- The JWT's claims and the token exchange's answer (`token`, `expires_at`), and that a revoked token gets 401.
- `GET /orgs/{org}/installation` and `GET /app` with the app's JWT, and the slug that names the bot user.
- The app permissions above are enough, and no more are needed.

**The access check**
- `GET /repos/{owner}/{repo}/collaborators/{user}/permission`: what an org member without access gets (404 or `none`), and `role_name` for custom roles.
- What each role may do: triage to request reviews and close; an issue's author closing their own with read.
- Internal repos (Enterprise Cloud): who reads them, and that they count as restricted.
- A secret team is visible only to its members and org owners.

**Reading and writing**
- Repo search through an installation sees the installed repos, and public ones.
- A file over 1 MB comes back without content.
- A bot's app merging under branch protection, and whether it needs to be on a bypass list.
- A bot's installation token writes only to the repos its app is installed on, and reads public ones.
- What the permission endpoint gives a non-collaborator on a public repo: with `none`, such a person can't open issues or comment there through an agent, though GitHub would let them.
- Rate limits: 403 or 429 with `x-ratelimit-remaining: 0`.
