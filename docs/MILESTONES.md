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
    MS4 --> MS5["MS5 Config as code"]
    MS4 --> MS6["MS6 Event triggers"]
    MS4 --> MS7["MS7 Agents together"]
    MS4 --> MS8["MS8 Coding handoff"]
    MS5 --> MS9["MS9 Hardening"]
    MS6 --> MS9
    MS7 --> MS9
    MS8 --> MS9
    MS9 --> MS10["MS10 Submission"]
```

`MS5`–`MS8` depend only on `MS4`, so their order can change.

| ID | Milestone | Status |
|---|---|---|
| MS0 | Project skeleton and fast checks | Not started |
| MS1 | Execution core | Not started |
| MS2 | Policy, identity and the tool gateway | Not started |
| MS3 | Mattermost and the first real conversation | Not started |
| MS4 | Knowledge and the seed-data use cases | Not started |
| MS5 | Configuration as code | Not started |
| MS6 | Event triggers and scheduled work | Not started |
| MS7 | Agents working together | Not started |
| MS8 | Coding-agent handoff | Not started |
| MS9 | Operations and hardening | Not started |
| MS10 | Submission | Not started |

## MS0. Project skeleton and fast checks

- **Goal:** an empty app that runs in the stack and can be checked in seconds.
- **Scope:** the uv workspace with the core package and the modules MS0 needs ([M40](ASSUMPTIONS.md#delivery), [M43](ASSUMPTIONS.md#delivery)), with Pydantic AI pinned ([M32](ASSUMPTIONS.md#delivery)); one app image with API and worker roles in Docker Compose ([S1](ASSUMPTIONS.md#simplifications)); Postgres migrations; config loading; JSON logs and OpenTelemetry with redaction, sent to Arize Phoenix in Compose ([M25](ASSUMPTIONS.md#observability-and-quality)); the module-check command ([M39](ASSUMPTIONS.md#verification)), with ruff, ty ([M42](ASSUMPTIONS.md#verification)) and the import-linter layers contract ([M43](ASSUMPTIONS.md#delivery)), which also runs the existing `scripts/check-docs`.
- **Done when:** one command starts the app healthy beside the four systems; module checks run in seconds; a test shows a secret in a log or span is redacted.
- **Decide first:** nothing open. The module layout ([AQ2](ARCHITECTURE.md#open-design-questions)) is answered in [M43](ASSUMPTIONS.md#delivery).

## MS1. Execution core

- **Goal:** runs that survive crashes and waits, built and tested entirely with fakes.
- **Scope:** events table with a duplicate check; job queue with a cap on runs in parallel ([M18](ASSUMPTIONS.md#execution)); team and requester columns on run data ([M13](ASSUMPTIONS.md#identity-and-policy)); Pydantic AI's agent loop with the scripted fake model and fake tools behind the gateways ([M32](ASSUMPTIONS.md#delivery)); run state saved at each step, with resume after a crash ([M14](ASSUMPTIONS.md#execution)); pausing for an event and resuming; the audit log ([S3](ASSUMPTIONS.md#simplifications)); run limits ([M17](ASSUMPTIONS.md#execution)); a minimal spec loaded from `config-repo/` and compiled for the loop ([M41](ASSUMPTIONS.md#delivery)).
- **Done when:** crash-and-resume tests pass ([M38](ASSUMPTIONS.md#verification)); a paused run resumes in a new process; duplicate events are dropped; a run stops at its limits.
- **Decide first:** [AQ3](ARCHITECTURE.md#open-design-questions) run-state and audit tables, [AQ4](ARCHITECTURE.md#open-design-questions) event format, [AQ5](ARCHITECTURE.md#open-design-questions) minimal spec schema.

## MS2. Policy, identity and the tool gateway

- **Goal:** every tool call is checked, runs as the requester, and can't be duplicated.
- **Scope:** principals and team lookup ([H4](ASSUMPTIONS.md#high-confidence)); layered default-deny policy ([M9](ASSUMPTIONS.md#identity-and-policy)); risk classes and approval decisions, using the pause and resume from MS1 ([M10](ASSUMPTIONS.md#identity-and-policy)); secrets store ([M12](ASSUMPTIONS.md#identity-and-policy)); acting as the user ([S4](ASSUMPTIONS.md#simplifications)); no repeated writes within a run ([M15](ASSUMPTIONS.md#execution)); the audit view, through the module that filters run data by the reader ([M13](ASSUMPTIONS.md#identity-and-policy)); the first real MCP server.
- **Done when:** policy table tests pass; contract tests pass for the first MCP server; a write repeated in the same run never creates a second object.
- **Decide first:** [AQ6](ARCHITECTURE.md#open-design-questions) policy format, [AQ7](ARCHITECTURE.md#open-design-questions) team lookup, [AQ8](ARCHITECTURE.md#open-design-questions) MCP transport, and which system gets the first MCP server.

## MS3. Mattermost and the first real conversation

- **Goal:** a person asks in a thread and gets a correct, permission-safe answer from a real model.
- **Scope:** bot accounts, created by the bootstrap ([M41](ASSUMPTIONS.md#delivery)); WebSocket intake; mentions and DMs; the thread as memory ([M20](ASSUMPTIONS.md#memory-and-knowledge)); reactions and progress ([M35](ASSUMPTIONS.md#triggers)); approval buttons; the audience check and DM fallback ([H8](ASSUMPTIONS.md#high-confidence), [M23](ASSUMPTIONS.md#guardrails)); a real provider behind the model gateway, through Vercel AI Gateway with the per-machine switch to Anthropic ([D20](ASSUMPTIONS.md#decided)); the Mattermost test driver ([M37](ASSUMPTIONS.md#verification)).
- **Done when:** end-to-end tests cover a question, an approval and a DM fallback; the permission canaries pass ([M38](ASSUMPTIONS.md#verification)); a live multi-turn run with tools through Vercel keeps thinking blocks and prompt caching ([D20](ASSUMPTIONS.md#decided)).
- **Decide first:** [AQ9](ARCHITECTURE.md#open-design-questions) provider, [AQ10](ARCHITECTURE.md#open-design-questions) bot provisioning, [AQ11](ARCHITECTURE.md#open-design-questions) who posts to Mattermost.

## MS4. Knowledge and the seed-data use cases

- **Goal:** agents do useful work across all four systems.
- **Scope:** MCP servers for the remaining systems; retrieval through search APIs with citations ([M21](ASSUMPTIONS.md#memory-and-knowledge)); easy-to-undo write tools; the untrusted-content rule ([M22](ASSUMPTIONS.md#guardrails)); the Core seed-data use cases ([H7](ASSUMPTIONS.md#high-confidence), [USE_CASES.md](USE_CASES.md#core)); the scenario seed, as a bootstrap part ([D19](ASSUMPTIONS.md#decided), [what it needs](USE_CASES.md#scenario-seed)); agent evals with a real model ([M27](ASSUMPTIONS.md#observability-and-quality)).
- **Done when:** each Core use case has at least one seeded scenario with its expected result, and its eval passes its threshold.
- **Decide first:** the scenario data format, location and marker per system; eval thresholds; which use cases to demo (proposal in [USE_CASES.md](USE_CASES.md#questions-this-raises)). The eval tool is decided ([M27](ASSUMPTIONS.md#observability-and-quality)).

## MS5. Configuration as code

- **Goal:** teams change their agents through reviewed PRs, without a restart.
- **Scope:** the bootstrap pushes `config-repo/` to Gitea, which replaces the local directory as the source ([S7](ASSUMPTIONS.md#simplifications), [M41](ASSUMPTIONS.md#delivery)); reload on merge; code owners for policies and grants ([M7](ASSUMPTIONS.md#composition)); skills ([M5](ASSUMPTIONS.md#composition)); spec versions recorded per run; evals on spec PRs; `/agent help` and `/agent runs` ([H1](ASSUMPTIONS.md#high-confidence)).
- **Decide first:** [AQ12](ARCHITECTURE.md#open-design-questions) config repo layout, [AQ13](ARCHITECTURE.md#open-design-questions) evals on PRs.

## MS6. Event triggers and scheduled work

- **Goal:** agents start from Gitea, Redmine and schedules, not only from chat.
- **Scope:** Gitea and Redmine webhooks ([H2](ASSUMPTIONS.md#high-confidence)); the shared agent account ([S12](ASSUMPTIONS.md#simplifications)); schedules and scheduled scans, such as stale PRs and stuck requests ([M19](ASSUMPTIONS.md#triggers)).

## MS7. Agents working together

- **Goal:** people don't need to know which agent to ask.
- **Scope:** delegation and handoff ([M6](ASSUMPTIONS.md#composition)); the front-door bot ([M34](ASSUMPTIONS.md#triggers)).
- **Decide first:** [AQ14](ARCHITECTURE.md#open-design-questions) the front-door bot's name.

## MS8. Coding-agent handoff

- **Goal:** platform agents hand coding tasks to a coding-agent backend.
- **Scope:** the `coding-agent` MCP server with the stub backend, repo-scoped tokens and budget-based approval ([D16](ASSUMPTIONS.md#decided)). It reuses the pause and resume from MS1.

## MS9. Operations and hardening

- **Goal:** the platform is safe to run for many teams.
- **Scope:** cost and latency reports, `/agent usage` ([M25](ASSUMPTIONS.md#observability-and-quality)); circuit breakers and provider fallback ([M16](ASSUMPTIONS.md#execution)); trace access control; "approve similar actions"; the setup form ([M2](ASSUMPTIONS.md#composition)); one command for all gates.

## MS10. Submission

- **Goal:** a reviewer can run it, follow it and judge the trade-offs.
- **Scope:** finished design docs, trade-offs and what would differ in production ([H10](ASSUMPTIONS.md#high-confidence)); a demo script; the zip, built from tracked files only, with the one-command start checked from a fresh unzip ([D18](ASSUMPTIONS.md#decided), [H9](ASSUMPTIONS.md#high-confidence)).
