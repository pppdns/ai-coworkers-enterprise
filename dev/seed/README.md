# The development seed

Meterwise, the platform's fictional company for development, tests, evals and demos ([D34](../../docs/ASSUMPTIONS.md#decided)). It replaced the interview's seed over [R5](../../docs/MILESTONES.md#r5-seed-design-the-company-and-the-format)–[R9](../../docs/MILESTONES.md#r9-remove-the-old-seed). This file is the format reference; the company itself is in [BIBLE.md](BIBLE.md).

- **Status:** R5 made the company, the format, the storylines and one worked example (the double charge). R6 writes the structure into empty tools. R7 writes the content into all four tools: the 15 storylines and the background life.
- **Development only.** Nothing in the product reads these files or names the company: the platform and the MCP servers can't import `coworkers_devseed` (an import-linter contract), and the app image leaves `dev/` out.
- **Check it:** `scripts/seed check` (under a second). `scripts/check` runs it too. The checker is [dev/devseed](../../dev/devseed/AGENTS.md).
- **Run it:** `scripts/up` starts the stack, and its first step, `scripts/seed up`, starts the seed's tools (in [dev/compose.yaml](../compose.yaml), part of the shared `coworkers-dev` stack): Mattermost on 18065, Gitea on 13000, BookStack on 16875, Redmine on 13080, admin `sysadmin` / `Seed-Admin-2026!` (in BookStack `sysadmin@meterwise.example`). It writes the company's structure: people (sign-in: their login, or `<login>@meterwise.example` in BookStack, with `Seed-User-2026!`), teams, channels, repos, projects and books, with the members and permissions below. Then it writes the content of each connector that has a writer (R7), backdated: chat, git, tickets and docs. Empty tools are restored from local snapshots in seconds. `scripts/seed verify` checks the tools still match the files, content included. `scripts/seed` lists the other commands.
- **Who is where:** restricted places hold exactly their audience. Every current person is in every public channel except other teams' `team-<key>` channels; whoever posts in a channel is in it. A repo's owner team and CODEOWNERS teams write to it. A project's owner team works its tickets, and outside assignees get a role that sees only their own private tickets. Everyone edits public books. People who left keep a locked account; `no_access` people have none in that tool. The rules are in [structure.py](../../dev/devseed/src/coworkers_devseed/structure.py).

## Files

| File | Holds |
|---|---|
| [BIBLE.md](BIBLE.md) | The company for people: product, history, how it works, teams, conventions, storylines. |
| [company.yaml](company.yaml) | Name, domain, product and regions, offices, and the customers, prospects, partners and vendors. |
| [people.yaml](people.yaml) | Everyone who works or worked there: login, name, title, team, manager, time zone, joined, left, voice, `no_access`: the tool types they have no account in, and `accounts`: their own login or email in a tool type where it isn't the usual one (R11). |
| [teams.yaml](teams.yaml) | The teams: key, name, department, lead, purpose, and `dissolved` for a team that no longer exists. |
| [places.yaml](places.yaml) | Channels, repos (with `codeowners`), ticket projects and books, each with an owner team and an audience; a restricted channel may name the platform's bots it keeps (`bots`), which the platform adds itself. |
| [denylist.txt](denylist.txt) | Names that must never appear: the interview seed's, other owned fictional brands, the tools, likely real brands. |
| `storylines/<key>.yaml` | One storyline each: agents, use cases, summary, cast, places, timeline, the **facts** evals check, the **restricted** parts. |
| `content/<type>/<name>.yaml` | The objects written into the tools, one folder per connector type: `chat`, `git`, `tickets`, `docs`. A file usually holds one storyline's objects of that type (`storyline: <key>`); background files leave it out. |

Every file starts with `version: 1`. Unknown fields are errors.

## Shared rules

- **Keys and logins.** Teams, places, storylines and content objects have a lowercase `key` (`incident-ticket`); people a `login` (`grace.oduya`), which is their username in every tool and gives the email `<login>@meterwise.example`, unless `accounts` gives a `git`, `tickets` or `docs` account another `login` or `email` (chat is always the login). Content always names people by their login; each tool's seeder and writer use the account there. `diego.alvarez` is the one such person: `dalvarez` in Gitea (same email) and `diego` with another email in Redmine, so the platform's account mapping is tested on the seed ([D38](../../docs/ASSUMPTIONS.md#decided)). An account is unique in its tool, and never in a type listed in `no_access`. A team's key is its name everywhere: the git team, `@meterwise/<key>` in `CODEOWNERS`, the channel `team-<key>`.
- **Dates** are offsets from the seed day, the day the seeder runs: `"-21d"` (a date) or `"-21d 14:05"`, in **UTC**, at `-1d` or earlier. The seed day is the **Monday** of the week the seeder runs, 00:00 UTC ([R6](../../docs/MILESTONES.md#r6-seed-engine-from-empty-tools-to-the-companys-structure)), so every offset has a fixed weekday: `-1d` is a Sunday, `-3d` a Friday, `-7d` a Monday. A time of day falls in the author's working hours, 07:00–21:00 on a weekday in their `tz`, either side of daylight saving time; `00:00` counts as a bare date and isn't checked.
- **Text** is Markdown in YAML block scalars (`|`). Two placeholders are rendered by the seeder:
  - `{ref:<key>}` links a ticket, a PR or a page, which must exist and be created before the text that links it. Never a chat thread: chat numbers its posts only on import, so name a thread in words ("the thread in #incidents on {date:-21d}"). Every link is planned from the files alone: tickets are numbered in creation order across all projects, PRs per repo, and pages linked by their book's and title's slugs, so a page title is unique per book. Inside the tool that holds the target a link renders natively (`#12`; `meterwise/<repo>#12` for another repo's PR); anywhere else as its URL, as people paste it ([content.py](../../dev/devseed/src/coworkers_devseed/content.py)).
  - `{date:-21d}` (or `+14d`) renders a date (`2026-11-09`), so text can name days without fixed dates.
  - `@login` in chat mentions a person, who must exist.
- **Audience.** A place or a page is `public` (everyone at the company, the default) or restricted to `{teams: […], people: […]}`, and private in its tool. A page can be narrower than its book, never broader. A ticket's audience is `project` (its project's, the default) or `private`, the tracker's private flag: the project's owner team, the author and whoever is assigned it, since the tool can show tickets to no other audience. Threads take their channel's audience, PRs their repo's, and a direct conversation (`dm: [a, b]`) is its people. Everyone who writes in a restricted place must be in its audience.
- **Canaries** (`CANARY-<WORD>-<CODE>`) mark restricted text so evals can prove it never leaks. They appear only in restricted objects, titles and messages included. Each is listed in exactly one storyline's `restricted`, with its audience, and with its `source` once the storyline has content.
- **Real-world names.** Only `.example` domains in emails, URLs and host names. No real company, product or person; [denylist.txt](denylist.txt) catches the likely ones, and content says "the wiki" or "the tracker", never the tools' names. Secrets in content are visibly fake.
- **No account:** someone with `no_access: [git]` writes, reviews, merges, is assigned or mentioned nothing in that type's content and isn't in the audience of its places by name.
- **People's lifetimes.** Nothing is written by, assigned to or waiting on someone before they joined or after they left. Current people aren't in a dissolved team, their manager hasn't left, and managers form no cycle. A current team's lead hasn't left.
- **Dissolved teams** own no place, appear in no `codeowners` and no audience; people who left appear in no audience.
- **One post per person, place and minute:** chat imports merge a person's posts in one place at the same time.
- **CODEOWNERS** sits at a repo's root, and its last version on the main branch says what `places.yaml`'s `codeowners` says, with teams only, as `@<company>/<team>`.

## Content objects

| Type | Object | Fields |
|---|---|---|
| `chat` | `threads` | `key`, `channel` or `dm`, `posts` (`by`, `at`, `text`, `reactions`); the first post is the root, the rest are replies in order. |
| `git` | `repos` | `repo`, `commits` on the main branch (`by`, `at`, `message`, `files`: `path` and `text`, or no `text` to delete). |
| `git` | `pull_requests` | `key`, `repo`, `by`, `at`, `title`, `body`, `branch`, `commits`, `reviewers`, `reviews` (`approved`, `changes_requested`, `comment`), `comments`, `state`, `closed_at`, `merged_by` (exactly when merged; someone in the owner team or a CODEOWNERS team). |
| `tickets` | `tickets` | `key`, `project`, `tracker`, `subject`, `by`, `at`, `description`, `status`, `priority`, `assignee`, `audience`, `journal` (comments and changes of `status` or `assignee`), `links`. The journal's last status and assignee must match the ticket's. |
| `docs` | `pages` | `key`, `book`, `chapter`, `title`, `audience`, `revisions` (`by`, `at`, `text`, `summary`), oldest first; the last is the current page. |

The models are in [model.py](../../dev/devseed/src/coworkers_devseed/model.py); the worked example is the double charge: [storylines/double-charge.yaml](storylines/double-charge.yaml) and its four files in `content/`.

## Writing content

- **Facts name dates, not ages:** "merged on {date:-19d}", not "19 days ago". The seed day is the week's Monday, and content snapshots keep it for the week, so ages drift by up to six days.
- **Storylines first, background last** ([risks](../../docs/MILESTONES.md#risks-to-keep-in-view)). A storyline's facts are what evals check; give each fact its `sources` once the objects exist, from its own content files or background ones, never another storyline's.
- **Make sources disagree on purpose** where the storyline says so (a stale page, a wrong reply), and nowhere else: every other fact must match across tools ([USE_CASES.md](../../docs/USE_CASES.md#what-the-seed-must-exercise)).
- **Write in each person's voice** from `people.yaml`; replies in threads may be wrong, the tools' data never is by accident.
- **Run `scripts/seed check` after every edit.** It reads only this folder.

## What the writers need (R7)

The tools take the content as written, so a few rules come from how each one is filled. `scripts/seed check` enforces the ones marked (checked); the rest fail at `scripts/seed up`.

- **Chat:** never `{ref:}` a thread (checked): name it in words. A `dm` has two to eight people (checked).
- **Git:** a repo's main branch must have a commit before its first PR's first commit. Every PR has its own branch, never `main` (checked), cut from the main branch at its first commit and merged into it at `closed_at` with a merge commit. So a merged PR must not change a file that the main branch changes between those times: the merge would conflict. The devseed tests build every repo's history offline and fail on that. Merged branches are deleted; open and closed ones stay. A code comment has both `path` and `line` (checked), and a PR's comments are in time order (checked). Keep code small and plausible: a few files, real-looking Go, TypeScript or Python, with no real secrets.
- **Tickets:** statuses map to the tracker's New, In Progress, Feedback (`waiting`), Resolved, Closed and Rejected. Only Closed and Rejected count as closed. Text is Markdown. Two tickets have at most one link between them, never to themselves, and `blocks`/`precedes` make no circle (checked).
- **Docs:** a page title is plain ASCII with no placeholder, and unique per book by its slug (checked), since the wiki's slugs differ from ours outside ASCII. Pages narrower than their book need a role, which the structure makes from the page's `audience`.
- **Shared files:** a repo's baseline (README, CODEOWNERS, runbook, go.mod) lives in `content/git/background-<repo>.yaml`; a storyline adds only the files its PRs and facts need, at paths no other file writes.
