# Core package: `foo-platform`

Instructions for coding agents working on the core app. The repo-wide rules are in the [root AGENTS.md](../../AGENTS.md); the design is in [docs/ARCHITECTURE.md](../../docs/ARCHITECTURE.md).

## Layout

One package, import name `foo_platform`, code in `src/` ([M43](../../docs/ASSUMPTIONS.md#delivery)). One subpackage per component, in layers; imports only go down, and a module's public API is what its `__init__.py` exports.

| Module | Layer | Does | Since |
|---|---|---|---|
| `cli` | 1 | The `foo-platform` command: `api`, `worker`, `bootstrap`, `migrate`, `trace-check`. Sets up logging, then the redactor, then tracing, in that order. `worker` wires `runs` with no model provider (MS3), no MCP server (MS2) and the fake chat, so a run it picks up fails with a clear reason | MS0 |
| `api` | 1 | FastAPI app. MS0: `GET /healthz` (200 when the database answers, else 503) | MS0 |
| `bootstrap` | 1 | One-shot first-start setup that only creates what's missing ([M41](../../docs/ASSUMPTIONS.md#delivery)). MS0 parts: apply migrations; create the app's Phoenix system API key with the admin secret, or replace a key Phoenix rejects | MS0 |
| `runs` | 2 | Intake (`submit`: an event and its run or answer, in one transaction), `execute` (one job: continue from the saved conversation, pause, finish or fail), the worker (cap, leases, `LISTEN foo_jobs`), and the `runs` table. Approvals and late results share one wait: answers collect on the run row until every pending call has one ([M14](../../docs/ASSUMPTIONS.md#execution)). A worker settles a run only while it holds the job's lease, checked in the settling transaction | MS1 |
| `agents` | 3 | `build`: a spec into a Pydantic AI agent, with the checks in one fixed order, outermost first: the outer slot (tracing; MS2's policy), audit, repeat check, `SaveState`. Run limits ([M17](../../docs/ASSUMPTIONS.md#execution)) | MS1 |
| `tool_gateway` | 4 | MCP toolsets per spec, the requester and run in each call's `_meta`, and `RepeatCheck`: no risk class → refused; a write already logged in this run → the logged result ([M15](../../docs/ASSUMPTIONS.md#execution)) | MS1 |
| `model_gateway` | 4 | Resolves a spec's `model` through the model list. No provider until MS3; tests pass `FunctionModel` | MS1 |
| `chat` | 4 | The chat interface and `FakeChat`, which records and logs posts | MS1 |
| `identity` | 5 | `Principal` only; team lookup is MS2 | MS1 |
| `events` | 5 | Event envelope v1 ([M19](../../docs/ASSUMPTIONS.md#triggers)); `accept` drops a duplicate `dedup_key` | MS1 |
| `jobs` | 5 | The queue: `claim` (oldest first, `SKIP LOCKED`, expired leases), `renew`, `finish`, `retry_later`, `fail` | MS1 |
| `audit` | 5 | `record`, `find_write`, `for_run` (the one query module) for `audit_log`; bodies redacted; `AuditCapability` logs model calls | MS1 |
| `management` | 5 | Spec schema v1 and `load_spec` from `config-repo/` ([M2](../../docs/ASSUMPTIONS.md#composition)) | MS1 |
| `db` | 6 | Connection pool (psycopg 3) and the migration runner; SQL files in `db/migrations/` | MS0 |
| `telemetry` | 6 | JSON logs, OpenTelemetry to Phoenix, and the redactor both go through ([D13](../../docs/ASSUMPTIONS.md#decided)) | MS0 |
| `settings` | 6 | `FOO_*` environment variables and the secret files in the mounted volumes | MS0 |

The other modules in M43 are created by their milestones. The layers contract is in the root [pyproject.toml](../../pyproject.toml) (`[tool.importlinter]`): a module that doesn't exist yet is written `(name)`, and `exhaustive = true` fails any module not listed. **When you create a module,** remove its parentheses there and add it to this table.

## Rules for this package

- **Pin exact versions** with `uv add --package foo-platform --bounds exact <pkg>`. The workspace only takes releases at least 7 days old (`exclude-newer`). Re-copy the `building-pydantic-ai-agents` skill when the Pydantic AI pin changes ([.agents/AGENTS.md](../../.agents/AGENTS.md#copied-third-party-skills)).
- **Secrets never reach a log or span unmasked.** Log with `logging` and `extra=`; the JSON formatter redacts. Spans reach the exporter only through `RedactingSpanExporter`. Register every secret the process loads (`telemetry.register_secrets`), the way `Settings.secret_values()` does. Use `SecretStr` for secret settings.
- **Secrets come from files the stack writes,** not from `.env`: `FOO_SECRETS_DIR` (volume `platform-secrets`) and, for the bootstrap only, `FOO_PHOENIX_SECRETS_DIR` (volume `phoenix-secrets`). The api and worker never mount the Phoenix admin secret.
- **Migrations are forward only.** Never edit an applied file; the runner refuses a changed checksum. Rules: [db/migrations/README.md](src/foo_platform/db/migrations/README.md).
- **Tests mirror the modules:** `tests/<module>/`. Fakes shared by several modules go in `tests/fakes/` and are imported as `fakes.*`: the fake Redmine MCP server, rows for tests below `runs`, and the run harness (scripted model, `Gate`, `Harness.drain`).
- **Tests that need Postgres are marked `db`** and take the `db_url` fixture, a throwaway database of their own ([tests/conftest.py](tests/conftest.py)). `scripts/check` skips them; `scripts/test-layer runs` runs them.
- **Waits come from the outer slot.** An MCP server can't raise `ApprovalRequired` or `CallDeferred` across the protocol, so a capability outside the others raises them: MS2's policy check; in tests, `fakes.runtime.Gate`.

## Verify

**Module checks** (seconds, no network or containers; [M36](../../docs/ASSUMPTIONS.md#verification)):

```sh
scripts/check telemetry        # one module: ruff, format, ty, import layers, its tests, docs
scripts/check                  # everything, about 5 s
uv run pytest packages/platform/tests/telemetry -k pipeline   # one test while iterating
```

A pass prints `all checks passed`. A failure prints the failing step's output and `failed: <steps>`.

**Layer checks** (the running stack, under a minute):

```sh
scripts/test-layer db          # migrations on a throwaway database: apply, rerun (nothing), edited file refused
scripts/test-layer runs        # every test marked db, from the host; about 35 s
scripts/test-layer runs -k crash   # narrow it; arguments after the layer go to pytest
```

`runs` starts the dev-only `db-port` forwarder (`127.0.0.1:55432` → `postgres:5432`, Compose profile `dev`) with `--no-deps` if it's down, and stops nothing. Each test copies a migrated template database and drops it after. The crash-and-resume tests ([tests/runs/test_crash_and_resume.py](tests/runs/test_crash_and_resume.py)) start real worker processes (`tests/runs/worker_proc.py`) that `os._exit` at a chosen point; the next process takes the job over when its 1 s lease runs out. A pass prints `layer check passed: runs`.

It runs the app image, so after changing `db/` or a migration, rebuild first: `docker compose -p takehome build platform-api`.

**Live checks** (the running `takehome` stack). Start or update it with `docker compose -p takehome up -d --wait`; add `--build` after a code change. Then:

| Check | Command | Pass |
|---|---|---|
| App healthy | `curl -s localhost:8090/healthz`; `docker compose -p takehome ps` | `{"status":"ok","db":"ok"}`; `platform-api` and `platform-worker` healthy, `platform-init` and `platform-bootstrap` exited 0 |
| Start is idempotent | run `up -d --wait` again; read `docker compose -p takehome logs platform-bootstrap platform-init` | No container recreated except the one-shots; bootstrap says the key on file works; init creates no secret |
| Redaction reaches Phoenix | `docker compose -p takehome run --rm --no-deps platform-api trace-check "key sk-ant-api03-<40 fake chars>"`, then read the span back by its `trace_id_sent` (below) | The attribute shows `[REDACTED:api_key:…]`; the fake value appears nowhere in the span |
| Schemas apart | as `foo_platform`: `select count(*) from phoenix.spans`; as `phoenix`: `select count(*) from public.schema_migrations` | Both `permission denied for schema` |
| Phoenix sign-in | open http://localhost:6006, `admin@localhost` / `Foo-Admin-2026!` | The Projects page, with no forced password change |

Read a span back with the app's own key, inside the network:

```sh
docker compose -p takehome exec -T -e TID=<trace_id_sent> platform-api python -c "
import json, os, urllib.request
key = open('/run/platform-secrets/phoenix_api_key').read().strip()
req = urllib.request.Request('http://phoenix:6006/v1/projects/foo-platform/spans?trace_id=' + os.environ['TID'], headers={'authorization': 'Bearer ' + key})
print(json.dumps(json.load(urllib.request.urlopen(req))['data'][0]['attributes']))"
```

Query the platform's database: `docker compose -p takehome exec -T postgres psql -U mmuser -d foo_platform`. Never print the files in the secrets volumes.

**Live check of the worker without touching the shared app:** build the image under its own tag (`docker build -t foo-platform:check .`), create a throwaway database as `mmuser`, run `docker run --rm --network takehome_default -e FOO_DATABASE_URL=postgresql://foo_platform:platformpass@postgres:5432/<db> foo-platform:check migrate`, then start its `worker` the same way and `submit` an event from the host through `127.0.0.1:55432`. Until MS3, a pass is a run that fails with "no model provider is configured yet", a `run_failed` audit entry, and a `chat post` log line. Drop the database and the image after.

**Pitfalls**
- **Don't apply an unmerged branch's migrations to the shared `foo_platform` database.** They're forward only: once applied, a worktree without those files fails with "its file is gone", and an edited one with "changed after it was applied". Rebuilding `platform-bootstrap` from a branch applies them, so check new migrations on throwaway databases (`test-layer db`, `test-layer runs`, the live check above) until they're on `main`. `docker compose -p takehome build platform-api` from a branch also retags the shared `foo-platform:dev`, and the next `up` without `--build` from any checkout runs it: after `test-layer db`, rebuild it from the main checkout.
- **`cost_limit` needs price data.** Pydantic AI enforces the cost limit only for models it has prices for; with `FunctionModel` it warns `CostNotFoundWarning` and skips it. Check the model list's models when MS3 adds the provider.
- `up` from a worktree recreates `postgres` and `wiki-db` when another checkout created them: their bind mounts are relative paths. It's a one-second restart with the data kept, but it interrupts every session; see [LEARNINGS](../../.agents/LEARNINGS.md#up-from-another-checkout-recreates-postgres-and-wiki-db). To touch only the platform, name its services: `up -d --wait platform-init phoenix platform-bootstrap platform-api platform-worker`.
- Phoenix refuses non-TLD emails such as `x@localhost` for new users (HTTP 500), except its built-in admin.
- `scripts/check` runs `uv sync --frozen`; after `uv add`, commit `uv.lock` with the change.
- pytest exits 5 when a folder has no tests; `scripts/check` treats that as a pass and says so.
