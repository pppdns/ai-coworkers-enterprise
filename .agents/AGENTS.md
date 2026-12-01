# Coding-agent tooling

Files that exist only so **coding agents** can build this repo ([terms](../AGENTS.md#terms)). Platform agents never use them; the platform's own MCP servers are part of the design ([M4](../docs/ASSUMPTIONS.md#composition)). When to use each skill and server: [AGENTS.md](../AGENTS.md#coding-agent-skills-and-mcp-servers).

## Layout

```
.agents/
  AGENTS.md       this file
  LEARNINGS.md    lessons for coding agents
  skills/         shared skills; each has a symlink in .claude/skills/
  mcp/            run.sh, tokens.sh, and the gitignored .env with dev tokens
  hooks/          scripts that coding-tool hooks run (Claude Code: .claude/settings.json)
```

## What goes here, and what doesn't

Put a file here only if **only coding agents use it**. Anything people or CI also run is project-wide and lives outside `.agents/` ([AGENTS.md](../AGENTS.md#working-on-this-repo)).

| Coding-agent only: `.agents/` | Project-wide: `scripts/`, or the repo root for environment files |
|---|---|
| Skills, MCP launchers and their dev tokens, hook scripts | Verification commands for each tier ([M39](../docs/ASSUMPTIONS.md#verification)), used by people, CI and coding agents |
| Notes and lessons for coding agents | Environment start, reset and seed tooling (`docker-compose.yml`, `seed/`, `*-init/`) |
| Helpers that only make sense inside an agent session | Build, migration and doc-check scripts |

- **Nothing project-wide depends on `.agents/`.** CI, the platform and project scripts never call into it, so the folder can change without breaking them.
- **Promote, don't copy.** When people or CI need a coding-agent script, move it to the project-wide side and point the coding-agent files at it.
- **Skills call project-wide commands** rather than repeating them.

## Setup

```sh
scripts/seed up
docker compose -p coworkers-dev up -d --wait
.agents/mcp/tokens.sh      # mints admin tokens into .agents/mcp/.env (gitignored); rerun after a seed restore or a reset
```

- **`.agents/mcp/tokens.sh`**: creates a `dev-mcp` token per tool for the development seed's admin, `sysadmin` (BookStack's is the seed's fixed dev token), plus two low-privilege ones for the platform: a read-only database role (`coworkers_platform_ro`, schema `public` only) and a Phoenix viewer user's API key. Writes `.agents/mcp/.env`. Reruns replace the tokens, so other worktrees' copies go stale: rerun it there too. Needs the seed's tools and the platform services up. Since R8d every tool server (`gitea`, `redmine`, `redmine-community`, `bookstack`, `mattermost`) reads the seed's tools, which the platform works against.
- **`.agents/mcp/run.sh <name>`**: starts one server over stdio, with its pinned version and flags. The `seed-<tool>` servers need no tokens: they sign in to the development seed's tools with its dev admin (`scripts/seed up` first). Every coding tool's MCP config calls this script, so a config copy per tool stays one line per server. `run.sh headers phoenix` prints the auth header for Phoenix's HTTP server instead, for tools that read headers from a command.
- **Configs:** [.mcp.json](../.mcp.json) for Claude Code, the only coding tool configured today. Its `mcpServers` format is the common one; other tools get a copy in their own format when needed ([AGENTS.md](../AGENTS.md#working-on-this-repo)). The `phoenix` entry uses Claude Code's `headersHelper`; a tool without it needs the header from `run.sh headers phoenix` some other way.
- **Needs:** Docker, `uv`, Node, `jq`, `openssl`.
- **Claude Code** asks you to approve the project MCP servers on first use. Its Mattermost write tools are allowed in [.claude/settings.json](../.claude/settings.json) and don't prompt, so every coding tool relies on the shared rule in [AGENTS.md](../AGENTS.md#coding-agent-skills-and-mcp-servers) and `dev-env`: ask before posting.

## Coding-tool setup

What each coding tool reads. Shared files hold the logic; tool files only point at them ([AGENTS.md](../AGENTS.md#working-on-this-repo)).

- **All tools:** the root and nested `AGENTS.md` files. Skills in `.agents/skills/`.
- **Claude Code:**
  - [.claude/settings.json](../.claude/settings.json): shared permissions, the `SessionStart` and `PostToolUse` hooks, and `worktree.baseRef: head`, so CLI worktrees (`claude -w`) branch from your local `HEAD`. The desktop app ignores that setting and branches from the local `origin/main` ref.
  - [.claude/agents/](../.claude/agents/): the subagents. `.claude/skills/`: one symlink per shared skill. [.mcp.json](../.mcp.json): the MCP servers.
  - [.worktreeinclude](../.worktreeinclude): gitignored files copied into every new worktree (the MCP tokens and the root `.env` with personal keys).
  - Personal settings go in `.claude/settings.local.json`, which is gitignored.
- **Codex:** reads `AGENTS.md` and `.agents/skills/`. It stops reading once the `AGENTS.md` files on its path pass 32 KiB combined; raise `project_doc_max_bytes` in `~/.codex/config.toml` when that happens. User-invoked skills carry `agents/openai.yaml` with `allow_implicit_invocation: false`, the Codex equivalent of `disable-model-invocation: true`.
- **Cursor:** not configured.
- **Rules behind Claude-only prompts:** the prompts before reading `.env` files, editing `seed/` or force-pushing are also rules in [AGENTS.md](../AGENTS.md#coding-agent-workflow), so tools without those prompts follow them too. The prompt before stopping or resetting the stack has no ask-first rule behind it: a reset is allowed when the work needs it, and the prompt is only a last check. The prompts match command text only. A force push written as `git -C <dir> push -f`, or `cat .env` in a shell, doesn't trigger them, so the rule is what holds there.

### Hooks

Hook scripts read the hook's JSON input and work in the session's checkout (its `cwd`), because desktop-app worktree sessions run hooks from the main checkout. They print one line only when there's something to say.

| Script | When | What |
|---|---|---|
| [hooks/sync-main.sh](hooks/sync-main.sh) | Session start; also run by hand after a merge and before creating a worktree ([AGENTS.md](../AGENTS.md#coding-agent-workflow)) | Fetches `origin`. Fast-forwards local `main` if it has no commits of its own and its checkout is clean, then fast-forwards a fresh worktree (on a branch, not pushed, clean, no commits of its own) to `origin/main`. Never merges, rebases or resets. |
| [hooks/env-status.sh](hooks/env-status.sh) | Session start | Says when Docker or a `coworkers-dev` service isn't running, or when this checkout has no MCP tokens, with the command to fix it. |
| [hooks/format.sh](hooks/format.sh) | After each file edit or write (`PostToolUse`) | Runs `ruff format` on the file if it's Python and not excluded. Silent; never blocks. Other coding tools: the pre-commit hook catches what they leave unformatted. |

The git **pre-commit hook** is project-wide, not a coding-agent hook: [.githooks/pre-commit](../.githooks/pre-commit) runs `scripts/check --staged`, turned on per clone by `scripts/setup-git-hooks` ([README](../README.md#develop)).

## Installed

| Name | What | Version | Access | Why this one | Alternatives |
|---|---|---|---|---|---|
| `gitea` | [gitea-mcp](https://gitea.com/gitea/gitea-mcp), Docker image | 1.13.0 | Read-only (`GITEA_READONLY` and read-scope token) | Official, maintained by Gitea | `gitea-mcp` on PyPI (third party) |
| `redmine` | The platform's own server ([packages/mcp-redmine](../packages/mcp-redmine/AGENTS.md)), `uv run --isolated` | this repo | Read-only: started with only its read tools (`search_issues`, `get_issue`), as the admin key's own account | Dogfooding: coding agents use what platform agents use (MS2) | `redmine-community` below |
| `redmine-community` | [redmine-mcp-server](https://github.com/jztan/redmine-mcp-server), `uvx` | 2.22.0 | Read-only (`REDMINE_MCP_READ_ONLY`) | Widest coverage: wiki pages, time entries, projects and the other reads ours doesn't have until MS4 | [onozaty/redmine-mcp-server](https://github.com/onozaty/redmine-mcp-server) |
| `bookstack` | [bookstack-mcp](https://github.com/ttpears/bookstack-mcp), `npx` | 5.7.1 | Read-only (default; `BOOKSTACK_ENABLE_WRITE=true` opens writes) | Writes off by default | [pnocera/bookstack-mcp-server](https://github.com/pnocera/bookstack-mcp-server) (more tools, no write guard). No official server |
| `mattermost` | [mcp-server-mattermost](https://github.com/cloud-ru-tech/mcp-server-mattermost), `uvx` | 0.6.1 | **Read and write.** No read-only mode; its write tools are allowed in `.claude/settings.json`, so the rule to ask before posting is what holds. Writes land in the seed's chat | Needs only a token, no plugin | Official server, which needs the Agents plugin configured ([D15](../docs/ASSUMPTIONS.md#decided)) |
| `seed-mattermost`, `seed-gitea`, `seed-redmine`, `seed-bookstack` | The platform's own servers (`packages/mcp-*`), `uv run --isolated`, against the development seed's tools on ports 1xxxx | this repo | Read-only (Mattermost reads as `SEED_MATTERMOST_AS`, default `rosa.lindqvist`). Each launch signs in with the seed's dev admin, so no token goes stale after a reset | R7's done-when reads the seed through the platform's servers; they need no tokens | The token-based servers above, which read the same tools since R8d |
| `playwright` | [Playwright MCP](https://github.com/microsoft/playwright-mcp), `npx` | 0.0.85 | Isolated browser profile | Lets any coding tool check Mattermost UI flows, such as approval buttons | A coding tool's built-in browser, where it has one |
| `postgres` | [MCP Toolbox for Databases](https://github.com/googleapis/mcp-toolbox) `--prebuilt postgres`, Docker image on the stack's network | 1.18.0 | Read-only: role `coworkers_platform_ro` with `default_transaction_read_only`, schema `public` of `coworkers_platform` only, not Phoenix's | Official (Google), maintained, works through a database role, so read-only is the database's job | [crystaldba/postgres-mcp](https://github.com/crystaldba/postgres-mcp): release 0.3.0 has a restricted-mode bypass fixed only on `main`, and breaks under `uvx` with `mcp` 2.x |
| `phoenix` | Phoenix's built-in MCP server at `http://localhost:6006/mcp`, over HTTP | the stack's Phoenix (22.0.1) | Read-only: a Phoenix viewer's key; Phoenix refuses viewers' writes (tested). Code mode off in the stack (`PHOENIX_ENABLE_MCP_CODE_MODE=false`) | Official, ships with Phoenix; traces, spans and Phoenix's SQL over them | `@arizeai/phoenix-mcp`, discontinued; a stdio bridge such as `mcp-remote`, which would hold the key and changed maintainers |
| `context7` | [Context7](https://github.com/upstash/context7), hosted | hosted | Read-only docs lookup | Current docs for Pydantic AI, the MCP SDK and the rest of the stack ([M32](../docs/ASSUMPTIONS.md#delivery)) | Web search |
| `phoenix-docs` | [Phoenix Docs MCP](https://arize.com/docs/phoenix/integrations/mcp#phoenix-docs-mcp), Arize's docs on Mintlify's host (`arizeai-433a7140.mintlify.app`) | hosted | Read-only search; its `submit_feedback` tool is denied in [.claude/settings.json](../.claude/settings.json) | Official, current docs for the tracing UI ([M25](../docs/ASSUMPTIONS.md#observability-and-quality)) | context7; Phoenix's `llms.txt` |
| skill `mcp-builder` | [anthropics/skills](https://github.com/anthropics/skills/tree/main/skills/mcp-builder) at `e4bb5d9` | copied | — | Guide for the four MCP servers we build ([M4](../docs/ASSUMPTIONS.md#composition)) | — |
| skills `uv`, `ruff`, `ty` | [astral-sh/agent-plugins](https://github.com/astral-sh/agent-plugins) at `855418f` (no releases) | copied | — | Official, for the decided Python tooling ([M40](../docs/ASSUMPTIONS.md#delivery), [M42](../docs/ASSUMPTIONS.md#verification)) | The `astral` plugin, which also starts an unpinned `uvx ty@latest` language server |
| skill `building-pydantic-ai-agents` | Official, from the `pydantic-ai-slim` 2.71.0 wheel (`pydantic_ai/.agents/skills/`) | copied | — | The agent loop ([M32](../docs/ASSUMPTIONS.md#delivery)). The wheel's copy is newer than the [pydantic/skills](https://github.com/pydantic/skills) repo's | The `ai` plugin from pydantic/skills, which tracks `main`; `library-skills` (third party) |
| skill `phoenix-tracing` | [Arize-ai/phoenix](https://github.com/Arize-ai/phoenix/tree/main/skills) at tag `arize-phoenix-v22.0.1` | copied | — | Official; span kinds, sessions, metadata and masking for the tracing UI ([M25](../docs/ASSUMPTIONS.md#observability-and-quality)). It doesn't cover Pydantic AI's span processor | Phoenix's built-in MCP serves the same skill for the running version (`load_skill` in the `phoenix` server) |
| skills `docker-compose-patterns`, `docker-build-strategies` | [docker/skills](https://github.com/docker/skills) v0.3.1 | copied | — | Official; MS0's app image and Compose services | The Docker plugin, which also registers Docker's hosted docs MCP |
| skills `design-postgres-tables`, `postgres-database-migration` | [timescale/pg-aiguide](https://github.com/timescale/pg-aiguide) v0.6.1 | copied | — | No official PostgreSQL skill exists; plain Postgres guidance for the run-state and audit tables ([tables](../docs/ARCHITECTURE.md#data-and-storage)) and migrations | pg-aiguide's hosted docs MCP, which sends queries to Tiger Data |
| skill `dev-env` | [our own](skills/dev-env/SKILL.md) | — | — | Start, reset, tokens, API auth, acting as a user, seed overview | — |
| skills `brainstorm-plan`, `plan-review`, `simplify-plan`, `ask-clarifying-questions` | our own, adapted from the maintainer's other projects | — | User-invoked only | Repeatable planning prompts that follow the repo's milestones and IDs | Typing the prompt each time |
| skills `caffeinate`, `caffeinate-kill` | our own | — | User-invoked only; macOS | Keeps the Mac awake and unlocked during long runs, so SSH commit signing keeps working ([LEARNINGS](LEARNINGS.md#commits-fail-with-agent-refused-operation-while-the-mac-is-locked)) | `caffeinate` by hand |
| skill `verify` | [our own](skills/verify/SKILL.md) | — | — | Picks the checks for a change and says how to read them; preloaded in `verifier` and `test-runner` | Each agent working it out from the `AGENTS.md` files |
| subagents `verifier`, `test-runner` | our own, in [.claude/agents/](../.claude/agents/); `verifier` on Opus, `test-runner` on Sonnet | — | Claude Code only | Review and run checks outside the main session, `test-runner` on a cheaper model ([AGENTS.md](../AGENTS.md#coding-agent-workflow)). Both preload the `verify` skill | Running checks in the main session |

Skills live in `.agents/skills/`, a path several coding tools read. Claude Code reads `.claude/skills/`, so each skill gets a symlink there: `ln -s ../../.agents/skills/<name> .claude/skills/<name>`.

### Copied third-party skills

Copied with their license files. Where a skill's text would make a coding agent break a repo rule, it's patched, and each patched file carries a `Modified for this repo` comment. Everything else in them is general guidance that the repo's rules override ([AGENTS.md](../AGENTS.md#coding-agent-skills-and-mcp-servers)). Left as is on purpose: unpinned `pip`/`npx` examples and Phoenix Cloud notes in `phoenix-tracing`, pip-based Dockerfiles in `docker-build-strategies`, TimescaleDB and Neon mentions in the Postgres skills.

| Skill | Patched |
|---|---|
| `ty` | Dropped the claim that the plugin configures a language server |
| `building-pydantic-ai-agents` | In `SKILL.md`, `AGENTS-CORE.md`, `TESTING-AND-DEBUGGING.md` and `COMMON-TASKS.md`: Logfire code and its setup wizard, Pydantic AI Gateway model strings and the Logfire-only HTTP capture are gone; tracing goes to Phoenix over OpenTelemetry ([M25](../docs/ASSUMPTIONS.md#observability-and-quality)), and model access points at the model gateway ([D20](../docs/ASSUMPTIONS.md#decided)). In `CAPABILITIES-AND-HOOKS.md`, a hook example that told the model to follow a discovered `AGENTS.md` now only logs it |
| `phoenix-tracing` | Dropped `instrumentation-atif-python.md`, which uploads coding-agent transcripts to Phoenix |
| `docker-compose-patterns` | Keeps this repo's `docker-compose.yml` name (`SKILL.md`, `checks/verification.md`, `assets/bad-vs-good.md`, `references/volumes-and-networks.md`); follows this repo's rule on recreating the shared stack; drops links to Docker skills not copied here |
| `docker-build-strategies` | Drops links to Docker skills not copied here; asks before destructive commands |
| `postgres-database-migration` | Asks before cancelling another session's query, because the server is shared |

**Updating one:** copy the new pinned version over it, re-apply the patches above, read the diff, and update the version in *Installed*. Re-copy `building-pydantic-ai-agents` from the wheel whenever `uv.lock` changes the Pydantic AI version, so the skill matches the code.

### Our own skills

Written here, for this repo. None is missing today; more will come up as the platform code lands (see [Add later](#add-later)).

- **Write one when a task keeps coming back:** a multi-step procedure, or know-how specific to this repo, that a coding agent had to work out and would have to work out again. Signs: you did the same steps a second time, or a [LEARNINGS](LEARNINGS.md) entry grew into a procedure. Move such an entry into the skill and delete it.
- **Don't write one for** a rule (it goes in an `AGENTS.md`), a single command (a script, or a LEARNINGS entry), or general knowledge a third-party skill or the docs already cover.
- **Keep it short.** The description says when to use it. The body gives the steps, calls project-wide commands and links to docs rather than repeating them.
- **Coding-agent content only,** never platform-agent content ([terms](../AGENTS.md#terms)).
- **Add it like any skill:** `.agents/skills/<name>/SKILL.md`, a symlink in `.claude/skills/`, and the rows in *Installed* and in [AGENTS.md](../AGENTS.md#coding-agent-skills-and-mcp-servers) ([Adding a server or skill](#adding-a-server-or-skill)). A user-invoked one also sets `disable-model-invocation: true` and carries `agents/openai.yaml` ([Coding-tool setup](#coding-tool-setup)).
- **Keep them current:**
  - Update a skill in the same change that alters what it describes: a command, path, step, format or decision.
  - Fix it on the spot when it turns out wrong, stale or incomplete while you use it.
  - Delete one that's no longer needed, with its symlink and its rows.

## Add later

Each waits for the decision or milestone that makes it useful ([MILESTONES.md](../docs/MILESTONES.md)).

| Add | When | Candidates |
|---|---|---|
| Pydantic AI Harness skill | The first Harness module is added ([M32](../docs/ASSUMPTIONS.md#delivery)). None is planned through MS2: saving run state is our own capability ([M14](../docs/ASSUMPTIONS.md#execution)) and run limits are core's ([M17](../docs/ASSUMPTIONS.md#execution)) | `pydantic-ai-harness` from the wheel of the pinned version. Trim it first: about half covers code execution ([D14](../docs/ASSUMPTIONS.md#decided)), browsing and hosted integrations |
| pydantic-evals and pytest skills | An official one appears. The eval tool is decided ([M27](../docs/ASSUMPTIONS.md#observability-and-quality)), but on 2026-11-28 neither project had a skill, and Pydantic's `logfire-evals` assumes Logfire | Until then: context7, and the short pydantic-evals section in `building-pydantic-ai-agents` |
| LLM provider skill or docs server | The provider is decided: Anthropic ([M28](../docs/ASSUMPTIONS.md#observability-and-quality)). Add it when [MS3](../docs/MILESTONES.md#ms3-mattermost-and-the-first-real-conversation) puts a real model behind the model gateway. OpenAI's docs follow for [R17](../docs/MILESTONES.md#r17-model-benchmarks-and-a-second-provider). The hosted gateway is already decided ([D20](../docs/ASSUMPTIONS.md#decided)) and is config, not code, so it needs no tool | That provider's official skill or docs MCP; for Anthropic, the `claude-api` skill from [anthropics/skills](https://github.com/anthropics/skills) |
| The platform's other MCP servers, as coding-agent tools | They run since R7 as `seed-gitea`, `seed-bookstack` and `seed-mattermost`, beside the community servers, which read the same tools since R8d; `redmine` and `seed-redmine` are now the same server on the same Redmine. Swap when one set proves enough | Replace the community server for that system, as `redmine` did: a stdio entry point, read-only, as the token's own account. Drop `redmine-community` once ours covers the reads coding agents use |
| Coding-agent skills for writing platform-agent specs, policies and skills | Their formats are settled and built: spec ([M2](../docs/ASSUMPTIONS.md#composition), [MS1](../docs/MILESTONES.md#ms1-execution-core)) and policy ([M9](../docs/ASSUMPTIONS.md#identity-and-policy), [MS2](../docs/MILESTONES.md#ms2-policy-identity-and-the-tool-gateway)) are decided; spec v2 with per-connector tool blocks came in [R4](../docs/MILESTONES.md#r4-connector-registry-and-agent-resolution) | Write our own; [anthropics `skill-creator`](https://github.com/anthropics/skills/tree/main/skills/skill-creator) for the `SKILL.md` format. The specs and skills themselves are product content and stay out of `.agents/` ([terms](../AGENTS.md#terms)) |
| MCP configs for other coding tools | Someone uses Codex, Cursor or another tool here | A copy of `.mcp.json` in that tool's format, calling `.agents/mcp/run.sh` |

## Adding a server or skill

- **Add it once the decision it depends on is made,** so it's there when that milestone is planned. Don't install ahead of a decision. A server that needs a running service waits until the service exists.
- **Prefer official servers and skills;** otherwise pick a maintained one with a read-only mode.
- **Pin the version** in `.agents/mcp/run.sh`, preferably a release at least a week old. Bump on purpose.
- **Read-only by default.** If a server can't be read-only, make the client ask before its write tools.
- **Tokens come from `.agents/mcp/tokens.sh`,** never from a committed file.
- **Read a third-party skill before copying it in,** every file, and record its source commit. Copy its license files too. Patch it only where it would make a coding agent break a repo rule, and list the patch under [Copied third-party skills](#copied-third-party-skills).
- **Link every new skill** into `.claude/skills/`, so Claude Code finds it.
- **Keep it tool-neutral:** shared files first, tool-specific config only points at them ([AGENTS.md](../AGENTS.md#working-on-this-repo)).
- **Record it here** with what it is, why it was chosen, and the alternatives, and move it from *Add later* to *Installed*. Add a row to the table in [AGENTS.md](../AGENTS.md#coding-agent-skills-and-mcp-servers) saying when to use it.
