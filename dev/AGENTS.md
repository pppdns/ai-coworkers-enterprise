# Dev tooling: MCP servers and skills

Skills and MCP servers for **coding agents** that build this repo ([terms](../AGENTS.md#terms)). Platform agents never use them; the platform's own MCP servers are part of the design ([M4](../docs/ASSUMPTIONS.md#composition)). When to use each: [AGENTS.md](../AGENTS.md#coding-agent-skills-and-mcp-servers).

## Setup

```sh
docker compose -p takehome up -d --wait
dev/tokens.sh      # mints admin tokens into dev/.env (gitignored); rerun after every reset
```

- **`dev/tokens.sh`**: creates a `dev-mcp` token per system for the admin accounts and writes `dev/.env`. Reruns replace the tokens. Side effect: turns on personal access tokens in Mattermost, which the seed has off ([L4](../docs/ASSUMPTIONS.md#low-confidence-each-tied-to-an-open-question)).
- **`dev/mcp.sh <name>`**: starts one server over stdio, with its pinned version and flags. Every coding tool's MCP config calls this script, so a config copy per tool stays one line per server.
- **Configs:** [.mcp.json](../.mcp.json) for Claude Code, the only coding tool configured today. Its `mcpServers` format is the common one; other tools get a copy in their own format when needed ([AGENTS.md](../AGENTS.md#working-on-this-repo)).
- **Needs:** Docker, `uv`, Node, `jq`, `openssl`.
- **Claude Code** asks you to approve the project MCP servers on first use, and asks before each Mattermost write ([.claude/settings.json](../.claude/settings.json)). Other tools rely on the shared rule in [AGENTS.md](../AGENTS.md#coding-agent-skills-and-mcp-servers) and `foo-env`: ask before posting.

## Installed

| Name | What | Version | Access | Why this one | Alternatives |
|---|---|---|---|---|---|
| `gitea` | [gitea-mcp](https://gitea.com/gitea/gitea-mcp), Docker image | 1.13.0 | Read-only (`GITEA_READONLY` and read-scope token) | Official, maintained by Gitea | `gitea-mcp` on PyPI (third party) |
| `redmine` | [redmine-mcp-server](https://github.com/jztan/redmine-mcp-server), `uvx` | 2.22.0 | Read-only (`REDMINE_MCP_READ_ONLY`) | Widest coverage, active, read-only mode, stdio | [onozaty/redmine-mcp-server](https://github.com/onozaty/redmine-mcp-server) |
| `bookstack` | [bookstack-mcp](https://github.com/ttpears/bookstack-mcp), `npx` | 5.7.1 | Read-only (default; `BOOKSTACK_ENABLE_WRITE=true` opens writes) | Writes off by default | [pnocera/bookstack-mcp-server](https://github.com/pnocera/bookstack-mcp-server) (more tools, no write guard). No official server |
| `mattermost` | [mcp-server-mattermost](https://github.com/cloud-ru-tech/mcp-server-mattermost), `uvx` | 0.6.1 | **Read and write.** No read-only mode; the client asks before writes | Needs only a token, no plugin | Official server, which needs the Agents plugin configured ([D15](../docs/ASSUMPTIONS.md#decided)) |
| `playwright` | [Playwright MCP](https://github.com/microsoft/playwright-mcp), `npx` | 0.0.85 | Isolated browser profile | Lets any coding tool check Mattermost UI flows, such as approval buttons | A coding tool's built-in browser, where it has one |
| `context7` | [Context7](https://github.com/upstash/context7), hosted | hosted | Read-only docs lookup | Current library docs for whatever stack M32 picks | Web search |
| skill `mcp-builder` | [anthropics/skills](https://github.com/anthropics/skills/tree/main/skills/mcp-builder) at `e4bb5d9` | copied | — | Guide for the four MCP servers we build ([M4](../docs/ASSUMPTIONS.md#composition)) | — |
| skill `foo-env` | [our own](../.agents/skills/foo-env/SKILL.md) | — | — | Start, reset, tokens, API auth, acting as a user, seed overview | — |

Skills live in `.agents/skills/`, a path several coding tools read; `.claude/skills` is a symlink to it. The `dev/` folder may move once the repo layout is decided ([AQ2](../docs/ARCHITECTURE.md#open-design-questions)).

## Add later

Each waits for the decision or milestone that makes it useful ([MILESTONES.md](../docs/MILESTONES.md)).

| Add | When | Candidates |
|---|---|---|
| Postgres MCP for the platform database | The first migration exists ([MS0](../docs/MILESTONES.md#ms0-project-skeleton-and-fast-checks)); most useful once the journal schema is settled ([AQ3](../docs/ARCHITECTURE.md#open-design-questions), [MS1](../docs/MILESTONES.md#ms1-durable-execution-core)) | [crystaldba/postgres-mcp](https://github.com/crystaldba/postgres-mcp) in `restricted` mode, pinned |
| Tracing MCP | [M25](../docs/ASSUMPTIONS.md#observability-and-quality) picks Jaeger or Phoenix; tracing starts in [MS0](../docs/MILESTONES.md#ms0-project-skeleton-and-fast-checks) | Phoenix MCP (`@arizeai/phoenix-mcp`), or Jaeger's if one exists by then |
| Language and framework skills | [AQ1](../docs/ARCHITECTURE.md#open-design-questions) picks the language and agent-loop framework ([MS0](../docs/MILESTONES.md#ms0-project-skeleton-and-fast-checks)) | Official skills or docs servers from the chosen SDK or framework |
| LLM provider skill or docs server | [AQ9](../docs/ARCHITECTURE.md#open-design-questions) picks the provider for platform agents ([MS3](../docs/MILESTONES.md#ms3-mattermost-and-the-first-real-conversation)) | That provider's official skill or docs MCP |
| The platform's own MCP servers, as coding-agent tools | Each one passes its contract tests against its seeded system: the first in [MS2](../docs/MILESTONES.md#ms2-policy-identity-and-the-tool-gateway), the rest in [MS4](../docs/MILESTONES.md#ms4-knowledge-and-the-seed-data-use-cases) | Replace the community server for that system, so we dogfood our own |
| Coding-agent skills for writing platform-agent specs, policies and skills | Their formats are settled: spec [AQ5](../docs/ARCHITECTURE.md#open-design-questions) ([MS1](../docs/MILESTONES.md#ms1-durable-execution-core)), policy [AQ6](../docs/ARCHITECTURE.md#open-design-questions) ([MS2](../docs/MILESTONES.md#ms2-policy-identity-and-the-tool-gateway)), config repo [AQ12](../docs/ARCHITECTURE.md#open-design-questions) ([MS5](../docs/MILESTONES.md#ms5-configuration-as-code)) | Write our own; [anthropics `skill-creator`](https://github.com/anthropics/skills/tree/main/skills/skill-creator) for the `SKILL.md` format. The specs and skills themselves are product content and stay out of `.agents/` ([terms](../AGENTS.md#terms)) |
| Verification and eval skill | The module-check command exists ([MS0](../docs/MILESTONES.md#ms0-project-skeleton-and-fast-checks), [M39](../docs/ASSUMPTIONS.md#verification)) | Our own, wrapping the tier commands |
| MCP configs for other coding tools | Someone uses Codex, Cursor or another tool here | A copy of `.mcp.json` in that tool's format, calling `dev/mcp.sh` |

## Adding a server or skill

- **Add it when the work needs it** and the decision it depends on is made. Don't install ahead of a decision.
- **Prefer official servers and skills;** otherwise pick a maintained one with a read-only mode.
- **Pin the version** in `dev/mcp.sh`, preferably a release at least a week old. Bump on purpose.
- **Read-only by default.** If a server can't be read-only, make the client ask before its write tools.
- **Tokens come from `dev/tokens.sh`,** never from a committed file.
- **Read a third-party skill before copying it in,** and record its source commit.
- **Keep it tool-neutral:** shared files first, tool-specific config only points at them ([AGENTS.md](../AGENTS.md#working-on-this-repo)).
- **Record it here** with what it is, why it was chosen, and the alternatives, and move it from *Add later* to *Installed*. Add a row to the table in [AGENTS.md](../AGENTS.md#coding-agent-skills-and-mcp-servers) saying when to use it.
