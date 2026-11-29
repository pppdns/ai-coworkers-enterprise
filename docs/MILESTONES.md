# Milestones

The order in which the platform is built. Each milestone extends the earlier ones; none should need an earlier one reworked. Later milestones are still vague on purpose and get detail as the [architecture](ARCHITECTURE.md) is decided. Milestone IDs are `MS0`… (not the `M` IDs in [ASSUMPTIONS.md](ASSUMPTIONS.md)).

How far the take-home build gets depends on [Q1](ASSUMPTIONS.md#q1-what-is-being-evaluated); the target slice is [M33](ASSUMPTIONS.md#delivery). Features beyond the last milestone are in [FUTURE_WORK.md](FUTURE_WORK.md).

## How the order is chosen

- **Foundations first:** anything expensive to retrofit is in place from the start (below).
- **Fakes before real systems:** each milestone is fully testable with the test doubles ([M37](ASSUMPTIONS.md#verification)) before it depends on a real system or model.
- **Decide when needed:** each milestone lists the design questions to settle before starting it. No need to decide earlier than that.
- **Done means verified and documented:** the milestone's checks pass ([D17](ASSUMPTIONS.md#decided)) and the docs are current, as [AGENTS.md](../AGENTS.md#working-on-this-repo) lists, including this file.

## In place from the start

Adding these later would mean rewriting earlier work, so they're part of `MS0` and `MS1` even in their simplest form:

- **A team and a requester on every row of run data,** read through one module that filters by the reader ([M13](ASSUMPTIONS.md#identity-and-policy)).
- **A principal on every run and step:** requester, agent and team ([H8](ASSUMPTIONS.md#high-confidence), [M8](ASSUMPTIONS.md#identity-and-policy)).
- **Every model call through the model gateway, every tool call through the tool gateway,** even while both are fakes ([M4](ASSUMPTIONS.md#composition), [M28](ASSUMPTIONS.md#observability-and-quality)).
- **The audit log as the single record of what happened,** with a versioned schema ([S3](ASSUMPTIONS.md#simplifications)).
- **The platform's checks as capabilities around the agent loop,** with policy outermost ([M32](ASSUMPTIONS.md#delivery)).
- **A key on every write,** so a finished write isn't made again ([M15](ASSUMPTIONS.md#execution)).
- **One versioned event format** for every trigger ([M19](ASSUMPTIONS.md#triggers)).
- **Redaction in the logging and tracing pipeline** ([D13](ASSUMPTIONS.md#decided)).
- **Fast module checks** ([M36](ASSUMPTIONS.md#verification)).

## Overview

```mermaid
flowchart LR
    MS0["MS0 Skeleton"] --> MS1["MS1 Execution core"] --> MS2["MS2 Policy and tool gateway"] --> MS3["MS3 Mattermost"] --> MS4["MS4 Knowledge and use cases"]
    MS4 --> MS5["MS5 Config as code"] --> MS12["MS12 Summaries and a support agent"] --> MS11["MS11 Benchmarks and tuning"] --> MS10["MS10 Submission"]
```

Re-planned with the user on 2026-11-29: the build is close to the task, and reviewers spend minutes on it, so what's left makes the existing platform usable and polished instead of adding new kinds of features. Scheduled work (MS6) and the setup form (MS9) were cut. `MS5` shows how a team sets up an agent; `MS12` adds the use cases a reviewer expects to try first; `MS11` tunes models, prompts and tool descriptions over every suite, so it runs after the new agents exist.

| ID | Milestone | Status |
|---|---|---|
| MS0 | Project skeleton and fast checks | Done |
| MS1 | Execution core | Done |
| MS2 | Policy, identity and the tool gateway | Done |
| MS3 | Mattermost and the first real conversation | Done |
| MS4 | Knowledge and the seed-data use cases | Done |
| MS5 | Configuration as code | In progress: [M45](ASSUMPTIONS.md#composition) built |
| MS6 | Scheduled work | Cut: [F41](FUTURE_WORK.md#f41-scheduled-work) |
| MS7 | Agents working together | Cut: [F29](FUTURE_WORK.md#f29-delegation-and-a-front-door-bot) |
| MS8 | Coding-agent handoff | Cut: [F21](FUTURE_WORK.md#f21-coding-agent-backends) |
| MS9 | Setup form and full gates | Cut: [F42](FUTURE_WORK.md#f42-setup-form); the gates are built ([M39](ASSUMPTIONS.md#verification)) |
| MS12 | Thread summaries and a support agent | Not started |
| MS11 | Model benchmarks and a second provider, with tuning | Not started |
| MS10 | Submission | Started early: the demo video and the zip script |

## MS0. Project skeleton and fast checks

- **Status:** done on 2026-11-29. What exists and how to check it: [packages/platform/AGENTS.md](../packages/platform/AGENTS.md). Also built: the coding-agent tooling that waited for MS0 ([.agents/AGENTS.md](../.agents/AGENTS.md#installed)).
- **Goal:** an empty app that runs in the stack and can be checked in seconds.
- **Scope:** the uv workspace with the core package and the modules MS0 needs ([M40](ASSUMPTIONS.md#delivery), [M43](ASSUMPTIONS.md#delivery)), with Pydantic AI pinned ([M32](ASSUMPTIONS.md#delivery)); one app image with API and worker roles in Docker Compose ([S1](ASSUMPTIONS.md#simplifications)); Postgres migrations; config loading; JSON logs and OpenTelemetry with redaction, sent to Arize Phoenix in Compose ([M25](ASSUMPTIONS.md#observability-and-quality)); the module-check command ([M39](ASSUMPTIONS.md#verification)), with ruff, ty ([M42](ASSUMPTIONS.md#verification)) and import-linter's layer check ([M43](ASSUMPTIONS.md#delivery)); the command also runs the existing `scripts/check-docs`. A one-shot Compose service creates the platform's database and role, and Phoenix's schema and role in it ([M30](ASSUMPTIONS.md#delivery)).
- **Done when:** one command starts the app healthy beside the four systems; module checks run in seconds; a test shows a secret in a log or span is redacted.
- **Decide first:** nothing open. The module layout ([AQ2](ARCHITECTURE.md#open-design-questions)) is answered in [M43](ASSUMPTIONS.md#delivery). Also decided: Python 3.14 ([M40](ASSUMPTIONS.md#delivery)), migrations as SQL files ([M43](ASSUMPTIONS.md#delivery)), where the platform's and Phoenix's data live ([M30](ASSUMPTIONS.md#delivery)), and `scripts/check` as the module-check command ([M39](ASSUMPTIONS.md#verification)). Settled while building: how Phoenix's secrets are made and how people sign in to its UI ([tracing-ui.md](decisions/tracing-ui.md#secrets-and-sign-in)).

## MS1. Execution core

- **Status:** done on 2026-11-29. What exists and how to check it: [packages/platform/AGENTS.md](../packages/platform/AGENTS.md). Built here rather than in MS2: the repeat check ([M15](ASSUMPTIONS.md#execution)), because the crash-and-resume tests need it. Settled while building: the queue's lease, retry and limit values ([Execution model](ARCHITECTURE.md#execution-model)).
- **Goal:** runs that survive crashes and waits, built and tested entirely with fakes.
- **Scope:** events table with a duplicate check; job queue with a cap on runs in parallel ([M18](ASSUMPTIONS.md#execution)); team and requester columns on run data ([M13](ASSUMPTIONS.md#identity-and-policy)); Pydantic AI's agent loop with the scripted fake model and fake tools behind the gateways ([M32](ASSUMPTIONS.md#delivery)); run state saved at each step, with resume after a crash ([M14](ASSUMPTIONS.md#execution)); pausing for an event and resuming; the audit log ([S3](ASSUMPTIONS.md#simplifications)); run limits ([M17](ASSUMPTIONS.md#execution)); a minimal spec loaded from `config-repo/` and compiled for the loop ([M41](ASSUMPTIONS.md#delivery)).
- **Done when:** crash-and-resume tests pass ([M38](ASSUMPTIONS.md#verification)); a run paused for an approval, or for a tool's late result ([D23](ASSUMPTIONS.md#decided)), resumes in a new process; duplicate events are dropped; a run stops at its limits.
- **Decide first:** nothing open. Answered on 2026-11-28: the tables and how state is saved ([M14](ASSUMPTIONS.md#execution), [tables](ARCHITECTURE.md#data-and-storage)), the event format ([M19](ASSUMPTIONS.md#triggers), [fields](ARCHITECTURE.md#events)) and the minimal spec schema ([M2](ASSUMPTIONS.md#composition)).

## MS2. Policy, identity and the tool gateway

- **Status:** done on 2026-11-29. What exists and how to check it: [packages/platform/AGENTS.md](../packages/platform/AGENTS.md) and [packages/mcp-redmine/AGENTS.md](../packages/mcp-redmine/AGENTS.md).
  - **Settled with the user:** platform admins as a settings list ([M13](ASSUMPTIONS.md#identity-and-policy)), and a private `platform-tests` project in the seeded Redmine for the contract tests.
  - **Settled while building:** `foo-agents` is a Redmine admin, and the server refuses calls without a requester ([S12](ASSUMPTIONS.md#simplifications); scheduled runs would change that, [F41](FUTURE_WORK.md#f41-scheduled-work)).
  - **Also built:** `foo-platform runs show` ([M39](ASSUMPTIONS.md#verification)).
  - **Also built:** the coding agents' `redmine` MCP server is now ours, read-only ([.agents/AGENTS.md](../.agents/AGENTS.md#installed)).
- **Goal:** every tool call is checked, runs as the requester, and can't be duplicated.
- **Scope:** principals and team lookup ([H4](ASSUMPTIONS.md#high-confidence)); layered default-deny policy ([M9](ASSUMPTIONS.md#identity-and-policy)); risk classes and approval decisions, using the pause and resume from MS1 ([M10](ASSUMPTIONS.md#identity-and-policy)); secrets store ([M12](ASSUMPTIONS.md#identity-and-policy)); acting as the user ([S4](ASSUMPTIONS.md#simplifications)); no repeated writes within a run, proven against Redmine (the check itself arrived in MS1, [M15](ASSUMPTIONS.md#execution)); the audit view, through the module that filters run data by the reader ([M13](ASSUMPTIONS.md#identity-and-policy)); the first real MCP server, for Redmine, running in-process ([M4](ASSUMPTIONS.md#composition)); the bootstrap's first part, which creates the Redmine credential ([M12](ASSUMPTIONS.md#identity-and-policy)); the team file, generated once from the seed ([H4](ASSUMPTIONS.md#high-confidence)).
- **Done when:** policy table tests pass; contract tests pass for the first MCP server; a write repeated in the same run never creates a second object.
- **Decide first:** nothing open. Answered on 2026-11-28: the policy rule format ([M9](ASSUMPTIONS.md#identity-and-policy)), the team lookup source ([H4](ASSUMPTIONS.md#high-confidence)), the MCP transport and the first MCP server ([M4](ASSUMPTIONS.md#composition)), and where the secrets store's key and MS2's credential come from ([M12](ASSUMPTIONS.md#identity-and-policy)).

## MS3. Mattermost and the first real conversation

- **Status:** done on 2026-11-29. What exists and how to check it: [packages/platform/AGENTS.md](../packages/platform/AGENTS.md).
  - **Settled with the user:** the chat adapter posts everything ([AQ11](ASSUMPTIONS.md#delivery)); one bot per agent, named by a `bot` field in the spec ([AQ10](ASSUMPTIONS.md#high-confidence)); end-to-end tests with a scripted model against the real Mattermost.
  - **Settled while building:** the coarse audience check ([S22](ASSUMPTIONS.md#simplifications)); signed approval buttons ([M10](ASSUMPTIONS.md#identity-and-policy)); message and answer dedup keys that name the agent and the person ([Events](ARCHITECTURE.md#events)); the route switch's names ([D20](ASSUMPTIONS.md#decided)).
  - **Checked live:** D20's Vercel check and M28's list (`scripts/test-layer model`), and a demo through the app image with the real model: a question with a tool call and a follow-up from the thread, and an approval answered in the DM.
  - **Also built:** `scripts/verify` ([M39](ASSUMPTIONS.md#verification)).
  - **Not built here:** slash commands ([H1](ASSUMPTIONS.md#high-confidence)): `/agent help` is MS5's, `/agent runs` is [F43](FUTURE_WORK.md#f43-run-status-in-mattermost).
- **Goal:** a person asks in a thread and gets a correct, permission-safe answer from a real model.
- **Scope:** bot accounts, created by the bootstrap ([M41](ASSUMPTIONS.md#delivery)); WebSocket intake; mentions and DMs; the thread as memory ([M20](ASSUMPTIONS.md#memory-and-knowledge)); reactions and progress ([M35](ASSUMPTIONS.md#triggers)); approval buttons; the audience check and DM fallback ([H8](ASSUMPTIONS.md#high-confidence), [M23](ASSUMPTIONS.md#guardrails)); a real provider behind the model gateway, through Vercel AI Gateway with the per-machine switch to Anthropic ([D20](ASSUMPTIONS.md#decided)); the Mattermost test driver ([M37](ASSUMPTIONS.md#verification)).
- **Done when:** end-to-end tests cover a question, an approval and a DM fallback; the permission canaries pass ([M38](ASSUMPTIONS.md#verification)); a live multi-turn run with tools through Vercel keeps thinking blocks and prompt caching ([D20](ASSUMPTIONS.md#decided)).
- **Decide first:** [AQ10](ARCHITECTURE.md#open-design-questions) bot provisioning, [AQ11](ARCHITECTURE.md#open-design-questions) who posts to Mattermost. The provider and models are answered, with a list of things to check live ([M28](ASSUMPTIONS.md#observability-and-quality)).

## MS4. Knowledge and the seed-data use cases

- **Status:** done on 2026-11-29. What exists and how to check it: [packages/platform/AGENTS.md](../packages/platform/AGENTS.md), the three new servers' `AGENTS.md`, and [scenario-seed/README.md](../scenario-seed/README.md).
  - **Built:** MCP servers for Gitea, BookStack and Mattermost (reads), and Redmine's `update_issue`; company-wide agents ([M44](ASSUMPTIONS.md#composition)) with `helpdesk`, plus `deal-desk` and an extended `triage`; answers where they were asked ([D27](ASSUMPTIONS.md#decided)); PR approvals and merges that ask first ([D28](ASSUMPTIONS.md#decided)); the scenario seed with its ledger ([D19](ASSUMPTIONS.md#decided)); the evals and `scripts/eval` ([M27](ASSUMPTIONS.md#observability-and-quality)), whose UC8 cases are the canary suite ([M38](ASSUMPTIONS.md#verification)).
  - **Done when, checked:** every Core case in the demo set has seeded scenarios with expected results, and every suite passes its bar on the agents' chosen models, canaries included. Each agent's model was picked from eval runs ([M28](ASSUMPTIONS.md#observability-and-quality)); all of MS4's model calls came to an estimated $4, well under the $50 allowed (agent calls summed from the audit log, the grader's estimated).
  - **Checked live:** the bootstrap twice through the app image (the second run keeps every credential and seeds nothing); UC2, UC6, UC1 and UC7 asked in seeded threads as seeded users, answered by the real model through the app image.
  - **Settled while building:** Gitea auto-requests the CODEOWNERS team on every PR, so a stale review asks named members; BookStack has no token API and takes only reads with a session cookie, so its bootstrap uses the web forms; a run's first prompt carries the thread's link.
  - **Added after the merge:** UC3, in `helpdesk`'s suite. Its scenarios are threads about the seed's own stale runbooks, approved answer and repo docs; the agent's existing instructions passed them, so none changed.
  - **Added after the merge, too:** UC5, as two `helpdesk` cases on the seed's own stuck request: its status and who should act, and a refusal to approve it.
  - **Not built here:** the coding agents' Gitea and BookStack MCP servers are still the community ones ([.agents/AGENTS.md](../.agents/AGENTS.md#add-later)).
- **Goal:** agents do useful work across all four systems.
- **Scope:** MCP servers for the remaining systems; retrieval through search APIs with citations ([M21](ASSUMPTIONS.md#memory-and-knowledge)); easy-to-undo write tools for the remaining systems; the untrusted-content rule ([M22](ASSUMPTIONS.md#guardrails)); the Core seed-data use cases ([H7](ASSUMPTIONS.md#high-confidence), [USE_CASES.md](USE_CASES.md#core)); the scenario seed, as a bootstrap part ([D19](ASSUMPTIONS.md#decided), [what it needs](USE_CASES.md#scenario-seed)); agent evals with a real model ([M27](ASSUMPTIONS.md#observability-and-quality)).
- **Done when:** each Core use case in the demo set (UC1, UC2, UC4, UC6, UC7, UC8; UC3 and UC5 if time allows, decided with the user) has at least one seeded scenario with its expected result, and its eval passes its threshold.
- **Decide first:** nothing open. Answered on 2026-11-29 with the user:
  - the demo set ([USE_CASES.md](USE_CASES.md#questions-this-raises)); the scenario data and its ledger ([D19](ASSUMPTIONS.md#decided)); the eval bar and runner ([M27](ASSUMPTIONS.md#observability-and-quality)), with up to $50 of model calls for MS4 and each agent's model picked from eval runs on smaller entries;
  - company-wide agents, pulled in from F14 ([M44](ASSUMPTIONS.md#composition)); answers where they were asked ([D27](ASSUMPTIONS.md#decided)); PR approvals and merges, asking first ([D28](ASSUMPTIONS.md#decided));
  - the write tools: Redmine `update_issue` (asks); Gitea `create_issue`, `comment`, `request_review`, and `close_issue`, `approve_pr`, `merge_pr` (ask); BookStack `comment_on_page`, and `create_page`, `update_page` (ask), through a shared account after checking the requester's permission ([M11](ASSUMPTIONS.md#identity-and-policy)); Mattermost reads only ([AQ11](ASSUMPTIONS.md#delivery)); no new policy condition for untrusted content ([M22](ASSUMPTIONS.md#guardrails)).

## MS5. Configuration as code

- **Goal:** a team sets up or changes its agent through a reviewed PR in Gitea, and the bot picks it up without a restart.
- **Scope** (slimmed with the user on 2026-11-29):
  - the bootstrap creates the config repo in Gitea and pushes `config-repo/` once, which replaces the image's copy as the source ([S7](ASSUMPTIONS.md#simplifications), [M41](ASSUMPTIONS.md#delivery));
  - **built first:** teams add remote MCP servers by config, `teams/<team>/mcp/<name>.yaml`, with DeepWiki for the Architecture team's new `research` agent and examples to copy ([M45](ASSUMPTIONS.md#composition), added with the user on 2026-11-29);
  - a `CODEOWNERS` file there: each team's folder reviewed by that team, company files, and each team's `policy.yaml` and `mcp/` folder, by platform admins ([M7](ASSUMPTIONS.md#composition), [M45](ASSUMPTIONS.md#composition));
  - the worker and api reload after a merge; a commit that doesn't load is refused whole and the last good config stays;
  - a new agent's bot is made on reload, so a merged spec can be asked at once ([H3](ASSUMPTIONS.md#high-confidence));
  - the config commit recorded per run ([M2](ASSUMPTIONS.md#composition));
  - the Gitea MCP server refuses reads of the config repo, with its contract test ([M27](ASSUMPTIONS.md#observability-and-quality));
  - `/agent help`: the agents in this channel and what each does ([H1](ASSUMPTIONS.md#high-confidence)).
- **Not built here:** skills ([F44](FUTURE_WORK.md#f44-skills)), `/agent runs` ([F43](FUTURE_WORK.md#f43-run-status-in-mattermost)), and the setup form ([F42](FUTURE_WORK.md#f42-setup-form)).
- **Decide first:** the rest of [AQ12](ARCHITECTURE.md#open-design-questions), the config repo layout (our proposal: today's `config-repo/` layout, unchanged), and how a merge is noticed (our proposal: polling the default branch, simpler than S7's webhook). *Already answered:* eval suites stay in the config repo, and the Gitea MCP server refuses reads of that repo ([M27](ASSUMPTIONS.md#observability-and-quality)).

## MS6. Scheduled work

**Cut** with the user on 2026-11-29: stale PRs and stuck requests only show over days and weeks, and the build is reviewed in minutes. Schedules, scans and digests moved to [F41](FUTURE_WORK.md#f41-scheduled-work); the same use cases work on request ([UC4](USE_CASES.md#uc4-chase-a-stale-pr-review), [UC5](USE_CASES.md#uc5-check-on-and-unstick-a-request)).

## MS7. Agents working together

**Cut.** Delegation and the front-door bot moved to [F29](FUTURE_WORK.md#f29-delegation-and-a-front-door-bot).

## MS8. Coding-agent handoff

**Cut.** The handoff designed in [D16](ASSUMPTIONS.md#decided) moved to [F21](FUTURE_WORK.md#f21-coding-agent-backends).

## MS9. Setup form and full gates

**Cut** with the user on 2026-11-29. The setup form moved to [F42](FUTURE_WORK.md#f42-setup-form): teams set up agents through PRs ([MS5](#ms5-configuration-as-code)). The one command for every gate, `scripts/verify`, was built in MS3 and grows with each layer ([M39](ASSUMPTIONS.md#verification)). Cost reports and `/agent usage` are [F33](FUTURE_WORK.md#f33-usage-reports).

## MS12. Thread summaries and a support agent

- **Goal:** the first thing a reviewer tries works, and an agent for Support shows the pattern beyond engineering and sales.
- **Scope** (chosen with the user on 2026-11-29):
  - [UC16](USE_CASES.md#uc16-summarize-a-thread), "summarize this thread", in `helpdesk`, with eval cases and a permission canary;
  - a `support-desk` agent for the Support team: customer-reply drafts from the approved macros ([UC10](USE_CASES.md#uc10-draft-a-customer-reply)), and a new escalation linked to the known ticket and incident ([UC9](USE_CASES.md#uc9-is-this-already-known)); its spec, grants, bot, scenario seed and eval suite.
- **Not built here:** an on-call agent for incidents and first-pass PR reviews ([UC9](USE_CASES.md#uc9-is-this-already-known), [UC12](USE_CASES.md#uc12-first-pass-pr-review-and-coding-handoff)).
- **Decide first:** which `support-*` team owns `support-desk` (the config repo's team file has several) and where it's reached; the long thread UC16's cases need, which the seed doesn't have, so it goes in the scenario seed.
- **Done when:** both suites pass their bar, canaries included, on the cheapest entry that meets it ([M28](ASSUMPTIONS.md#observability-and-quality)); both are asked live in seeded threads through the app image.

## MS11. Model benchmarks and a second provider

Runs after `MS12`, so it covers every suite, and before `MS10`.

- **Goal:** the models, prompts and tool descriptions platform agents use are chosen from measurements, across Anthropic and OpenAI models.
- **Scope:**
  - OpenAI models as entries in the model list, by default through the same Vercel gateway ([M28](ASSUMPTIONS.md#observability-and-quality), [AQ17](ARCHITECTURE.md#open-design-questions)), so a Vercel key is needed to run them;
  - a benchmark command that runs the eval suites ([M27](ASSUMPTIONS.md#observability-and-quality)) several times per model and writes one table of quality, cost and latency per model, with cost and latency read from the audit log ([S3](ASSUMPTIONS.md#simplifications));
  - tuning between a baseline and the final run: what each agent's model receives (instructions, first prompt, tool schemas) is checked against its traces, and the MCP tools' descriptions get the facts a model needs to pick and call them; each change answers a failure or waste seen in traces, and stays only if the results hold or improve, so prompts don't grow for nothing;
  - the platform's owner confirms or changes the defaults in the model list from that table. Routing between models during a run stays deferred ([F30](FUTURE_WORK.md#f30-model-routing-fallback-and-circuit-breakers)).
- **Done when** (our proposal): the table covers the three Anthropic entries and at least one OpenAI model on every suite; the evals run end to end on an OpenAI model, through the same policy checks, approvals and audit entries; [M28](ASSUMPTIONS.md#observability-and-quality) records the chosen defaults, the table behind them and what tuning changed.
- **Decide first:** [AQ17](ARCHITECTURE.md#open-design-questions). *Answered with the user on 2026-11-29:* 5 runs per case and $60 for all of MS11, asked again before going over. *Still open:* which OpenAI models, picked from the gateway's live list when MS11 starts.

## MS10. Submission

- **Goal:** a reviewer can run it, follow it and judge the trade-offs.
- **Scope:** finished design docs, trade-offs and what would differ in production ([H10](ASSUMPTIONS.md#high-confidence)); a demo script; the zip, built from tracked files only, with the one-command start checked from a fresh unzip ([D18](ASSUMPTIONS.md#decided), [H9](ASSUMPTIONS.md#high-confidence)).
- **Started early:**
  - The demo video ([demo/](../demo/README.md)), recorded from the live stack with a real model on 2026-11-29. Re-record it before submitting if the platform changes what it shows.
  - The zip: `scripts/build-zip` packages `main` with its history and checks the zip's files and history ([D18](ASSUMPTIONS.md#decided)). The one-command start from a fresh unzip passed on 2026-11-29: empty volumes, a cold image build, three agents answering and `scripts/verify` green ([how](EVALUATIONS.md#demo-and-submission)). Rerun it before submitting.
