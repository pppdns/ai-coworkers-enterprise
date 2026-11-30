# packages/devseed

The development seed's format and its offline check ([R5](../../docs/MILESTONES.md#r5-seed-design-the-company-and-the-format), [D34](../../docs/ASSUMPTIONS.md#decided)). The seed's files are in [dev/seed/](../../dev/seed/README.md), which documents the format. Since R6 it also runs the seed's tools: the `coworkers-seed` Compose project ([dev/compose.yaml](../../dev/compose.yaml)), their first admins, the company's structure in them, and their snapshots. Since R7 it writes the content too, one connector at a time ([R7](../../docs/MILESTONES.md#r7-seed-content-engines-per-connector-then-storylines)).

## Modules

| Module | Holds |
|---|---|
| `model.py` | Pydantic models for every seed file (strict: unknown fields are errors), the offset dates (`"-21d 14:05"`, UTC) and audiences. |
| `check.py` | `check(dir) -> Report`: parses every file, then the rules across files. Each `Problem` names its file and the path inside it. |
| `structure.py` | `load(dir) -> Structure`: the checked seed as the tools need it, people (who left, who has no account where), current teams, and each place's members by the rules in its docstring. `canonical()` gives the bytes the structure snapshot is keyed by. |
| `content.py` | `load(dir, org) -> Content`: every content file, the seed day (the week's Monday, UTC), and the link plan: each ticket's, PR's and page's identity in its tool, from the files alone. `Content.render` fills in `{ref:}` and `{date:}` as written in a given tool. |
| `writers/` | One module per connector with content, in `WRITERS` by the registry's names (R7): `build(content, structure)` gives the bytes it writes (the content snapshot's key), `write` puts them into a tool holding only the structure, `verify` lists what differs and probes who reads restricted content. Chat: `mattermost.py`, through the bulk import. |
| `seeders/` | One module per connector, in `SEEDERS` by the registry's names: `seed(structure, changes)` reconciles the tool with the structure both ways through its API (a dry `Changes` only lists the differences), `probe(structure)` asks the tool, as a person inside and one outside, who sees each place. `base.py`: `Changes`, `Probe`. |
| `stack.py` | The `coworkers-seed` project: each connector's tool (by the registry's names), its services, the volumes a snapshot saves and its URL from the host; `compose`, `up`, `exec_in`; the dev logins and passwords. |
| `admins.py` | Each tool's first admin through its own CLI ([R6b](../../docs/MILESTONES.md#r6-seed-engine-from-empty-tools-to-the-companys-structure)): `ready` signs in through the API; `ensure` sets the tool up when that fails, or always with `again`. Every step only makes what's missing, so a half-finished setup is completed on the next run. BookStack's admin gets a fixed dev API token through tinker, since BookStack makes tokens only in its UI. |
| `redmine_setup.rb` | What Redmine has no API for, piped to `rails runner -`: the admin, the REST API, sign-in required, default data, the `Task` and `Request` trackers. |
| `snapshot.py` | Snapshots per connector and stage (`structure`, `content`) in `~/.cache/coworkers/seed/<connector>-<stage>-<hash>/` (machine-wide, shared by worktrees, [D35](../../docs/ASSUMPTIONS.md#decided)): `fingerprint` (the tool's services as Compose resolves them, the stage's code, the seed files it reads), `save` (stops the tool, tars its volumes), `load` (replaces its volumes, leaving it stopped); it keeps the newest three per connector and stage, so worktrees on different setup code don't delete each other's. `state`/`mark`: what a tool's volumes hold (`<stage>:<hash>`), recorded in the cache when a snapshot is saved or loaded, tied to the volumes' creation time. `decide`: what `up` does with a tool given that and the snapshots. `snapshot` saves only a stage the volumes hold now. |
| `__main__.py` | `python -m coworkers_devseed <command>`, wrapped by `scripts/seed`: `check`, `up`, `verify`, `snapshot`, `restore`, `down`. |

## Rules

- **Development only.** The platform and the MCP servers never import this package (the import-linter contract "The product never imports the dev seed"), and the app image doesn't install it. Nothing it knows about the company may move into product code.
- **Offline and fast.** The check reads only the seed folder: no network, no tools, well under a second, so it runs on every edit and in `scripts/check`.
- **Only the seed's own stack.** The live commands work on the `coworkers-seed` project and never touch the shared `coworkers-dev` stack. It's one per machine, like `coworkers-dev`: every worktree uses the same one, and `down` removes it for all of them (snapshots stay).
- **A new rule gets a case** in `tests/test_seed_check.py`'s table: a small edit to a copy of the seed and the message it must produce.

## Verify

- **Fast loop:** `scripts/seed check` (the real seed; prints the counts or one line per problem), and `scripts/check devseed` (lint, types, import contracts, the tests in an environment with only this package, the seed check, docs).
- **What a pass looks like:** `seed ok: 50 people, 9 teams, …`; `all checks passed`.
- **The test:** `uv run --no-sync pytest packages/devseed`: the real seed has no problems, and each broken copy fails with its message. Break a rule in `check.py` on purpose to see its case fail.
- **Live loop** (Docker; check `uptime` first: Mattermost runs emulated on Apple silicon):
  - `scripts/seed up`: starts the tools and seeds the structure; each says `restored from its snapshot`, or `seeded:` with what it created or changed and `snapshot saved` when no snapshot matched. A second `up` says `seeded: nothing to change` for each.
  - **Content** (R7), for each tool with a writer: `content up to date` when its volumes already hold it, `restored its content snapshot`, or `imported …; content snapshot saved` after putting the tool back to its bare structure (its snapshot, else empty volumes seeded again). Content is never reconciled, so any change to the content, the structure or the code rewrites all of that tool's content, about a minute. A tool with content is written and seeded only on its bare structure: whatever else its volumes hold (older content, a write cut short) is replaced by the structure snapshot, or the volumes are emptied. `up --stage structure` stops before the content, and so it also takes a tool's content away. The rules are `snapshot.decide`, with a table test in `tests/test_stages.py`.
  - `scripts/seed verify`: per tool `0 difference(s), N/N probes passed`, then `seed verified`. For a tool with content it also reads every thread back (posts, authors, times, text, reactions) and probes a DM as a member and an outsider; anything else lists the differences and failed probes and exits 1. To see it fail, change a restricted place's members by hand through the tool's API as the admin ([dev-env](../../.agents/skills/dev-env/SKILL.md) has the logins); the next `up` repairs it.
  - `scripts/seed down`, then `scripts/seed up`: every tool `restored from its snapshot`, then healthy (`docker compose -p coworkers-seed ps`) and verified. About 25 s on the maintainer's Mac; from scratch, when a changed input means no snapshot matches, about 3 minutes.
  - Iterate on one seeder without the CLI: `Changes(dry_run=True)`, `SEEDERS["gitea"].seed(structure.load(Path("dev/seed")), changes)`, then `changes.diff`.
  - `scripts/seed restore gitea`: one tool alone, about 20 s, most of it its healthcheck's interval.
  - Sign in to each at its URL as `sysadmin` / `Seed-Admin-2026!` (BookStack: `sysadmin@meterwise.example`).
- **Read the seed through the platform's own servers:** `.agents/mcp/run.sh seed-mattermost` (and `seed-gitea`, `seed-redmine`, `seed-bookstack`), in `.mcp.json`. Each signs in with the seed's dev admin at launch; `seed-gitea` mints a token per launch and never deletes one, since others may use it (a content rebuild drops them). Mattermost's reads as `SEED_MATTERMOST_AS` (default `rosa.lindqvist`), so team channels she isn't in stay hidden.
- **Pitfalls:**
  - **The seed day moves every Monday:** `verify` then reports every post as different until `up` writes the content for the new week.
  - **A hand edit to a tool with content isn't repaired by `up`,** which trusts the state marker and says `content up to date`. `verify` shows it; `scripts/seed restore <connector>` puts the content snapshot back.
  - Mattermost's import runs as a job: `mmctl --local import process --bypass-upload` on a zip copied into the container's `/tmp`, polled with `import job show`. mmctl's `--json` answers are lists of one.
  - Changing `stack.py`, `admins.py`, `redmine_setup.rb` or a tool's services changes its hash. On empty volumes the next `up` sets the tool up from scratch; on a running tool it reruns the setup (each step only makes what's missing) before saving, so a snapshot reflects its code. A step that changes or removes something already made needs `down` first.
  - `scripts/seed snapshot` saves a tool as it is, hand-made changes included, under its current hash; prefer `up`.
  - The hash covers the Compose services, which name floating image tags (`gitea/gitea:1.24`, `redmine:6.0`), not digests: a newer patch image pulled later keeps the hash. Same tags as the shared stack.
  - The connector names in `stack.TOOLS` are the registry's (`connectors.CONNECTORS`) by convention; nothing checks it, since devseed can't import the platform.
  - Mattermost's image has no shell: its healthcheck is `mmctl --local system status`, which needs local mode on. Its prepackaged plugins, the Agents plugin among them, are off ([D15](../../docs/ASSUMPTIONS.md#decided)).
  - BookStack's `artisan tinker` fails as `abc` unless `HOME` points somewhere writable; `admins.py` passes `HOME=/tmp`.
  - **Not reconciled:** accounts no longer in the seed (removed from `people.yaml`, or given `no_access` later) keep their accounts, and in BookStack their roles; roles other than Editor and `audience-*` on a seeded BookStack person aren't checked. `down` and `up` start clean.
  - The structure snapshot is keyed by the structure itself, not the seed files: a content edit that changes no member keeps it, one that adds a poster to a team channel doesn't.
  - Tool quirks the seeders handle: Mattermost caps a team at 50 members unless `MaxUsersPerTeam` is raised (the Compose file does); Gitea reports a team's `permission` as `none` once `units_map` is set, so compare `units_map`; Redmine's `/users.json` lists all statuses only with `status=*`; BookStack people have no API access, so its probe opens the book's page in a signed-in session.
