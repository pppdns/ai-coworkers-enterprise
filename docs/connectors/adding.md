# Adding a connector

How a developer adds a connector for a new company tool ([D30](../ASSUMPTIONS.md#decided)). This is for coding agents and people building the platform. The per-connector setup guides in this folder are for operators. The kit was built in [R13](../MILESTONES.md#r13-connector-kit-and-the-first-new-connector).

**The kit:**
- `scripts/new-connector <name> <type> [title]` writes the skeleton: the MCP server package with its tests, the core package's connector module, the dev seeder and writer, and the setup guide. Every place left to fill in is marked `KIT:`.
- This guide.
- The shared lists below, which the script prints and never edits.
- A module test (`packages/platform/tests/connectors/test_kit.py`) keeps the skeleton passing lint, types and its own tests.

## Before you start

- **One tool, one connector, one type:** `chat`, `git`, `tickets` or `docs`. A new type changes `ConnectorType` in `management/specs.py` and the agents' `needs`. Ask first.
- **Only one chat connector** may be on at a time ([D30](../ASSUMPTIONS.md#decided)). A chat connector also implements the chat interface (`connectors/mattermost/`).
- **Settle how it acts as the requester** before writing code. It must never give anyone more than they could reach directly ([D4](../ASSUMPTIONS.md#decided)):
  - **`as_user`:** the tool lets an admin's credential act as another user (Gitea's `Sudo`, Redmine's `X-Redmine-Switch-User`), and the tool applies that user's own permissions. Prefer this.
  - **`checked`:** the tool can't do that, so the server checks the requester's permissions itself before every read and write, as the shared account (BookStack, Wiki.js). The check is a port of the tool's own rule. It needs a table test, and a contract test that compares its answers with the tool's own, asked as each person (the permission canary). Its writes are then the agent's bot's (`writes_as_bot`, below).
  - Hosted tools too, rather than a token per person ([D42](../ASSUMPTIONS.md#decided)).
- **Self-hosted, with a pinned image** that runs in the dev stack ([D30](../ASSUMPTIONS.md#decided)). Check it runs on arm64, and check the load the stack can take. A hosted tool differs in places: [Hosted tools](#hosted-tools).
- **The name** is lowercase letters and digits (`bookstack`). It is the registry's name, the package's (`coworkers_mcp_<name>`) and the env prefix (`COWORKERS_<NAME>__`).

## 1. The skeleton

```sh
scripts/new-connector <name> <type> "<Title>"
```

It writes only new files and refuses if one exists. Then work through the sections below in order, and keep `scripts/check mcp-<name>` passing from the first step.

## 2. The MCP server (`packages/mcp-<name>`)

- **Tools.** Name a tool as the type's other connectors name theirs, with the same arguments where the tool allows. The built-in agents' prompts then work unchanged, and the eval checks (`docs.get_page`) find it ([D31](../ASSUMPTIONS.md#decided)). Each connector still keeps its own tools, and a tool the type's others lack is fine. Today's names:

  | Type | Tools |
  |---|---|
  | chat | `search_posts`, `get_thread`, `get_user`, `channel_members` |
  | git | `search_repos`, `get_file`, `list_dir`, `list_pull_requests`, `get_pull_request`, `team_members`, `create_issue`, `comment`, `request_review`, `close_issue`, `approve_pr`, `merge_pr` |
  | tickets | `search_issues`, `get_issue`, `create_issue`, `add_comment`, `link_issues`, `close_issue`, `update_issue` |
  | docs | `search`, `get_page`, `comment_on_page`, `create_page`, `update_page` |

- **Risk classes.** Each tool is in `RISKS` and declares its class (`read`, `write`, `hard_write`, `external`, [M10](../ASSUMPTIONS.md#identity-and-policy)). Classify like the type's others: an approval, a merge or an edit that replaces text is `hard_write`.
- **What every server does** (the skeleton has it, and its stubbed tests check it):
  - it refuses a call without `_meta.act_as`;
  - it gives one answer for "forbidden" and "missing";
  - every result object names its `audience` (`public` or `restricted`, [S22](../ASSUMPTIONS.md#simplifications));
  - every write names the agent (`(via the agent …)`);
  - with `_meta.as_bot`, a bot's own account ([D40](../ASSUMPTIONS.md#decided)), a write goes only where that account is a member, where the tool would let any account write (a public project, a readable repo); an `as_user` server checks it, a `checked` one already applies the account's own groups;
  - it has a read-only stdio mode for coding agents.
- **Rules:** never import the core ([M40](../ASSUMPTIONS.md#delivery)); pin dependencies exactly; [the Redmine server's rules](../../packages/mcp-redmine/AGENTS.md) apply.
- **Tests:**
  - `tests/test_<name>_server.py` stubs the tool's HTTP; add a table test for every rule the server decides itself;
  - `tests/test_<name>_contract.py`, marked `<name>`, runs against the seeded tool as the seed's people;
  - each test file's name is unique in the repo.
- **For coding agents** (optional): the read-only stdio mode as a server in `.agents/mcp/run.sh`, `.mcp.json` and [.agents/AGENTS.md](../../.agents/AGENTS.md), as `seed-bookstack` is.

## 3. The core package's connector (`connectors/<name>.py`)

- **Settings:** a `ConnectorSettings` subclass with `env_prefix="COWORKERS_<NAME>__"`. Add fields only for what the tool needs beyond the common ones ([setup guides](README.md)).
- **`ensure`:** the bootstrap's part. It keeps a stored credential that works. Otherwise, as the tool's admin, it finds or creates the shared account and makes it a credential. It never changes a company's roles, groups or settings ([D39](../ASSUMPTIONS.md#decided)); if the tool forces a change, the setup guide says so.
- **`find_account`:** the one account with exactly the person's email, counting only addresses users can't set themselves ([D38](../ASSUMPTIONS.md#decided)).
- **`access`**, **`auth`** (the header the credential goes in), **`risks=RISKS`**. **`directory`** only if the tool can be the directory ([D33](../ASSUMPTIONS.md#decided)).
- **`bots`:** the tool's side of bots' own accounts ([D40](../ASSUMPTIONS.md#decided)), a `BotTool` (`connectors/base.py`): find, create (non-admin), list and set its groups, enable and disable, as the shared account. `connectors/bots.py` does the rest; `RedmineBots` is the model. Settings: if the tool knows accounts by email, `ACCOUNTS_BY_EMAIL = True`. Check it live as `tests/connectors/test_bots_live.py` does.
- **`writes_as_bot`** for a `checked` tool (R15c, [D40](../ASSUMPTIONS.md#decided)): every write goes with the agent's bot's own credential, so the tool checks the bot too and shows it as the author. Its `bots` part is then also a `BotWriter`: `kind` and `credential(account, have, cfg)`, which keeps `have` while it works and otherwise makes one (`BookStackBots`: an API token; `WikijsBots`: a password). Its server takes `bot_credentials` (bot → email and credential) and writes as `_meta.bot`, refusing a bot without one; the contract tests make test bots with the connector's own code and show a write authored by the bot, and refused by the tool for a bot without the place's access.
- **The registry and the workspace:**
  - `connectors/__init__.py`: the import and its place in `CONNECTORS`;
  - `packages/platform/pyproject.toml`: the dependency and its `[tool.uv.sources]` entry, then `uv lock`;
  - the `Dockerfile`'s `COPY packages/mcp-<name>/pyproject.toml` line;
  - the root `pyproject.toml`: the pytest marker, and import-linter's `root_packages` and the M40, D34 and R10 contracts.
- **A setup test** with the tool's HTTP stubbed, as `tests/connectors/test_gitea_setup.py`, when `ensure` has branches of its own.

## 4. The development tool (`dev/`)

- **Compose:** the tool and its own database in `dev/compose.yaml`, every image pinned exactly, a healthcheck, and the volumes a snapshot saves. A port in the `1xxxx` range.
- **`stack.TOOLS`:** its entry, with its type and its link shapes (`Links`). A test checks the names and types against the registry. Adding an entry changes no other tool's snapshots.
- **The seeder** (`seeders/<name>.py`, in `SEEDERS`):
  - `admin_ready` and `ensure_admin`: the first admin, with the tool's CLI or setup step;
  - `SETUP_RERUNS`;
  - `seed(structure, changes)`: reconciles the tool both ways;
  - `probe`: asks the tool, as people inside and outside, who sees each restricted place.
  - The structure's rules are in `structure.py`. A seeded person signs in with `stack.USER_PASSWORD`.
- **The writer** (`writers/<name>.py`, in `WRITERS`), for a type with content:
  - `build`: the deterministic payload;
  - `write`: backdated to the seed's times and authors, through an import or the API, then SQL for what the API stamps itself;
  - `verify`: reads it back.
  - Render text with `content.render(text, "<type>", urls, tool="<name>")`, so links to the type's own objects take this tool's shape.
  - Links from other types still point at the type's primary tool (`content.TOOL_OF_TYPE`). With a second tool of a type in place, those links name the primary tool, and agents find the object by search.
- **Close what the tool opens by default** to people who aren't signed in or have no group (Wiki.js's Guests group reads every page), and probe it.
- **The loop:** `scripts/seed check`, `scripts/seed up <name>`, `scripts/seed verify <name>`. The pitfalls are in [dev/devseed](../../dev/devseed/AGENTS.md#verify).

## 5. The layer check

- `scripts/test-layer`: a function `layer_mcp_<name>` that makes the tool's throwaway place (named `platform-tests` or `Platform tests`, which `verify` leaves out), and runs `pytest -m <name> packages/mcp-<name>/tests`. Also add its lines to the script's usage text. The dispatch and `scripts/verify` pick it up by the package's name.
- For a `checked` connector, the permission canary runs here: for every seed object and a set of people in and outside each restricted audience, the server's answer equals the tool's own, asked as each person (Wiki.js's: `packages/mcp-wikijs/tests/test_wikijs_contract.py`). Make it fail once with a broken rule, and make it fail if it saw only one kind of answer.

## 6. The built-in agents and their evals

- **Tool blocks:** a `<name>:` block in each agent in `agents/` that has a block of the same type, with the same tool names. An agent resolves to the blocks of its enabled connectors ([D32](../ASSUMPTIONS.md#decided)).
- **Policy:** grants in each team's `policy.yaml` beside the type's other connector (`<name>.*` where the team grants `<other>.*`). `scripts/check policy` checks every default agent's tools exist and are granted.
- **Eval undo:** an entry in `evals/hooks.py`'s `UNDO` for each tool that writes during evals, so cases stay repeatable.
- **Eval settings:** `tests/evals/test_agent_evals.py` turns each seeded tool on with the common settings; a setting the evals need beyond those (Wiki.js's `public_group`) goes in its `extra` table.
- **Eval checks** name the type (`docs.get_page`), never a connector, and resolve to the enabled one ([D31](../ASSUMPTIONS.md#decided)).
- **The done-when:** `scripts/eval --swap <type>=<name>` passes every suite's bar and every canary with the new connector in place of the primary one.

## 7. Settings and deployment

- **Development:** `dev/platform.env` (`ENABLED`, `URL`, `PUBLIC_URL`, `ACCOUNT_EMAIL`) and `dev/compose.env` (admin logins).
  - A second connector of a type stays `ENABLED=false` in the shared stack, so live agents don't change; evals turn it on with `--swap`.
  - `dev/platform.yaml` makes the bootstrap wait for an enabled tool.
- **Deployment:** `deploy/coworkers.env.example`, `deploy/env.example`, the admin variables in `deploy/compose.yaml`, and `dev/deploy-check/`.

## 8. Docs

- `docs/connectors/<name>.md` and its row in [README.md](README.md).
- Also:
  - the connector list in [D30](../ASSUMPTIONS.md#decided);
  - the root [README.md](../../README.md) and [AGENTS.md](../../AGENTS.md) (docs map, status);
  - [EVALUATIONS.md](../EVALUATIONS.md) (its layer check);
  - [MILESTONES.md](../MILESTONES.md).

## Hosted tools

A tool the vendor hosts (GitHub, Linear; [R19](../MILESTONES.md#r19-popular-connectors), [F45](../FUTURE_WORK.md#f45-hosted-connectors)) follows the steps above, with these differences. GitHub is the model: [github.md](github.md), [packages/mcp-github](../../packages/mcp-github/AGENTS.md).
- **Our own MCP server** ([D43](../ASSUMPTIONS.md#decided)), `checked` with `writes_as_bot` ([D42](../ASSUMPTIONS.md#decided)).
- **Settings:** a `HostedSettings` subclass, with the vendor's URLs as defaults and its own `REQUIRED`. Secrets are `SecretStr` fields read only by the bootstrap ([D39](../ASSUMPTIONS.md#decided)), passed to the bootstrap service in `deploy/compose.yaml`.
- **No shared account or admin login:** the platform signs in as its own app, which the operator makes and installs. `ensure` checks its credential, keeps it, and changes nothing in the tool.
- **Bots are apps** ([D40](../ASSUMPTIONS.md#decided)): `bot_apps`, a `BotApps` (`connectors/base.py`) whose `check` takes a bot's fields from `BOT_APPS` and returns its account and the credential to keep; `bots.sync_apps` does the rest. No `bots` part and no `BOT_GROUPS`: access is what the operator grants the app in the tool.
- **A credential that isn't a plain token** (an app key swapped for short-lived tokens): `client_auth`, the httpx auth the platform's own calls use.
- **No dev tool** (skip section 4). Instead, check fidelity offline: pin the vendor's published API description (OpenAPI, a GraphQL schema) and check every stubbed request and answer against it.
- **Offline first, then live:** the layer check skips (`skip`, exit 3) until a test workspace is named in the environment, and `scripts/verify` lists it as outstanding. Mark each claim taken from the vendor's docs `R19b:` (or the live step's ID) where it's made, and list it in the setup guide's "Not yet checked live".

## Checklist

- [ ] `scripts/new-connector`; every `KIT:` filled in
- [ ] MCP server: tools named as the type's, risks, stubbed tests; `scripts/check mcp-<name>`
- [ ] Connector module (with `bots`; a `checked` tool also `writes_as_bot` and a `BotWriter`), registry, workspace lists, `uv lock`, Dockerfile
- [ ] Dev tool: Compose, `stack.TOOLS`, seeder, writer; `scripts/seed up <name>` and `verify` (a hosted tool: the pinned API description instead)
- [ ] `layer_mcp_<name>`; `scripts/test-layer mcp-<name>`
- [ ] Tool blocks, grants, eval undo hooks; `scripts/check policy evals`
- [ ] Settings in `dev/` and `deploy/`; the setup guide
- [ ] `scripts/eval --swap <type>=<name>`; `scripts/verify`
