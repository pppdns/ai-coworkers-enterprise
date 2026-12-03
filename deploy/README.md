# Run the platform against your own tools

This folder runs the platform on its own, against tools your company already runs ([R12](../docs/MILESTONES.md#r12-dev-stack-and-deployment-split)): the app's three roles (bootstrap, api, worker), its Postgres and Arize Phoenix for traces. It starts no tool and holds no development data. The development stack runs this same file with the development seed's tools ([docker-compose.yml](../docker-compose.yml), [dev/](../dev/seed/README.md)).

**Early.** Tested only against the development seed's tools, on macOS with Docker Desktop (`scripts/test-layer deploy`), not yet against a company's own tools. There's no published image yet: Compose builds it from this repo ([R18](../docs/MILESTONES.md#r18-first-public-release)).

## What you need

- Docker with Compose 2.24 or newer, and this repo.
- An LLM key: a Vercel AI Gateway key, or an Anthropic key ([D20](../docs/ASSUMPTIONS.md#decided)). Company data goes to the model provider ([D22](../docs/ASSUMPTIONS.md#decided)).
- One chat tool and any of the git, tickets and docs tools the platform has a connector for, each with an admin login for the first start. What each needs: [Mattermost](../docs/connectors/mattermost.md), [Gitea](../docs/connectors/gitea.md), [Redmine](../docs/connectors/redmine.md), [BookStack](../docs/connectors/bookstack.md).
- A URL where your chat tool's server reaches this stack's API, for the approval buttons.

## Start it

```sh
cd deploy
cp env.example .env                       # the secrets: passwords, the LLM key, the tools' admin logins
cp coworkers.env.example coworkers.env    # the settings: which tools, their URLs, the shared accounts
# fill both in
docker compose up -d --build
docker compose logs platform-bootstrap    # what the setup made in each tool
docker compose run --rm --no-deps platform-worker agents   # which agents are on, and why not
```

- **Two files** (decided 2026-12-01): `coworkers.env` holds the settings every app role reads. `.env` holds the secrets, and Compose hands each one only to the service that needs it: the LLM key to the worker, the tools' admin logins to the bootstrap. Keep both out of git.
- **On every start,** `platform-init` creates the platform's database, its roles and the generated keys, then the bootstrap applies migrations, gets Phoenix's API key, and sets each enabled connector up ([M41](../docs/ASSUMPTIONS.md#delivery)). Each part only creates what's missing. A connector whose setup fails is logged and stays off, and the rest start without it.
- **After the first start,** the platform's credentials are in its encrypted secrets store ([M12](../docs/ASSUMPTIONS.md#identity-and-policy)). Remove the tools' admin logins from `.env` and run `docker compose up -d` again. The bootstrap keeps credentials that still work.
- **Put the admin logins back** when the bootstrap needs them again: for a new agent's chat bot after an upgrade, or when a stored credential stops working (a revoked token, a lost `platform-secrets` volume). Its log says which.

## Reach it

- **API:** `PLATFORM_API_BIND` (default `127.0.0.1:8090`). It serves `/healthz` and the approval callback, `POST /mattermost/actions`. Your chat server must reach that callback at `COWORKERS_MATTERMOST__ACTIONS_URL`: put the API behind your reverse proxy, or bind it where the chat server can reach it.
- **Traces:** Phoenix at `PHOENIX_BIND` (default `127.0.0.1:6006`), signed in as `admin@localhost` with `PHOENIX_ADMIN_PASSWORD`. Secrets are redacted from traces ([D13](../docs/ASSUMPTIONS.md#decided)).
- **Platform admins,** who may read any run's data, are the chat logins in `COWORKERS_PLATFORM_ADMINS` ([M13](../docs/ASSUMPTIONS.md#identity-and-policy)).
- **The web console,** for platform admins only, at `/console` on the API ([D41](../docs/ASSUMPTIONS.md#decided)): set `COWORKERS_CONSOLE_URL` to the API's address as browsers reach it, such as `https://coworkers.example.com`, behind your HTTPS proxy (the session cookie is `Secure` on https). People sign in through the chat tool: the bootstrap registers the console there, an OAuth app in Mattermost ([guide](../docs/connectors/mattermost.md#what-the-bootstrap-creates-or-changes)), so the admin login is needed on the first start with it. It shows every run, what a waiting run waits on and each run's audit log, and the agents, connectors and policy, read-only, with no credential; opening a run that isn't yours is in that run's audit log. `platform-init` makes the key that signs its sessions; deleting the `platform-secrets` volume signs everyone out.

## Teams

The built-in agents belong to teams: `help-bot` to `it` (company-wide), `triage-bot` to `eng-billing`, `deal-bot` to `sales` ([agents/](../agents/README.md)). A team's members get its agent's member-only grants.
- **From a tool** (recommended): `COWORKERS_DIRECTORY=redmine`. A person's teams are their Redmine groups, read on every job; a group's name must be the team's id ([D33](../docs/ASSUMPTIONS.md#decided)).
- **From a file:** mount a team file in the format of [dev/team-file.yaml](../dev/team-file.yaml) and name it in `COWORKERS_TEAM_FILE`. Add the mount in a `compose.override.yaml` next to `compose.yaml`, which Compose reads too (git ignores it).
- **Neither:** nobody is in a team, so only rules for anyone apply. It fails closed, and the api and worker log it.

## Schedules

Agents can also run on a schedule, such as a team's standup digest ([F41](../docs/FUTURE_WORK.md#f41-scheduled-work), [R15](../docs/MILESTONES.md#r15-scheduled-work)). A scheduled run has no requester: it acts as its agent's bot's own account in each tool ([D40](../docs/ASSUMPTIONS.md#decided)), so it needs one.
- **The bots' accounts:** for each tool the agent reads, name the bot and the tool's groups it may use in `COWORKERS_<NAME>__BOT_GROUPS`, as JSON: `{"standup-it": ["it"]}` ([connector guides](../docs/connectors/README.md)). The bootstrap makes the account and keeps it to those groups on every start. In chat, add the bot to the channel the schedule posts in with `COWORKERS_MATTERMOST__BOT_CHANNELS` if it isn't its team's.
- **Bots that write in BookStack or Wiki.js** need an account there whatever runs them: those tools can't act as the requester, so every write there is the bot's own (R15c). In BookStack, also give each such bot a role you make with only "Access system API" ([BookStack's guide](../docs/connectors/bookstack.md#bots-own-accounts)). Without one, the bot's writes there are refused, and the bootstrap logs a warning.
- **The schedule file:** mount a file in the format of [dev/schedules.yaml](../dev/schedules.yaml) into the worker, as for a team file, and name it in `COWORKERS_SCHEDULE_FILE`. Each schedule names the agent, a cron expression in a time zone, the channel and the request.
- **When they fire:** every worker fires each due slot once; a slot more than `COWORKERS_SCHEDULE_GRACE_MINUTES` (60) late, because no worker was up, is skipped. `COWORKERS_SCHEDULES_ENABLED=false` stops them firing on their own.
- **By hand:** `docker compose exec platform-worker coworkers-platform schedules list`, and `schedules fire <name> [--at <time>]` for one slot, now or past (a future one is refused: it would take that slot's place). Firing a slot again does nothing. A schedule whose bot isn't in its channel is skipped with a warning.

## Upgrade, back up, reset

- **Upgrade:** `git pull`, then `docker compose up -d --build`. The bootstrap applies new migrations. Runs waiting for an approval resume after the restart ([M14](../docs/ASSUMPTIONS.md#execution)).
- **What the volumes hold:**
  - `pgdata`: runs, the audit log, the job queue, the encrypted secrets store and Phoenix's traces.
  - `platform-secrets`: the app's keys. Losing `secrets_key` makes the stored credentials unreadable; the bootstrap then needs the admin logins to make new ones.
  - `phoenix-secrets`: Phoenix's keys.

  Back them up together.
- **Reset:** `docker compose down -v` deletes all of it: every run, the audit log, the credentials. Tokens the platform made in your tools stay there until you revoke them.

## Known limits

- **Team ids come from the development seed.** The built-in agents' team ids and `help-bot`'s Redmine project names (its instructions) are the development seed's, so your directory's groups must use the same ids. Agents are built in and changed in code ([D29](../docs/ASSUMPTIONS.md#decided)).
- **Tokens pile up.** The bootstrap never revokes a token it replaces.
- **One shared admin account per tool** acts for everyone ([S12](../docs/ASSUMPTIONS.md#simplifications), [S4](../docs/ASSUMPTIONS.md#simplifications)). Its credential is the most valuable secret here.
