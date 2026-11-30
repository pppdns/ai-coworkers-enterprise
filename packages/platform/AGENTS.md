# Core package: `coworkers-platform`

Instructions for coding agents working on the core app. The repo-wide rules are in the [root AGENTS.md](../../AGENTS.md); the design is in [docs/ARCHITECTURE.md](../../docs/ARCHITECTURE.md).

## Layout

One package, import name `coworkers_platform`, code in `src/` ([M43](../../docs/ASSUMPTIONS.md#delivery)). One subpackage per component, in layers; imports only go down, and a module's public API is what its `__init__.py` exports.

| Module | Layer | Does | Since |
|---|---|---|---|
| `cli` | 1 | The `coworkers-platform` command: `api`, `worker`, `bootstrap`, `migrate`, `trace-check`, `runs show <run> --as <login>` (M39), and `agents` (R4: each agent on or off with the enabled connectors, and why; reads the app's environment and `agents/`, reaching no tool or database). Warns on stderr about connector variables named before R4 (`COWORKERS_REDMINE_URL`), which are ignored. Loads the enabled connectors' settings first (`connectors.load`; a bad one exits 2), then sets up logging, then the redactor, then tracing, in that order. `worker` logs each agent that's off, builds the enabled connectors' MCP servers and the Mattermost adapter from the secrets store, and the model gateway on `COWORKERS_LLM_ROUTE` with its key; without Mattermost enabled it posts to the logging fake chat, and without a key a run fails saying what to set | MS0 |
| `api` | 1 | FastAPI app. MS0: `GET /healthz` (200 when the database answers, else 503). MS3: in its lifespan, with Mattermost enabled, one WebSocket per bot of an agent that's on (`chat.listen`, reconnecting); a post addressed to a bot becomes a `message` event and gets `:eyes:` once accepted; `POST /mattermost/actions` verifies a button's signed context and submits an `approval` event as the clicker (`api/mattermost.py`). `GET /try/<scenario>` redirects to a scenario seed thread's permalink, from the ledger, for the README's try-it links (404 without one, 422 for an ID not shaped `UC<n>-<n>`) | MS0 |
| `evals` | 1 | Platform-agent evals ([M27](../../docs/ASSUMPTIONS.md#observability-and-quality)): `load_suites` (YAML cases in `agents/**/evals/`), the checks as pydantic-evals evaluators, `EvalEnv` (a throwaway database, the bootstrap's parts, the real servers and model, a worker in process, the fake chat given the scenario's thread; it stops at the start unless every connector's server is built, since suites load with all of them on) and `run_suite`, held to `PASS_RATE` with every canary case passing; a case's writes are undone after it | MS4 |
| `bootstrap` | 1 | One-shot first-start setup that only creates what's missing ([M41](../../docs/ASSUMPTIONS.md#delivery)): apply migrations; create the app's Phoenix system API key with the admin secret, or replace a key Phoenix rejects; then each enabled connector's setup (`connectors.ensure_all`, below); then the scenario seed. | MS0 |
| `connectors` | 2 | The connector registry ([D30](../../docs/ASSUMPTIONS.md#decided), R4): `CONNECTORS`, one `Connector` per company tool (name, type, settings model, credential name, MCP server, setup), one module each. Each connector's settings come from `COWORKERS_<NAME>__*` (`ENABLED`, `URL`, `PUBLIC_URL`, `ADMIN_PASSWORD`; Mattermost also `TEAM`, `ACTIONS_URL`; BookStack also `EMAIL_DOMAIN`, since its users have no username); it's on only with `ENABLED=true`, and an enabled one without its required settings fails `load`. `catalog` gives `management` every connector's type and which are on; `build_servers` builds the enabled ones' MCP servers in process with their credentials from `secrets` ([M4](../../docs/ASSUMPTIONS.md#composition), S21), leaving out one with no credential yet, and the worker resolves agents against the connectors it built, so that one counts as off: an agent that only uses it optionally runs without it, and one that needs it is off with the reason; `ensure_all` runs their setup in list order, a failure (`ConnectorSetupError`, an HTTP error) logged and the others going on, so the platform starts without that connector. Setup parts: `redmine` (MS2): the shared Redmine account `foo-agents`, a Redmine admin, with its API key in the secrets store; kept while it works. `mattermost` (MS3): as the seed's admin, turns on bot accounts, access tokens and the approval URL's host among Mattermost's allowed internal connections; per spec, its bot (a new one joins the team in `COWORKERS_MATTERMOST__TEAM` and channel `team-<team>`; an existing one isn't added back, H3) and a working token in the secrets store (`mattermost.bot.<bot>`, older tokens not revoked); and the key that signs approval buttons (`mattermost.actions_key`); since MS4 also the reader bot `foo-agents`, a system admin, for the Mattermost MCP server (`mattermost.reader`). It signs in as admin only with the password set or a token to replace; one bot's error doesn't stop the others; only agents that are on get a bot. `load_mattermost` builds the adapter with every bot token on file, so an agent turned off can still post a run's failure; the api listens only for agents that are on. `gitea` (MS4): the shared Gitea account `foo-agents`, a Gitea admin, with its token in the secrets store (`gitea.token`); a token that works is kept, otherwise the account gets a fresh random password (never kept) and a new token. MS4 part (`bookstack`): `foo-agents` with the Admin role and its token (`bookstack.token`), made through BookStack's web forms as the seed's admin, since BookStack has no API for tokens; a replaced token isn't revoked. It also adds BookStack's default comment permissions to the Editor role, every employee's, which the seed gives only to Admin, so agents may comment for employees ([D4](../../docs/ASSUMPTIONS.md#decided)); the role's other permissions are sent back with them, as BookStack replaces the whole list. The bootstrap's `scenarios` part (MS4): the scenario seed from `scenario-seed/` (`COWORKERS_SCENARIO_DIR`), written as each object's author through the shared accounts, recorded in the `scenario_objects` ledger, and adopted by natural key on a ledger miss; skipped unless all four connectors are on ([scenario-seed/README.md](../../scenario-seed/README.md)) | R4 |
| `runs` | 3 | Intake (`submit`: an event and its run or answer, in one transaction; a message for an agent that's off is refused with why), `execute` (one job: continue from the saved conversation, pause, finish or fail; a first step opens with the thread from the chat interface, M20, and takes the thread's ID as its conversation ID, one Phoenix session per thread, M25; the reply and cards are private when the run read anything restricted, M23), the worker (cap, leases, `LISTEN coworkers_jobs`), and the `runs` table. Approvals and late results share one wait: answers collect on the run row until every pending call has one ([M14](../../docs/ASSUMPTIONS.md#execution)). A worker settles a run only while it holds the job's lease, checked in the settling transaction | MS1 |
| `agents` | 4 | `build`: a resolved spec into a Pydantic AI agent, with the enabled connectors' tools, with the checks in one fixed order, outermost first: the outer slot (tracing), `PolicyCheck`, `Progress` (the name of each call policy let through, to the progress post), audit, repeat check, `SaveState`. Run limits ([M17](../../docs/ASSUMPTIONS.md#execution)) | MS1 |
| `tool_gateway` | 5 | MCP toolsets per spec, one per connector, the requester and run in each call's `_meta`, server errors as failed calls; the servers come from `connectors.build_servers` ([M4](../../docs/ASSUMPTIONS.md#composition)); `RepeatCheck`: a write already logged in this run → the logged result ([M15](../../docs/ASSUMPTIONS.md#execution)); it also logs each result's `audience` (`result_audience`, `public` only if the server marked every object so, M23) | MS1 |
| `model_gateway` | 5 | Resolves a spec's `model` through the model list to an `AnthropicModel` on the configured route: Vercel AI Gateway or Anthropic directly (`COWORKERS_LLM_ROUTE`, D20), with per-block prompt caching; prices Vercel's answers under Anthropic's ID. Tests pass `FunctionModel` through `build` | MS1 |
| `chat` | 5 | The chat interface (`thread`, `thread_id`, `progress`, replies and cards with a `private` flag, failures) and `FakeChat`, which records and logs posts. The Mattermost adapter (`MattermostChat`, MS3): posts as each agent's bot, reactions (M35), one progress post per run, approval cards whose buttons carry a signed context (`sign_action`/`verify_action`), and answers and cards go where they were asked, an answer from a restricted source ending with a note (`with_source_note`, D27; until MS4 they went to the requester's DM). `connectors.load_mattermost` builds it | MS1 |
| `rundata` | 5 | `audit_view`: a run's audit entries for its requester and the platform admins (`COWORKERS_PLATFORM_ADMINS`) only; an admin view is logged as `run_viewed` ([M13](../../docs/ASSUMPTIONS.md#identity-and-policy)) | MS2 |
| `policy` | 6 | `decide`, the layered default-deny engine ([M9](../../docs/ASSUMPTIONS.md#identity-and-policy)), the risk classes, and `PolicyCheck`, which audits every decision and turns *deny* into a failed call and *ask* into a wait ([M10](../../docs/ASSUMPTIONS.md#identity-and-policy)) | MS2 |
| `identity` | 6 | `Principal`, and team lookup from the team file: `team_directory(config_dir)`, cached by mtime, with `team_of` and `is_member` ([H4](../../docs/ASSUMPTIONS.md#high-confidence)) | MS1 |
| `secrets` | 6 | `SecretsStore`: AES-256-GCM rows in `secrets`, keyed by `secrets_key` from the volume; every value read is registered with the redactor ([M12](../../docs/ASSUMPTIONS.md#identity-and-policy)) | MS2 |
| `events` | 6 | Event envelope v1 ([M19](../../docs/ASSUMPTIONS.md#triggers)); `accept` drops a duplicate `dedup_key` | MS1 |
| `jobs` | 6 | The queue: `claim` (oldest first, `SKIP LOCKED`, expired leases), `renew`, `finish`, `retry_later`, `fail` | MS1 |
| `audit` | 6 | `record`, `find_write`, `for_run` (the one query module) and `read_restricted` (did the run read a result not marked public) for `audit_log`; bodies redacted; `AuditCapability` logs model calls. People read entries through `rundata` | MS1 |
| `management` | 6 | The agents files and their schemas: `load_spec` (spec v2, [M2](../../docs/ASSUMPTIONS.md#composition); a team's agent, or a company-wide one it owns, M44), `list_specs` (every agent, teams' then company-wide; fails on two agents with one bot, or one team with a team and a company-wide agent of one name), `load_policies` (rule format v1, [M9](../../docs/ASSUMPTIONS.md#identity-and-policy)), `load_teams` (the team file). A spec loads against a `Catalog` (every connector's type, and which are on, from `connectors`): a block for no built-in connector is refused (D29); `LoadedSpec.tools` holds the enabled connectors' tools, and `off` why the agent is off when a type it `needs` has no enabled connector ([D32](../../docs/ASSUMPTIONS.md#decided)) | MS1 |
| `db` | 7 | Connection pool (psycopg 3) and the migration runner; SQL files in `db/migrations/` | MS0 |
| `telemetry` | 7 | JSON logs, OpenTelemetry to Phoenix, and the redactor both go through ([D13](../../docs/ASSUMPTIONS.md#decided)) | MS0 |
| `settings` | 7 | `COWORKERS_*` environment variables and the secret files in the mounted volumes; no connector's, which `connectors` reads | MS0 |

The other modules in M43 are created by their milestones. The layers contract is in the root [pyproject.toml](../../pyproject.toml) (`[tool.importlinter]`): a module that doesn't exist yet is written `(name)`, and `exhaustive = true` fails any module not listed. **When you create a module,** remove its parentheses there and add it to this table.

## Rules for this package

- **Pin exact versions** with `uv add --package coworkers-platform --bounds exact <pkg>`. The workspace only takes releases at least 7 days old (`exclude-newer`). Re-copy the `building-pydantic-ai-agents` skill when the Pydantic AI pin changes ([.agents/AGENTS.md](../../.agents/AGENTS.md#copied-third-party-skills)).
- **Secrets never reach a log or span unmasked.** Log with `logging` and `extra=`; the JSON formatter redacts. Spans reach the exporter only through `RedactingSpanExporter`. Register every secret the process loads (`telemetry.register_secrets`), the way `Settings.secret_values()` and `connectors.secret_values()` (every `SecretStr` field of every connector, enabled or not, since a disabled one's password can still be in the environment) do. Use `SecretStr` for secret settings.
- **Secrets come from files the stack writes,** not from `.env`: `COWORKERS_SECRETS_DIR` (volume `platform-secrets`) and, for the bootstrap only, `COWORKERS_PHOENIX_SECRETS_DIR` (volume `phoenix-secrets`). The api and worker never mount the Phoenix admin secret.
- **Migrations are forward only.** Never edit an applied file; the runner refuses a changed checksum. Rules: [db/migrations/README.md](src/coworkers_platform/db/migrations/README.md).
- **Tests mirror the modules:** `tests/<module>/`. Fakes shared by several modules go in `tests/fakes/` and are imported as `fakes.*`: the fake Redmine MCP server, rows for tests below `runs`, and the run harness (scripted model, `Gate`, config files with policy and a team file, `Harness.drain`).
- **Tests that need Postgres are marked `db`** and take the `db_url` fixture, a throwaway database of their own ([tests/conftest.py](tests/conftest.py)). `scripts/check` skips them; `scripts/test-layer runs` runs them. Tests that need the seeded Redmine are also marked `redmine`; `scripts/test-layer mcp-redmine` runs them.
- **Waits come from a capability, not the server.** An MCP server can't raise `ApprovalRequired` or `CallDeferred` across the protocol. `PolicyCheck` raises approvals; in tests, `fakes.runtime.Gate` in the outer slot defers calls for late results. That Gate sits outside `PolicyCheck`, so a deferred test call gets no decision: a real source of late results (F21) must go inside `PolicyCheck`, after `outer`, or "no tool runs without a decision" breaks.
- **Policy, specs and the team file are read on every job,** so a test changes a file and the next job sees it. Add a new config file to `fakes.runtime.write_spec` when runs need it.

## Verify

**Module checks** (seconds, no network or containers; [M36](../../docs/ASSUMPTIONS.md#verification)):

```sh
scripts/check telemetry        # one module: ruff, format, ty, import layers, its tests, docs
scripts/check                  # everything, about 5 s
uv run pytest packages/platform/tests/telemetry -k pipeline   # one test while iterating
```

A pass prints `all checks passed`. A failure prints the failing step's output and `failed: <steps>`.

**Layer checks** (the running stack, a minute or two):

```sh
scripts/test-layer db          # migrations on a throwaway database: apply, rerun (nothing), edited file refused
scripts/test-layer runs        # every test marked db, from the host; about 35 s
scripts/test-layer runs -k crash   # narrow it; arguments after the layer go to pytest
scripts/test-layer mcp-redmine # the Redmine server against the seeded Redmine, and the repeat proof; seconds
scripts/test-layer mattermost  # end to end against the real Mattermost and Redmine, scripted model; about 15 s
scripts/test-layer model       # the real model through each route (paid, about $0.03): thinking, caching, cost
scripts/verify                 # every module and layer check, one at a time; --live adds model
```

**Evals** (the real model against the stack, paid; [M27](../../docs/ASSUMPTIONS.md#observability-and-quality)):

```sh
scripts/eval                              # every suite, about 2 minutes, under a dollar on the agents' models
scripts/eval helpdesk --case uc2          # one suite, the cases whose name contains uc2
scripts/eval --model balanced --out DIR   # every agent on another model-list entry; JSON reports in DIR
```

A pass prints each suite's pass rate and cost, then `evals passed`. A failing case shows which check failed, the tools it ran with their arguments, and the start of its reply. The run uses the per-machine route (`COWORKERS_LLM_ROUTE`, D20), a throwaway database, and the scenario seed as the ledger records it (adopting the seeded objects). Afterwards tickets it filed are deleted, its comments in Redmine, Gitea and BookStack deleted (cases may run on the provided seed's objects), issues closed and review requests withdrawn, each once, though a run is undone again when the suite ends. A comment is matched exactly (its text and the server's footer, made minutes before the call was logged), and one it can't find is logged as a warning. Deleting can't restore an object's "updated" time or BookStack's activity log, so a case on the provided seed's objects should forbid writes (`no_writes`). The agents' bots aren't needed: posts go to the fake chat.

`mattermost` ([tests/e2e](tests/e2e/)) runs the api role (uvicorn, a free port on 127.0.0.1) and a worker in the pytest process, on one throwaway database, with the scripted `Director` model, the real Redmine server and the real bootstrap part for its own bot `platform-e2e`. Mattermost reaches the approval callback at `host.docker.internal`, so it works on Docker Desktop; on Linux it would need the `mattermost` service to map `host.docker.internal` and the server to listen beyond 127.0.0.1 (not tested). A pass prints `layer check passed: mattermost`. It leaves an archived `e2e-…` channel, closed tickets in `platform-tests`, the bot `platform-e2e` with its DMs with `lena.rossi` and `ada.tanaka`, and `host.docker.internal` among Mattermost's `AllowedUntrustedInternalConnections`. The bot joins the seeded `team-eng-api-gateway` channel when it's first made, and the fixture takes it out again.

`model` needs no stack. It reads `AI_GATEWAY_API_KEY` from the root `.env` and `COWORKERS_ANTHROPIC_API_KEY` from the environment, and skips a route without its key. A pass prints each route's requests with their cache reads and the run's cost.

`runs` starts the dev-only `db-port` forwarder (`127.0.0.1:55432` → `postgres:5432`, Compose profile `dev`) with `--no-deps` if it's down, and stops nothing. Each test copies a migrated template database and drops it after. The crash-and-resume tests ([tests/runs/test_crash_and_resume.py](tests/runs/test_crash_and_resume.py)) start real worker processes (`tests/runs/worker_proc.py`) that `os._exit` at a chosen point; the next process takes the job over when its 1 s lease runs out. A pass prints `layer check passed: runs`.

It runs the app image, so after changing `db/` or a migration, rebuild first: `docker compose -p coworkers-dev build platform-api`.

**Live checks** (the running `coworkers-dev` stack). Start or update it with `docker compose -p coworkers-dev up -d --wait`; add `--build` after a code change. Then:

| Check | Command | Pass |
|---|---|---|
| Try-it links | `curl -sI localhost:8090/try/UC2-01`; `curl -sI localhost:8090/try/UC9-99` | `302` with `location: http://localhost:8065/foo/pl/<post>`, the post in the ledger (`select ref from scenario_objects where scenario = 'UC2-01'`); then `404`. Needs the stack's api built from this code |
| App healthy | `curl -s localhost:8090/healthz`; `docker compose -p coworkers-dev ps` | `{"status":"ok","db":"ok"}`; `platform-api` and `platform-worker` healthy, `platform-init` and `platform-bootstrap` exited 0 |
| Agents and connectors | `docker compose -p coworkers-dev run --rm --no-deps -e COWORKERS_BOOKSTACK__ENABLED=false platform-worker agents` (and without `-e`) | Without `-e`: four connectors enabled, every agent `on`. With BookStack off: `helpdesk` and `deal-desk` `off`, each saying it needs a docs connector; `triage` `on` with gitea, mattermost and redmine. `-e COWORKERS_GITEA__URL=` exits 2 naming `COWORKERS_GITEA__URL`. It touches nothing running. In zsh, a variable holding `-e …` needs `${=var}` to split |
| Start is idempotent | run `up -d --wait` again; read `docker compose -p coworkers-dev logs platform-bootstrap platform-init` | No container recreated except the one-shots; bootstrap says the Phoenix key on file works and "Redmine credential on file works"; init creates no secret |
| A run as a reader may see it | `docker compose -p coworkers-dev exec -T platform-api coworkers-platform runs show <run> --as <login>` | The requester and an admin get the entries (an admin view adds `run_viewed`); anyone else gets "no run … that <login> may see" and exit 1 |
| Redaction reaches Phoenix | `docker compose -p coworkers-dev run --rm --no-deps platform-api trace-check "key sk-ant-api03-<40 fake chars>"`, then read the span back by its `trace_id_sent` (below) | The attribute shows `[REDACTED:api_key:…]`; the fake value appears nowhere in the span |
| A thread is one Phoenix session | Ask a bot twice in one thread as a test user (for example `ada.tanaka` in a DM with `helpdesk`), then `listProjectSessions` for `coworkers-platform` (MCP `phoenix`) | One session whose `session_id` is the thread's root post ID, with both runs' traces; spans' `session.id` is that plain ID, `mcp.session.id` still `[REDACTED:cookie:…]` |
| Schemas apart | as `coworkers_platform`: `select count(*) from phoenix.spans`; as `phoenix`: `select count(*) from public.schema_migrations` | Both `permission denied for schema` |
| Phoenix sign-in | open http://localhost:6006, `admin@localhost` / `Foo-Admin-2026!` | The Projects page, with no forced password change |

Read a span back with the app's own key, inside the network:

```sh
docker compose -p coworkers-dev exec -T -e TID=<trace_id_sent> platform-api python -c "
import json, os, urllib.request
key = open('/run/platform-secrets/phoenix_api_key').read().strip()
req = urllib.request.Request('http://phoenix:6006/v1/projects/coworkers-platform/spans?trace_id=' + os.environ['TID'], headers={'authorization': 'Bearer ' + key})
print(json.dumps(json.load(urllib.request.urlopen(req))['data'][0]['attributes']))"
```

Query the platform's database: `docker compose -p coworkers-dev exec -T postgres psql -U mmuser -d coworkers_platform`. Never print the files in the secrets volumes.

**Live check of the bootstrap and worker without touching the shared app:**
1. Build the image under its own tag: `docker build -t coworkers-platform:check .`.
2. Create a throwaway database as `mmuser`, and a throwaway volume with a `secrets_key` (64 hex characters, owned by 10001).
3. Run its `bootstrap` twice with `docker run --rm --network coworkers-dev_default`, passing `COWORKERS_DATABASE_URL=postgresql://coworkers_platform:platformpass@postgres:5432/<db>`, `COWORKERS_SECRETS_DIR`, `COWORKERS_REDMINE__ENABLED=true`, `COWORKERS_REDMINE__URL=http://redmine:3000` and `COWORKERS_REDMINE__ADMIN_PASSWORD`. The first run stores the Redmine credential; the second says it works.
   The default agents also need a docs and a git connector, or they're off and get no bot: pass `COWORKERS_GITEA__ENABLED=true`, `COWORKERS_GITEA__URL=http://gitea:3000`, `COWORKERS_GITEA__ADMIN_PASSWORD`, `COWORKERS_BOOKSTACK__ENABLED=true`, `COWORKERS_BOOKSTACK__URL=http://wiki:80`, `COWORKERS_BOOKSTACK__EMAIL_DOMAIN=foo.example` and `COWORKERS_BOOKSTACK__ADMIN_PASSWORD` too (check with the `agents` role first); `MCP servers ready` then names all four.
   Pass also `COWORKERS_MATTERMOST__ENABLED=true`, `COWORKERS_MATTERMOST__URL=http://mattermost:8065`, `COWORKERS_MATTERMOST__TEAM=foo`, `COWORKERS_MATTERMOST__ADMIN_PASSWORD`, and `COWORKERS_MATTERMOST__ACTIONS_URL=http://<api container name>:8000/mattermost/actions`. The first run makes the default agents' bots (or finds them) and stores their tokens; the second says "bot token on file works".
4. Start its `api` (with `COWORKERS_API_HOST=0.0.0.0`, under that container name) and its `worker` the same way, the worker with `COWORKERS_LLM_ROUTE` and `COWORKERS_AI_GATEWAY_API_KEY` (or `COWORKERS_ANTHROPIC_API_KEY`) in its environment, never on the command line.
5. In a throwaway channel with the bot and `lena.rossi`, ask as her (the e2e driver works from a script). A pass is:
   - the log lines `MCP servers ready` with every enabled connector and `Mattermost bots ready`;
   - a threaded reply from the real model, `:eyes:` then `:white_check_mark:`, and a progress post naming the tools;
   - a follow-up in the thread answered from the thread;
   - a request to close a `platform-tests` ticket: the card in the thread, her approval closes it, the card shows "Approved by @lena.rossi", and the answer ends with the restricted-source note (the ticket is private);
   - `runs show` for her run as her, refused as `ada.tanaka`; the run's spans in Phoenix by the audit entries' `trace_id`, with no key in them.
6. Drop the containers, the database, the volume and the image afterwards, archive the channel, and take the api container's name back out of Mattermost's `AllowedUntrustedInternalConnections`.

**Pitfalls**
- **Don't apply an unmerged branch's migrations to the shared `coworkers_platform` database.** They're forward only: once applied, a worktree without those files fails with "its file is gone", and an edited one with "changed after it was applied". Rebuilding `platform-bootstrap` from a branch applies them, so check new migrations on throwaway databases (`test-layer db`, `test-layer runs`, the live check above) until they're on `main`. `docker compose -p coworkers-dev build platform-api` from a branch also retags the shared `coworkers-platform:dev`, and the next `up` without `--build` from any checkout runs it: after `test-layer db`, rebuild it from the main checkout.
- **`cost_limit` needs price data.** Pydantic AI enforces the cost limit only for models it has prices for; with `FunctionModel` it warns `CostNotFoundWarning` and skips it. The model list's models are priced (checked by `test-layer model`); Vercel's answers only through the gateway's own pricing.
- **Test files need unique basenames across folders:** pytest imports them by name, so a second `test_mattermost.py` fails collection in `scripts/check` (not in the pre-commit hook, which runs no tests).
- **A developer's shell may set `COWORKERS_LLM_ROUTE` and `COWORKERS_ANTHROPIC_API_KEY`** (the per-machine switch, D20). Settings read them, so a test about settings `delenv`s them first; Compose passes the shell's values to the worker over the root `.env`.
- `up` from a worktree recreates `postgres` and `wiki-db` when another checkout created them: their bind mounts are relative paths. It's a one-second restart with the data kept, but it interrupts every session; see [LEARNINGS](../../.agents/LEARNINGS.md#up-from-another-checkout-recreates-postgres-and-wiki-db). Naming the platform's services (`up -d --wait platform-init phoenix platform-bootstrap platform-api platform-worker`) spares `wiki-db` but still restarts `postgres`, their dependency.
- **Demos on the shared stack can change what an eval expects.** A ticket someone files from a scenario's thread makes the agent link it, rightly, instead of filing, so that UC6 case fails until the ticket is gone. Look at the reply before suspecting the agent.
- Phoenix refuses non-TLD emails such as `x@localhost` for new users (HTTP 500), except its built-in admin.
- `scripts/check` runs `uv sync --frozen`; after `uv add`, commit `uv.lock` with the change.
- pytest exits 5 when a folder has no tests; `scripts/check` treats that as a pass and says so.
