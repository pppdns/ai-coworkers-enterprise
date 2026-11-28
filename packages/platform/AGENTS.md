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

**Live checks** (the running `takehome` stack; the details land with the Compose services, below).

**Pitfalls**
- `scripts/check` runs `uv sync --frozen`; after `uv add`, commit `uv.lock` with the change.
- pytest exits 5 when a folder has no tests; `scripts/check` treats that as a pass and says so.
