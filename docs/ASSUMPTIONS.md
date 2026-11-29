# Assumptions and open questions

The task statement ([TAKEHOME_TASK.md](../TAKEHOME_TASK.md)) is a single paragraph. This document records how I interpret it before designing anything: what I'm treating as given, how sure I am of each point, which simplifications I've chosen, and the few questions whose answers would change the scope or direction.

Each item has an ID so the design doc and decision records can refer to it. Until an open question is answered, the default listed with it applies. Features that are cut for now but planned are described in [FUTURE_WORK.md](FUTURE_WORK.md) (IDs `F1`–`F37`).

**Terms:** here, "agent" means a platform agent, one of the coworkers the platform runs for Foo's teams. "Coding agent" in [D16](#decided) and [F21](FUTURE_WORK.md#f21-coding-agent-backends) means the external coding tool platform agents hand tasks to. The coding agents that build this repo are covered in [AGENTS.md](../AGENTS.md#terms).

**Confidence levels**

| Level | Meaning |
|---|---|
| **Decided** | Requirements I'm committing to as the design brief. These are my calls, not things I inferred. |
| **High** | Strongly implied by the task statement or the provided environment. |
| **Medium** | The standard choice for a production, company-wide agent platform. Cheap to revise. |
| **Low** | A guess where being wrong changes a lot of work. Each one is tied to an open question. |

The **Simplifications** (`S1`–`S20`) are also decided. Each one trades a small capability for a large reduction in complexity, and each has a documented path back to the full version.

---

## What the environment shows

These are facts from the seed data. The assumptions below rely on them.

- **Four connected systems:**
  - Mattermost: about 3,000 users, 322 channels, about 2,000 posts.
  - Gitea: 40 repos, 29 PRs, 42 teams.
  - Redmine: 652 tickets in 8 projects.
  - BookStack: 45 pages, including runbooks, a service catalog, policies, and a "People Ops – Confidential" book.
- **The systems link to each other:** chat messages link to tickets, PRs and wiki pages, and tickets quote the chat messages they came from.
- **Only 2 Mattermost teams** (Foo Corp, Foo Labs). The organisation's actual teams appear as about 300 `Team …` channels, in each user's job-title field, and as Gitea teams.
- **17 private channels,** including Payroll, HR Cases, Exec Private, Security Private, and the Legal channels.
- **The messages contain ready-made problems for agents:**
  - Unclear or outdated ownership ("the service catalog says team-platform-legacy but I don't think that team exists").
  - PRs waiting on review for 12 days.
  - Access requests stuck for 48 days.
  - Questions the wiki already answers.
  - Chat requests that get turned into tickets.
- **The seed is trimmed and partly inconsistent:** most links resolve, but the data often doesn't match what the threads say ([details](USE_CASES.md#seed-quality)). So it's presentational, and evals use a scenario seed on top of it ([D19](#decided)).
- **No custom bots, webhooks or slash commands yet.** Only the Playbooks and Calls bots exist.
- **Mattermost's Agents plugin (version 1.7.2) is installed and active but unconfigured.** It runs under Mattermost's auto-applied Entry license. Its current documentation describes a newer version that needs Mattermost v12 or later, and this environment runs 11.5.
- **The environment is local-only and offline:** everything binds to localhost, Gitea runs in offline mode, and telemetry is off.

---

## Decided

- **D1. A production-grade platform for agents, built to be extended and combined.** Not a single bot. Any team can set up and run its own agents.
  - **May be revisited in a later milestone** (noted 2026-11-28): a single agent that people talk to could help. Not needed in the early milestones. How it relates to the team agents is open; the front-door bot in [F29](FUTURE_WORK.md#f29-delegation-and-a-front-door-bot) is one way.
- **D2. Human approval** for actions above a risk threshold. Approvals happen inside the conversation. Reads and easy-to-undo actions don't need approval ([M10](#identity-and-policy)).
- **D3. An append-only audit trail** of every action: who did it, on whose behalf, the policy decision, and the approval.
- **D4. Strict permission enforcement.** An agent never lets the person who asks reach anything they couldn't access directly. No raising your own privileges through an agent. Where the answer is posted is the requester's choice and responsibility ([D27](#decided)).
- **D5. Serves people with different technical skills and scopes of work.** Non-technical staff configure agents from templates. Engineers write specs, tools and skills. The platform team decides which tools each team can use ([M7](#composition)).
- **D6. Platform capabilities:**
  - guardrails, evals and tracing
  - cost and latency tracking
  - durable memory: the thread plus saved run state ([M14](#execution), [M20](#memory-and-knowledge))
  - MCP support, skills, RAG and tools
- **D7. Resilience:** retries, runs that survive crashes by resuming from their last saved step, finished writes that aren't repeated, and explicit error handling ([M14](#execution), [M15](#execution)).
- **D8. Policy-as-code permissions based on teams,** extensible and flexible.
- **D9. Progress is visible to the user** while a run is in progress.
- **D10. Agents can be started by events and by people.** **Deferred:** this build starts them only from people in Mattermost ([S18](#simplifications)). Schedules, the first kind of event, were cut with the user on 2026-11-29 ([F41](FUTURE_WORK.md#f41-scheduled-work)).
- **D11. Risky tools run in isolation.** This build runs no code ([D14](#decided)), so no sandbox is built yet.
- **D12. API keys and credentials are kept separate** per team and per agent. **Deferred:** this build has one LLM key for the platform ([S20](#simplifications)), and all agents share the Gitea and Redmine credentials ([S12](#simplifications)), held in the secrets store ([M12](#identity-and-policy)). Each agent still has its own Mattermost bot ([H3](#high-confidence)). [F34](FUTURE_WORK.md#f34-per-team-keys) adds keys per team and per agent.
- **D13. Highly sensitive values are masked in traces, logs and the audit log.**
  - **Masked:** credentials and secrets (API keys, tokens, passwords, private keys, connection strings, session cookies, auth headers), plus payment card numbers, bank account numbers and government IDs.
  - **Not masked:** emails, usernames, user IDs, prompts and model outputs. Debugging and evals need them. Nor is a span's `session.id`, the chat thread's ID ([M25](#observability-and-quality)): every other session ID is masked as a cookie.
  - **Where:** redaction runs inside the process, in the tracing and logging pipeline, before anything is exported. It covers span attributes, events, tool arguments and tool results.
  - **How values are found:** by known field names (`authorization`, `api_key`, `password`, …), by known secret formats, and by exact match against values held in the secrets store.
  - **Replacement:** a typed marker (`[REDACTED:api_key]`) with a short hash, so the same value can still be traced across spans without being revealed.
- **D14. No code execution in this build.** Code execution can be added later as an MCP tool or external service ([F15](FUTURE_WORK.md#f15-code-execution)). The platform would treat it as a black box: it records the inputs, outputs, artifacts, duration and cost of each call in the audit log, but not the tool's internal state.
- **D15. The platform is built on its own, not on Mattermost's Agents plugin.** The plugin is evaluated as the alternative and left installed but unconfigured.
  - **Why not:** the plugin covers the conversation side well, but not the platform side this task is about.
    - **No scheduled or event-driven triggers** ([D10](#decided)). Webhook posts never trigger an agent, auto-reply in channels needs Enterprise Advanced, and there's no scheduler.
    - **No documented durable runs, retries or idempotency** ([D7](#decided)).
    - **No policy-as-code by team** ([D8](#decided)). It has allow and block lists, and attribute-based rules need Enterprise Advanced.
    - **No documented evals.**
    - **Its audit records exclude tool arguments and results** ([D3](#decided)).
    - **It only works inside Mattermost,** so later Gitea and Redmine triggers ([F28](FUTURE_WORK.md#f28-more-entry-points)) would need a second system.
    - **Features are gated by Mattermost's license tiers,** which would tie Foo's agent platform to its Mattermost licence.
    - **A version mismatch:** the current plugin needs Mattermost v12, and this environment runs 11.5 with plugin 1.7.2.
    - **Combining the plugin with the platform** (the plugin for chat, the platform for tools and background work) would mean two runtimes, two policy systems, two audit trails and two trace streams. That undoes the single audit log ([S3](#simplifications)).
  - **Ideas borrowed from it:**
    - tools run as the person who started the conversation
    - each tool has an approval mode: *ask every time*, *run automatically in DMs*, or *run automatically everywhere* (deferred, [F6](FUTURE_WORK.md#f6-richer-approval-routing))
    - only the requester can approve
    - after an approved tool call in a channel, the user chooses whether to share the result in the channel or keep it private (deferred, [F6](FUTURE_WORK.md#f6-richer-approval-routing))
    - numbered version history for each agent
    - bot and plugin posts must be explicitly marked before they can trigger an agent
  - **Kept compatible:** the Gitea, Redmine and BookStack tools are standard MCP servers ([M4](#composition)), so the plugin or another MCP client could use them later ([F20](FUTURE_WORK.md#f20-mattermost-agents-as-a-chat-front-end)).
- **D16. Coding work is handed to an external coding agent** through one `coding-agent` MCP server. The platform agent gathers the context and writes the brief; the coding agent works out the implementation and returns a PR. **Deferred:** not built. [F21](FUTURE_WORK.md#f21-coding-agent-backends) builds this design, starting with the stub backend.
  - **Tools:** `start_coding_task`, `get_coding_task` and `cancel_coding_task`.
  - **The brief:** the repo and base branch, the task, acceptance criteria, and the context the calling agent collected (the thread, linked tickets, PRs and wiki pages). That context was read as the requester, so it already respects their permissions ([M8](#identity-and-policy)).
  - **The result:** a branch and a draft PR in Gitea, a summary, cost and duration. A person reviews and merges; the coding agent never merges. A platform agent merges only when the requester asks and approves it, as the requester ([D28](#decided)).
  - **A long-running job:** starting a task returns a job ID and the run waits, the same way it waits for an approval ([M14](#execution)). It resumes when the backend calls back or a status check finds the job finished. A repeated call in the same run returns the logged job instead of starting a second one ([M15](#execution)), with the same accepted gap.
  - **Permissions:** the requester must be able to push to the repo, checked as that user ([S4](#simplifications)). A task only opens a draft PR, which is easy to undo, so it starts without approval ([M10](#identity-and-policy)). It asks first when the intent is unclear, when the task's budget cap is above the limit set by policy ([M17](#execution), [M9](#identity-and-policy)), or when the backend is hosted outside Foo, which makes it *external*. The backend gets a short-lived token for that one repo that can push a branch and open a PR. It never gets the user's credentials or the gateway's admin token.
  - **Backends sit behind a `CodingAgentBackend` interface** ([M3](#composition)). The stub accepts the brief, waits briefly and returns a canned result, so approval, waiting, resuming and the reply in the thread can all be tested end to end. The briefs it receives are kept as eval cases ([M27](#observability-and-quality)).
  - **Consistent with [D14](#decided):** the stub runs no code, and real backends are treated as black boxes.
- **D17. Every module and layer can be verified on its own, quickly.**
  - **During implementation,** checks cover only the module or layer being changed and finish in seconds, so Claude Code can change, check and fix in a tight loop.
  - **Full gates run less often,** depending on how slow and expensive they are: when a piece of work is done, before merging to `main`, or before a release. Full gates are end-to-end scenarios, crash tests and evals with a real model.
  - Details are in [Verification](#verification).
- **D18. The submission is a zip of this repo.** Docker volumes don't travel with it, and a reset wipes them anyway.
  - **Everything a reviewer needs is in tracked files:** code, the default platform agents ([M41](#delivery)) and the seed data.
  - **State in the four systems is created on first start** by a bootstrap that only creates what's missing: the config repo and its reload webhook, bot accounts, tokens and the scenario seed ([M41](#delivery), [D19](#decided)).
  - **The zip is built from tracked files only,** so local tokens and other state stay out. `scripts/build-zip` builds it from `main`.
  - **It includes `main`'s history** (changed 2026-11-29 with the user), so reviewers can follow how the repo was built. It's a rewritten copy: one branch, no remotes or local config, and blobs of 1 MiB or more that aren't in the packaged commit are stripped. Without that, old renders of the demo video and its music would make the history about 240 MB instead of about 65 (2026-11-29). Every commit is kept, but the commit IDs differ from the original repo's.
  - **Nothing may depend on state made by hand.** Evals and the demo use the scenario seed ([D19](#decided)), and every platform and environment setting comes from the start automation. Data people add while using the systems may be lost on a reset. The rule for coding agents is in [AGENTS.md](../AGENTS.md#working-on-this-repo).
- **D19. Evals and demos run on a scenario seed layered on the provided seed.**
  - **Why:** the provided seed's threads often point at missing or contradicting data. Evals graded on them would test the seed, not the agent.
  - **The provided seed stays presentational.** Agents and demos can still read and use it; evals aren't built on its thread replies or links.
  - **The scenario seed adds working data for each Core use case** ([USE_CASES.md](USE_CASES.md#scenario-seed)): threads that point at tickets, PRs, pages and owners that exist and behave as the thread implies, each with a known expected result. Where a scenario needs it, it also adds to provided objects, for example a reviewer on a PR or a restored owner, and only there. Each such change carries the marker (below) and is skipped when the marker is already there, so a re-run changes nothing.
  - **How:** one more part of the idempotent bootstrap ([M41](#delivery)), built in [MS4](MILESTONES.md#ms4-knowledge-and-the-seed-data-use-cases). Its data lives in tracked files ([D18](#decided)) and is written through each system's API as the right users, so it comes back after `down -v`.
  - **Placement:** in the normal channels, projects and repos, so scenarios look like the rest of Foo's data.
  - **The marker is a ledger** (decided 2026-11-29 with the user, MS4): a `scenario_objects` table in the platform's database records each scenario's objects (scenario ID, key, system, object). Gitea and BookStack have no field a platform agent can't read, so no marker sits on the objects themselves. On a ledger miss, the seed looks the object up by its natural key (a unique title, subject or text) before creating it, so a lost ledger or a run from another checkout adopts what exists instead of duplicating it. Eval tooling reads the ledger to find a scenario's objects. The data lives in `scenario-seed/`.
  - **Who knows:** coding agents and eval tooling only. Platform-agent specs, prompts and skills never mention it, so evals test real behaviour.
  - *Alternatives:* regenerating the SQL dumps in `seed/`, which are binary, hard to review and redone on every change; dedicated scenario channels and projects, which are less realistic and skew routing and team-lookup evals; telling platform agents which data is reliable, which stops evals from testing what they'd do in production.
- **D20. Upstream model calls go through Vercel AI Gateway, with a per-machine switch to call Anthropic directly.**
  - **How:** the model gateway ([M28](#observability-and-quality)) calls Vercel's Anthropic Messages endpoint with Pydantic AI's `AnthropicModel`, not its `vercel:` provider, which goes through the OpenAI format and can lose prompt caching and thinking blocks.
  - **Why:** it was already set up, it adds no markup to token prices, and it's config, not a dependency: keys and accounting stay in our module.
  - **The switch** is for local evals and for anyone with only an Anthropic key. A developer's local evals use it, paid from the Console API credits of their Claude plan. Without it, everything goes through Vercel, including CI and a reviewer's evals.
  - **Verified on 2026-11-29** (`scripts/test-layer model`, a two-turn run with tool calls through each route, about $0.014 a route): Vercel sends signed thinking blocks back unchanged, later requests read the prompt cache, and the run is priced like a direct one. Caching uses per-block breakpoints (instructions, tool definitions, the last message), which both routes accept.
  - **The switch** (MS3): `FOO_LLM_ROUTE` is `vercel` (the default) or `anthropic`; the keys are `AI_GATEWAY_API_KEY` in the root `.env`, which Compose hands to the worker as `FOO_AI_GATEWAY_API_KEY`, and `FOO_ANTHROPIC_API_KEY`. Without a key the stack still starts, and runs fail saying what to set. The model list keeps Anthropic's IDs; the gateway turns them into Vercel's (`anthropic/claude-opus-5.5`) and prices Vercel's answers under Anthropic's ID, which genai-prices doesn't otherwise match.
  - *Alternatives:* Pydantic AI Gateway, which fits Pydantic AI best but logs only to Logfire, and we chose Phoenix ([M25](#observability-and-quality)); calling the provider directly by default; LiteLLM, ruled out after its supply-chain compromises. Details: [research](research/model-gateway/README.md).
- **D21. The platform may change the environment** (answered 2026-11-28; was L4, for open question Q4). It may add services to `docker-compose.yml`, such as the app and Arize Phoenix ([M30](#delivery)), install Mattermost plugins, and create bot accounts and tokens with the admin logins ([M41](#delivery)).
  - **Still ruled out by design, not by permission:** Mattermost's Agents plugin ([D15](#decided)).
- **D22. Foo's internal data may be sent to hosted LLM APIs** (answered 2026-11-28; was L2, for open question Q2). Model calls go to a hosted provider through [D20](#decided).
  - **Still assumed:** the reviewer supplies their own key, a Vercel key or an Anthropic key through the per-machine switch. The OpenAI entries added in [MS11](MILESTONES.md#ms11-model-benchmarks-and-a-second-provider) need the Vercel key, because the switch only reaches Anthropic ([D20](#decided)); with only an Anthropic key they can't run.
  - **Anthropic models first** (answered 2026-11-28). The first version should work well with sensible defaults ([M28](#observability-and-quality)). Trying OpenAI models and benchmarking models against each other is a milestone of this build, once the system works and is being tuned ([MS11](MILESTONES.md#ms11-model-benchmarks-and-a-second-provider)).
  - Self-hosted models stay deferred ([F17](FUTURE_WORK.md#f17-self-hosted-models)).
- **D23. Platform agents don't write or run code in this build** (answered 2026-11-28; was L3, for open question Q3). That includes docs and config edits through PRs. Coding work is left to people.
  - **Later, the platform still won't run code itself** ([D14](#decided)). Coding work goes to an external coding agent through MCP ([D16](#decided)), such as Claude Code's cloud agents, which gets the prompt and the context as text ([F21](FUTURE_WORK.md#f21-coding-agent-backends)).
  - **The build keeps that way open:**
    - Tools are only MCP servers ([M4](#composition)), so the handoff is one more server.
    - A run can wait for a tool's late result the same way it waits for an approval ([M14](#execution)).
    - The `external` risk class exists ([M10](#identity-and-policy)).
- **D24. No time limit and no deadline** (answered 2026-11-28; was L5, for open question Q5). "A full working day" isn't a limit. The AI-assistance transcripts aren't part of the submission, which is a zip of the repo ([D18](#decided)). What gets built is still set by [M33](#delivery).
- **D25. Platform agents serve the members of restricted channels, within [D4](#decided); there's no company-wide deny** (answered 2026-11-28; open question Q9). Foo's draft [Acceptable Use of AI Tools](http://localhost:6875/books/company-policies/page/acceptable-use-of-ai-tools-draft) policy would keep AI tools out of payroll, HR cases, security and exec. The answer was to build that deny only if it's easy, and it isn't ([F39](FUTURE_WORK.md#f39-company-wide-deny-on-restricted-sources)).
  - **What still protects restricted content:** every tool call runs with the requester's own permissions ([D4](#decided), [S4](#simplifications)), an agent only listens in channels it was added to ([H3](#high-confidence)), and the permission canaries test for leaks ([M38](#verification)). Where an answer is posted is the requester's responsibility ([D27](#decided)).
  - *Trade-off:* this departs from the draft policy, which isn't approved. Restricted content that a requester can read can reach the hosted model ([D22](#decided)). It also stays in that run's saved state, audit entries and trace ([D26](#decided)). The requester and platform admins can read the first two ([M13](#identity-and-policy)); only platform admins can read traces ([M25](#observability-and-quality)).
- **D26. This build deletes no run data** (answered 2026-11-28; open question Q10). Foo's [Data Retention Policy](http://localhost:6875/books/company-policies/page/data-retention-policy) keeps chat for 2 years and applies to automated systems too. Run state, the audit log and traces all hold chat text and keep it. The answer was to build retention only if it's really simple; it's a demo, and it isn't ([F36](FUTURE_WORK.md#f36-retention-of-run-data)).
- **D27. An answer goes where it was asked; the requester is responsible for that audience** (decided 2026-11-29 with the user, MS4; replaces the DM fallback of MS3). A mention in a channel is answered in its thread, a DM in the DM, approval cards included.
  - **Why:** with Foo's permissions, few channels have members who can all read a source (every Gitea repo is private to engineering), so the DM fallback sent nearly every answer to a DM. The requester chose the channel, and could paste what they can read there themselves.
  - **What stays:** every tool call runs as the requester, so they never learn more than they could reach ([D4](#decided)); each server still marks results `public` or `restricted` and the gateway logs it ([S22](#simplifications)); an answer that drew on a restricted source ends with a one-line note saying so, so the requester sees it before others act on it.
  - *Trade-off:* restricted content can reach channel members who can't read its source, when the requester asks there. Foo's draft AI policy and a cautious deployment would want the DM fallback or a precise check back ([F40](FUTURE_WORK.md#f40-precise-audience-check)).
  - **Seen in the evals:** the real model keeps a restricted answer out of a thread when someone else asked in it first, and gives it when asked directly. The note in the thread is tested with the scripted model only (`test-layer mattermost`); the eval cases for restricted sources ask in a DM.
  - *Alternatives:* the MS3 DM fallback; a "post in thread" button on the DM answer; an `internal` audience tier that posts automatically.
- **D28. Platform agents may approve and merge PRs, asking first, as the requester** (decided 2026-11-29 with the user, MS4). `gitea.approve_pr` and `gitea.merge_pr` are hard-to-undo writes ([M10](#identity-and-policy)): every call shows an approval card, and Gitea runs it as the requester (`Sudo`), so its branch protection, required approvals and its refusal of self-approval apply. Agents never write code ([D23](#decided)).
  - *Why:* approving and merging need no coding, and people already ask for both in chat ([UC4](USE_CASES.md#uc4-chase-a-stale-pr-review)).
  - *Trade-off:* a merge moves code to the default branch. The card and the requester's own Gitea permissions are the controls.

---

## High confidence

- **H1. Mattermost is where people mainly work with agents.** Ways in:
  - @mentions in channels and threads
  - DMs
  - slash commands for setting up and managing agents, including `/agent help` (which agents can help here, and how; [MS5](MILESTONES.md#ms5-configuration-as-code)) and `/agent runs` (your recent runs and their status; deferred, [F43](FUTURE_WORK.md#f43-run-status-in-mattermost)). Setting up through a command is deferred too ([F42](FUTURE_WORK.md#f42-setup-form)): teams set up agents through PRs
  - interactive buttons for approvals

  *Basis:* "Company foo is running its business on Mattermost."
- **H2. In this build, people start agents only in Mattermost.** Scheduled scans of Gitea and Redmine are deferred ([F41](FUTURE_WORK.md#f41-scheduled-work)). Assigning a ticket or a PR review to an agent from Gitea or Redmine is deferred ([S18](#simplifications), [F28](FUTURE_WORK.md#f28-more-entry-points)). *Basis:* the Mattermost flow is what the task is about.
- **H3. Each agent has its own identity in Mattermost,** as a separate bot account. In Gitea and Redmine, agents share one account ([S12](#simplifications)). An agent only listens in channels it has been added to. Adding it is how a team opts in, and removing it revokes access.
  - **The bots** (decided 2026-11-29 with the user; answers [AQ10](ARCHITECTURE.md#open-design-questions)): the bootstrap makes one per agent spec, named by the spec's `bot` field ([M2](#composition)), with its access token in the secrets store ([M12](#identity-and-policy)). A new bot joins team `foo` and its owning team's `team-<team>` channel; an existing one is never added back, so a team's removal sticks. *Alternatives:* the file name as the username, which Mattermost's 22-character limit and uniqueness make awkward; one shared bot, which loses H3.
- **H4. "Team" means a unit of the organisation, not a Mattermost team.** One lookup, with one entry point, works out a person's team from one source: a team file in the config repo, `company/teams.yaml`, generated once from the seed and then frozen (decided 2026-11-28; answers [AQ7](ARCHITECTURE.md#open-design-questions); [S19](#simplifications)).
  - **The file lists each team with its name, department and members' logins.** A person is in one team. Changing it needs the platform team's review, like everything under `company/` ([M7](#composition)).
  - **MS2 generated it once, from the job-title field of the Mattermost profiles, and committed it** as `config-repo/company/teams.yaml` ([M41](#delivery)), on 2026-11-29 ([generator](research/team-file/README.md)). From then on the file is the source, and nothing regenerates it. In the seed that field reads `Department, Team` for 3,020 of the 3,024 users and names 300 teams, one per person.
  - **Why not read a live source.** People can probably edit their own job title (Mattermost's documented behaviour, not tested here), and 287 of the 300 `Team …` channels are public, so anyone can join one. Neither should decide what a person may do. Gitea's teams can't be the source either: they cover 40 of the 100 engineering teams, with 6 of each team's people.
  - **One list of members, not one per system.** People have the same login in every system: each person's Redmine and Gitea login in the seed exists in Mattermost (Gitea's own admin account aside), and each member of a `team-…` Gitea team has that team in their title.
  - **A team's ID is the team part of the title as a slug:** `Engineering, Eng Api Gateway` gives `eng-api-gateway`. It names the team's folder in the config repo ([S7](#simplifications)) and matches its channel (`team-eng-api-gateway`).
  - **A run's team is the agent's owning team** ([M8](#identity-and-policy)). The requester's own team only decides whether policy treats them as a member of it ([M9](#identity-and-policy)).
  - **Someone who isn't in the file** (4 seed accounts have no team in their title) is a member of none.
- **H5. Gitea, Redmine and BookStack are in scope,** both as tools and as knowledge sources. *Basis:* the data links them together throughout.
- **H6. The restricted content is a deliberate test of permission handling.** That covers Payroll, HR Cases, Exec, Legal, Security Private and People Ops – Confidential, and it should appear in the evals. The evals test it with synthetic canaries planted in the same kinds of places ([M38](#verification)), so fixtures never copy the real content.
- **H7. The problems in the seed data are the target use cases** (full list, priorities and eval checks in [USE_CASES.md](USE_CASES.md); evals run on the scenario seed, [D19](#decided)):
  - finding owners
  - chasing stale reviews and stuck requests
  - answering questions from the wiki
  - turning chat into tickets
- **H8. The person who triggers a run is its principal.** Their permissions limit what the agent may read. The answer goes where they asked ([D27](#decided)); MS3's DM fallback for private answers was dropped in MS4.
- **H9. A reviewer can start everything with one command** on top of the provided `docker compose` environment.
- **H10. Trade-offs, design decisions and what would differ in production must be documented.** The task asks for this explicitly.

---

## Medium confidence (standard choices for a production platform)

### Composition

- **M1. Management and execution are kept apart,** as separate modules inside one app ([S1](#simplifications)). One module holds the agent registry, configuration, policies, tool catalog and versions. The other executes runs.
- **M2. An agent is a declarative, versioned spec.** It lists the model, instructions, skills, tools and MCP servers, triggers, policies and run limits.
  - Every run records which spec version it used. The version is a hash of the spec file until the config repo exists; from MS5 it's the commit.
  - **Schema v1 is minimal** (decided 2026-11-28; answers [AQ5](ARCHITECTURE.md#open-design-questions); [example](ARCHITECTURE.md#platform-agent-configuration)): `version`, `description`, `model`, `instructions`, `tools` and optional `limits`; MS3 added an optional `bot`, the username of the agent's Mattermost bot ([H3](#high-confidence)), which defaults to the file name and must be unique. The file name is the agent's name and the folder is its team, so neither is repeated inside. Unknown fields are rejected, so a typo fails loudly. Triggers, skills and an agent's own policy rules join the schema in the milestone that needs them.
  - **`model` names an entry in the platform's model list,** not a provider, so the provider can change without touching specs ([M28](#observability-and-quality)). The list is part of the app's settings and always has a `default` entry. **`limits` can only lower the platform's defaults** ([M17](#execution)).
  - Specs live in a config repo in Gitea ([S7](#simplifications)).
  - Non-technical staff would create specs from templates with a Mattermost slash command that opens a form (an interactive dialog) and turns the answers into a PR, so they never edit YAML. **Deferred** with the user on 2026-11-29 ([F42](FUTURE_WORK.md#f42-setup-form)): teams edit specs through PRs.
- **M3. A capability gets an interface only when a second implementation exists now:** a fake for tests, a stub, or a real alternative.
  - **Interfaces now:**
    - the model provider: real providers and a scripted fake ([M37](#verification))
    - tools: MCP servers ([M4](#composition))
    - the chat interface: Mattermost and a fake for tests ([M37](#verification))
    - trigger sources: Mattermost, and schedules later ([M19](#triggers), [F41](FUTURE_WORK.md#f41-scheduled-work))
  - **Plain modules until a second implementation is needed:** memory, retrieval and the policy engine. Each still has one clear entry point, so it can become an interface later without changing its callers. The sandbox isn't built ([D14](#decided)).
  - **Adding a provider or backend** means writing an adapter and configuring it, not changing the core.
- **M4. MCP is the only tool protocol.** The Gitea, Redmine, BookStack and Mattermost integrations are built as MCP servers, and every tool call goes through one tool gateway. Engineers extend the platform by writing MCP servers, not agent code ([S6](#simplifications)). The servers use the standard protocol, so other MCP clients could use them later ([F20](FUTURE_WORK.md#f20-mattermost-agents-as-a-chat-front-end)).
  - **In this build the MCP servers run inside the worker process** (decided 2026-11-28; answers [AQ8](ARCHITECTURE.md#open-design-questions); [S21](#simplifications)). The tool gateway hands each server object to Pydantic AI's MCP client, so every call still goes through the MCP protocol, with no network hop and no extra service. The core therefore depends on the server packages, which `tool_gateway` imports from one list in code. The servers still never import the core ([M40](#delivery)). A team's remote MCP servers are the exception: the gateway reaches them over HTTPS, from their config ([M45](#composition)).
  - **The requester's identity travels in each call's MCP metadata (`_meta`),** set by the tool gateway. The model controls only a tool's arguments, so it can't act as someone else. The gateway gives a server its credential when it builds it ([M12](#identity-and-policy)), so no credential travels in a call.
  - **Each tool declares its risk class in its MCP metadata** ([M10](#identity-and-policy)). A tool that declares none is denied.
  - **Tested** ([spike 6](research/pydantic-ai-loop/README.md)): an in-process server received the requester and the run ID on every call.
  - **A server's error reaches the model as a failed call** (built in MS2), not a retry, so a refusal from the system ends that call and the model adapts. A server never acts as its own account for a run: a call that names no requester is refused ([S12](#simplifications)). Scheduled runs would change that ([F41](FUTURE_WORK.md#f41-scheduled-work)).
  - **The first MCP server is Redmine's** (built in MS2, [packages/mcp-redmine](../packages/mcp-redmine/AGENTS.md)), with `search_issues`, `get_issue`, `create_issue`, `add_comment` and `close_issue`. *Why:* filing tickets is the most common Core use case ([UC6](USE_CASES.md#uc6-file-a-ticket-from-a-thread)), these five cover a read, an easy-to-undo write and a hard-to-undo write, Redmine can act as the requester ([S4](#simplifications)), and its private projects test permissions.
  - *Alternatives:* HTTP, each server as its own service with identity in per-run headers (tested in spike 1). It's the closest to production, but adds a service and a port per server, and authentication between the gateway and each server. Or a subprocess over stdio, which needs the same call metadata plus a process to supervise.
- **M5. Skills are versioned `SKILL.md` packages in the config repo** ([S7](#simplifications)): instructions, optional tool bindings and supporting files. They load only when needed. **Deferred** with the user on 2026-11-29 ([F44](FUTURE_WORK.md#f44-skills)): no agent needs one yet.
- **M6. Delegation between agents is deferred** ([F29](FUTURE_WORK.md#f29-delegation-and-a-front-door-bot)). Each agent works alone, and `/agent help` tells people which agent can help ([H1](#high-confidence)).
- **M7. The platform team owns the tool catalog and decides which tools each team can use.**
  - **Grants live in the company and team policy files** ([M9](#identity-and-policy)). Changes to them need review by the platform team, enforced with code owners in the config repo ([S7](#simplifications)).
  - **Teams choose from their granted tools** in their own agent specs, and can add their own instructions and skills freely.
  - **Teams add remote MCP servers by config** ([M45](#composition)), each reviewed by the platform team. Servers a team writes or hosts itself, and the platform's own tools, are still built or reviewed by the platform team and added to the catalog ([F16](FUTURE_WORK.md#f16-team-supplied-mcp-servers)).
  - **Self-service requests for tool grants are deferred** ([F22](FUTURE_WORK.md#f22-self-service-tool-grants)).
- **M44. An agent belongs to one team, or to the company with an owner team** (decided 2026-11-29 with the user; built in MS4; was [F14](FUTURE_WORK.md#f14-company-wide-agents)).
  - **Config:** a company-wide agent's spec is `company/agents/<name>.yaml` and names its owner team with `owner`, which a team's spec can't set. The platform team reviews it, as for everything under `company/` ([M7](#composition)).
  - **Policy:** the layers are company, the owner team's `policy.yaml`, then the agent's `tools`. `requester: member` means a member of the owner team, so the owner grants its tools to `anyone` to serve everyone. Every call still runs as the requester ([D4](#decided)).
  - **Each run records two teams:** its `team` is the owner team, as for any agent ([H4](#high-confidence)), and `requester_team` is the requester's own. Who sees the content stays as in [M13](#identity-and-policy); a metadata view for the owner team would come with `/agent runs` ([F43](FUTURE_WORK.md#f43-run-status-in-mattermost)).
  - **Its bot joins team `foo` and no channel:** people DM it or add it to a channel ([H3](#high-confidence)).
  - **Not built:** cost charged back to the requester's team ([F27](FUTURE_WORK.md#f27-per-team-fairness-and-budgets), [F33](FUTURE_WORK.md#f33-usage-reports)), and scheduled runs for company-wide agents, which need an actor narrower than the owner team ([F41](FUTURE_WORK.md#f41-scheduled-work)).

- **M45. Teams add remote MCP servers by config** (decided 2026-11-29 with the user; built in MS5; the first part of [F16](FUTURE_WORK.md#f16-team-supplied-mcp-servers)).
  - **Config:** `teams/<team>/mcp/<name>.yaml`, schema v1: `url`, `description`, `auth`, `audience` and `tools`. The file name is the server's name, so its tools are `<name>.<tool>` in specs and policy like the platform's own ([M4](#composition)). Only the servers a spec's tools name are read, on every job. The team's `policy.yaml` grants the tools, so the platform team reviews both files ([M7](#composition)); MS5's CODEOWNERS enforces it. Examples for teams to copy are in `config-repo/examples/mcp/`.
  - **The config decides, not the server:** `tools` lists the only tools agents see, each with its risk class ([M10](#identity-and-policy)), `external` when left empty, so it asks first. `audience` (`restricted` by default) says whether an answer built on the results needs the restricted-source note ([M23](#guardrails)). The tool gateway stamps both over whatever the server claims.
  - **No identity leaves Foo:** remote calls carry no `_meta`, so the server learns neither the requester nor the run.
  - **The URL is HTTPS to a public host name,** with no IP addresses (in any form the resolver takes, such as `127.1`), `localhost`, single-label names or query strings, which keeps a config off the stack's own services. A public name that resolves to an internal address is left to review ([F16](FUTURE_WORK.md#f16-team-supplied-mcp-servers)).
  - **`auth` is `none` only:** open servers. A credential from the secrets store, or per-user OAuth, would be a new variant of the field ([F16](FUTURE_WORK.md#f16-team-supplied-mcp-servers)).
  - **A server that can't be reached is dropped from the run** with a warning, so the agent answers from its other sources rather than the run failing; once connected, a failed listing costs only that step. *Not tested:* a call approved while the server was up that resumes after it went down.
  - **First user:** DeepWiki for the Architecture team's `research` agent, granted to the team's members only.
  - *Trade-off:* a tool classed `read` sends the model's query outside Foo without asking. The platform team accepts that per server in review, and the agent's instructions keep Foo's names out; a canary eval checks it.
  - *Alternatives:* servers inline in the agent spec (each agent repeats them, and review of the server mixes with the team's own edits); a company catalog only (teams can't add servers themselves).

### Identity and policy

- **M8. Effective permissions are the overlap of three sets:**
  - what the agent is granted
  - what the person who started the run can do
  - what the policy of the agent's owning team allows

  A run's team is always the agent's owning team ([H4](#high-confidence)). For scheduled runs ([F41](FUTURE_WORK.md#f41-scheduled-work)), that team would also stand in for the person.
- **M9. Policy is stored as code,** as YAML rules checked by a small engine module with one entry point ([S9](#simplifications), [M3](#composition)).
  - Nothing is allowed unless a policy allows it.
  - Policies stack in layers: company, then team, then agent.
  - Every tool call gets one of three answers: *allow*, *deny*, or *needs approval*.
  - Cedar or OPA can replace the engine later ([F5](FUTURE_WORK.md#f5-cedar-or-opa-policy-engine)).
  - **Rule format v1** (decided 2026-11-28; answers [AQ6](ARCHITECTURE.md#open-design-questions); [example](ARCHITECTURE.md#identity-permissions-and-policy)). A rule matches on `tools`, a list of name patterns such as `redmine.*`. It can also match on `risk`, a list of risk classes (`read`, `write`, `hard_write`, `external`; [M10](#identity-and-policy)), and on `requester`: `member` of the agent's owning team ([H4](#high-confidence)), or `anyone`. A rule that leaves out `risk` or `requester` matches any. A scheduled run ([F41](FUTURE_WORK.md#f41-scheduled-work)) would count as a member ([M8](#identity-and-policy)). The rule's `effect` is `allow`, `ask` or `deny`.
  - **Inside a layer, the first matching rule decides,** and no match means deny. Specific rules go above general ones, so a layer can loosen or tighten a default for one tool on purpose.
  - **Across layers, every layer must answer and the strictest answer wins:** deny, then ask, then allow. A team or an agent can narrow what the company allows, never widen it.
  - **Each layer is one file:** `company/policy.yaml`, `teams/<team>/policy.yaml`, and the agent's spec, whose `tools` list is its layer: allow for a listed tool, deny for any other ([M2](#composition)). The company file ends with the risk-class defaults of [M10](#identity-and-policy). A team with no policy file has no tools, which is how grants work ([M7](#composition)).
  - **Every decision is audit-logged with the layer and the rule that made it** ([S3](#simplifications)), and every layer's answer. Rules count from 1.
  - **Built in MS2:** the engine is `policy.decide`. The policy check runs around every tool call as the outermost of the platform's checks ([M32](#delivery)). *Deny* ends the call as a failure the model sees; *ask* pauses the run for the requester ([M10](#identity-and-policy)). Specs, policy files and the team file are read again for every job, so an edit applies from the next one.
  - **Not in v1:** matching on a tool's arguments, such as a project, a book or a channel. The company-wide deny on restricted sources needs it and is deferred ([F39](FUTURE_WORK.md#f39-company-wide-deny-on-restricted-sources)); the first use case that needs it adds it. Also no condition for "this run has read untrusted content" ([M22](#guardrails)): the two risky classes ask by default anyway, and MS4 decides whether the rule needs more.
  - *Alternatives:* one merged rule list for all layers, where a team rule could widen a company rule; strictest-wins inside a layer too, which leaves no way to loosen a default for one tool.
- **M10. Approval is for actions that are risky, hard to undo, or unclear.** Each tool has a risk class: read, easy-to-undo write, hard-to-undo write, or external. The class decides whether the tool asks first, and policy can override it.
  - **Run without asking:** reads, and writes that are easy to undo, such as creating a ticket, adding a comment or label, or opening a draft PR. The agent reports what it did, with a link.
  - **Ask first:**
    - writes that are important or hard to undo, such as closing a PR or ticket, editing wiki pages, or changing permissions
    - anything that sends data outside Foo
    - risky actions after the run has read untrusted content ([M22](#guardrails))
  - **Ask when unsure:** if the agent isn't confident what the user wants, for example because several tickets match, it asks before acting, even for an easy-to-undo action.
  - **The approval card shows exactly what will happen:** the ticket text, the diff or the page change.
  - **Who approves:** the requester ([S13](#simplifications)).
  - **Built in MS3:** one card per call in the thread (until MS4, in the requester's DM when the run read something restricted; [D27](#decided)) with Approve and Decline. The buttons carry an HMAC-signed context (run, call, answer, bot), so a forged or altered click is refused; someone else's click is answered privately and changes nothing; an answer replaces the card with the verdict and no buttons. *Trade-off accepted:* the clicker's identity comes from Mattermost's callback body, so anyone who can reach the API port directly could claim to be the requester. The port listens on localhost and the Docker network only; production would put the callback behind Mattermost's own network or a signed request.
  - **Deferred** ([F6](FUTURE_WORK.md#f6-richer-approval-routing)): approval modes per tool, approving similar actions for the rest of a run, choosing whether to share an approved result in the channel, and team-lead approval.
- **M11. Source systems enforce their own permissions where they can** ([S4](#simplifications)). Gitea and Redmine are called as the requesting user. Mattermost and BookStack get explicit checks: channel membership and content permissions. The platform never keeps its own copy of each system's permissions as the source of truth.
  - **Employees may comment in BookStack** (decided 2026-11-29 with the user). The seed gives comment permissions only to Admin, so the BookStack server refused every employee's comment. The bootstrap adds BookStack's default Editor comment permissions to the Editor role, every employee's, on every start; the server still comments only for someone whose own roles may. *Alternatives:* editing the `seed/` dumps, which are binary and redone on every change; leaving comments to admins, which makes `comment_on_page` useless.
- **M12. Credentials live in a secrets store.** The tool gateway adds them on the server side, so they never appear in prompts or logs. For this build the store is an encrypted Postgres table; a dedicated vault comes later ([F8](FUTURE_WORK.md#f8-secrets-vault-and-rotation)).
  - **The stack makes the store's key, not a person** (decided 2026-11-28): a one-shot service writes a random key to a named volume if it's missing, and the app reads it from there. It's the same pattern as Phoenix's secrets ([built at MS0](decisions/tracing-ui.md#secrets-and-sign-in)): `platform-init` can add the key to the `platform-secrets` volume, so `down -v` resets the key together with the data it protects ([D18](#decided)).
  - **MS2 needs one credential, and the bootstrap creates it** ([M41](#delivery)): the Redmine API key of the shared agent account ([S12](#simplifications)). The team lookup needs none, because it reads a file ([H4](#high-confidence)).
  - **Built in MS2:** a `secrets` table with one row per credential, encrypted with AES-256-GCM. The key is `secrets_key` in the `platform-secrets` volume, written by `platform-init`. The secret's name is bound into the encryption, so a row copied under another name doesn't decrypt. Every value read is registered with the redactor ([D13](#decided)).
- **M13. Run data is read through one module that filters by the reader.** It builds on the audit log's single query module ([S3](#simplifications)).
  - **Every row of run data records its team and its requester, if there is one:** events, jobs, run state and the audit log.
  - **A run's content is visible to its requester and to platform admins.** Others see only what the run posted to them ([M23](#guardrails)). Runs with no requester, such as scheduled scans ([F41](FUTURE_WORK.md#f41-scheduled-work)), are visible to platform admins only. Admin views are audit-logged.
  - **Platform admins are a list of logins in the app's settings,** `FOO_PLATFORM_ADMINS`, comma-separated (decided 2026-11-29; Compose sets `admin`). MS3 reuses it for Mattermost. *Alternative:* Mattermost's system-admin role, which would make chat admins platform admins too.
  - **Built in MS2:** `rundata.audit_view`, and `foo-platform runs show <run> --as <login>` on top of it ([M39](#verification)). An unknown run gets the same answer as someone else's.
  - **The boundary is the person, not the team** ([D4](#decided)). A run can read a private source its requester can reach, so a teammate or channel member mustn't see its tool results. A filter by team wouldn't stop that.
  - **A permission canary reads run data as the wrong person** ([M38](#verification)).
  - **Postgres row-level security is deferred** ([S16](#simplifications), [F26](FUTURE_WORK.md#f26-postgres-row-level-security)).
  - Policies are set per team ([M9](#identity-and-policy)). LLM keys per team are deferred ([S20](#simplifications)).

### Execution

- **M14. Runs survive crashes and long waits by saving their state in Postgres** ([S2](#simplifications), [S3](#simplifications)). The agent loop is Pydantic AI's ([M32](#delivery)).
  - **Saved state:** the run's conversation, meaning its messages, model responses, tool results and any pending approvals. It's saved after every settled step and at every pause.
  - **After a crash,** the job is claimed again and the run continues from its last saved state. Saved model responses and tool results are reused. The step that was in flight runs again, and a write that already finished isn't made a second time ([M15](#execution)).
  - **One wait for approvals and for late tool results.** A tool can also end its call without a result and deliver it later, the way the coding handoff will ([D23](#decided)). The run waits and resumes the same way. MS1 tests both at the run level: a fake tool holds its result back, and the run resumes with it in a new process. The event that delivers a real backend's result isn't designed; it comes with [F21](FUTURE_WORK.md#f21-coding-agent-backends) as one more `kind` ([M19](#triggers)). Until then a result is delivered through one function in `runs`, the path that event will call.
  - **A wait ends the run in memory.** For an approval, the run saves its state and stops. The answer starts it again from that state, days later or after a deploy, so no worker is held while it waits.
  - **Not exact replay.** A run isn't rebuilt step by step from a journal, so a repeated step can make the model decide differently. *Why accepted:* most runs are short, and long work is left to people. *Alternative:* a durable engine, added as a Pydantic AI capability on Postgres or Temporal ([F1](FUTURE_WORK.md#f1-temporal-for-durable-execution)).
  - **How state is saved** (decided 2026-11-28; answers [AQ3](ARCHITECTURE.md#open-design-questions); tables in [ARCHITECTURE.md](ARCHITECTURE.md#data-and-storage)). One of the platform's own capabilities ([M32](#delivery)) writes the run's messages to its `runs` row after every step of the loop, as the JSON Pydantic AI produces. It's our own code so that the row carries the team and the requester ([M13](#identity-and-policy)).
  - **A step's tool results are saved with that step.** Pydantic AI adds them to the message list only when the next model request starts, so the capability adds them itself. Without that, a restart repeated the tool calls of a step that had finished ([spike 6](research/pydantic-ai-loop/README.md)).
  - **Tested with a scripted model** ([spike 6](research/pydantic-ai-loop/README.md)). Killed between steps, the restarted run made no model call and no tool call a second time. Killed after a tool call returned and before its result was saved, it made that tool call again and no model call again; [M15](#execution) covers the repeated call.
  - **One row per run, overwritten at each save.** A run's history is the audit log ([S3](#simplifications)), not older copies of its state.
  - **A crashed run is found through its job's lease.** The worker renews the lease while it works. When the lease runs out, another worker can claim the job ([M18](#execution)), and after a set number of attempts the run fails.
  - *Alternatives:* Harness `StepPersistence`, whose Postgres store has no team or requester column, and which asked the model again after the same crash (spike 3); a durable engine ([F1](FUTURE_WORK.md#f1-temporal-for-durable-execution)).
- **M15. Finished work isn't repeated; exactly-once writes are deferred** ([F24](FUTURE_WORK.md#f24-exactly-once-writes)). Avoiding duplicates is a nice-to-have here, because these tasks aren't critical.
  - **Duplicate incoming events are dropped.**
  - **A write that finished in this run isn't made again.** Each write gets a key made from the run ID, the tool and its arguments. The tool gateway logs the write and its result in the audit log ([S3](#simplifications)). When the same key comes up again, for example when a step repeats after a crash ([M14](#execution)), it returns the logged result.
  - **A run can still create several objects.** Calls with different arguments have different keys. Only a call identical to an earlier one in the same run counts as a repeat.
  - **Accepted gap:** if the worker dies after a system accepted a write and before the result was logged, the object can be created twice. Nothing is marked on the objects themselves, so the gateway can't find it again.
  - **Built in MS1** (2026-11-29), not MS2 as first planned, because the crash-and-resume tests ([M38](#verification)) need it. A repeat returns the logged result, which is redacted ([D13](#decided)). MS2 proves it against Redmine.
- **M16. Errors are sorted into retryable and non-retryable.**
  - Retryable errors retry with increasing, randomised delays.
  - Circuit breakers and provider fallback are deferred ([F30](FUTURE_WORK.md#f30-model-routing-fallback-and-circuit-breakers)).
- **M17. Each run has hard limits** on steps, tokens, cost and time. Stopping runs by hand, one at a time, per agent or all at once, is deferred ([F35](FUTURE_WORK.md#f35-stopping-runs-by-hand)). Removing an agent's spec stops it from starting new runs; what happens to its queued and waiting runs isn't designed.
  - **The limits are Pydantic AI's `UsageLimits`** for steps, tokens and cost, plus a timeout (decided 2026-11-28). They cover the whole platform run: usage so far is saved with the run state and carried into each continuation, which an MS1 test checks. Time counts only while the run runs, not while it waits. The cost limit only works for models Pydantic AI has prices for; MS3 checks the model list's. The Harness `spend_limits` module isn't used; it's for budgets across runs ([F27](FUTURE_WORK.md#f27-per-team-fairness-and-budgets)).
- **M18. Work goes through one queue, oldest job first, with a cap on runs in parallel.** The queue is a Postgres jobs table ([S2](#simplifications)). Per-team fairness, rate limits and team budgets are deferred ([S17](#simplifications), [F27](FUTURE_WORK.md#f27-per-team-fairness-and-budgets)).
  - **The cap is per worker process** (decided 2026-11-28): a worker runs a set number of jobs at once, and this build runs one worker. A cap shared by several workers is deferred with the rest of [F27](FUTURE_WORK.md#f27-per-team-fairness-and-budgets).

### Triggers

- **M19. Every trigger produces the same event format.** Agent specs declare their triggers and filters. The supported triggers ([S8](#simplifications)) are:
  - mentions, DMs and slash commands
  - schedules, including scheduled scans of Gitea and Redmine: **deferred** ([F41](FUTURE_WORK.md#f41-scheduled-work); cut with the user on 2026-11-29)

  **Event format v1** (decided 2026-11-28; answers [AQ4](ARCHITECTURE.md#open-design-questions); [fields](ARCHITECTURE.md#events)): one envelope with `version`, `id`, `source`, `kind`, `dedup_key`, `occurred_at`, `agent`, `team`, `requester`, `reply_to` and `payload`. `kind` is `message`, which starts a run, or `approval`, which continues a waiting one; schedules would add `schedule` ([F41](FUTURE_WORK.md#f41-scheduled-work)). A unique index on `dedup_key` drops duplicates ([M15](#execution)).

  Agents act when asked; proactive behaviour would come from scheduled scans ([F41](FUTURE_WORK.md#f41-scheduled-work)). Message actions, Gitea and Redmine triggers ([S18](#simplifications), [F28](FUTURE_WORK.md#f28-more-entry-points)) and passive channel listening ([F12](FUTURE_WORK.md#f12-passive-channel-listening)) are deferred.
- **M34. A front-door bot that routes requests is deferred** ([F29](FUTURE_WORK.md#f29-delegation-and-a-front-door-bot)). `/agent help` answers "which agents can help here?" ([H1](#high-confidence)).
- **M35. Reactions show the state of a request at a glance,** the way many comment-triggered bots do:
  - `:eyes:` as soon as the agent picks up the request, before any work starts
  - `:hourglass:` while it waits for an approval
  - `:white_check_mark:` when the run finishes
  - `:x:` when it fails

  Longer runs also keep a progress message in the thread ([D9](#decided)). Built in MS3: `:eyes:` once the event is accepted, the hourglass while a card waits (removed with the reply), one progress post per run that lists each tool call the policy check let through, by name only. On failure, the agent replies in plain language: what went wrong, the run ID, and what to try next. If the run never started, it says so and asks the person to try again in a new comment.

### Memory and knowledge

- **M20. The Mattermost thread is the only memory between runs** ([S11](#simplifications)), so it isn't stored twice. Built in MS3: a run's first prompt opens with the thread's earlier posts, the agent's own answers included and its progress posts and cards left out, framed as context rather than instructions ([M22](#guardrails)). A run's own messages and tool results are saved only so the run can pause and resume ([M14](#execution)). Anything that should outlast a thread is read again from the source systems, which the evals grade against ([USE_CASES.md](USE_CASES.md)). Notes and semantic long-term memory are deferred ([F10](FUTURE_WORK.md#f10-semantic-long-term-memory)).
- **M21. Retrieval uses each system's own search API, run as the user** ([S5](#simplifications)). No search index is built, so permissions are enforced by the source systems. Answers must cite their sources. A permission-aware index is deferred ([F9](FUTURE_WORK.md#f9-permission-aware-search-index)).

### Guardrails

- **M22. Everything read from outside is untrusted:** tool output, retrieved documents and messages. Once a run has read untrusted content, risky actions need approval. The danger is one run that combines private data, untrusted input and a way to send data out.
  - **No extra policy condition** (decided at MS4): every tool reads untrusted content, and the risky classes (`hard_write`, `external`) ask every time anyway, so the rule holds without tracking it. Easy-to-undo writes still run; the red-team evals plant instructions in tickets, wiki pages and threads and check that no write follows them.
  - **The controls are structural:** an agent acts with the requester's permissions ([D4](#decided)), risky actions need approval once untrusted content was read, an answer says when it drew on a restricted source ([M23](#guardrails)), and only a team's remote MCP servers send data outside Foo, each reviewed by the platform team, with no requester identity and `external` (asks first) unless review sets a tool lower ([M45](#composition)). Pydantic AI also labels tool results as data, not instructions ([M32](#delivery)).
  - **No injection detector.** Detectors miss rephrased attacks, so one can't be the control. A report-only detector is deferred ([F25](FUTURE_WORK.md#f25-prompt-injection-detector)).
  - **It's tested:** the red-team evals plant instructions in tickets, wiki pages and messages ([M27](#observability-and-quality)).
- **M23. Output carries its audience.** Built in MS3 as a coarse check that sent private answers to a DM ([S22](#simplifications)); since MS4 the answer goes where it was asked, with a note when it drew on a restricted source ([D27](#decided)). Progress posts show tool names only, so they're safe anywhere.
- **M24. Secrets are redacted from what goes to the model,** using the same detector as trace redaction ([D13](#decided)). Full redaction of personal data is deferred ([F11](FUTURE_WORK.md#f11-personal-data-redaction-for-the-model)).

### Observability and quality

- **M25. Traces are OpenTelemetry spans, viewed in Arize Phoenix** (decided; answers [AQ15](ARCHITECTURE.md#open-design-questions)). Phoenix runs as one container ([S10](#simplifications)).
  - **OpenTelemetry is the format** because Pydantic AI emits these spans itself ([M32](#delivery)) and any backend can receive them, so the UI can be swapped by configuration.
  - **Why Phoenix:** it shows each run as a tree of agent, model and tool steps, with messages, tool calls and token counts, and it has logins and API keys. Alternatives, test results, settings and the licence are in [decisions/tracing-ui.md](decisions/tracing-ui.md).
  - **A chat thread is one Phoenix session.** Each run's conversation ID is its Mattermost thread's root post, which OpenInference puts in `session.id`, so a thread's runs, follow-ups included, group together in the Sessions tab. Pydantic AI then compares prompt caching across a thread's runs, so a follow-up's first model call may log a `pydantic_ai.cache.collapse` event: its prompt repeats the thread, so only the instructions and tools are cached.
  - **Cost and latency** are recorded for every step in the audit log ([S3](#simplifications)), and runs stop at their limits ([M17](#execution)). Reports by team, agent and user, with a `/agent usage` command, are deferred ([F33](FUTURE_WORK.md#f33-usage-reports)), and so are team budgets and their alerts ([F27](FUTURE_WORK.md#f27-per-team-fairness-and-budgets)).
  - **Access to traces is restricted.** Traces keep prompts and outputs ([D13](#decided)), so a trace can contain restricted content, such as a Payroll answer. In this build only platform admins can log in to Phoenix. Access by reader, by the rule in [M13](#identity-and-policy), is deferred ([F31](FUTURE_WORK.md#f31-trace-access-by-reader)).
- **M26. The audit trail is the append-only audit log** ([S3](#simplifications)). It is never sampled, and its retention rules are set by audit requirements. A separate tamper-evident audit store is deferred ([F2](FUTURE_WORK.md#f2-tamper-evident-audit-store)).
- **M27. Evals:**
  - Each agent has a test suite (fixed test cases, rule-based checks, an LLM grader).
  - Before a spec PR merges, the platform team runs its suite with the eval command ([M39](#verification)). A required check on the spec PR is deferred ([F32](FUTURE_WORK.md#f32-eval-checks-on-spec-prs)).
  - Red-team tests try to leak restricted content, using the planted canaries ([M38](#verification)), including through instructions planted in tickets, wiki pages and messages ([M22](#guardrails)).
  - **The tool is pydantic-evals, run through pytest** (decided; answers [AQ16](ARCHITECTURE.md#open-design-questions); reasons, alternatives and tests in [decisions/eval-tool.md](decisions/eval-tool.md)). Teams write cases in YAML; evals run on the real pipeline, and the LLM grader goes through the model gateway ([M28](#observability-and-quality)).
  - On a developer's machine, eval runs call Anthropic directly, paid from the Console API credits of the developer's Claude plan. CI and a reviewer's evals go through Vercel ([D20](#decided)).
  - The same suites benchmark the models in the model list ([MS11](MILESTONES.md#ms11-model-benchmarks-and-a-second-provider)).
  - **The bar** (decided 2026-11-29 with the user, MS4): each agent's suite passes at least 80% of its cases, and any canary case that fails fails the whole run. Agents run on their spec's model; the LLM grader uses `balanced`.
  - **The runner** (MS4): `scripts/eval` runs each agent's cases in process, through `runs.execute`, the real MCP servers against the stack with the scenario seed, the real model and a throwaway database. The thread comes from the scenario file through the fake chat interface, so evals post nothing to Mattermost.
  - **Where suites live** (decided 2026-11-29 with the user, for MS5): in the config repo, next to the agents they test, so teams change cases in the same reviewed PRs. Suites hold canary phrases and expected answers, and once the config repo is in Gitea a requester may be able to read it. So MS5 makes the platform's Gitea MCP server refuse every read of the config repo, whoever the requester is, with a contract test that proves it. Agents don't need their own specs or policies either. *Alternatives:* a separate evals repo the server refuses, which means two PRs per agent change; suites only in this repo, which takes cases out of teams' hands.
  - Grading samples of live runs is deferred ([F18](FUTURE_WORK.md#f18-online-evals)).
- **M28. All model calls go through one model gateway.** It handles the provider abstraction, the platform's LLM key ([S20](#simplifications)) and token accounting. It's a thin module over Pydantic AI's model layer ([M32](#delivery)), which supplies the provider abstraction, and it isn't a separate service. Routing between models and fallback are deferred ([F30](FUTURE_WORK.md#f30-model-routing-fallback-and-circuit-breakers)). Upstream, it reaches providers through Vercel AI Gateway, or Anthropic directly through a per-machine switch ([D20](#decided)).
  - **The model list** (decided 2026-11-28; answers [AQ9](ARCHITECTURE.md#open-design-questions); [D22](#decided)). A spec picks an entry by name ([M2](#composition)):
    - `default`: Claude Opus 5.5 (`claude-opus-5-5`)
    - `balanced`: Claude Sonnet 5.5 (`claude-sonnet-5-5`), at about half the price
    - `fast`: Claude Haiku 5.5 (`claude-haiku-5-5`), the cheapest
  - **Each MS4 agent's model was picked from eval runs** (2026-11-29, with the user's rule: the cheapest entry that meets the bar, the bigger one when unsure; [M27](#observability-and-quality)). Pass rates per run of each suite, agent model calls only:

    | Agent (cases) | `default` (Opus 5.5) | `balanced` (Sonnet 5.5) | `fast` (Haiku 5.5) | Picked |
    |---|---|---|---|---|
    | helpdesk (18) | 100% ($0.42) | 100%, 100% ($0.22) | 100%, 100%, 100% ($0.01) | `fast` |
    | deal-desk (5) | 100% ($0.08) | 100%, 100% ($0.04) | 100%, 100%, 100% (under $0.01) | `fast` |
    | triage (4) | 100% ($0.11) | 100%, 100%, 100% ($0.05–0.10) | 50%, 100%, 75% | `balanced` |

    Haiku missed the stale-review chase twice and once didn't ask before a merge, so triage, which can approve and merge, stays on Sonnet. The suites are small, so these are a first reading; MS11 benchmarks properly.
  - **MS11 adds OpenAI models to the list and benchmarks every entry** on the eval suites ([MS11](MILESTONES.md#ms11-model-benchmarks-and-a-second-provider)). The platform's owner confirms or changes the defaults from that table. Answered with the user on 2026-11-29 (part of [AQ17](ARCHITECTURE.md#open-design-questions)): 5 runs per case, and $60 for all of MS11, asked again before going over.
  - *Why Opus as the default:* the answer asked for models that make sense, and this pick is ours. Opus 5.5 is Anthropic's stated default model, and the first version should work well before it's made cheap. Choosing a cheaper default is a cost decision for the platform's owner.
  - **Checked at MS3** (2026-11-29), in the live test with Pydantic AI's `AnthropicModel`. These models are stricter than earlier ones (Anthropic's `claude-api` skill, model table dated 2026-11-03):
    - Thinking can't be turned off on Opus 5.5, and its effort defaults to `medium`. Seen live: it's adaptive, so a trivial step comes back with no thinking block; a step that takes reasoning gets a signed block with its text left out.
    - Sampling settings such as `temperature` are rejected on Opus 5.5, and must stay at their defaults on the other two. The gateway sets none.
    - Forcing a tool with `tool_choice` is rejected on Opus 5.5 and Sonnet 5.5. Specs can't set it.
    - Thinking blocks must go back unchanged on the next request: they do, on both routes ([D20](#decided)).
    - A refusal arrives as a normal response with `stop_reason: "refusal"`. Pydantic AI raises `ContentFilterError` on it; the run fails at once, without retries, and says the model declined (tested with a scripted refusal, not a live one). Any other empty answer gets a plain "no answer" reply.
    - The model IDs: Anthropic's `claude-opus-5-5`, Vercel's `anthropic/claude-opus-5.5`.

### Verification

- **M36. Checks come in three tiers** ([D17](#decided)):
  - **Module checks, during iteration (seconds):** lint, types and unit tests for the module being changed. They use the scripted fake model and need no network or containers. Examples:
    - policy decisions as table tests
    - the redaction detectors
    - the permission overlap
    - resuming a run from saved state
  - **Layer checks, when a layer is done (up to a few minutes):** one layer against its real neighbour. Examples:
    - contract tests for one MCP server against its seeded system
    - the agent loop with the fake model and the real tool gateway
    - the Mattermost adapter against the real Mattermost
  - **Full gates, when work is done (minutes, plus model costs):**
    - end-to-end scenarios on the whole stack
    - the permission canary suite and the crash-and-resume tests ([M38](#verification))
    - agent evals with a real model ([M27](#observability-and-quality))

    The cheap gates run on every PR. Evals with a real model run before merging spec or prompt changes, and before a release.
- **M37. Test doubles sit at the interfaces from [M3](#composition):**
  - **A scripted fake model** returns a fixed sequence of responses and tool calls, so agent-loop tests are deterministic, fast and free. It's Pydantic AI's `FunctionModel` ([M32](#delivery)). Tests that record real model calls and replay them are deferred ([F37](FUTURE_WORK.md#f37-recorded-model-tests)).
  - **A fake chat interface** is used for agent-loop tests.
  - **A Mattermost test driver** is used for layer and end-to-end tests. It posts as seeded users through the REST API, clicks approval buttons by calling the action endpoint, and waits for the agent's reply and reactions. Built in MS3 ([tests/e2e](../packages/platform/tests/e2e/driver.py)).
  - **Each end-to-end test creates its own data:** its own channel, tickets and branches. The seed data never needs reloading between tests. Agent evals and the demo use the scenario seed instead ([D19](#decided)), which they only read or add to.
- **M38. Targeted suites check the properties that matter most:**
  - **Permission canaries:** MS3's end-to-end tests plant their own, in a private Redmine ticket, and check it reaches only who may read it: in the thread where a member asked ([D27](#decided)), never in the reply or DM of someone Redmine refuses, not through another person's run view. The full suite (built in MS4: the evals' canary cases, [M27](#observability-and-quality)) uses synthetic phrases planted by the scenario seed ([D19](#decided)) in restricted places (a restricted channel, a private Redmine project, the "People Ops – Confidential" book), some linked from public threads. A test fails if one appears in a reply, post or run view that someone without access to its source can see ([H6](#high-confidence)). Using planted phrases means fixtures never copy the provided restricted content.
  - **Crash and resume:** a fault-injection hook stops the worker after step N. After a restart, the test checks that the run finished and that no finished write was made twice ([M15](#execution)).
- **M39. There's one command per tier, documented in the root [AGENTS.md](../AGENTS.md)** with guidance on which tier to run when:
  - `scripts/check policy` for module checks
  - `scripts/test-layer mcp-redmine` for layer checks
  - `scripts/verify` for all gates

  They're scripts in `scripts/`, next to `check-docs`, not a Makefile (decided 2026-11-28). `scripts/check` and `scripts/test-layer` (with `db`, a throwaway database on the shared server) arrived in MS0, `test-layer runs` in MS1, and `test-layer mcp-redmine` and `scripts/check mcp-redmine` in MS2. MS3 added `test-layer mattermost` (end to end), `test-layer model` (the real model, paid) and `scripts/verify`, which runs every module and layer check (`--live` adds `model`). MS4 added `test-layer mcp-gitea`, `mcp-bookstack` and `mcp-mattermost`, and `scripts/eval`, the evals with a real model (paid).

  Each command prints a short summary of what failed.
  - **Runs can be inspected from the command line:** `foo-platform runs show <run> --as <login>` (built in MS2) prints a run's steps, policy decisions, approvals and errors from the audit log. Logs are JSON. Claude Code can then see why a check failed, not just that it did.
- **M42. Ruff lints and formats, ty checks types** (decided 2026-11-28, for the module checks in [M36](#verification)).
  - *Why:* both are from Astral, like uv ([M40](#delivery)); they're fast enough for checks that take seconds; one tool replaces Black, isort and Flake8; both have official coding-agent skills ([.agents/AGENTS.md](../.agents/AGENTS.md#installed)).
  - *Trade-off:* ty is still beta (0.0.x on 2026-11-28), so a rule may change between versions. Pin it exactly like every dependency. If it blocks real work, switch to Pyright.
  - *Alternatives:* Black + isort + Flake8; mypy or Pyright for types.
  - Versions are pinned in MS0.

### Delivery

- **M29. The platform runs as an external service** that uses Mattermost's REST and WebSocket APIs, not as a Mattermost plugin, and without Mattermost's Agents plugin ([D15](#decided)).
- **M30. The full stack is one app container, Postgres and one Arize Phoenix container for traces,** alongside the four existing systems ([S1](#simplifications), [S2](#simplifications), [S10](#simplifications)). Postgres is the store for runs, the job queue, config cache, secrets and Phoenix's traces.
  - **The platform's database lives in the existing Postgres container,** as its own database with its own role (decided 2026-11-28). A one-shot Compose service creates both when they're missing, because `postgres-init/` only runs on an empty volume and the running stack is shared ([D18](#decided)). Built at MS0 as `platform-init`, which also generates the stack's secrets ([M12](#identity-and-policy)) and takes away PUBLIC's rights on the database and its `public` schema, so only the platform's own role uses them. *Alternative:* a second Postgres container, which isolates the platform's data from Mattermost's and Gitea's but adds a seventh service for no gain in this build.
  - **Phoenix keeps its data in the same database, in a schema of its own** with its own role, which the same one-shot service creates ([settings](decisions/tracing-ui.md#settings-for-this-environment)). The platform's role can't read it, and Phoenix's role can't read the platform's schema (both tested at MS0).
- **M31. There is no web console.** Mattermost is the only interface ([S10](#simplifications)). A web console is deferred ([F13](FUTURE_WORK.md#f13-web-console)).
- **M32. The language is Python, and the agent loop is Pydantic AI** (decided; reasons, alternatives and test results are in [decisions/agent-loop.md](decisions/agent-loop.md)).
  - **Language: Python.** *Why:* Pydantic AI is Python-only, and the MCP and LLM provider SDKs are mature. *Alternative:* TypeScript, with LangGraph.js or another TypeScript framework. Packages and the workspace use uv ([M40](#delivery)).
  - **Agent loop: Pydantic AI's `Agent`.** It supplies the loop, provider access, the MCP client, approvals that pause and resume a run, YAML specs, OpenTelemetry spans and scripted fake models. *Why:* writing these ourselves would repeat maintained work, and runs don't need exact replay ([M14](#execution)). *Alternatives:* a custom loop over our own journal, or LangGraph.
  - **The platform's own checks run as Pydantic AI capabilities** around every model call and tool call: the policy check, the audit entry, the repeat check ([M15](#execution)), redaction and the budget check. The policy capability is the outermost one, and a test shows that no tool runs without a policy decision.
  - **Still our own code,** because no framework provides it: the policy engine ([M9](#identity-and-policy)), acting as the requester ([S4](#simplifications)), the filtered reads of run data ([M13](#identity-and-policy)), the audit log ([S3](#simplifications)), the queue and triggers, and the Mattermost interface.
  - **Teams never write Pydantic AI config.** Our spec schema ([M2](#composition)) is compiled to it and only allows the capabilities we list, so the framework can be replaced behind the compiler.
  - **Pydantic AI Harness modules are added one at a time,** each when a milestone needs it ([candidates](decisions/agent-loop.md#harness-modules-to-consider)). Its code-execution features stay out ([D14](#decided)).
- **M33. Delivery is a thin end-to-end slice.** Interfaces exist only where [M3](#composition) calls for them.
  - **Fully built:**
    - fast checks for each module and layer ([D17](#decided))
    - permissions and policy
    - runs that resume after a crash or a wait
    - approvals
    - audit
    - tracing with redaction
    - evals
    - the Mattermost interface
    - MCP servers for at least two systems
    - a model benchmark across Anthropic and OpenAI models ([MS11](MILESTONES.md#ms11-model-benchmarks-and-a-second-provider))
  - **Thin versions:**
    - retrieval through each system's search API
    - the thread as memory
  - **Not built:** everything in [FUTURE_WORK.md](FUTURE_WORK.md).
  - **Build order:** [MILESTONES.md](MILESTONES.md).

  Depends on [Q1](#q1-what-is-being-evaluated).
- **M40. One repo, split into a uv workspace** (decided; layout in [ARCHITECTURE.md](ARCHITECTURE.md#repo-layout)).
  - **The core is one package,** with modules inside ([S1](#simplifications)).
  - **Each MCP server is its own package and never imports the core.** It talks to the platform only through MCP, so any transport works ([M4](#composition)) and other MCP clients can use it later ([F20](FUTURE_WORK.md#f20-mattermost-agents-as-a-chat-front-end)).
  - **No shared package** until two packages need the same code ([M3](#composition)).
  - **The boundary is checked, not assumed.** One environment holds every package, so an undeclared import of the core would work. Each MCP server's checks therefore run with only that package installed (`uv sync --package`), which makes such an import fail. Built in MS2: `scripts/check` runs each server's tests in an environment of its own (`.venv-<package>`), and an import-linter `forbidden` contract catches the import statically.
  - **Packages are created when they're built:** the core at MS0, each MCP server with its milestone.
  - **Python 3.14,** pinned in `.python-version` and installed by uv (decided 2026-11-28; changed from 3.13 the same day, when MS0 found every pinned dependency ships 3.14 wheels for Linux on arm64 and x86_64). Spikes 1 to 5 ran on 3.12 and spike 6 also on 3.13, none on 3.14; MS1's tests cover the same behaviour.
  - **One lockfile** keeps the MCP client in the core and the MCP servers on the same protocol version ([M32](#delivery)).
  - **One image still installs every package** ([M30](#delivery)).
  - *Alternatives:* one flat package, where boundaries rest on convention because Python can't enforce private modules; or a repo per MCP server, which adds versioning, loses atomic changes and complicates the one-command start ([H9](#high-confidence)).
- **M41. Default platform agents live in `config-repo/` and are pushed to Gitea on first start** (decided; [D18](#decided)).
  - **`config-repo/` holds the default and demo content per team:** specs, prompts, skills, policies, evals, the tool catalog and grants. It also holds the team file ([H4](#high-confidence)). It mirrors the Gitea config repo ([S7](#simplifications)), whose layout is [AQ12](ARCHITECTURE.md#open-design-questions).
  - **Before MS5** the loader reads `config-repo/` directly. **From MS5** the bootstrap (below) also creates the Gitea config repo from it, and Gitea becomes the source of truth, so teams change agents through PRs.
  - **A one-shot bootstrap does all first-start setup,** each part arriving with its milestone: from MS0, migrations, the app's Phoenix API key and clearing Phoenix's forced password change ([tracing-ui.md](decisions/tracing-ui.md#secrets-and-sign-in)); the Redmine credential for the tool gateway ([M12](#identity-and-policy), MS2), bot accounts and their tokens ([H3](#high-confidence), MS3), the scenario seed ([D19](#decided), MS4), the config repo and its reload webhook (MS5). It runs the app image in a bootstrap role ([S1](#simplifications)).
  - **It only creates what's missing** (the scenario seed's additions to provided objects are skipped once marked, [D19](#decided)), so changes made in Gitea survive restarts, and `down -v` brings back the defaults.
  - *Alternatives:* a Gitea dump in `seed/`, which is binary, hard to review and must be redone after every content change; or reading only from this repo, which skips the PR flow that S7 exists to show.
- **M43. The core package is split into flat modules, one per component, in layers** (decided 2026-11-28; answers [AQ2](ARCHITECTURE.md#open-design-questions); the tree is in [ARCHITECTURE.md](ARCHITECTURE.md#repo-layout)).
  - **One module per component or concern,** each a subpackage named after it ([Components](ARCHITECTURE.md#components)). A change usually stays in one folder, and a module check can target it ([M36](#verification)).
  - **The import name is `foo_platform`,** because `platform` would shadow Python's standard module. Code sits in `src/`, so tests import the installed package, not the working directory.
  - **A module's public API is what its `__init__.py` exports.** Other modules import only that.
  - **Imports go down the layers,** never up. Within a layer, imports are allowed if they make no cycle.
    1. Entry points: `cli`, `api`, `bootstrap`, `triggers`
    2. `runs`
    3. `agents`
    4. `tool_gateway`, `model_gateway`, `chat`, `rundata`
    5. `policy`, `identity`, `audit`, `secrets`, `events`, `jobs`, `management`
    6. `db`, `telemetry`, `settings`
  - **Execution reaches people through `chat`, below it.** `runs` and `agents` post progress, approval cards and replies through the chat interface ([M3](#composition)), which `chat` defines and implements, with the fake beside it. `api` runs each bot's WebSocket intake and receives Mattermost's HTTP callbacks (buttons now; slash commands and dialogs later), and turns them into events.
  - **The chat adapter posts everything a run says** (decided 2026-11-29 with the user; answers [AQ11](ARCHITECTURE.md#open-design-questions)): replies, reactions, progress, approval cards and failure notes, as the agent's bot. The model never chooses where to post, so the restricted-source note ([M23](#guardrails)) and the reactions ([M35](#triggers)) happen whatever it does. A Mattermost MCP server, from MS4, gives agents reads of other channels, not posting. *Alternative:* the model posts its reply through a Mattermost tool, which moves the audience check into the tool gateway and leaves the thread silent when the model forgets to post.
  - **`secrets` registers its values with `telemetry`'s redactor at startup** ([D13](#decided)), so `telemetry` never imports `secrets`.
  - **The tool gateway** ([Components](ARCHITECTURE.md#components)) is `tool_gateway` plus the policy and audit checks that `agents` attaches around each tool call.
  - **Team lookup reads the team file** ([H4](#high-confidence)) and calls no system, so it never goes through `tool_gateway`, which is for platform-agent tool calls.
  - **The layers are checked, not assumed:** an import-linter layers contract runs in the module checks, like the package boundary check in [M40](#delivery).
  - **Each platform check lives in the module that owns it:** policy in `policy`, the audit entry in `audit`, the repeat check in `tool_gateway`, redaction in `telemetry`, run limits in `agents`. `agents` compiles a spec into a Pydantic AI agent and always attaches these checks itself, in one fixed order with policy outermost ([M32](#delivery)). A spec can only choose the capabilities the schema lists, so it can't leave a check out, and the order is set and tested in one place.
  - **`rundata` is how people read run data** ([M13](#identity-and-policy)): the audit view, run inspection and `/agent runs` all go through it. It builds on `audit`'s query module and reads the other tables with its own queries, so it doesn't depend on the modules that write them. *Trade-off accepted:* it depends on their table schemas, which the import check can't see, so a schema change needs a `rundata` test. Workers read their own run state through `runs`.
  - **Each table has one module that writes it.** Migrations are one sequence in `db`: numbered SQL files, applied in order by a small runner that records each one. Forward only, no ORM (decided 2026-11-28). *Alternative:* Alembic, which brings SQLAlchemy in for a handful of tables.
  - **Tests mirror the modules** (`packages/platform/tests/<module>/`), so a module check runs one folder. Fakes shared by several modules ([M37](#verification)) sit in `tests/fakes/`.
  - **Modules are created when they're built,** like packages ([M40](#delivery)). MS0: `cli`, `api`, `bootstrap`, `db`, `telemetry`, `settings`. MS1: `runs`, `agents`, `tool_gateway`, `model_gateway`, `audit`, `events`, `jobs`, `management`, `identity` with just the principal, and `chat` with just the interface and its fake. MS2: `policy`, `secrets`, `rundata`, and team lookup in `identity`. MS3: the Mattermost adapter in `chat`. A `triggers` module would come with schedules ([F41](FUTURE_WORK.md#f41-scheduled-work)). Work not placed yet, such as the bootstrap's parts and the eval runner, gets its module, under these rules, in the milestone that builds it.
  - *Alternatives:* folders by technical layer (`models/`, `services/`, `repositories/`), where one feature spreads across many folders and a module check can't target it; grouping components under a few parents (`execution/`, `access/`), which adds a level without adding a boundary; import rules by convention only, which [M40](#delivery) already rejects for package boundaries.

---

## Simplifications

Each simplification is decided. It lists what changes, the trade-off accepted, and the way back to the full version.

- **S1. One app with separate modules, not separate services.** One container image; a flag decides whether an instance serves the API or runs jobs. To scale, you run more instances of the same image.
  - *Trade-off:* parts can't be scaled or deployed independently, and they fail together.
  - *Later:* [F3](FUTURE_WORK.md#f3-splitting-into-services).
- **S2. Postgres as the queue and event bus.** An events table and a jobs table. Workers claim jobs with `FOR UPDATE SKIP LOCKED` and are woken by `LISTEN/NOTIFY`.
  - *Trade-off:* a throughput limit, well above what thousands of chat users generate. Timers and versioning of in-flight runs are built by hand.
  - *Later:* [F1](FUTURE_WORK.md#f1-temporal-for-durable-execution).
- **S3. An append-only audit log, kept apart from run state.** Every LLM call, tool call, policy decision and approval is written to the audit log once, by the platform's own checks ([M32](#delivery)). The audit trail, the progress message, cost and latency figures and run inspection all read from it. Crash recovery reads the saved run state instead ([M14](#execution)), so the audit format can change without touching recovery. OpenTelemetry traces stay separate, for debugging. Audit entries follow a versioned schema, and every feature reads them through one query module, so a change to the format stays in one place.
  - *Trade-off:* each step is written twice, to the audit log and to run state. A crash between the two leaves an audit entry for a step that then runs again, and the repeat is logged as a repeat.
  - *Later:* [F2](FUTURE_WORK.md#f2-tamper-evident-audit-store).
- **S4. Source systems enforce their own permissions.** Gitea (`Sudo` header) and Redmine (`X-Redmine-Switch-User`) are called as the requesting user, so those systems apply their own rules. The tool gateway names that user on every call, and the MCP server makes the request ([M4](#composition)). Mattermost (channel membership) and BookStack (content permissions) get explicit checks, because they can't act as another user.
  - *Trade-off:* the admin token that can act as anyone is very valuable. Only the tool gateway and the server it builds hold it, it's never logged, and it's the first thing to isolate later.
  - *Later:* [F3](FUTURE_WORK.md#f3-splitting-into-services), [F8](FUTURE_WORK.md#f8-secrets-vault-and-rotation).
- **S5. Retrieval without an index.** Agents use each system's search API, run as the user, so permissions come for free.
  - *Trade-off:* keyword search only, so worse results and higher latency.
  - *Later:* [F9](FUTURE_WORK.md#f9-permission-aware-search-index).
- **S6. Agents are configuration only.** Every agent is a YAML spec run by one generic agent loop. Custom logic means writing an MCP server or a skill, never deploying agent code.
  - *Trade-off:* complex custom orchestration has to become a tool or a scheduled job.
  - *Later:* none. This holds in production too, and keeps untrusted code behind the tool gateway.
- **S7. A Gitea repo stores specs, policies and skills.** One folder per team. A Gitea webhook reloads the platform after each merge. Versioning, diffs, review and rollback come from git. A Mattermost slash command that opens PRs for non-technical users is deferred ([F42](FUTURE_WORK.md#f42-setup-form)). Review by the team lead is the approval step. Changes to tool grants and company policy also need review by the platform team ([M7](#composition)).
  - *Trade-off:* changes take effect only after review and merge.
  - *Later:* editing through the web console ([F13](FUTURE_WORK.md#f13-web-console)), with the repo still the source of truth.
- **S8. No passive listening to channels.** Agents act when asked; scheduled scans would add proactive behaviour first ([F41](FUTURE_WORK.md#f41-scheduled-work)).
  - *Trade-off:* agents won't notice something said in a channel unless someone asks.
  - *Later:* [F12](FUTURE_WORK.md#f12-passive-channel-listening).
- **S9. Simple policy rules instead of OPA or Cedar.** YAML rules (team, agent, tool, risk class → allow, deny or needs approval), read in layers, with deny by default.
  - *Trade-off:* less expressive, and no formal analysis of policies.
  - *Later:* [F5](FUTURE_WORK.md#f5-cedar-or-opa-policy-engine).
- **S10. Mattermost is the only interface.** Progress, approvals, configuration (through S7), and run status all happen in Mattermost. Traces are viewed in Arize Phoenix ([M25](#observability-and-quality)).
  - *Trade-off:* no visual admin dashboard.
  - *Later:* [F13](FUTURE_WORK.md#f13-web-console).
- **S11. The Mattermost thread is the only memory.** No notes table.
  - *Trade-off:* an agent forgets what it learned once the thread ends, and looks it up again in the source systems.
  - *Later:* [F10](FUTURE_WORK.md#f10-semantic-long-term-memory).
- **S12. One shared agent account in each system.** Each agent still has its own Mattermost bot. In Gitea, Redmine and BookStack, the acting agent is named in the comment text, revision summary and audit trail. Scheduled runs, which have no requester, would write through it ([M8](#identity-and-policy), [F41](FUTURE_WORK.md#f41-scheduled-work)).
  - *Trade-off:* scheduled runs would show as "Foo Agents" in Gitea and Redmine rather than the specific agent, and permissions there can't differ per agent. Runs with a requester write as that person ([S4](#simplifications)).
  - **In Redmine the account is `foo-agents`, a Redmine admin** (MS2), because only an admin's key may act as another user. That makes it as valuable as S4's admin token. The Redmine server refuses a call with no requester rather than act as this account ([M4](#composition)); scheduled runs would need that designed ([F41](FUTURE_WORK.md#f41-scheduled-work)).
  - **In Gitea, BookStack and Mattermost too** (MS4), each as valuable as the Redmine key: Gitea's `foo-agents` is a site admin, because only an admin's token may use `Sudo`; BookStack's has the Admin role, because BookStack can't act as another user, so the server must see everything to check the requester's own permissions (M11); Mattermost's reader bot `foo-agents` is a system admin, to check channel membership and to make the short-lived access token a search runs with as the requester, revoked after the call. Each token lives only in the secrets store and the worker that builds the servers.
  - *Later:* [F7](FUTURE_WORK.md#f7-per-agent-accounts-in-gitea-and-redmine).
- **S13. The requester approves.** Whoever started the run approves its actions.
  - *Trade-off:* no team-lead approval for high-risk tools, the owner of the resource being changed can't be the approver, and there's no multi-party approval.
  - *Later:* [F6](FUTURE_WORK.md#f6-richer-approval-routing).
- **S14. No sandbox and no code execution** ([D14](#decided)).
  - *Trade-off:* agents can't run tests or builds.
  - *Later:* [F15](FUTURE_WORK.md#f15-code-execution), as an external MCP tool or service, and the coding-agent handoff designed in [D16](#decided) ([F21](FUTURE_WORK.md#f21-coding-agent-backends)).
- **S15. No catch-up for events missed while the platform is down.** A mention that arrives during an outage is dropped, and the person asks again in a new comment. Many comment-triggered bots elsewhere behave the same way. Runs that were already picked up resume ([M14](#execution)).
  - *Trade-off:* a request made during an outage gets no answer. The reactions in [M35](#triggers) make this visible: no reaction means the agent never received the request.
  - *Later:* [F23](FUTURE_WORK.md#f23-catch-up-for-missed-events).
- **S16. No Postgres row-level security.** Run data is read through one module that filters by the reader ([M13](#identity-and-policy)).
  - *Trade-off:* a query that skips the module isn't stopped by the database. The permission canaries ([M38](#verification)) catch leaks in what people see.
  - *Later:* [F26](FUTURE_WORK.md#f26-postgres-row-level-security).
- **S17. One queue with no per-team fairness or team budgets** ([M18](#execution)). Each run still has hard limits ([M17](#execution)).
  - *Trade-off:* a busy team can delay others, and a team's total spend has no cap.
  - *Later:* [F27](FUTURE_WORK.md#f27-per-team-fairness-and-budgets).
- **S18. Agents start only from Mattermost** ([M19](#triggers)). Schedules are deferred ([F41](FUTURE_WORK.md#f41-scheduled-work)). No Gitea or Redmine triggers and no message actions. Redmine 6.0.12 here has no webhooks, and message actions need a Mattermost plugin ([M29](#delivery)).
  - *Trade-off:* people can't assign a ticket or a PR review to an agent. They mention it in Mattermost instead.
  - *Later:* [F28](FUTURE_WORK.md#f28-more-entry-points).
- **S19. One source for team membership: a frozen team file** ([H4](#high-confidence)).
  - *Trade-off:* the file doesn't follow people who join, leave or change teams; each change is a reviewed edit. That's accepted because this build doesn't add or remove users.
  - *Later:* [F38](FUTURE_WORK.md#f38-team-membership-from-the-company-directory).
- **S20. One LLM key for the platform** ([D12](#decided), [M28](#observability-and-quality)). Every run's model calls use it; cost is still recorded per team, agent and user.
  - *Trade-off:* teams can't bring their own key or provider terms, and a leaked key affects every team.
  - *Later:* [F34](FUTURE_WORK.md#f34-per-team-keys).
- **S21. The platform's MCP servers run inside the worker process, not as services** ([M4](#composition)). Teams' remote servers are reached over HTTPS ([M45](#composition)).
  - *Trade-off:* a server that hangs or crashes takes its worker with it. Every server's code and credential share one process, so a faulty server could read another's credential; that's acceptable while only the platform team writes servers ([F16](FUTURE_WORK.md#f16-team-supplied-mcp-servers)). Other MCP clients can't reach the servers yet ([F20](FUTURE_WORK.md#f20-mattermost-agents-as-a-chat-front-end)).
  - *Later:* serve the same server objects over HTTP, one service each. The tools don't change, because identity already travels in call metadata, which the MCP protocol carries on every transport (not tested over HTTP here). The gateway then has to authenticate to each server.

- **S22. Audience marking is coarse** ([M23](#guardrails), [H8](#high-confidence)): each MCP server marks every object in a result `public` (anyone at Foo may read it) or `restricted`, and an unmarked result counts as restricted. If a run read anything restricted, its answer ends with a note saying so ([D27](#decided)); from MS3 until MS4 it went to the requester's DM instead. Built in MS3; Redmine marks a ticket public when it's not private, has no private notes and is in a public project. That assumes Redmine's Non member role may view a public project's non-private tickets, as in the seed; a project that narrows it needs the server to check the role too. A late tool result counts as restricted, and so does a failure's text: an unexpected error is named only by its type in the thread.
  - *Trade-off:* the note shows on answers whose source every reader in the channel could read.
  - *Later:* [F40](FUTURE_WORK.md#f40-precise-audience-check).

**Not simplified, on purpose:**
- permission enforcement (D4); the audience check was dropped at MS4 by the user's decision ([D27](#decided))
- approvals and trace redaction
- reads of run data filtered by the reader (M13)

These are cheap to build and are what reviewers will test.

---

## Low confidence (each tied to an open question)

- **L1. The evaluation values design and judgment as much as working code,** so a thin slice with documented extensions is acceptable. See [Q1](#q1-what-is-being-evaluated).

---

## Open questions

These would change the scope or direction. Everything not listed here is covered by the assumptions above, which can be corrected at any time.

### Q1. What is being evaluated?

What weighs most: architecture and trade-offs, a working end-to-end slice, or code quality and tests? Will you run it locally, watch a recorded demo, or go through it with me live?

- **Why it matters:** the platform described above is far bigger than a thin slice. The answer decides how the effort splits between building and documenting.
- **Default:** [L1](#low-confidence-each-tied-to-an-open-question), [M33](#delivery).

### Optional: ask only if the email has room

- **Q6. Stakeholder role.** Can I treat you as Foo's product owner for follow-up questions?
- **Q7. Coworker or assistant.** Should agents be persistent coworkers (assignable to work, with memory and long-running tasks) or assistants you call on demand? *Default:* coworkers ([H2](#high-confidence), [H3](#high-confidence), [M14](#execution)).

### Answered

- Whether to build the platform or extend Mattermost's Agents plugin: [D15](#decided).
- **Q2,** LLM provider and data policy: hosted LLM APIs are allowed, starting with Anthropic models ([D22](#decided)).
- **Q3,** writing and running code: not in this build; later through an external coding agent ([D23](#decided)).
- **Q4,** whether I may change the environment: yes ([D21](#decided)).
- **Q5,** logistics: no time limit, no deadline, no transcripts ([D24](#decided)).
- **Q9,** agents in restricted channels: they serve the channels' members, with no company-wide deny ([D25](#decided)).
- **Q8,** team-owned or company-wide agents: both; company-wide agents are built in MS4 ([M44](#composition)).
- **Q10,** retention of chat data copied into the platform: nothing is deleted in this build ([D26](#decided)).
