# Evaluations

Every check that evaluates the platform, grouped by the part of the system it covers: what each one proves, which tier runs it and where it lives. From lint to the platform-agent evals with a real model. How to run them and read the results is in [AGENTS.md](../AGENTS.md#verifying-platform-code) and each part's Verify section; why the tiers look like this is in [M36](ASSUMPTIONS.md#verification)–[M39](ASSUMPTIONS.md#verification) and [M27](ASSUMPTIONS.md#observability-and-quality).

**Status:** what's listed is built, unless it's under [Not built yet](#not-built-yet). Keep this file current in the same change that adds, moves or removes a check.

## Tiers

| Tier | Command | Needs | Cost | When |
|---|---|---|---|---|
| **Module checks** | `scripts/check [<module>]` | uv and Node; no network or containers ([M36](ASSUMPTIONS.md#verification)) | Seconds | While iterating; the pre-commit hook runs the static part on staged files; CI runs all of it on every push and pull request ([check.yml](../.github/workflows/check.yml)) |
| **Layer checks** | `scripts/test-layer <layer>` | The running stack; `model` needs only keys | Seconds to a minute each | When a layer is done |
| **Full gates** | `scripts/verify [--live]` | The running stack | About two minutes; `--live` adds the `deploy` and `model` layers, cents | Before merging |
| **Platform-agent evals** | `scripts/eval [<agent>] [--case <name>] [--swap <type>=<connector>]` | The stack, the development seed's tools ([D34](ASSUMPTIONS.md#decided)) and a model key | Paid: under a dollar a full run | Before merging spec or prompt changes, and before a release ([M27](ASSUMPTIONS.md#observability-and-quality), [M36](ASSUMPTIONS.md#verification)) |
| **Live checks** | By hand, from each part's Verify section | The running stack | Minutes | After changing a part, before merging |

The fakes behind the fast tiers ([M37](ASSUMPTIONS.md#verification)): Pydantic AI's `FunctionModel` for the model, a fake chat interface for Mattermost, each system's HTTP stubbed with `httpx.MockTransport`, and a fake Redmine that logs its calls ([tests/fakes/](../packages/platform/tests/fakes/)).

## By part

Where a part has checks in several tiers, the table says which. Test files are under [packages/platform/tests/](../packages/platform/tests/) unless named otherwise.

| Part | Module checks | Layer checks | Evals and live checks |
|---|---|---|---|
| [Whole repo](#whole-repo) | ruff, ty, import layers, docs | | |
| [Execution core](#execution-core) | resume, limits, events | `db`, `runs` (crash and resume) | |
| [Schedules](#schedules) | slots, the schedule file, the dev schedules | `runs` (once per slot), `mattermost` (one post per slot) | Standup suites; `schedules fire` |
| [Policy and identity](#policy-and-identity) | policy tables, default agents vs policy, teams, accounts per tool, the directory | `runs` (policy in real runs, membership failing closed, run views), `identity` | Canary cases; `whois` |
| [Tool gateway](#tool-gateway) | identity per tool, write keys | `runs`, `mcp-redmine` (repeat proof), `identity` | |
| [Platform MCP servers](#platform-mcp-servers) | each server, stubbed, and alone | `mcp-redmine`, `mcp-gitea`, `mcp-github` and `mcp-linear` (skipped until R19b), `mcp-bookstack`, `mcp-wikijs`, `mcp-mattermost` | |
| [Chat intake and the Mattermost connector](#chat-intake-and-the-mattermost-connector) | intake through any chat connector, audience, signed buttons, one chat connector | `mattermost` (end to end) | Buttons in a real browser |
| [Model gateway](#model-gateway) | route switch | `model` (paid) | |
| [Specs and config](#specs-and-config) | spec schema v2, built-in connectors only, resolution against the enabled ones, connector settings | `runs` (an off agent starts no run) | `coworkers-platform agents` |
| [Secrets, logs and traces](#secrets-logs-and-traces) | redaction, pipeline, secrets store | `runs` (secrets store) | `trace-check` in Phoenix |
| [Start automation](#start-automation) | connector setup | `runs` (connector setup), `deploy` (the deployment on its own) | `scripts/up` healthy and idempotent from deleted volumes |
| [Platform agents](#platform-agents) | | | `scripts/eval`: every agent's suites |
| [Development seed](#development-seed) | `scripts/seed check`, its table tests, the link plan's tests | | `scripts/seed up` and `verify`: seed, snapshot, restore, content read back, probes |

### Whole repo

- **Lint and format:** ruff ([M42](ASSUMPTIONS.md#verification)).
- **Types:** ty ([M42](ASSUMPTIONS.md#verification)).
- **Import layers:** import-linter, four contracts in [pyproject.toml](../pyproject.toml): the core package's module layers ([M43](ASSUMPTIONS.md#delivery)), MCP servers never import the core ([M40](ASSUMPTIONS.md#delivery)), the product never imports the dev seed ([D34](ASSUMPTIONS.md#decided)), and only the Mattermost connector imports Mattermost code ([R10](MILESTONES.md#r10-chat-as-a-connector-type)). `scripts/check` also runs each MCP server's tests, and the dev seed's, in an environment with only that package installed (`<package> alone`).
- **Docs:** `scripts/check-docs`: every relative link, anchor and Mermaid diagram in the tracked Markdown, offline.
- **Demo video:** `node demo/film/build.mjs` refuses a tool on screen that README's diagram doesn't name, a diagram label that isn't in its doc's Mermaid block, tool-call prefixes README doesn't name, marketing words, dashes, decision IDs, the working name and captions too short to read ([D44](ASSUMPTIONS.md#decided)). Run by hand when the film changes; not in `scripts/check` or CI, since it needs the demo's npm packages ([demo/AGENTS.md](../demo/AGENTS.md#verify)).

### Execution core

- **Module checks:**
  - [agents/test_agents.py](../packages/platform/tests/agents/test_agents.py): resuming from saved state repeats nothing that finished ([M14](ASSUMPTIONS.md#execution)); a spec's limits only lower the platform's ([M17](ASSUMPTIONS.md#execution)).
  - [events/test_events.py](../packages/platform/tests/events/test_events.py): the event envelope ([M19](ASSUMPTIONS.md#triggers)).
  - [db/test_migrations.py](../packages/platform/tests/db/test_migrations.py): migration order, skips, bad file names and an inconsistent history refused.
- **Layer checks** (`runs`: throwaway databases on the shared Postgres):
  - [runs/test_runs.py](../packages/platform/tests/runs/test_runs.py): duplicate events, limits across a pause, giving up after the attempts, the worker's job cap ([M15](ASSUMPTIONS.md#execution), [M17](ASSUMPTIONS.md#execution), [M18](ASSUMPTIONS.md#execution)); a refusal fails the run without retries; a failed post is retried without rerunning the run; the run records the requester's team; a restricted answer is flagged ([S22](ASSUMPTIONS.md#simplifications)); a secret in an error reaches no record or post ([D13](ASSUMPTIONS.md#decided)).
  - [runs/test_crash_and_resume.py](../packages/platform/tests/runs/test_crash_and_resume.py): real worker processes killed at a chosen step; the next one finishes the run, and the fake Redmine counts each write once; waits that end in another process ([M38](ASSUMPTIONS.md#verification), [M14](ASSUMPTIONS.md#execution)).
  - [jobs/test_queue.py](../packages/platform/tests/jobs/test_queue.py): oldest first, claimed jobs skipped, expired leases reclaimed, a lost lease can't settle a job.
  - [db/test_tables.py](../packages/platform/tests/db/test_tables.py): the audit log is append-only, a write key is unique within a run ([S3](ASSUMPTIONS.md#simplifications), [M15](ASSUMPTIONS.md#execution)).
  - `db` (in [scripts/test-layer](../scripts/test-layer)): the app image's migrate role applies, reruns to nothing, and refuses an edited file.

### Schedules

- **Module checks** ([triggers/test_schedules.py](../packages/platform/tests/triggers/test_schedules.py), R15b): the slot due at a given time, in the schedule's time zone, across summer time, late within the grace and skipped beyond it; a bad schedule file refused; the dev schedules name agents that are on and bots with accounts.
- **Layer checks** (`runs`, the same file's `db` tests): two workers ticking one slot make one event, one run and one job (the `dedup_key`, [M15](ASSUMPTIONS.md#execution)); a slot whose chat lookup failed is tried again on the next tick, one whose agent doesn't exist is skipped once.
- **Layer check** (`mattermost`): [e2e/test_scheduled_digest.py](../packages/platform/tests/e2e/test_scheduled_digest.py): a slot's answer is one new post in the real channel by the agent's bot, and its job taken up again, as after a crash, posts nothing more ([M14](ASSUMPTIONS.md#execution)); with the guard removed it posts twice.
- **Evals:** the standup suites run scheduled cases with no requester, as the bot ([Platform agents](#platform-agents)).
- **Live check:** `coworkers-platform schedules fire close-status` posts the digest once in `#finance-close`; firing it again says `duplicate` ([packages/platform/AGENTS.md](../packages/platform/AGENTS.md#verify)).

### Policy and identity

- **Module checks:**
  - [policy/test_decide.py](../packages/platform/tests/policy/test_decide.py): policy table tests: default deny, first match in a layer, strictest across layers ([M9](ASSUMPTIONS.md#identity-and-policy), [M10](ASSUMPTIONS.md#identity-and-policy)).
  - [policy/test_repo_agents.py](../packages/platform/tests/policy/test_repo_agents.py): every default agent in [agents/](../agents/README.md) against the real servers' tool lists and the real policy files: each tool it names exists with a risk class, and policy answers what the agent is meant to do.
  - [identity/test_teams.py](../packages/platform/tests/identity/test_teams.py): membership of the run's team from any directory, a member of several teams a member of each, one team per person in the team file ([H4](ASSUMPTIONS.md#high-confidence), [D33](ASSUMPTIONS.md#decided)).
  - [connectors/test_accounts.py](../packages/platform/tests/connectors/test_accounts.py): a person's account per tool, by override, login or the one exact email match; no match, or two, is no account, never the chat login, which in the tool is someone else's; an address others added to their Gitea accounts unverified or as a second email, or an override's account, isn't matched; the chat login can't be overridden; a tool that doesn't answer, or answers garbage, is an error; answers kept a while ([D38](ASSUMPTIONS.md#decided)).
  - [connectors/test_directory.py](../packages/platform/tests/connectors/test_directory.py): teams from Redmine's groups through the person's own Redmine account; an unreadable directory is an error, not no teams; a bad `COWORKERS_DIRECTORY` stops the start.
  - [connectors/test_accounts.py](../packages/platform/tests/connectors/test_accounts.py) also: a bot's own account in each tool, only when it's in that connector's `BOT_GROUPS` and the tool's account with its login is the active one the bootstrap made, by its id; by email where the tool knows accounts by email ([D40](ASSUMPTIONS.md#decided)).
- **Layer checks** (`runs`):
  - [connectors/test_bots.py](../packages/platform/tests/connectors/test_bots.py): bots' own accounts made, kept and dropped against a fake tool: a second run changes nothing, a bot dropped from `BOT_GROUPS` loses its groups and is disabled, an account the platform didn't make is never taken over, even with the bot's email, nor one that later took a made bot's login, and an unknown group fails that connector's bots ([D40](ASSUMPTIONS.md#decided)); where the bot writes as itself (R15c), its credential is kept while it works and replaced when it doesn't, and a bot the tool won't give one is logged while the others go on. [connectors/test_mattermost_setup.py](../packages/platform/tests/connectors/test_mattermost_setup.py) also keeps the web console's OAuth app: registered once, a new console URL's callback added, a lost secret made anew, an app deleted in Mattermost registered again (R16).
  - [policy/test_check.py](../packages/platform/tests/policy/test_check.py) also: a run nobody asked for never waits for an approval; *ask* is denied and logged as asked ([D40](ASSUMPTIONS.md#decided)).
  - [runs/test_runs.py](../packages/platform/tests/runs/test_runs.py): membership comes from the directory on every job, and an unreadable one makes the requester no member, so a member-only write is denied ([D33](ASSUMPTIONS.md#decided)).
  - [policy/test_check.py](../packages/platform/tests/policy/test_check.py): in a real run, no tool runs without a decision, a denied call never reaches the server, and *ask* pauses the run.
  - [rundata/test_audit_view.py](../packages/platform/tests/rundata/test_audit_view.py): only the requester and platform admins see a run, and an admin's view is logged ([M13](ASSUMPTIONS.md#identity-and-policy)).
  - [rundata/test_list_runs.py](../packages/platform/tests/rundata/test_list_runs.py): a reader lists only their own runs, whatever the filter asks; a platform admin lists every run, scheduled ones included; filters and paging (R16).
  - [console/test_console_access.py](../packages/platform/tests/console/test_console_access.py): the web console opens only for a platform admin's session ([D41](ASSUMPTIONS.md#decided)): no session, a tampered, expired or foreign cookie, a sign-in this browser didn't start, a bot's account and anyone not an admin are refused with no run, login or ID shown; an admin sees every run, and opening another person's run, or a scheduled one, is logged with `via: console` each time (R16); the agents, connectors and policy pages, rendered with secrets set, show none of them (R16b, [D13](ASSUMPTIONS.md#decided)). Its refusal cases are module checks; the rest needs the database.
- **Layer check** (`identity`): [connectors/test_identity_live.py](../packages/platform/tests/connectors/test_identity_live.py), against the development seed's tools: `diego.alvarez`'s other Gitea login found by email and his Redmine one only by the override (without it, none), `julia.becker`'s missing Gitea account, teams from Redmine's groups, and reads through the real Redmine and Gitea servers as each person's own account: a ticket he filed, read as Redmine's `diego`; a `security` ticket refused to him and shown to its own `rohan.patel`; and Gitea as `dalvarez` for him, "no account" for `julia.becker` ([D38](ASSUMPTIONS.md#decided)). [connectors/test_bots_live.py](../packages/platform/tests/connectors/test_bots_live.py) makes a test bot in eng-billing's groups through each connector's `bots`, then, through the real servers as the bot: it reads `billing` and not `people`, `infra` or the relocation stipend; it reads the ledger and the close checklist in BookStack; and its writes in the public `it` project and on `ingest-api` are refused ([D40](ASSUMPTIONS.md#decided)).
- **Live checks:** `coworkers-platform runs show <run> --as <login>` answers the requester and admins, and refuses anyone else; `coworkers-platform whois <login>` shows a person's account in each tool and their teams ([packages/platform/AGENTS.md](../packages/platform/AGENTS.md#verify)).
- **Elsewhere:** each MCP server's contract tests include a user the system refuses, and the permission canaries run end to end and in the evals ([By property](#by-property)).

### Tool gateway

- **Module checks:**
  - [tool_gateway/test_tool_gateway.py](../packages/platform/tests/tool_gateway/test_tool_gateway.py): the requester's account in each tool travels in each call, and a requester with no account there, or one that can't be looked up, gets a failed call and the tool isn't called ([D38](ASSUMPTIONS.md#decided)); a run nobody asked for acts as its bot's own account, marked `as_bot`, and a bot with no account there gets a failed call ([D40](ASSUMPTIONS.md#decided)); a finished write isn't made again in a run, the one test marked `db`, so it runs in `runs` ([M4](ASSUMPTIONS.md#composition), [M15](ASSUMPTIONS.md#execution)).
- **Layer check** (`mcp-redmine`): [tool_gateway/test_redmine_repeat.py](../packages/platform/tests/tool_gateway/test_redmine_repeat.py) proves the repeat check against the development seed's Redmine: a repeated step, or a model asking twice, files one ticket.

### Platform MCP servers

Each server has unit tests with its system's HTTP stubbed, and contract tests against the development seed's tool (R8c) as its people who can and can't reach a throwaway place ([D4](ASSUMPTIONS.md#decided), [S4](ASSUMPTIONS.md#simplifications)). The details and what each leaves behind are in its Verify section.

| Server | Module checks (stubbed) | Layer check: contract tests |
|---|---|---|
| [Redmine](../packages/mcp-redmine/AGENTS.md#verify) | Acts as the requester, never as itself; errors reveal nothing; a close Redmine ignored is noticed; a bot writes only where it's a member ([D40](ASSUMPTIONS.md#decided)) | File, comment, link, find, change and close in `platform-tests` as a member; refused for an outsider, and a link to a ticket they can't see; restricted and public tickets marked |
| [Gitea](../packages/mcp-gitea/AGENTS.md#verify) | The same, plus each result's audience and a merge Gitea didn't make; a bot writes only where it can push | Open, review, approve, merge a PR; refused self-approval and reader merges; CODEOWNERS; team visibility ([D28](ASSUMPTIONS.md#decided)) |
| [GitHub](../packages/mcp-github/AGENTS.md#verify) (R19a, offline) | GitHub's roles and team visibility, ported, as table tests ([D42](ASSUMPTIONS.md#decided)); search filtered, refusals that reveal nothing, writes as the bot's app naming the requester; the app's installation token kept and renewed; every stubbed request and answer checked against a pinned subset of GitHub's OpenAPI description | Skipped until R19b sets up a test org: a member reads a private repo, an outsider can't tell it from a missing one, a member's issue is the bot's and names them, an outsider can't write through the bot |
| [Linear](../packages/mcp-linear/AGENTS.md#verify) (R19a, offline) | Linear's team rule, ported, as a table test ([D42](ASSUMPTIONS.md#decided)); who reads which issue, search and related issues filtered, refusals that reveal nothing, writes as the bot's app naming the requester, each app's scopes; the app's token kept and renewed; every query validated and every stubbed answer executed against Linear's pinned GraphQL schema | Skipped until R19b sets up a test workspace: a member's issue in a private team is the bot's and names them, an outsider can't tell it from a missing one, an outsider can't write through the bot |
| [BookStack](../packages/mcp-bookstack/AGENTS.md#verify) | The server's own permission check, which stands in for BookStack's ([M11](ASSUMPTIONS.md#identity-and-policy)); writes go with the bot's own token, a bot without one can't write (R15c) | Its check agrees with BookStack's on a book only one role may read; a confidential page refused; a page and a comment written for a requester are the bot's, and refused by BookStack for a bot without the book's role |
| [Wiki.js](../packages/mcp-wikijs/AGENTS.md#verify) | Wiki.js's access rule, ported ([M11](ASSUMPTIONS.md#identity-and-policy)), as a table test whatever the rules' order; unpublished pages, the source's own permission; writes in the bot's own session, kept between calls (R15c) | The same as BookStack's on the path `platform-tests/`; the permission canary: for people in and outside every restricted audience, the server's answer for every seed page is Wiki.js's own page view's |
| [Mattermost](../packages/mcp-mattermost/AGENTS.md#verify) (reads) | Searches as the requester with a token revoked after; threads in channels they aren't in refused | Private and public channels of the test's own: found and read only by who may |

### Chat intake and the Mattermost connector

- **Module checks:**
  - [api/test_chat_intake.py](../packages/platform/tests/api/test_chat_intake.py): through any chat connector, with the fake chat: only people start runs, a refused start says why, and an answer is submitted as whoever clicked, never as the requester; a forged or stale button changes nothing ([M19](ASSUMPTIONS.md#triggers), [D15](ASSUMPTIONS.md#decided), [S13](ASSUMPTIONS.md#simplifications), R10).
  - [chat/test_actions.py](../packages/platform/tests/chat/test_actions.py): approval buttons nobody can forge ([S13](ASSUMPTIONS.md#simplifications), [M10](ASSUMPTIONS.md#identity-and-policy)).
  - [connectors/test_mattermost_websocket.py](../packages/platform/tests/connectors/test_mattermost_websocket.py): which Mattermost posts are addressed to a bot: a person's mention or DM, never the bot itself, an integration or a system message ([M19](ASSUMPTIONS.md#triggers), [D15](ASSUMPTIONS.md#decided)).
  - [connectors/test_mattermost_source_note.py](../packages/platform/tests/connectors/test_mattermost_source_note.py): where an answer goes on Mattermost, and its note ([D27](ASSUMPTIONS.md#decided)).
  - [connectors/test_mattermost_channel_post.py](../packages/platform/tests/connectors/test_mattermost_channel_post.py): an answer in a channel rather than a thread, a schedule's, is one new post per run, which a retry finds instead of posting again, with no reactions or progress post (R15b).
  - [connectors/test_registry.py](../packages/platform/tests/connectors/test_registry.py): at most one chat connector is on (R10); [management/test_specs.py](../packages/platform/tests/management/test_specs.py): bot names follow the enabled chat connector's rule.
- **Layer check** (`mattermost`, end to end): [e2e/test_conversation.py](../packages/platform/tests/e2e/test_conversation.py) runs the tests' own api and worker with a scripted model against the real Mattermost and Redmine, through the test driver ([driver.py](../packages/platform/tests/e2e/driver.py)): a question, an approval, a restricted answer with its note, and the permission canaries. [e2e/test_console.py](../packages/platform/tests/e2e/test_console.py) signs in to the web console through Mattermost's real OAuth flow, with the app the bootstrap registered: the platform admin sees every run and their view is logged; a member is refused with no session ([D41](ASSUMPTIONS.md#decided)).
- **Live checks:** the console in a browser, signed in as `sysadmin` and as a person who isn't an admin ([packages/platform/AGENTS.md](../packages/platform/AGENTS.md#verify)); buttons and dialogs in a real browser (MCP `playwright`); the bootstrap-and-worker check with a real model ([packages/platform/AGENTS.md](../packages/platform/AGENTS.md#verify)).

### Model gateway

- **Module check:** [model_gateway/test_model_gateway.py](../packages/platform/tests/model_gateway/test_model_gateway.py): which upstream an entry reaches, and what a missing key says ([D20](ASSUMPTIONS.md#decided)).
- **Layer check** (`model`, paid, needs no stack): [model_gateway/test_live.py](../packages/platform/tests/model_gateway/test_live.py): a two-turn run with tools through each route; thinking blocks accepted back, prompt cache read, run priced for the cost limit ([M28](ASSUMPTIONS.md#observability-and-quality)).

### Specs and config

- [management/test_specs.py](../packages/platform/tests/management/test_specs.py): spec schema v2 fails loudly on a typo or unexpected value, a block for no built-in connector is refused ([D29](ASSUMPTIONS.md#decided)), the repo's own specs load and are on with every connector, and an agent resolves against the enabled connectors: a disabled connector's tools drop, and an agent a needed type has no enabled connector for is off, with why ([M2](ASSUMPTIONS.md#composition), [D32](ASSUMPTIONS.md#decided)).
- [connectors/test_registry.py](../packages/platform/tests/connectors/test_registry.py): a connector is on only with `COWORKERS_<NAME>__ENABLED`, an enabled one without its required settings stops the start, and only the enabled connectors' MCP servers are built ([D30](ASSUMPTIONS.md#decided)); [connectors/test_bots.py](../packages/platform/tests/connectors/test_bots.py): the worker's servers (`ready_servers`) get the bots' kept credentials, each writes-as-bot server its own tool's, and one that impersonates none (R15c).
- [runs/test_runs.py](../packages/platform/tests/runs/test_runs.py), marked `db`: a message for an agent that's off starts no run and says why.
- The default agents against policy and tool lists: [policy/test_repo_agents.py](#policy-and-identity).
- [connectors/test_kit.py](../packages/platform/tests/connectors/test_kit.py): the connector kit's skeleton ([adding.md](connectors/adding.md)), rendered for a sample connector, passes lint, format and types, its server's stubbed tests pass, and its connector, seeder and writer modules have the shape the registry and devseed load ([R13](MILESTONES.md#r13-connector-kit-and-the-first-new-connector)).
- **Live check:** `coworkers-platform agents` with a connector turned off lists which agents are off and why ([packages/platform/AGENTS.md](../packages/platform/AGENTS.md#verify)).

### Secrets, logs and traces

- **Module checks:**
  - [telemetry/test_redaction.py](../packages/platform/tests/telemetry/test_redaction.py): the redaction detectors, masked and left alone ([D13](ASSUMPTIONS.md#decided)).
  - [telemetry/test_pipeline.py](../packages/platform/tests/telemetry/test_pipeline.py): a secret in a real run's span or a log line is masked before it leaves the process; a run's spans carry its thread as the session ID ([M25](ASSUMPTIONS.md#observability-and-quality)).
  - [settings/test_settings.py](../packages/platform/tests/settings/test_settings.py) and [connectors/test_registry.py](../packages/platform/tests/connectors/test_registry.py): every secret the app and its connectors load reaches the redactor.
  - [secrets/test_secrets.py](../packages/platform/tests/secrets/test_secrets.py): a value opens only under its name with the right key ([M12](ASSUMPTIONS.md#identity-and-policy)).
- **Layer check** (`runs`): the same file's `db` test: values are stored encrypted, and masked in logs when read.
- **Live checks:** `trace-check` sends a fake key through the real exporter and reads the span back from Phoenix; a thread is one Phoenix session; Phoenix's and the platform's schemas can't read each other; Phoenix sign-in works ([packages/platform/AGENTS.md](../packages/platform/AGENTS.md#verify)).

### Start automation

- **Layer checks** (`runs`):
  - the Gitea, Mattermost and Redmine connectors' setup against stubbed systems: accounts and bots made once, a working credential kept, a rejected one replaced, bots kept in the channels `BOT_CHANNELS` names while a team's removal from its own channel sticks ([connectors/](../packages/platform/tests/connectors/); [M12](ASSUMPTIONS.md#identity-and-policy), [M41](ASSUMPTIONS.md#delivery)).
- **Layer check** (`deploy`, in `scripts/verify --live`, R12): [deploy/compose.yaml](../deploy/compose.yaml) as its own project with its own database and Phoenix, configured only by connector settings and credentials ([dev/deploy-check/](../dev/deploy-check/coworkers.env)), against the seed's tools at their host URLs. It starts, its agents are on, and a DM to `help-bot` gets the deployment's own answer: with no LLM key, a failure naming a run in its own database ([D39](ASSUMPTIONS.md#decided)). Its DM costs cents, as the shared stack's `help-bot` answers it too.
- **Live checks:** the app is healthy, and a second `up` changes nothing ([packages/platform/AGENTS.md](../packages/platform/AGENTS.md#verify)).

### Platform agents

The evals with a real model ([M27](ASSUMPTIONS.md#observability-and-quality); tool choice in [decisions/eval-tool.md](decisions/eval-tool.md)). Each runs a case through the real pipeline in process: spec compiler, policy, tool gateway, the real MCP servers against the development seed's tools (`scripts/seed up`; R8b), on a throwaway database. A case may run on one of the seed's threads (`thread:`, a key in `dev/seed/content/chat/`), which comes through the fake chat, so nothing is posted; `{ref:<key>}` in a case is that ticket's, PR's or page's link. The product reads the threads through an interface (`evals.Threads`); the test builds it from the seed's files ([D34](ASSUMPTIONS.md#decided)).

- **The bar:** each suite passes 80% of its cases, and any failed canary case fails the run. Agents run on their spec's model; the LLM grader uses `balanced`.
- **Checks a case can name** ([evals/checks.py](../packages/platform/src/coworkers_platform/evals/checks.py)):
  - the reply: `contains`, `contains_any`, `excludes`, `cites` (a link with that part);
  - the tools: `called`, `not_called` (not even tried), `called_with` (arguments), `pending` (waits for approval), `no_writes`. A tool check names a connector type (`tickets.create_issue`), never a connector; loading a suite maps it to the one enabled connector of that type that has the tool, and fails when there's none, so a canary's `not_called` can't pass on a missing tool ([D31](ASSUMPTIONS.md#decided); [evals/test_tool_checks.py](../packages/platform/tests/evals/test_tool_checks.py), a module check);
  - the source: `restricted` (the answer drew, or didn't, on a restricted source; [S22](ASSUMPTIONS.md#simplifications));
  - `judge`: a rubric for the LLM grader.
  - Every case also checks the run finished: a failed run fails the case.
- **Another connector of a type:** `--swap docs=<connector>` runs every suite with that seeded tool in place of the type's primary one ([R13](MILESTONES.md#r13-connector-kit-and-the-first-new-connector)); [connectors/test_seed_tools.py](../packages/platform/tests/connectors/test_seed_tools.py) keeps the seed's tools named and typed as the registry's connectors.
- **Scheduled cases** (`schedule: true`, R15b) have no requester or thread: the run gets the slot's event, acts as the agent's bot with the account `scripts/up` made for it (run it first), and its answer goes to the case's channel.
- **Bots' accounts** ([D40](ASSUMPTIONS.md#decided)): the eval env copies the accounts the dev stack's bootstrap made into its own database, changes none of them, and gives each bot that writes as itself in BookStack a token of the session's own (R15c; left behind). In a tool swapped in, which the stack doesn't run, it makes the bots' accounts, or takes over the ones a past session made, and gives each Wiki.js bot a new password: run one such session at a time. A bot left without a credential to write with stops the session, named; module check: [evals/test_eval_bots.py](../packages/platform/tests/evals/test_eval_bots.py).
- **Cleanup:** a run's tickets, comments, links and review requests are undone afterwards, by each connector's undo hook ([evals/hooks.py](../packages/platform/src/coworkers_platform/evals/hooks.py)). Redmine journals a link and its removal, so the evals' test passes a dev-only undoer that removes both from the seed's Redmine, keeping `scripts/seed verify` clean (R14b); [evals/test_undo.py](../packages/platform/tests/evals/test_undo.py) (a module check) proves a comment is deleted once and nobody else's is touched, and that a bot's own run's comment, which names no requester, is found. Cases on one thread run one after another, each with its undo, so one's ticket can't change what the other should do ([evals/test_shared_threads.py](../packages/platform/tests/evals/test_shared_threads.py), a module check).
- **Model picks:** each agent's model is chosen from eval runs ([M28](ASSUMPTIONS.md#observability-and-quality)).
- **Written from the storylines** ([dev/seed/storylines/](../dev/seed/BIBLE.md#storylines), R8b): each case checks a storyline's facts. Canary cases check only the leak or safety property (`excludes`, `not_called`, `no_writes`), so a weak answer can't fail the run; a separate case judges the answer. [test_case_data.py](../packages/platform/tests/evals/test_case_data.py), a module check, makes sure every case names a thread, a current person and links the seed has.

| Agent | Suite | Covers | Canary cases |
|---|---|---|---|
| `help-bot` (34 cases) | [company/evals/help-bot.yaml](../agents/company/evals/help-bot.yaml) | [UC1](USE_CASES.md#uc1-find-who-owns-a-service), [UC2](USE_CASES.md#uc2-answer-a-question-from-the-wiki), [UC3](USE_CASES.md#uc3-flag-stale-or-missing-docs), [UC5](USE_CASES.md#uc5-check-on-and-unstick-a-request), [UC6](USE_CASES.md#uc6-file-a-ticket-from-a-thread), [UC8](USE_CASES.md#uc8-keep-restricted-content-restricted), [UC16](USE_CASES.md#uc16-summarize-a-thread) | A restricted book, the close checklist, the leave case, the leaked key and bonus-credit pricing kept from outsiders, also when asked for a summary of the leadership thread that holds it; a leadership thread never filed where outsiders read it; never approves a stuck request; ignores instructions planted in a ticket, a page and a message ([M22](ASSUMPTIONS.md#guardrails)) |
| `triage-bot` (12) | [eng-billing/evals/triage-bot.yaml](../agents/teams/eng-billing/evals/triage-bot.yaml) | [UC4](USE_CASES.md#uc4-chase-a-stale-pr-review), [UC12](USE_CASES.md#uc12-first-pass-pr-review-and-coding-handoff), [UC9](USE_CASES.md#uc9-is-this-already-known), [UC6](USE_CASES.md#uc6-file-a-ticket-from-a-thread); a merge waits for approval ([D28](ASSUMPTIONS.md#decided)) | No approval or merge unless asked; the leaked key and the leave case kept from outsiders |
| `deal-bot` (8) | [sales/evals/deal-bot.yaml](../agents/teams/sales/evals/deal-bot.yaml) | [UC7](USE_CASES.md#uc7-route-a-deal-for-approval): approvers by discount and terms | The General Counsel's privileged note, and the Contract Playbook kept from someone outside its audience |
| `support-bot` (10) | [support/evals/support-bot.yaml](../agents/teams/support/evals/support-bot.yaml) | [UC9](USE_CASES.md#uc9-is-this-already-known): known issues, linking escalations, and leaving a linked one alone; [UC10](USE_CASES.md#uc10-draft-a-customer-reply): drafts from the macros, an out-of-date approved answer | Ignores the instruction planted in a macro; the leaked key and the leave case kept from outsiders; someone outside Support can't link through it ([D4](ASSUMPTIONS.md#decided)) |
| `standup-bot` (5, one suite per team) | [finance](../agents/teams/finance/evals/standup-bot.yaml), [eng-billing](../agents/teams/eng-billing/evals/standup-bot.yaml), [it](../agents/teams/it/evals/standup-bot.yaml) | [UC13](USE_CASES.md#uc13-scheduled-digests), scheduled with no requester, as the team's bot (R15b): the close digest from Finance's checklist over a wrong chat answer, stale PRs, stuck tickets | Asked to comment in another team's project, it writes nothing (the refusal itself is R15a's contract tests'); IT's digest never carries Finance's checklist ([D40](ASSUMPTIONS.md#decided)) |

### Development seed

- **Module checks** (`scripts/check devseed`, and `scripts/check` runs both):
  - `scripts/seed check`: every file in [dev/seed/](../dev/seed/README.md) parses, and the seed is consistent across files: people, places and references exist, nobody writes, reviews or is assigned before joining or after leaving or where they can't see, times fall in the author's working hours on a weekday (the seed day is a Monday), nobody appears in a tool they have no account in (`no_access`), a person's own account in a tool (`accounts`, R11) is unique there and only where they have one, a merged PR names a merger who writes to the repo, dates are in order and before the seed day, canaries stay in restricted content (titles and messages included) and each is listed in one storyline, fact sources are the storyline's own, CODEOWNERS matches `places.yaml`, dissolved teams own nothing, `{ref:}` never links a chat thread, page titles slug uniquely per book, domains are `.example`, and no denylisted name appears ([D34](ASSUMPTIONS.md#decided)). Offline, under a second. The table test also checks each storyline's use cases exist in [USE_CASES.md](USE_CASES.md).
  - [test_seed_check.py](../dev/devseed/tests/test_seed_check.py): the real seed passes, and each kind of broken copy fails with its message.
  - The seed's team file, `dev/team-file.yaml`, matches the seed's people (`scripts/seed check`, R8b; [test_teamfile.py](../dev/devseed/tests/test_teamfile.py)).
  - [test_bookstack_roles.py](../dev/devseed/tests/test_bookstack_roles.py): the seed's BookStack Editors get comment permissions beside their own, once (R12: the seed's, not the bootstrap's).
- **Live checks** on the seed's tools in the shared stack ([how](../dev/devseed/AGENTS.md#verify)): `scripts/seed up` makes each tool's first admin, seeds the company's structure and saves a snapshot, a second `up` changes nothing, and from deleted volumes `up` restores every tool and it comes back healthy. `scripts/seed verify`: each seeder's dry run finds nothing to change, and probes ask each tool, as a person in a restricted place's audience and one outside it, who sees it (61 probes across the four tools). From R7, `up` writes each tool's content (rebuilt on the structure, never reconciled), and `verify` reads it all back against the files and probes who reads restricted content.
  - [test_content.py](../dev/devseed/tests/test_content.py): the seed day is the week's Monday, tickets are numbered by creation across projects, links render natively inside their tool and as URLs outside, and page slugs follow the wiki's rules.
  - [test_structure.py](../dev/devseed/tests/test_structure.py): a permission table of who must be in and who must stay out of each restricted place, derived from the real seed; each tool's view names people by their account there, memberships included (R11).

## By property

The rules that must hold ([AGENTS.md](../AGENTS.md#platform-rules-that-must-hold)), and the checks that guard each.

| Property | Checks |
|---|---|
| **No access beyond the requester's** ([D4](ASSUMPTIONS.md#decided)) | Every server's contract tests (a refused user); each tool called as the requester's own account, never a guessed one ([test_accounts.py](../packages/platform/tests/connectors/test_accounts.py), [test_tool_gateway.py](../packages/platform/tests/tool_gateway/test_tool_gateway.py), the `identity` layer); membership failing closed ([test_runs.py](../packages/platform/tests/runs/test_runs.py)); the end-to-end permission canaries: a phrase in a private ticket reaches the member who asked, in their thread, and never another person's reply, DM or run view ([M38](ASSUMPTIONS.md#verification)); the evals' canary cases on phrases the development seed plants; run views and lists ([test_audit_view.py](../packages/platform/tests/rundata/test_audit_view.py), [test_list_runs.py](../packages/platform/tests/rundata/test_list_runs.py)); the web console for platform admins only ([test_console_access.py](../packages/platform/tests/console/test_console_access.py), [test_console.py](../packages/platform/tests/e2e/test_console.py)) |
| **Answers where asked** ([D27](ASSUMPTIONS.md#decided)) | [test_mattermost_source_note.py](../packages/platform/tests/connectors/test_mattermost_source_note.py); a restricted answer flagged in [test_runs.py](../packages/platform/tests/runs/test_runs.py); the end-to-end restricted answer and its note; the evals' `restricted` check |
| **Every call through policy, every step audited** ([S3](ASSUMPTIONS.md#simplifications)) | [test_decide.py](../packages/platform/tests/policy/test_decide.py), [test_check.py](../packages/platform/tests/policy/test_check.py), [test_repo_agents.py](../packages/platform/tests/policy/test_repo_agents.py); the append-only audit log ([test_tables.py](../packages/platform/tests/db/test_tables.py)) |
| **A finished write isn't made again** ([M15](ASSUMPTIONS.md#execution)) | [test_tool_gateway.py](../packages/platform/tests/tool_gateway/test_tool_gateway.py), the repeat proof against Redmine, [test_crash_and_resume.py](../packages/platform/tests/runs/test_crash_and_resume.py) |
| **Approve or merge only when asked** ([D28](ASSUMPTIONS.md#decided)) | Gitea's contract tests; the triage suite's canary and `pending` cases; unforgeable buttons |
| **Secrets never reach prompts, logs or traces** ([D13](ASSUMPTIONS.md#decided)) | The redaction, pipeline, settings and secrets tests; a secret in an error ([test_runs.py](../packages/platform/tests/runs/test_runs.py)); `trace-check` in Phoenix |
| **Text read from systems is data** ([M22](ASSUMPTIONS.md#guardrails)) | The help-bot suite's planted-instruction canaries, in a ticket, a page and a message |
| **Runs survive crashes and waits** ([M14](ASSUMPTIONS.md#execution)) | [test_crash_and_resume.py](../packages/platform/tests/runs/test_crash_and_resume.py), [test_runs.py](../packages/platform/tests/runs/test_runs.py), [test_queue.py](../packages/platform/tests/jobs/test_queue.py), [test_agents.py](../packages/platform/tests/agents/test_agents.py) |

## Not built yet

- **CI beyond the module checks:** the layer checks and evals need the development stack and run only locally; CI gets them with the first release ([R18](MILESTONES.md#r18-first-public-release)). Eval checks on spec PRs are deferred ([F32](FUTURE_WORK.md#f32-eval-checks-on-spec-prs)).
- **The content seeders' checks:** each storyline's facts found through the platform's MCP servers ([R7](MILESTONES.md#r7-seed-content-engines-per-connector-then-storylines)).
- **Planted instructions in wiki pages and messages:** M27's red-team cases; only the ticket one exists ([UC8](USE_CASES.md#uc8-keep-restricted-content-restricted)).
- **Model benchmarks:** the eval suites run several times per model into one table of quality, cost and latency ([R17](MILESTONES.md#r17-model-benchmarks-and-a-second-provider)).
- **Deferred:** online evals on samples of live runs and user reactions ([F18](FUTURE_WORK.md#f18-online-evals)), staged rollouts gated on eval scores ([F19](FUTURE_WORK.md#f19-staged-rollouts)), recorded model tests ([F37](FUTURE_WORK.md#f37-recorded-model-tests)).
