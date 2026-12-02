# Migrations

Numbered SQL files, applied in order by [the runner](../migrations.py) and recorded in `schema_migrations` ([M43](../../../../../../docs/ASSUMPTIONS.md#delivery)). Forward only.

- **Name:** `NNNN_what_it_does.sql`, the next free number. Never renumber or edit an applied file: the runner refuses a changed checksum. Write a new migration instead.
- **One transaction per file,** so a file must not use statements that can't run in one (`CREATE INDEX CONCURRENTLY`). Write those as their own step when one is needed.
- **Each table has one module that writes it** ([M43](../../../../../../docs/ASSUMPTIONS.md#delivery)); say which in a comment at the top.
- **Check it** with `scripts/test-layer db`, and the tables with `scripts/test-layer runs` ([packages/platform/AGENTS.md](../../../../AGENTS.md#verify)).

MS1 added `events`, `runs`, `jobs` and `audit_log`; MS2 added `secrets` ([Data and storage](../../../../../../docs/ARCHITECTURE.md#data-and-storage)).

MS4 added `scenario_objects` (0007), the scenario seed's ledger; R9 dropped it (0008) with the seed.

R10 widened `events.source` from a fixed list to a connector's name (0009).

R15 added `bot_accounts` (0010), the bots whose own accounts the bootstrap made in each tool (D40).
