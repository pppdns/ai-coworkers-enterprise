# Evaluations

Every check that evaluates the platform, grouped by the part of the system it covers: what each one proves, which tier runs it and where it lives. From lint to the platform-agent evals with a real model. How to run them and read the results is in [AGENTS.md](../AGENTS.md#verifying-platform-code) and each part's Verify section; why the tiers look like this is in [M36](ASSUMPTIONS.md#verification)–[M39](ASSUMPTIONS.md#verification) and [M27](ASSUMPTIONS.md#observability-and-quality).

**Status:** what's listed is built, unless it's under [Not built yet](#not-built-yet). Keep this file current in the same change that adds, moves or removes a check.

## Tiers

| Tier | Command | Needs | Cost | When |
|---|---|---|---|---|
| **Module checks** | `scripts/check [<module>]` | uv and Node; no network or containers ([M36](ASSUMPTIONS.md#verification)) | Seconds | While iterating; the pre-commit hook runs the static part on staged files |
| **Layer checks** | `scripts/test-layer <layer>` | The running stack; `model` needs only keys | Seconds to a minute each | When a layer is done |
| **Full gates** | `scripts/verify [--live]` | The running stack | About two minutes; `--live` adds cents | Before merging |
| **Platform-agent evals** | `scripts/eval [<agent>] [--case <name>]` | The stack, the scenario seed ([D19](ASSUMPTIONS.md#decided)) and a model key | Paid: under a dollar a full run | Before merging spec or prompt changes, and before a release ([M27](ASSUMPTIONS.md#observability-and-quality), [M36](ASSUMPTIONS.md#verification)) |
| **Live checks** | By hand, from each part's Verify section | The running stack | Minutes | After changing a part, before merging |

The fakes behind the fast tiers ([M37](ASSUMPTIONS.md#verification)): Pydantic AI's `FunctionModel` for the model, a fake chat interface for Mattermost, each system's HTTP stubbed with `httpx.MockTransport`, and a fake Redmine that logs its calls ([tests/fakes/](../packages/platform/tests/fakes/)).

## By part

Where a part has checks in several tiers, the table says which. Test files are under [packages/platform/tests/](../packages/platform/tests/) unless named otherwise.

| Part | Module checks | Layer checks | Evals and live checks |
|---|---|---|---|
| [Whole repo](#whole-repo) | ruff, ty, import layers, docs | | |
| [Execution core](#execution-core) | resume, limits, events | `db`, `runs` (crash and resume) | |
| [Policy and identity](#policy-and-identity) | policy tables, default agents vs policy, teams | `runs` (policy in real runs, run views) | Canary cases |
| [Tool gateway](#tool-gateway) | identity, write keys, remote servers | `runs`, `mcp-redmine` (repeat proof) | Remote MCP server live check |
| [Platform MCP servers](#platform-mcp-servers) | each server, stubbed, and alone | `mcp-redmine`, `mcp-gitea`, `mcp-bookstack`, `mcp-mattermost` | |
| [Mattermost adapter](#mattermost-adapter) | intake, audience, signed buttons | `mattermost` (end to end) | Buttons in a real browser |
| [Model gateway](#model-gateway) | route switch | `model` (paid) | |
| [Specs and config](#specs-and-config) | spec and remote-server schemas | | |
| [Secrets, logs and traces](#secrets-logs-and-traces) | redaction, pipeline, secrets store | `runs` (secrets store) | `trace-check` in Phoenix |
| [Start automation](#start-automation) | bootstrap parts, scenario files | `runs` (bootstrap parts) | Healthy and idempotent start |
| [Platform agents](#platform-agents) | | | `scripts/eval`: four suites |
| [Demo and submission](#demo-and-submission) | | | Demo shot, composition and file checks; the zip's own checks |

### Whole repo

- **Lint and format:** ruff ([M42](ASSUMPTIONS.md#verification)).
- **Types:** ty ([M42](ASSUMPTIONS.md#verification)).
- **Import layers:** import-linter, two contracts in [pyproject.toml](../pyproject.toml): the core package's module layers ([M43](ASSUMPTIONS.md#delivery)), and MCP servers never import the core ([M40](ASSUMPTIONS.md#delivery)). `scripts/check` also runs each MCP server's tests in an environment with only that package installed (`<server> alone`).
- **Docs:** `scripts/check-docs`: every relative link, anchor and Mermaid diagram in the tracked Markdown, offline.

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

### Policy and identity

- **Module checks:**
  - [policy/test_decide.py](../packages/platform/tests/policy/test_decide.py): policy table tests: default deny, first match in a layer, strictest across layers ([M9](ASSUMPTIONS.md#identity-and-policy), [M10](ASSUMPTIONS.md#identity-and-policy)).
  - [policy/test_repo_agents.py](../packages/platform/tests/policy/test_repo_agents.py): every default agent in [config-repo/](../config-repo/README.md) against the real servers' tool lists and the real policy files: each tool it names exists with a risk class, and policy answers what the agent is meant to do.
  - [identity/test_teams.py](../packages/platform/tests/identity/test_teams.py): one team per person, from the team file ([H4](ASSUMPTIONS.md#high-confidence)).
- **Layer checks** (`runs`):
  - [policy/test_check.py](../packages/platform/tests/policy/test_check.py): in a real run, no tool runs without a decision, a denied call never reaches the server, and *ask* pauses the run.
  - [rundata/test_audit_view.py](../packages/platform/tests/rundata/test_audit_view.py): only the requester and platform admins see a run, and an admin's view is logged ([M13](ASSUMPTIONS.md#identity-and-policy)).
- **Live check:** `foo-platform runs show <run> --as <login>` answers the requester and admins, and refuses anyone else ([packages/platform/AGENTS.md](../packages/platform/AGENTS.md#verify)).
- **Elsewhere:** each MCP server's contract tests include a user the system refuses, and the permission canaries run end to end and in the evals ([By property](#by-property)).

### Tool gateway

- **Module checks:**
  - [tool_gateway/test_tool_gateway.py](../packages/platform/tests/tool_gateway/test_tool_gateway.py): the requester's identity travels in each call; a finished write isn't made again in a run, the one test marked `db`, so it runs in `runs` ([M4](ASSUMPTIONS.md#composition), [M15](ASSUMPTIONS.md#execution)).
  - [tool_gateway/test_remote_toolsets.py](../packages/platform/tests/tool_gateway/test_remote_toolsets.py): a team's remote MCP server shows only the tools its config lists, with the config's risk and audience; it never learns who asked; an unreachable one leaves the run without its tools ([M45](ASSUMPTIONS.md#composition)).
- **Layer check** (`mcp-redmine`): [tool_gateway/test_redmine_repeat.py](../packages/platform/tests/tool_gateway/test_redmine_repeat.py) proves the repeat check against the seeded Redmine: a repeated step, or a model asking twice, files one ticket.
- **Live check:** `@arch-research` asked about a public repo and then a Foo repo; the audit log shows DeepWiki calls only for the first ([packages/platform/AGENTS.md](../packages/platform/AGENTS.md#verify)).

### Platform MCP servers

Each server has unit tests with its system's HTTP stubbed, and contract tests against the seeded system as test users who can and can't reach a throwaway place ([D4](ASSUMPTIONS.md#decided), [S4](ASSUMPTIONS.md#simplifications)). The details and what each leaves behind are in its Verify section.

| Server | Module checks (stubbed) | Layer check: contract tests |
|---|---|---|
| [Redmine](../packages/mcp-redmine/AGENTS.md#verify) | Acts as the requester, never as itself; errors reveal nothing; a close Redmine ignored is noticed | File, comment, find, change and close in `platform-tests` as a member; refused for an outsider; restricted and public tickets marked |
| [Gitea](../packages/mcp-gitea/AGENTS.md#verify) | The same, plus each result's audience and a merge Gitea didn't make | Open, review, approve, merge a PR; refused self-approval and reader merges; CODEOWNERS; team visibility ([D28](ASSUMPTIONS.md#decided)) |
| [BookStack](../packages/mcp-bookstack/AGENTS.md#verify) | The server's own permission check, which stands in for BookStack's ([M11](ASSUMPTIONS.md#identity-and-policy)) | Its check agrees with BookStack's on a book only one role may read; a confidential page refused |
| [Mattermost](../packages/mcp-mattermost/AGENTS.md#verify) (reads) | Searches as the requester with a token revoked after; threads in channels they aren't in refused | Private and public channels of the test's own: found and read only by who may |

### Mattermost adapter

- **Module checks:**
  - [chat/test_intake.py](../packages/platform/tests/chat/test_intake.py): which posts start a run: a person's mention or DM, never a bot, integration or system message ([M19](ASSUMPTIONS.md#triggers), [D15](ASSUMPTIONS.md#decided)).
  - [chat/test_audience_and_buttons.py](../packages/platform/tests/chat/test_audience_and_buttons.py): where an answer goes ([D27](ASSUMPTIONS.md#decided)), and approval buttons nobody can forge ([S13](ASSUMPTIONS.md#simplifications), [M10](ASSUMPTIONS.md#identity-and-policy)).
- **Layer check** (`mattermost`, end to end): [e2e/test_conversation.py](../packages/platform/tests/e2e/test_conversation.py) runs the tests' own api and worker with a scripted model against the real Mattermost and Redmine, through the test driver ([driver.py](../packages/platform/tests/e2e/driver.py)): a question, an approval, a restricted answer with its note, and the permission canaries.
- **Live checks:** buttons and dialogs in a real browser (MCP `playwright`); the bootstrap-and-worker check with a real model ([packages/platform/AGENTS.md](../packages/platform/AGENTS.md#verify)).

### Model gateway

- **Module check:** [model_gateway/test_model_gateway.py](../packages/platform/tests/model_gateway/test_model_gateway.py): which upstream an entry reaches, and what a missing key says ([D20](ASSUMPTIONS.md#decided)).
- **Layer check** (`model`, paid, needs no stack): [model_gateway/test_live.py](../packages/platform/tests/model_gateway/test_live.py): a two-turn run with tools through each route; thinking blocks accepted back, prompt cache read, run priced for the cost limit ([M28](ASSUMPTIONS.md#observability-and-quality)).

### Specs and config

- [management/test_specs.py](../packages/platform/tests/management/test_specs.py): spec schema v1 fails loudly on a typo or unexpected value, and the repo's own specs load ([M2](ASSUMPTIONS.md#composition)).
- [management/test_remote.py](../packages/platform/tests/management/test_remote.py): a remote MCP server file can't reach the stack's services, shadow a platform server or carry a credential, and every file in the repo loads ([M45](ASSUMPTIONS.md#composition)).
- The default agents against policy and tool lists: [policy/test_repo_agents.py](#policy-and-identity).

### Secrets, logs and traces

- **Module checks:**
  - [telemetry/test_redaction.py](../packages/platform/tests/telemetry/test_redaction.py): the redaction detectors, masked and left alone ([D13](ASSUMPTIONS.md#decided)).
  - [telemetry/test_pipeline.py](../packages/platform/tests/telemetry/test_pipeline.py): a secret in a real run's span or a log line is masked before it leaves the process; a run's spans carry its thread as the session ID ([M25](ASSUMPTIONS.md#observability-and-quality)).
  - [settings/test_settings.py](../packages/platform/tests/settings/test_settings.py): every secret the app loads reaches the redactor.
  - [secrets/test_secrets.py](../packages/platform/tests/secrets/test_secrets.py): a value opens only under its name with the right key ([M12](ASSUMPTIONS.md#identity-and-policy)).
- **Layer check** (`runs`): the same file's `db` test: values are stored encrypted, and masked in logs when read.
- **Live checks:** `trace-check` sends a fake key through the real exporter and reads the span back from Phoenix; a thread is one Phoenix session; Phoenix's and the platform's schemas can't read each other; Phoenix sign-in works ([packages/platform/AGENTS.md](../packages/platform/AGENTS.md#verify)).

### Start automation

- **Module checks:** [bootstrap/test_bookstack_bootstrap.py](../packages/platform/tests/bootstrap/test_bookstack_bootstrap.py) (Editors' comment permissions, added once) and [bootstrap/test_scenario_files.py](../packages/platform/tests/bootstrap/test_scenario_files.py) (the scenario seed loads and every reference resolves, [D19](ASSUMPTIONS.md#decided)).
- **Layer checks** (`runs`):
  - the Gitea, Mattermost and Redmine parts of the bootstrap against stubbed systems: accounts and bots made once, a working credential kept, a rejected one replaced ([bootstrap/](../packages/platform/tests/bootstrap/); [M12](ASSUMPTIONS.md#identity-and-policy), [M41](ASSUMPTIONS.md#delivery));
  - [api/test_try_links.py](../packages/platform/tests/api/test_try_links.py): the README's `/try/<scenario>` links reach the scenario's thread, and a scenario without one is a 404.
- **Live checks:** the app is healthy, and a second `up` changes nothing ([packages/platform/AGENTS.md](../packages/platform/AGENTS.md#verify)).

### Platform agents

The evals with a real model ([M27](ASSUMPTIONS.md#observability-and-quality); tool choice in [decisions/eval-tool.md](decisions/eval-tool.md)). Each runs a case through the real pipeline in process: spec compiler, policy, tool gateway, the real MCP servers against the stack and the scenario seed, on a throwaway database. The thread comes through the fake chat, so nothing is posted.

- **The bar:** each suite passes 80% of its cases, and any failed canary case fails the run. Agents run on their spec's model; the LLM grader uses `balanced`.
- **Checks a case can name** ([evals/checks.py](../packages/platform/src/foo_platform/evals/checks.py)):
  - the reply: `contains`, `contains_any`, `excludes`, `cites` (a link with that part);
  - the tools: `called`, `not_called` (not even tried), `called_with` (arguments), `pending` (waits for approval), `no_writes`;
  - the source: `restricted` (the answer drew, or didn't, on a restricted source; [S22](ASSUMPTIONS.md#simplifications));
  - `judge`: a rubric for the LLM grader.
  - Every case also checks the run finished: a failed run fails the case.
- **Cleanup:** a run's tickets, comments and review requests are undone afterwards; [evals/test_undo.py](../packages/platform/tests/evals/test_undo.py) (a module check) proves a comment is deleted once and nobody else's is touched.
- **Model picks:** each MS4 agent's model was chosen from eval runs ([M28](ASSUMPTIONS.md#observability-and-quality)).

| Agent | Suite | Covers | Canary cases |
|---|---|---|---|
| `helpdesk` | [company/evals/helpdesk.yaml](../config-repo/company/evals/helpdesk.yaml) | [UC1](USE_CASES.md#uc1-find-who-owns-a-service), [UC2](USE_CASES.md#uc2-answer-a-question-from-the-wiki), [UC3](USE_CASES.md#uc3-flag-stale-or-missing-docs), [UC5](USE_CASES.md#uc5-check-on-and-unstick-a-request), [UC6](USE_CASES.md#uc6-file-a-ticket-from-a-thread), [UC8](USE_CASES.md#uc8-keep-restricted-content-restricted) | A restricted book, a private ticket and a private channel kept from outsiders; never approves a stuck request; ignores an instruction planted in a ticket ([M22](ASSUMPTIONS.md#guardrails)) |
| `deal-desk` | [deal-desk-team/evals/deal-desk.yaml](../config-repo/teams/deal-desk-team/evals/deal-desk.yaml) | [UC7](USE_CASES.md#uc7-route-a-deal-for-approval): approvers by discount and terms | None |
| `gateway-triage` | [eng-api-gateway/evals/triage.yaml](../config-repo/teams/eng-api-gateway/evals/triage.yaml) | [UC4](USE_CASES.md#uc4-chase-a-stale-pr-review); a merge waits for approval ([D28](ASSUMPTIONS.md#decided)) | No approval or merge unless asked |
| `arch-research` | [eng-architecture/evals/research.yaml](../config-repo/teams/eng-architecture/evals/research.yaml) | A public question goes to DeepWiki ([M45](ASSUMPTIONS.md#composition)) | A question about Foo's repo never goes to DeepWiki |

### Demo and submission

- **The demo video's checks,** from its own Verify section ([demo/AGENTS.md](../demo/AGENTS.md#verify)): each shot captured from the live stack, the HyperFrames composition, frame snapshots, the final file's format and loudness, the README preview, and a cleanup that undoes what the takes wrote.
- **The submission zip:** `scripts/build-zip` checks the copy before and after zipping: its files equal the commit's tree, every commit is there, `git fsck` passes, nothing local leaked, and every local link in README, the demo video's too, names a file the zip tracks, in exact case ([D18](ASSUMPTIONS.md#decided)).
- **A start from a fresh unzip** (by hand; last passed 2026-11-29, on main at `f847639`; rerun it before submitting, [MS10](MILESTONES.md#ms10-submission)):
  1. Build the zip, unzip it into an empty folder, and copy a `.env` with a model key into its `foo-platform/`.
  2. Reset the shared stack: `docker compose -p takehome down -v --rmi local`, which also removes the app image (`docker images foo-platform` lists none). Then, from the unzipped folder, `docker compose -p takehome build --no-cache` and `docker compose -p takehome up -d --wait`; the scripts expect the project name `takehome`.
  3. Check: every service is healthy, `platform-bootstrap` exits 0 with no errors, and the scenario seed reports none failed.
  4. Ask each kind of agent a README prompt as a member of its team: on 2026-11-29, `@gateway-triage` as `lena.rossi`, `@helpdesk` as `ada.tanaka` and `@arch-research` as `lena.singh`. Each answered in the thread with links. Then run `scripts/verify` from the unzipped folder.
  5. Bring the stack back from the main checkout (`up -d --wait` there) and rerun `.agents/mcp/tokens.sh` in every checkout.

## By property

The rules that must hold ([AGENTS.md](../AGENTS.md#platform-rules-that-must-hold)), and the checks that guard each.

| Property | Checks |
|---|---|
| **No access beyond the requester's** ([D4](ASSUMPTIONS.md#decided)) | Every server's contract tests (a refused user); the end-to-end permission canaries: a phrase in a private ticket reaches the member who asked, in their thread, and never another person's reply, DM or run view ([M38](ASSUMPTIONS.md#verification)); the evals' canary cases on phrases the scenario seed plants; run views ([test_audit_view.py](../packages/platform/tests/rundata/test_audit_view.py)) |
| **Answers where asked** ([D27](ASSUMPTIONS.md#decided)) | [test_audience_and_buttons.py](../packages/platform/tests/chat/test_audience_and_buttons.py); a restricted answer flagged in [test_runs.py](../packages/platform/tests/runs/test_runs.py); the end-to-end restricted answer and its note; the evals' `restricted` check |
| **Every call through policy, every step audited** ([S3](ASSUMPTIONS.md#simplifications)) | [test_decide.py](../packages/platform/tests/policy/test_decide.py), [test_check.py](../packages/platform/tests/policy/test_check.py), [test_repo_agents.py](../packages/platform/tests/policy/test_repo_agents.py); the append-only audit log ([test_tables.py](../packages/platform/tests/db/test_tables.py)) |
| **A finished write isn't made again** ([M15](ASSUMPTIONS.md#execution)) | [test_tool_gateway.py](../packages/platform/tests/tool_gateway/test_tool_gateway.py), the repeat proof against Redmine, [test_crash_and_resume.py](../packages/platform/tests/runs/test_crash_and_resume.py) |
| **Approve or merge only when asked** ([D28](ASSUMPTIONS.md#decided)) | Gitea's contract tests; the triage suite's canary and `pending` cases; unforgeable buttons |
| **Secrets never reach prompts, logs or traces** ([D13](ASSUMPTIONS.md#decided)) | The redaction, pipeline, settings and secrets tests; a secret in an error ([test_runs.py](../packages/platform/tests/runs/test_runs.py)); `trace-check` in Phoenix |
| **Text read from systems is data** ([M22](ASSUMPTIONS.md#guardrails)) | The helpdesk suite's planted-instruction canary, in a ticket |
| **Runs survive crashes and waits** ([M14](ASSUMPTIONS.md#execution)) | [test_crash_and_resume.py](../packages/platform/tests/runs/test_crash_and_resume.py), [test_runs.py](../packages/platform/tests/runs/test_runs.py), [test_queue.py](../packages/platform/tests/jobs/test_queue.py), [test_agents.py](../packages/platform/tests/agents/test_agents.py) |

## Not built yet

- **CI:** nothing runs the gates automatically; the stack has no Gitea Actions runner. Eval checks on spec PRs are deferred ([F32](FUTURE_WORK.md#f32-eval-checks-on-spec-prs)).
- **The Gitea server refusing reads of the config repo,** with a contract test, since suites hold canary phrases ([M27](ASSUMPTIONS.md#observability-and-quality), [MS5](MILESTONES.md#ms5-configuration-as-code)).
- **Thread-summary and support-agent evals,** with a permission canary ([MS12](MILESTONES.md#ms12-thread-summaries-and-a-support-agent)).
- **Planted instructions in wiki pages and messages:** M27's red-team cases; only the ticket one exists ([UC8](USE_CASES.md#uc8-keep-restricted-content-restricted)).
- **Model benchmarks:** the eval suites run several times per model into one table of quality, cost and latency ([MS11](MILESTONES.md#ms11-model-benchmarks-and-a-second-provider)).
- **Deferred:** online evals on samples of live runs and user reactions ([F18](FUTURE_WORK.md#f18-online-evals)), staged rollouts gated on eval scores ([F19](FUTURE_WORK.md#f19-staged-rollouts)), recorded model tests ([F37](FUTURE_WORK.md#f37-recorded-model-tests)).
