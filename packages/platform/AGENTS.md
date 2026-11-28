# Core package: `foo-platform`

Instructions for coding agents working on the core app. The repo-wide rules are in the [root AGENTS.md](../../AGENTS.md); the design is in [docs/ARCHITECTURE.md](../../docs/ARCHITECTURE.md).

## Layout

One package, import name `foo_platform`, code in `src/` ([M43](../../docs/ASSUMPTIONS.md#delivery)). One subpackage per component, in layers; imports only go down, and a module's public API is what its `__init__.py` exports.

| Module | Layer | Does | Since |
|---|---|---|---|
| `cli` | 1 | The `foo-platform` command: `api`, `worker`, `bootstrap`, `migrate`, `trace-check`. Sets up logging, then the redactor, then tracing, in that order. Holds the MS0 worker, which only idles with a heartbeat; MS1 moves job handling to `runs` | MS0 |
| `api` | 1 | FastAPI app. MS0: `GET /healthz` (200 when the database answers, else 503) | MS0 |
| `bootstrap` | 1 | One-shot first-start setup that only creates what's missing ([M41](../../docs/ASSUMPTIONS.md#delivery)). MS0 parts: apply migrations; create the app's Phoenix system API key with the admin secret, or replace a key Phoenix rejects | MS0 |
| `db` | 6 | Connection pool (psycopg 3) and the migration runner; SQL files in `db/migrations/` | MS0 |
| `telemetry` | 6 | JSON logs, OpenTelemetry to Phoenix, and the redactor both go through ([D13](../../docs/ASSUMPTIONS.md#decided)) | MS0 |
| `settings` | 6 | `FOO_*` environment variables and the secret files in the mounted volumes | MS0 |

The other modules in M43 are created by their milestones. The layers contract is in the root [pyproject.toml](../../pyproject.toml) (`[tool.importlinter]`): a module that doesn't exist yet is written `(name)`, and `exhaustive = true` fails any module not listed. **When you create a module,** remove its parentheses there and add it to this table.

## Rules for this package

- **Pin exact versions** with `uv add --package foo-platform --bounds exact <pkg>`. The workspace only takes releases at least 7 days old (`exclude-newer`). Re-copy the `building-pydantic-ai-agents` skill when the Pydantic AI pin changes ([.agents/AGENTS.md](../../.agents/AGENTS.md#copied-third-party-skills)).
- **Secrets never reach a log or span unmasked.** Log with `logging` and `extra=`; the JSON formatter redacts. Spans reach the exporter only through `RedactingSpanExporter`. Register every secret the process loads (`telemetry.register_secrets`), the way `Settings.secret_values()` does. Use `SecretStr` for secret settings.
- **Secrets come from files the stack writes,** not from `.env`: `FOO_SECRETS_DIR` (volume `platform-secrets`) and, for the bootstrap only, `FOO_PHOENIX_SECRETS_DIR` (volume `phoenix-secrets`). The api and worker never mount the Phoenix admin secret.
- **Migrations are forward only.** Never edit an applied file; the runner refuses a changed checksum. Rules: [db/migrations/README.md](src/foo_platform/db/migrations/README.md).
- **Tests mirror the modules:** `tests/<module>/`. Fakes shared by several modules go in `tests/fakes/` (none yet).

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
```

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

**Pitfalls**
- `up` from a worktree recreates `postgres` and `wiki-db` when another checkout created them: their bind mounts are relative paths. It's a one-second restart with the data kept, but it interrupts every session; see [LEARNINGS](../../.agents/LEARNINGS.md#up-from-another-checkout-recreates-postgres-and-wiki-db). To touch only the platform, name its services: `up -d --wait platform-init phoenix platform-bootstrap platform-api platform-worker`.
- Phoenix refuses non-TLD emails such as `x@localhost` for new users (HTTP 500), except its built-in admin.
- `scripts/check` runs `uv sync --frozen`; after `uv add`, commit `uv.lock` with the change.
- pytest exits 5 when a folder has no tests; `scripts/check` treats that as a pass and says so.
