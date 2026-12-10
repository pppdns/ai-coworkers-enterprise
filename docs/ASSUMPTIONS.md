# Decisions and assumptions

What the platform commits to, how sure we are of each point, which simplifications are chosen, and the questions still open. Each item has an ID so the other docs and the code can refer to it; IDs are stable, so numbers have gaps where items were removed. Features that are cut for now but planned are in [FUTURE_WORK.md](FUTURE_WORK.md) (IDs `F`). The build order is [MILESTONES.md](MILESTONES.md) (IDs `R`).

The project started on 2026-11-28 as a prototype for a fictional company and became an open source project on 2026-11-30 ([D29](#decided)). Items written before that may still refer to the first seed, whose names left with it in [R8](MILESTONES.md#r8-move-agents-tests-and-evals-to-the-new-seed) and [R9](MILESTONES.md#r9-remove-the-old-seed).

**Terms:** here, "agent" means a platform agent, one of the coworkers the platform runs for a company's teams. "Coding agent" in [D16](#decided) and [F21](FUTURE_WORK.md#f21-coding-agent-backends) means the external coding tool platform agents hand tasks to. The coding agents that build this repo are covered in [AGENTS.md](../AGENTS.md#terms). A **connector** is the platform's integration with one company tool, such as Mattermost or Gitea ([D30](#decided)).

**Confidence levels**

| Level | Meaning |
|---|---|
| **Decided** | Committed requirements and choices, made with the project's owner. |
| **High** | Strongly implied by the goals; unlikely to change. |
| **Medium** | The standard choice for a production agent platform. Cheap to revise. |

The **Simplifications** (`S`) are decided too. Each trades a small capability for a large reduction in complexity, and each has a documented path back to the full version.

---

## Decided

### Direction

Decided with the user on 2026-11-30, when the project was repurposed. The build order that follows from them is [MILESTONES.md](MILESTONES.md).

- **D29. An open source platform with a fixed, developer-maintained set of agents and connectors.** A company runs it against its own tools; its developers extend it in code. Teams don't add agents, tools or MCP servers themselves.
  - **Built-in agents first:** `help-bot` (company-wide), and the team agents ([M44](#composition)) `triage-bot` (engineering) and `deal-bot` (sales), which exist (renamed in R8), and `support-bot`, added in [R14](MILESTONES.md#r14-more-agent-skills), and `standup-bot` for team digests ([R15](MILESTONES.md#r15-scheduled-work)).
  - **Natural names** (decided in R5): the agents become `help-bot`, `triage-bot` and `deal-bot`, renamed in code and in chat in [R8](MILESTONES.md#r8-move-agents-tests-and-evals-to-the-new-seed).
  - **Why:** reviewed code and specs are simpler and safer than per-team configuration, and the platform's value is in the connectors, the checks and the agents that come with it.
  - *Replaces:* team self-service through a config repo in Gitea (the removed S7), teams' remote MCP servers (M45, removed in R3), the setup form and self-service grants.
  - *Alternatives:* keep the config repo but limit merges to admins; a deployment folder where operators add specs but no tools. Both keep a second way to change agents that this stage doesn't need.
- **D30. Integrations are connectors, grouped by type, added in code.** The types are `chat`, `git`, `tickets` and `docs`, with more as needed. A deployment enables the connectors for the tools it uses.
  - **The first set is self-hosted and open source:** Mattermost (chat), Gitea (git), Redmine (tickets), BookStack (docs), the four the platform already supports. They run in the development stack, so iteration needs no accounts or network. Wiki.js 2.5 (docs), the first connector built from the kit, followed in R13; it runs in the development stack with its connector off, and evals swap it in for BookStack.
  - **Hosted tools come later,** each as its own small milestone, starting in [R19](MILESTONES.md#r19-popular-connectors), with our own MCP servers ([D43](#decided), [F45](FUTURE_WORK.md#f45-hosted-connectors)). GitHub (git) and Linear (tickets) were built offline in R19a, from the vendors' docs, and wait for R19b to be checked live.
  - **A connector is a plain object in one list in code** ([M3](#composition)): no plugin discovery until someone outside the repo needs to add one. Built in R4 (`connectors.CONNECTORS`).
  - **Its settings are its own** (decided in R4): `COWORKERS_<NAME>__<FIELD>`, such as `COWORKERS_REDMINE__URL`, read by the connector's own settings model, so the core's settings name no tool. A connector is on only with `COWORKERS_<NAME>__ENABLED=true`; an enabled one without a required setting stops the start, naming it, so a half-configured connector never starts quietly broken.
    - *Alternatives:* `COWORKERS_CONNECTORS__REDMINE__URL`, longer, with secrets in a plain map until each connector reads its part; the flat `COWORKERS_REDMINE_URL`, which keeps every new connector editing the core's settings; on whenever its URL is set, where a typo turns it off silently.
  - **Chat is a connector type like the others** (decided with the user in [R10](MILESTONES.md#r10-chat-as-a-connector-type), 2026-12-01). A chat connector also implements the chat interface people are heard and answered through, and sets the rule its bot names follow. Its read MCP server is part of the same connector, so specs, grants and evals keep their `mattermost.*` tools. Every agent is reached through the enabled chat connector, so no spec field says how it's reached, and `needs: [chat]` still means it needs chat tools. At most one chat connector is enabled; a second stops the start.
    - *Alternatives:* the read server as its own tool connector, which renames every tool block, grant and eval for a split nobody needs yet; a spec field for reach (`reached_by: [chat]`), or `needs: [chat]` without a tool block, both worth having only once agents are reached by other triggers ([F41](FUTURE_WORK.md#f41-scheduled-work)); several chat connectors at once, which needs routing each answer back through the connector its event came from, with only one connector to test it on.
  - **Where a bot is reached beyond its team's channel is the chat connector's setting** (decided with the user in [R14](MILESTONES.md#r14-more-agent-skills), 2026-12-02): `COWORKERS_MATTERMOST__BOT_CHANNELS`, bot name to channel names, which the bootstrap keeps on every start. Specs stay free of a company's channel names.
    - *Alternatives:* a spec field naming channels, which ties product content to one company's chat; a person adding each bot by hand, which a reset loses ([D18](#decided)).
- **D31. Each connector keeps its own tools** (`gitea.get_file`, `redmine.search_issues`). There's no shared tool contract per type.
  - **Why:** each tool's API and permissions differ, a shared contract would be the lowest common denominator, and vendors' own MCP servers could be reused as they are (since [D43](#decided), only where they fit).
  - **Revisited in [R13](MILESTONES.md#r13-connector-kit-and-the-first-new-connector)** (decided with the user, 2026-12-02), when docs got a second connector: native tools stay, and two things keep a second connector cheap.
    - **Eval checks name the type** (`docs.get_page`), and loading a suite maps each to the one enabled connector of that type; with none or two, or a missing tool, the suite fails to load. Suites run unchanged on another connector (`scripts/eval --swap`).
    - **The kit's convention:** a new connector reuses its type's tool names and argument shapes where its tool allows ([adding.md](connectors/adding.md)), so the agents' prompts work unchanged. Nothing enforces it.
  - *Trade-off:* specs and policies still get a tool block and grants per connector, so a new connector edits each agent and team that uses its type.
  - *Alternatives:* a shared contract per type (`tickets.search`), which the second connector didn't need; type-named grants and blocks in specs and policies, which would hide which tool a run calls from policy and audit.
- **D32. Agents are YAML specs in this repo, resolved against the enabled connectors.** A spec names the connector types it needs and gives a tool block per connector it supports. At start an agent resolves to the enabled connectors' blocks, and is off, with a log line saying why, if a type it needs has none. Built in [R4](MILESTONES.md#r4-connector-registry-and-agent-resolution) (schema v2, [M2](#composition)): an agent that's off gets no bot, and a message for it starts no run.
  - *Alternative:* agents as Python code, which loses the readable, validated spec.
- **D33. Team membership comes from a connector named as the directory, with a YAML file as the fallback.** Built in [R11](MILESTONES.md#r11-identity-mapping-and-the-directory).
  - **How:** `COWORKERS_DIRECTORY=<connector>` names it; unset, the team file is the directory ([H4](#high-confidence)). A connector that can be one says how (`Connector.directory`). Redmine can: a person's teams are their Redmine user's groups, named by team id, found through their own Redmine account ([D38](#decided)). A person may be in several teams; policy counts them a member of each.
  - **Read on every job, failing closed** (decided with the user on 2026-12-01): membership is asked again for each job, as the team file is read. A directory that can't be read makes the requester no member for that job, with a warning, so unknown membership grants nothing a member-only rule would. A directory named but off, or a connector that can't be one, stops the start.
  - **Development uses Redmine's groups** (changed with the user on 2026-12-01, from the file): they match the team file member for member, and evals and the stack then exercise the live path every day. The team file stays generated and checked (`scripts/seed teams`), for the fallback, the fakes and tests. *Not chosen for development:* Gitea's teams leave out people with no git account; Mattermost Team Edition has no user groups, and its team channels gain anyone who posts there.
  - *Alternatives:* a file only, which goes stale as people move; no teams, which drops team agents and team policy; falling back to the file when the directory is down, which can grant membership someone has lost.
- **D34. The development seed is our own fictional company,** replacing the first seed ([R5](MILESTONES.md#r5-seed-design-the-company-and-the-format)–[R9](MILESTONES.md#r9-remove-the-old-seed)).
  - **Meterwise** (`meterwise.example`), a usage-based billing API, chosen with the user in R5. Its files are in `dev/seed/` ([format](../dev/seed/README.md), [the company](../dev/seed/BIBLE.md)), checked offline by `scripts/seed check`. *Rejected:* Pied Piper, HBO's brand, in a public repo.
  - **A B2B SaaS company:** one product, about 50 people in 6–8 teams, and a rich history: roughly 1,500 chat posts in real threads, 8–12 repos with commits, PRs and reviews, about 200 tickets and 80 wiki pages.
  - **Authored, committed and deterministic:** the company and every thread, ticket, PR and page are YAML and Markdown files in the repo, drafted with a model once and then reviewed and edited by hand. Every start produces the same data, so tests and evals can rely on exact facts.
  - **Written through each tool's API** by each connector's dev seeder, so a new connector seeds the same company.
  - **A believable timeline:** dates are offsets from today, backdated where the tool supports it, so stale reviews, old runbooks and stuck requests look their age.
  - **For development, tests, evals and demos only.** No product code, default or prompt names the company; a real deployment brings its own data.
  - *Alternatives:* a large generated company (slow to seed, hard to review); new database dumps (opaque, tied to tool versions, no help for new connectors); content generated by a model on each start (costly and not reproducible).
- **D35. Resets are fast through a local snapshot of the seeded tools.** The first start seeds through the APIs; a script then saves the tools' volumes locally, keyed by a hash of each tool's inputs (its Compose services, the seeder code and the seed files). Later resets restore it in seconds, and a changed input rebuilds it. Each connector can also be seeded alone. Since R6b the snapshots live in a machine-wide cache outside the repo, `~/.cache/coworkers/seed/`, shared by every worktree, as the seed's Compose project is ([dev/devseed](../dev/devseed/AGENTS.md)). Since R7 a second stage, the content, is snapshotted on top of the structure. It's rebuilt rather than reconciled when its inputs change ([R7](MILESTONES.md#r7-seed-content-engines-per-connector-then-storylines)).
  - *Alternatives:* always seeding through the APIs (minutes per reset); published prebuilt images (a release pipeline, tied to tool versions).
- **D36. A neutral working name now, the final name later.** One rerunnable script renames packages, env prefix, image and Compose project ([R2](MILESTONES.md#r2-rename-to-a-neutral-working-name)), so the final name is one more run.
- **D37. Apache-2.0,** for a permissive license with a patent grant, the common choice for infrastructure companies deploy.

### Platform

- **D1. A production-grade platform for agents, built to be extended and combined.** Not a single bot. Company-wide and team agents run side by side ([M44](#composition)); which agents exist is decided in code ([D29](#decided)).
  - A single agent that people talk to, routing to the others, may come later ([F29](FUTURE_WORK.md#f29-delegation-and-a-front-door-bot)).
- **D2. Human approval** for actions above a risk threshold. Approvals happen inside the conversation. Reads and easy-to-undo actions don't need approval ([M10](#identity-and-policy)).
- **D3. An append-only audit trail** of every action: who did it, on whose behalf, the policy decision, and the approval.
- **D4. Strict permission enforcement.** An agent never lets the person who asks reach anything they couldn't access directly. No raising your own privileges through an agent. Where the answer is posted is the requester's choice and responsibility ([D27](#decided)).
- **D5. Serves people with different technical skills.** Anyone uses agents in chat. Developers write agents, connectors and policies ([D29](#decided)).
- **D6. Platform capabilities:**
  - guardrails, evals and tracing
  - cost and latency tracking
  - durable memory: the thread plus saved run state ([M14](#execution), [M20](#memory-and-knowledge))
  - MCP support, skills, RAG and tools
- **D7. Resilience:** retries, runs that survive crashes by resuming from their last saved step, finished writes that aren't repeated, and explicit error handling ([M14](#execution), [M15](#execution)).
- **D8. Policy-as-code permissions based on teams,** extensible and flexible.
- **D9. Progress is visible to the user** while a run is in progress.
- **D10. Agents can be started by events and by people.** Today they start from people in chat and from schedules ([R15](MILESTONES.md#r15-scheduled-work), [M19](#triggers)); other events are deferred ([S18](#simplifications)).
- **D11. Risky tools run in isolation.** The platform runs no code ([D14](#decided)), so no sandbox is built yet.
- **D12. API keys and credentials are kept separate** per team and per agent. **Deferred:** one LLM key for the platform ([S20](#simplifications)), and one shared account per tool ([S12](#simplifications)), held in the secrets store ([M12](#identity-and-policy)). Each agent still has its own chat bot ([H3](#high-confidence)). [F34](FUTURE_WORK.md#f34-per-team-keys) adds keys per team and per agent.
- **D13. Highly sensitive values are masked in traces, logs and the audit log.**
  - **Masked:** credentials and secrets (API keys, tokens, passwords, private keys, connection strings, session cookies, auth headers), plus payment card numbers, bank account numbers and government IDs.
  - **Not masked:** emails, usernames, user IDs, prompts and model outputs. Debugging and evals need them. Nor is a span's `session.id`, the chat thread's ID ([M25](#observability-and-quality)): every other session ID is masked as a cookie.
  - **Where:** redaction runs inside the process, in the tracing and logging pipeline, before anything is exported. It covers span attributes, events, tool arguments and tool results.
  - **How values are found:** by known field names (`authorization`, `api_key`, `password`, …), by known secret formats, and by exact match against values held in the secrets store.
  - **Replacement:** a typed marker (`[REDACTED:api_key]`) with a short hash, so the same value can still be traced across spans without being revealed.
- **D14. No code execution.** Code execution can be added later as an MCP tool or external service ([F15](FUTURE_WORK.md#f15-code-execution)). The platform would treat it as a black box: it records the inputs, outputs, artifacts, duration and cost of each call in the audit log, but not the tool's internal state.
- **D15. The platform is built on its own, not on a chat tool's AI plugin,** such as Mattermost's Agents plugin.
  - **Why not:** such plugins cover the conversation side, not the platform side: no scheduled or event triggers ([D10](#decided)), no documented durable runs or idempotency ([D7](#decided)), no policy-as-code by team ([D8](#decided)), no evals, audit records without tool arguments and results ([D3](#decided)), features gated by the chat tool's license tiers, and they only work inside one chat tool, which [D30](#decided)'s chat connectors rule out. Combining one with the platform would split runtimes, policy, audit and traces in two ([S3](#simplifications)).
  - **Ideas borrowed from Mattermost's:** tools run as the person who started the conversation; per-tool approval modes (deferred, [F6](FUTURE_WORK.md#f6-richer-approval-routing)); only the requester approves; numbered version history per agent; bot posts must be explicitly marked before they can trigger an agent.
  - **Kept compatible:** the connectors' tools are standard MCP servers ([M4](#composition)), so another MCP client could use them later ([F20](FUTURE_WORK.md#f20-mattermost-agents-as-a-chat-front-end)).
- **D16. Coding work is handed to an external coding agent** through one `coding-agent` MCP server. The platform agent gathers the context and writes the brief; the coding agent works out the implementation and returns a PR. **Deferred:** not built. [F21](FUTURE_WORK.md#f21-coding-agent-backends) builds this design, starting with the stub backend.
  - **Tools:** `start_coding_task`, `get_coding_task` and `cancel_coding_task`.
  - **The brief:** the repo and base branch, the task, acceptance criteria, and the context the calling agent collected (the thread, linked tickets, PRs and wiki pages). That context was read as the requester, so it already respects their permissions ([M8](#identity-and-policy)).
  - **The result:** a branch and a draft PR, a summary, cost and duration. A person reviews and merges; the coding agent never merges. A platform agent merges only when the requester asks and approves it, as the requester ([D28](#decided)).
  - **A long-running job:** starting a task returns a job ID and the run waits, the same way it waits for an approval ([M14](#execution)). It resumes when the backend calls back or a status check finds the job finished. A repeated call in the same run returns the logged job instead of starting a second one ([M15](#execution)).
  - **Permissions:** the requester must be able to push to the repo, checked as that user ([S4](#simplifications)). A task only opens a draft PR, which is easy to undo, so it starts without approval ([M10](#identity-and-policy)). It asks first when the intent is unclear, when the task's budget cap is above the limit set by policy ([M17](#execution), [M9](#identity-and-policy)), or when the backend is hosted outside the company, which makes it *external*. The backend gets a short-lived token for that one repo. It never gets the user's credentials or the gateway's admin token.
  - **Backends sit behind a `CodingAgentBackend` interface** ([M3](#composition)). The stub accepts the brief, waits briefly and returns a canned result, so approval, waiting, resuming and the reply in the thread can be tested end to end.
- **D17. Every module and layer can be verified on its own, quickly.**
  - **During implementation,** checks cover only the module or layer being changed and finish in seconds, so a coding agent can change, check and fix in a tight loop.
  - **Full gates run less often,** depending on how slow and expensive they are: when a piece of work is done, before merging to `main`, or before a release. Full gates are end-to-end scenarios, crash tests and evals with a real model.
  - Details are in [Verification](#verification).
- **D18. Everything the platform, its tests, evals and demos rely on is reproducible from the repo.** Deleting every Docker volume and running the one-command start, `scripts/up` (R9), brings it all back: the seed's tools are filled from local snapshots or seeded, then accounts, tokens and bots are made by start automation that only creates what's missing. Nothing may depend on state made by hand. The rule for coding agents is in [AGENTS.md](../AGENTS.md#working-on-this-repo).
- **D19. Removed in R9.** It layered eval scenarios on the first seed; [D34](#decided)'s development seed and its storylines replaced it in R8b, and R9 deleted the files and their ledger.
- **D20. Upstream model calls go through Vercel AI Gateway, with a per-machine switch to call Anthropic directly.**
  - **How:** the model gateway ([M28](#observability-and-quality)) calls Vercel's Anthropic Messages endpoint with Pydantic AI's `AnthropicModel`, not its `vercel:` provider, which goes through the OpenAI format and can lose prompt caching and thinking blocks.
  - **Why:** it adds no markup to token prices, and it's config, not a dependency: keys and accounting stay in our module.
  - **The switch** is for local evals and for anyone with only an Anthropic key. Without it, everything goes through Vercel, including CI.
  - **Verified on 2026-11-29** (`scripts/test-layer model`, a two-turn run with tool calls through each route): Vercel sends signed thinking blocks back unchanged, later requests read the prompt cache, and the run is priced like a direct one. Caching uses per-block breakpoints (instructions, tool definitions, the last message), which both routes accept.
  - **Settings:** `COWORKERS_LLM_ROUTE` is `vercel` (the default) or `anthropic`; the keys are `COWORKERS_AI_GATEWAY_API_KEY` and `COWORKERS_ANTHROPIC_API_KEY`, which Compose hands to the worker alone: in a deployment from its `.env` ([D39](#decided)), in development from `AI_GATEWAY_API_KEY` in the root `.env`. Without a key the stack still starts, and runs fail saying what to set. The model list keeps Anthropic's IDs; the gateway turns them into Vercel's (`anthropic/claude-opus-5.5`) and prices Vercel's answers under Anthropic's ID.
  - *Alternatives:* Pydantic AI Gateway, which logs only to Logfire, and we chose Phoenix ([M25](#observability-and-quality)); calling the provider directly by default; LiteLLM, ruled out after its supply-chain compromises. Details: [research](research/model-gateway/README.md).
- **D22. Company data may be sent to hosted LLM APIs.** Model calls go to a hosted provider through [D20](#decided). Each deployment brings its own key.
  - **Anthropic models first,** with sensible defaults ([M28](#observability-and-quality)). OpenAI models and benchmarks come in [R17](MILESTONES.md#r17-model-benchmarks-and-a-second-provider); they need the Vercel key, because the switch only reaches Anthropic ([D20](#decided)).
  - Self-hosted models stay deferred ([F17](FUTURE_WORK.md#f17-self-hosted-models)).
- **D23. Platform agents don't write or run code.** That includes docs and config edits through PRs. Coding work is left to people.
  - **Later, the platform still won't run code itself** ([D14](#decided)). Coding work goes to an external coding agent through MCP ([D16](#decided)), which gets the prompt and the context as text ([F21](FUTURE_WORK.md#f21-coding-agent-backends)).
  - **The build keeps that way open:** tools are only MCP servers ([M4](#composition)), so the handoff is one more server; a run can wait for a tool's late result the same way it waits for an approval ([M14](#execution)); the `external` risk class exists ([M10](#identity-and-policy)).
- **D25. Platform agents serve the members of restricted channels, within [D4](#decided); there's no company-wide deny.** A deny on restricted sources isn't easy ([F39](FUTURE_WORK.md#f39-company-wide-deny-on-restricted-sources)).
  - **What protects restricted content:** every tool call runs with the requester's own permissions ([D4](#decided), [S4](#simplifications)), an agent only listens in channels it was added to ([H3](#high-confidence)), and the permission canaries test for leaks ([M38](#verification)). Where an answer is posted is the requester's responsibility ([D27](#decided)).
  - *Trade-off:* restricted content that a requester can read can reach the hosted model ([D22](#decided)). It also stays in that run's saved state, audit entries and trace ([D26](#decided)). The requester and platform admins can read the first two ([M13](#identity-and-policy)); only platform admins can read traces ([M25](#observability-and-quality)).
- **D26. The platform deletes no run data yet.** Run state, the audit log and traces keep chat text. Retention is [F36](FUTURE_WORK.md#f36-retention-of-run-data), needed before production.
- **D27. An answer goes where it was asked; the requester is responsible for that audience** (decided 2026-11-29). A mention in a channel is answered in its thread, a DM in the DM, approval cards included.
  - **Why:** few channels have members who can all read a source, so a DM fallback sent nearly every answer to a DM. The requester chose the channel, and could paste what they can read there themselves.
  - **What stays:** every tool call runs as the requester, so they never learn more than they could reach ([D4](#decided)); each server still marks results `public` or `restricted` and the gateway logs it ([S22](#simplifications)); an answer that drew on a restricted source ends with a one-line note saying so.
  - *Trade-off:* restricted content can reach channel members who can't read its source, when the requester asks there. A cautious deployment would want a precise audience check ([F40](FUTURE_WORK.md#f40-precise-audience-check)).
  - **Tested:** the real model keeps a restricted answer out of a thread when someone else asked in it first, and gives it when asked directly. The note in the thread is tested with the scripted model only (`test-layer mattermost`).
  - *Alternatives:* a DM fallback; a "post in thread" button on the DM answer; an `internal` audience tier that posts automatically.
- **D28. Platform agents may approve and merge PRs, asking first, as the requester** (decided 2026-11-29). `gitea.approve_pr` and `gitea.merge_pr` are hard-to-undo writes ([M10](#identity-and-policy)): every call shows an approval card, and the git tool runs it as the requester, so its branch protection, required approvals and refusal of self-approval apply. Agents never write code ([D23](#decided)).
  - *Why:* approving and merging need no coding, and people ask for both in chat ([UC4](USE_CASES.md#uc4-chase-a-stale-pr-review)).
  - *Trade-off:* a merge moves code to the default branch. The card and the requester's own permissions are the controls.
  - **Where writes are the bot's** ([D42](#decided)), an approval would be the bot's review, not the person's, so such a connector has no `approve_pr` (GitHub, decided 2026-12-03 with the user). Its `merge_pr` checks the requester may merge, asks with the card, and merges as the bot.
- **D38. A person is their chat login; the platform finds their own account in each tool** (decided 2026-12-01, [R11](MILESTONES.md#r11-identity-mapping-and-the-directory)).
  - **The chat login is the person's name everywhere in the platform:** events, runs, the audit log, approvals and `COWORKERS_PLATFORM_ADMINS`. Nothing stored changed.
  - **Their account in another tool is, in order:** the connector's override (`COWORKERS_<NAME>__ACCOUNTS`, a JSON map from chat login to account, decided with the user as a setting rather than a file, so a deployment is connector settings only, [R12](MILESTONES.md#r12-dev-stack-and-deployment-split)); the same login, where the connector matches by login (`MATCH_BY=login`); else the one account there with their chat account's email (`MATCH_BY=email`, the default), compared without case. In the chat tool the account is the login. BookStack has no usernames, so there the account is the email.
  - **Email matching trusts the chat tool's emails,** so they must be ones people can't set themselves: managed by an admin or an identity provider, or verified. A tool's side only counts an address its owner can't just claim: Gitea's primary, verified email; Redmine's and BookStack's, which only admins set in the seed. Where that doesn't hold, use `MATCH_BY=login` or overrides. An account an override names belongs to that person only and is never found by email for someone else. *Not done yet:* refusing a chat email the chat tool hasn't verified, which the development Mattermost doesn't track (its `RequireEmailVerification` is off and seeded users have no verified flag).
  - **No match is no account,** never the chat login instead, which in that tool may be someone else's. The tool gateway fails that call ("the requester has no account in …") without calling the tool; a lookup that errors fails the call too. Answers are kept 60 seconds per process.
  - **The mapping lives in the platform** (`connectors.ToolAccounts`), not the MCP servers: each server gets its tool's account in `_meta.act_as` and the chat login in `_meta.requester` (for credits), and stays free of the core ([M40](#delivery)). Each connector declares its access strategy: `as_user` (Redmine, Gitea: the tool acts as the account, [S4](#simplifications)) or `checked` (BookStack, Mattermost: the server checks the account's permissions, [M11](#identity-and-policy)). `coworkers-platform whois <login>` shows the result.
  - *Alternatives:* each MCP server looking people up by email itself, which spreads the override table across four packages; an email as the platform's name for people, which changes every stored requester and the admins list; falling back to the login, unsafe as above.
- **D39. A deployment is one Compose file with the platform alone, two env files, and the bootstrap setting the tools up with their admin login** (decided 2026-12-01, [R12](MILESTONES.md#r12-dev-stack-and-deployment-split); [deploy/](../deploy/README.md)).
  - **`deploy/compose.yaml`** runs Postgres, `platform-init`, Phoenix and the app's three roles, and nothing else; it names no tool and no development value. The development stack is the same file with the seed's settings and tools (the root `docker-compose.yml`, [dev/](../dev/seed/README.md)), so what developers run is what operators run.
  - **Two operator files:** `coworkers.env`, the settings every app role reads (connectors, directory, admins, limits); `.env`, the secrets, each interpolated only into the service that needs it, so only the worker gets the LLM key and only the bootstrap the tools' admin logins, as before. *Alternatives:* one env file for every role, which hands every role every secret; a mounted settings file, which needs loading code the env already gives.
  - **The bootstrap sets each tool up with its admin login** ([M41](#delivery)), on the first start and whenever a credential must be made again (a new agent's bot, a token that stopped working); between those, the admin logins can be removed. A setup guide per connector says what it makes and changes there ([docs/connectors/](connectors/README.md)). It changes nothing in a tool but its own accounts and Mattermost's settings (three, and its OAuth provider with the web console's OAuth app when the console is on, [D41](#decided)): the BookStack role change the seed needed moved to the seed. *Alternative:* the operator makes the accounts and tokens by hand and gives them as settings; it works with SSO-only tools, but needs more code and steps, and Mattermost's bots per agent would be made by hand.
  - **The image carries no development data:** the seed's engine is in `dev/devseed`, its team file in `dev/` (a path setting, [H4](#high-confidence)), and the eval suites stay out of the image.
- **D40. A run nobody asked for acts as its bot's own account in each tool; a bot's access is the tool's own groups** (decided 2026-12-02 with the user, [R15](MILESTONES.md#r15-scheduled-work)).
  - **Who a run acts as:** someone who asks is the run's principal, in every tool, as before ([D4](#decided), [D38](#decided)). A run with no requester, such as a scheduled one ([F41](FUTURE_WORK.md#f41-scheduled-work)), acts as its agent's bot: the chat tool's bot, and in each other tool a non-admin account of its own. The tool gateway names it in the call's metadata and marks it `as_bot` ([M4](#composition)).
  - **Access is configured per connector,** with `COWORKERS_<NAME>__BOT_GROUPS`: each bot and the tool's groups it's in (Redmine groups, Gitea `org/team`, BookStack roles, Wiki.js groups; Mattermost's channels stay `BOT_CHANNELS`). The bootstrap makes the account and keeps it in exactly those groups on every start, and disables a bot dropped from the setting; `bot_accounts` records the accounts it made, by their id in the tool; it takes over no other, even with the bot's email, and a run acts only as the recorded account. A bot sees what its groups are granted, not what the team's people reach one by one (a repo they're each collaborators on). The platform keeps no permissions of its own ([M11](#identity-and-policy)): a level such as read-only is a group the tool grants that way. A bot the setting doesn't name has no account there, and its calls fail with that reason.
  - **Where a tool can't act as the requester (BookStack, Wiki.js), every write is the bot's** (decided 2026-12-02 with the user, R15c). The server checks the requester's own permission first, as before, then writes with the bot's own credential, so the tool checks the bot's too and shows it as the author; the text still names the requester. The bootstrap keeps that credential in the secrets store (`<connector>.bot.<bot>`): a BookStack API token, which BookStack gives only to a role with "Access system API" that the operator makes and names in the bot's `BOT_GROUPS` (the platform changes no role), or a Wiki.js password it sets on the bot's account. A bot with none there can't write: the call fails and says why, and the bootstrap logs a warning.
  - **A bot writes only where it's a member:** group membership alone doesn't confine writes, because Redmine's non-member role lets any account file in a public project and any org account may comment on a repo that isn't private. So for an `as_bot` call the Redmine server checks the bot's project memberships and the Gitea server the repo's push permission before any write; BookStack and Wiki.js already check the account's own roles and groups.
  - **In hosted tools, a bot is an app** (decided 2026-12-03 with the user, [R19](MILESTONES.md#r19-popular-connectors)): a GitHub App per bot, a Linear OAuth app per bot (an app actor, not a paid seat). The operator makes and installs each and grants its access in the tool (its repos, its teams); the bootstrap only checks its credential, records it and keeps it in the secrets store, so `BOT_GROUPS` doesn't apply there (`BOT_APPS` names them). A run nobody asked for reads and writes with that app's token, so the tool applies the app's access. *Alternatives:* a user account per bot, as here, which GitHub and Linear can't make through their APIs and which may be a paid seat each; one app for every bot, which gives all bots one access set.
  - **Nobody can approve a call in such a run,** so policy's *ask* is a refusal there, audit-logged as a denial that asked ([M10](#identity-and-policy)).
  - **One bot, one access set.** A bot that serves several teams sees all their places, so a digest per team is a bot per team ([R15](MILESTONES.md#r15-scheduled-work)).
  - *Alternatives:* the schedule's owner, a named person every call runs as, which ties a team's digest to one person; the shared admin account limited by the platform to a map of each team's repos and projects (F41's first sketch), which needs argument matching in policy ([M9](#identity-and-policy)) and puts all of [D4](#decided) on that check.
- **D41. The web console is for platform admins, who sign in through the chat tool; its pages are rendered by the api** (decided 2026-12-03 with the user, [R16](MILESTONES.md#r16-web-console)).
  - **Platform admins only** (`COWORKERS_PLATFORM_ADMINS`, [M13](#identity-and-policy)): they operate and debug the platform. Anyone else who signs in is refused, with no session and nothing shown, and the admin check runs on every request. People who ask agents stay in chat, where the answers and approval cards are ([D27](#decided)); their own runs in the console are [F46](FUTURE_WORK.md#f46-requesters-own-runs-in-the-console). *Alternative:* everyone sees their own runs and admins all, as F13 first sketched; no use case needed it, and it needs per-person views and canaries.
  - **Sign-in through the chat tool**, since a person is their chat login ([D38](#decided)): the chat connector's `SignIn`; Mattermost is an OAuth 2.0 provider, and the bootstrap registers the console as a trusted OAuth app with `COWORKERS_CONSOLE_URL`'s callback. The token gives the login and is ended at once; the platform keeps no chat session. The console's session is a cookie signed with `console_key`, which `platform-init` makes. *Alternatives:* a one-time link a bot sends in chat, which needs an intake path besides runs and puts sign-in links in chat; an OIDC identity provider, which adds a service and a login mapping to the dev stack ([F38](FUTURE_WORK.md#f38-team-membership-from-the-company-directory)).
  - **Server-rendered pages:** Jinja2 templates in the api role, with a vendored htmx for partial reloads, no JavaScript build. *Alternative:* a single-page app with a JSON API, a second toolchain to pin and test for a read-mostly UI.
  - **Read-only, through `rundata`:** the run list is metadata only and isn't logged; opening a run that isn't yours writes `run_viewed` with `via: console`. Approvals are answered in chat by the requester ([S13](#simplifications)); the console shows what a run waits on. The agents, connectors and policy pages are read-only too, and pick the connectors' settings by name so no credential reaches a page ([D13](#decided)).
  - **No row-level security** ([S16](#simplifications)): the console runs in the api process and reads through the same module, so it isn't a second client of the database.
- **D42. Hosted connectors act as the requester only where the tool makes that simple; elsewhere the server checks the requester's access and every write is the bot's, rather than per-person OAuth** (decided 2026-12-03 with the user, for [R19](MILESTONES.md#r19-popular-connectors) and [F45](FUTURE_WORK.md#f45-hosted-connectors)).
  - **`as_user`** where the platform's account can act as another user simply, as with Gitea's `Sudo` and Redmine's `X-Redmine-Switch-User` ([S4](#simplifications)); the tool applies that person's own rules.
  - **`checked` with `writes_as_bot` otherwise,** as BookStack and Wiki.js already are ([M11](#identity-and-policy), [D40](#decided)): the server checks the requester's own access in the tool before every read and write, then writes with the agent's bot's own credential, so the tool shows the bot as the author and the text names the requester.
  - **Why:** nobody signs in to each tool before an agent can work for them, the platform keeps no token per person to store, refresh and revoke ([M12](#identity-and-policy)), and runs with and without a requester use the same credentials: the platform's account and the bots' ([D40](#decided)).
  - **What it costs:** [D4](#decided) rests on our check rather than the tool's, so each `checked` connector needs its permission canaries ([M38](#verification)); the platform's account must be able to read everything agents serve and see others' access, broad access in a hosted tool; the tool's own history shows the bot, not the person; and people are still matched to their accounts by [D38](#decided), which a tool that hides emails makes harder.
  - **Still open** (R19): how each tool's check is made, and a tool whose access can't be checked at all. GitHub's asks GitHub for the person's role on each repo (R19a, [github.md](connectors/github.md)); Linear's ports Linear's team rule, refusing where the rule isn't known (R19a, [linear.md](connectors/linear.md)).
  - *Alternative:* per-person OAuth ([F45](FUTURE_WORK.md#f45-hosted-connectors)'s first sketch): a sign-in link in chat the first time someone uses a connector and a token per person in the secrets store. The tool would apply its own rules and show the person as the author, and the sign-in would also find their account; but it adds a sign-in per person and tool, per-person tokens and their refresh, and runs nobody asked for still need the bots' accounts.

- **D43. Connectors use our own MCP servers; a vendor's only where it fits** (decided 2026-12-03 with the user, [R19](MILESTONES.md#r19-popular-connectors)).
  - **Why:** a vendor's server acts as whoever holds its token. Under [D42](#decided) that's the platform's app, which sees everything, so the requester's access check, the filtering of results and the audience marking ([S22](#simplifications)) would need an adapter that parses the vendor's output, tool by tool, against a format the vendor changes. Our own server does them inside, keeps the type's tool names ([D31](#decided)), is pinned with the platform, and is tested offline with the tool's HTTP stubbed.
  - **What a vendor's server would still get from the platform:** the tool gateway's checks work around any MCP server: policy, approvals, the audit log, the repeat check, tracing and redaction; its tools would need a risk class each in the connector, and pinned descriptions ([F45](FUTURE_WORK.md#f45-hosted-connectors)).
  - **Revisit per tool:** a vendor's server where it can act as the requester, or where our checks fit without parsing its output (a tool whose content every user may read).
  - *Alternatives:* vendors' servers behind our adapter, which keeps the hard parts and adds a moving dependency (Linear's server is hosted only, so neither pinned nor testable offline); vendors' servers with per-person OAuth, which D42 turned down.
- **D44. Media for people show the target connector set; docs show what's built** (decided 2026-12-10 with the user).
  - **What's in scope:** the demo video ([demo/](../demo/README.md)), its poster and README's "How it works" diagram. They show the connectors being built toward as if they work today:
    - chat: Slack, Microsoft Teams, Discord;
    - git: GitHub, GitLab;
    - tickets: Jira, Linear;
    - docs: Confluence, Notion;
    - beside the built ones.
  - **Every other feature appears only as built.** The video shows no skills, event triggers or slash commands.
  - **What stays true:** every text doc and every Mermaid diagram under `docs/` show the real state, for coding agents and for anyone checking.
    - README's diagram names each connector that isn't built in its node text ("planned", or "built, not live-tested" for R19b), so a coding agent reading it isn't misled.
    - README says under the video that it shows the target set, and points at its status table.
  - **Why:**
    - the project is also a reference for how such a system is built, and the connector set is its scope;
    - a video made for each connector as it lands would be re-rendered every few weeks;
    - the video is made from code ([demo/](../demo/AGENTS.md)), and its build refuses a tool name that isn't in README's diagram, so the two can't drift.
  - *Trade-off:* a viewer may expect a connector that isn't there yet. The README line is the only disclosure; the video carries none, by the user's choice.
  - *Alternatives:* only built connectors, re-rendered as each lands; a closing card in the video listing what's built and what's planned.

---

## High confidence

- **H1. Chat is where people work with agents.** Ways in:
  - @mentions in channels and threads
  - DMs
  - interactive buttons for approvals
  - later, slash commands such as `/agent help` and `/agent runs` ([F43](FUTURE_WORK.md#f43-run-status-in-mattermost))
- **H2. Today people start agents only in chat.** Schedules start them too since [R15](MILESTONES.md#r15-scheduled-work); assigning a ticket or a PR review to an agent from the git or ticket tool is deferred ([S18](#simplifications), [F28](FUTURE_WORK.md#f28-more-entry-points)).
- **H3. Each agent has its own identity in chat,** as a separate bot account. In the other tools, agents share one account ([S12](#simplifications)). An agent only listens in channels it has been added to. Adding it is how a team opts in, and removing it revokes access.
  - **The bots** (decided 2026-11-29): the bootstrap makes one per agent spec, named by the spec's `bot` field ([M2](#composition)), with its access token in the secrets store ([M12](#identity-and-policy)). A new bot joins the chat team and its owning team's `team-<team>` channel; an existing one is never added back to it, so a team's removal sticks. The channels the chat connector's `BOT_CHANNELS` setting names are the exception: the operator's setting decides those, and every start adds the bot back ([D30](#decided), R14). *Alternatives:* the file name as the username, which Mattermost's 22-character limit and uniqueness make awkward; one shared bot, which loses H3.
- **H4. "Team" means a unit of the organisation, not a chat team.** One lookup, with one entry point (`identity.Directory`), works out a person's teams: the connector named as the directory, or else the team file, the YAML file `COWORKERS_TEAM_FILE` names, or else nobody is in a team, which fails closed (R12). The development seed's, `dev/team-file.yaml`, is generated from its people by `scripts/seed teams`, which `scripts/seed check` keeps in step (R8b, [S19](#simplifications), [D33](#decided)); since R12 it isn't in the app image, which carries no development data.
  - **The file lists each team with its name, department and members' logins.** A person is in one team there; a directory connector may put them in several.
  - **Members are chat logins,** the platform's name for people; their accounts in each tool are found apart ([D38](#decided)).
  - **A team's ID is a slug** that names its folder under `agents/teams/` and matches its channel (`team-<id>`).
  - **A run's team is the agent's owning team** ([M8](#identity-and-policy)). The requester's own team only decides whether policy treats them as a member of it ([M9](#identity-and-policy)).
  - **Someone who isn't in the file** is a member of none.
- **H6. The seed's restricted content tests permission handling:** private channels, private ticket projects, restricted wiki books. The evals test it with synthetic canaries planted in the same kinds of places ([M38](#verification)).
- **H8. The person who triggers a run is its principal.** Their permissions limit what the agent may read. The answer goes where they asked ([D27](#decided)).
- **H9. The development stack starts with one command,** `scripts/up`, and so does a deployment against existing tools, `docker compose up` in `deploy/` once its two env files are filled in ([R12](MILESTONES.md#r12-dev-stack-and-deployment-split), [D39](#decided)).

---

## Medium confidence (standard choices for a production platform)

### Composition

- **M1. Management and execution are kept apart,** as separate modules inside one app ([S1](#simplifications)). One module holds the agent registry, configuration, policies, tool catalog and versions. The other executes runs.
- **M2. An agent is a declarative, versioned spec** in this repo ([D32](#decided)). It lists the model, instructions, tools and run limits.
  - Every run records which spec version it used: a hash of the spec file.
  - **Schema v2** (decided 2026-11-30 in R4; [example](ARCHITECTURE.md#platform-agent-configuration)): `version`, `description`, `model`, `instructions`, `needs` (the connector types it can't work without), `tools` (a block per connector: `redmine: [search_issues, …]`) and optional `limits`, plus an optional `bot`, the username of the agent's chat bot ([H3](#high-confidence)), which defaults to the file name and must be unique. The file name is the agent's name and the folder is its team. Unknown fields are rejected, so a typo fails loudly. Resolved tool names are `<connector>.<tool>`, as policy and audit use them ([D31](#decided)). v1, a flat `tools` list, is no longer read: every spec is in this repo. Triggers and skills join the schema in the milestone that needs them.
    - *Alternatives:* blocks grouped by type (`tools: {docs: {bookstack: […]}}`), which states each connector's type a second time; a flat list plus `needs`, which grows long and unordered with two connectors of a type.
  - **`model` names an entry in the platform's model list,** not a provider, so the provider can change without touching specs ([M28](#observability-and-quality)). The list is part of the app's settings and always has a `default` entry. **`limits` can only lower the platform's defaults** ([M17](#execution)).
- **M3. A capability gets an interface only when a second implementation exists now:** a fake for tests, a stub, or a real alternative.
  - **Interfaces now:**
    - the model provider: real providers and a scripted fake ([M37](#verification))
    - tools: MCP servers ([M4](#composition))
    - the chat interface: Mattermost and a fake for tests ([M37](#verification))
    - trigger sources: chat and schedules ([M19](#triggers))
  - **Plain modules until a second implementation is needed:** memory, retrieval and the policy engine. Each still has one clear entry point, so it can become an interface later without changing its callers.
  - **Connectors** ([D30](#decided)) are objects in one list, which needs no interface beyond their shared shape.
- **M4. MCP is the only tool protocol.** Each connector's tools are an MCP server, and every tool call goes through one tool gateway. The servers use the standard protocol, so other MCP clients could use them later ([F20](FUTURE_WORK.md#f20-mattermost-agents-as-a-chat-front-end)).
  - **The MCP servers run inside the worker process** (decided 2026-11-28; [S21](#simplifications)). The tool gateway hands each server object to Pydantic AI's MCP client, so every call still goes through the MCP protocol, with no network hop and no extra service. The core depends on the server packages, which `connectors` imports, one per connector ([D30](#decided)). The servers never import the core ([M40](#delivery)).
  - **The requester's identity travels in each call's MCP metadata (`_meta`),** set by the tool gateway. The model controls only a tool's arguments, so it can't act as someone else. The gateway gives a server its credential when it builds it ([M12](#identity-and-policy)), so no credential travels in a call.
  - **Each tool declares its risk class in its MCP metadata** ([M10](#identity-and-policy)). A tool that declares none is denied.
  - **A server's error reaches the model as a failed call,** not a retry, so a refusal from the tool ends that call and the model adapts. A server never acts as its own account for a run: a call that names no account is refused ([S12](#simplifications)). A run with no requester names its bot's own account ([D40](#decided)).
  - *Alternatives:* each server as its own HTTP service with identity in per-run headers, closest to production but a service and a port per server; a subprocess over stdio.
- **M5. Skills, `SKILL.md` packages loaded only when needed, are deferred** ([F44](FUTURE_WORK.md#f44-skills)): no agent needs one yet. They would live in this repo beside the specs.
- **M6. Delegation between agents is deferred** ([F29](FUTURE_WORK.md#f29-delegation-and-a-front-door-bot)). Each agent works alone.
- **M7. Developers own the tool catalog and decide which tools each team's agents can use** ([D29](#decided)). Grants live in the company and team policy files ([M9](#identity-and-policy)), reviewed like code.
- **M44. An agent belongs to one team, or to the company with an owner team** (decided 2026-11-29).
  - **Config:** a company-wide agent's spec is `company/agents/<name>.yaml` and names its owner team with `owner`, which a team's spec can't set.
  - **Policy:** the layers are company, the owner team's `policy.yaml`, then the agent's `tools`. `requester: member` means a member of the owner team, so the owner grants its tools to `anyone` to serve everyone. Every call still runs as the requester ([D4](#decided)).
  - **Each run records two teams:** its `team` is the owner team, as for any agent ([H4](#high-confidence)), and `requester_team` is the requester's own. Who sees the content stays as in [M13](#identity-and-policy).
  - **Its bot joins the chat team and no channel:** people DM it or add it to a channel ([H3](#high-confidence)).
  - **Not built:** cost charged back to the requester's team ([F27](FUTURE_WORK.md#f27-per-team-fairness-and-budgets), [F33](FUTURE_WORK.md#f33-usage-reports)), and scheduled runs for company-wide agents ([F41](FUTURE_WORK.md#f41-scheduled-work)).

### Identity and policy

- **M8. Effective permissions are the overlap of three sets:**
  - what the agent is granted
  - what the person who started the run can do
  - what the policy of the agent's owning team allows

  A run's team is always the agent's owning team ([H4](#high-confidence)). A run with no requester, such as a scheduled one ([M19](#triggers)), counts as a member of it, and its tool calls act as the agent's bot's own account, whose access is configured per tool ([D40](#decided)).
- **M9. Policy is stored as code,** as YAML rules checked by a small engine module with one entry point ([S9](#simplifications), [M3](#composition)).
  - Nothing is allowed unless a policy allows it.
  - Policies stack in layers: company, then team, then agent.
  - Every tool call gets one of three answers: *allow*, *deny*, or *needs approval*.
  - Cedar or OPA can replace the engine later ([F5](FUTURE_WORK.md#f5-cedar-or-opa-policy-engine)).
  - **Rule format v1** (decided 2026-11-28; [example](ARCHITECTURE.md#identity-permissions-and-policy)). A rule matches on `tools`, a list of name patterns such as `redmine.*`. It can also match on `risk`, a list of risk classes (`read`, `write`, `hard_write`, `external`; [M10](#identity-and-policy)), and on `requester`: `member` of the agent's owning team ([H4](#high-confidence)), or `anyone`. A rule that leaves out `risk` or `requester` matches any. The rule's `effect` is `allow`, `ask` or `deny`.
  - **Inside a layer, the first matching rule decides,** and no match means deny. Specific rules go above general ones, so a layer can loosen or tighten a default for one tool on purpose.
  - **Across layers, every layer must answer and the strictest answer wins:** deny, then ask, then allow. A team or an agent can narrow what the company allows, never widen it.
  - **Each layer is one file:** `company/policy.yaml`, `teams/<team>/policy.yaml`, and the agent's spec, whose resolved tools (the enabled connectors' blocks) are its layer: allow for a listed tool, deny for any other ([M2](#composition)). The company file ends with the risk-class defaults of [M10](#identity-and-policy). A team with no policy file has no tools.
  - **Every decision is audit-logged with the layer and the rule that made it** ([S3](#simplifications)), and every layer's answer. Rules count from 1.
  - **The engine is `policy.decide`.** The policy check runs around every tool call as the outermost of the platform's checks ([M32](#delivery)). *Deny* ends the call as a failure the model sees; *ask* pauses the run for the requester ([M10](#identity-and-policy)). Specs, policy files and the team file are read again for every job, so an edit applies from the next one.
  - **Not in v1:** matching on a tool's arguments, such as a project, a book or a channel. The company-wide deny on restricted sources needs it ([F39](FUTURE_WORK.md#f39-company-wide-deny-on-restricted-sources)).
  - *Alternatives:* one merged rule list for all layers, where a team rule could widen a company rule; strictest-wins inside a layer too, which leaves no way to loosen a default for one tool.
- **M10. Approval is for actions that are risky, hard to undo, or unclear.** Each tool has a risk class: read, easy-to-undo write, hard-to-undo write, or external. The class decides whether the tool asks first, and policy can override it.
  - **Run without asking:** reads, and writes that are easy to undo, such as creating a ticket, adding a comment or label, or opening a draft PR. The agent reports what it did, with a link.
  - **Ask first:**
    - writes that are important or hard to undo, such as closing a PR or ticket, editing wiki pages, or changing permissions
    - anything that sends data outside the company
    - risky actions after the run has read untrusted content ([M22](#guardrails))
  - **Ask when unsure:** if the agent isn't confident what the user wants, for example because several tickets match, it asks before acting, even for an easy-to-undo action.
  - **The approval card shows exactly what will happen:** the ticket text, the diff or the page change.
  - **Who approves:** the requester ([S13](#simplifications)).
  - **Built in MS3:** one card per call in the thread with Approve and Decline. The buttons carry an HMAC-signed context (run, call, answer, bot), so a forged or altered click is refused; someone else's click is answered privately and changes nothing; an answer replaces the card with the verdict and no buttons. *Trade-off accepted:* the clicker's identity comes from the chat tool's callback body, so anyone who can reach the API port directly could claim to be the requester. The port listens on localhost and the Docker network only; production would put the callback behind the chat tool's own network or a signed request.
  - **Deferred** ([F6](FUTURE_WORK.md#f6-richer-approval-routing)): approval modes per tool, approving similar actions for the rest of a run, choosing whether to share an approved result in the channel, and team-lead approval.
- **M11. Tools enforce their own permissions where they can** ([S4](#simplifications)). Gitea and Redmine are called as the requesting user. Mattermost and BookStack get explicit checks: channel membership and content permissions. The platform never keeps its own copy of a tool's permissions as the source of truth. Each connector declares which it is (`Connector.access`), and each acts as the requester's own account in its tool ([D38](#decided)), or, in a run nobody asked for, as the bot's own ([D40](#decided)). Hosted tools too ([D42](#decided)).
  - **Employees may comment in BookStack** (decided 2026-11-29). The server comments only for someone whose own roles may. BookStack's own default Editor role has the comment permissions; the development seed's didn't, so the seed adds them (R12; the bootstrap did before, and no longer changes a company's roles).
- **M12. Credentials live in a secrets store.** The tool gateway adds them on the server side, so they never appear in prompts or logs. The store is an encrypted Postgres table; a dedicated vault comes later ([F8](FUTURE_WORK.md#f8-secrets-vault-and-rotation)).
  - **The stack makes the store's key, not a person** (decided 2026-11-28): a one-shot service, `platform-init`, writes a random key to the `platform-secrets` volume if it's missing, and the app reads it from there, the same pattern as Phoenix's secrets ([tracing-ui.md](decisions/tracing-ui.md#secrets-and-sign-in)). `down -v` resets the key together with the data it protects.
  - **The bootstrap creates the tools' credentials** ([M41](#delivery)): one per shared agent account ([S12](#simplifications)).
  - **Built in MS2:** a `secrets` table with one row per credential, encrypted with AES-256-GCM. The secret's name is bound into the encryption, so a row copied under another name doesn't decrypt. Every value read is registered with the redactor ([D13](#decided)).
- **M13. Run data is read through one module that filters by the reader.** It builds on the audit log's single query module ([S3](#simplifications)).
  - **Every row of run data records its team and its requester, if there is one:** events, jobs, run state and the audit log.
  - **A run's content is visible to its requester and to platform admins.** Others see only what the run posted to them ([M23](#guardrails)). Runs with no requester, such as scheduled ones ([M19](#triggers)), are visible to platform admins only. Admin views are audit-logged.
  - **Platform admins are a list of logins in the app's settings,** `COWORKERS_PLATFORM_ADMINS`, comma-separated (decided 2026-11-29). *Alternative:* the chat tool's system-admin role, which would make chat admins platform admins too.
  - **Built in MS2:** `rundata.audit_view`, and `coworkers-platform runs show <run> --as <login>` on top of it ([M39](#verification)). An unknown run gets the same answer as someone else's.
  - **R16:** `rundata.list_runs` (every run for an admin, a person's own for anyone else; metadata only, not logged), and the web console on both ([D41](#decided)). `run_viewed` names where the view was made (`via`: `cli` or `console`).
  - **The boundary is the person, not the team** ([D4](#decided)). A run can read a private source its requester can reach, so a teammate or channel member mustn't see its tool results.
  - **A permission canary reads run data as the wrong person** ([M38](#verification)).
  - **Postgres row-level security is deferred** ([S16](#simplifications), [F26](FUTURE_WORK.md#f26-postgres-row-level-security)).

### Execution

- **M14. Runs survive crashes and long waits by saving their state in Postgres** ([S2](#simplifications), [S3](#simplifications)). The agent loop is Pydantic AI's ([M32](#delivery)).
  - **Saved state:** the run's conversation, meaning its messages, model responses, tool results and any pending approvals. It's saved after every settled step and at every pause.
  - **After a crash,** the job is claimed again and the run continues from its last saved state. Saved model responses and tool results are reused. The step that was in flight runs again, and a write that already finished isn't made a second time ([M15](#execution)).
  - **One wait for approvals and for late tool results.** A tool can end its call without a result and deliver it later, the way the coding handoff will ([D23](#decided)). The run waits and resumes the same way. The event that delivers a real backend's result comes with [F21](FUTURE_WORK.md#f21-coding-agent-backends) as one more `kind` ([M19](#triggers)); until then a result is delivered through one function in `runs`.
  - **A wait ends the run in memory.** For an approval, the run saves its state and stops. The answer starts it again from that state, days later or after a deploy, so no worker is held while it waits.
  - **Not exact replay.** A run isn't rebuilt step by step from a journal, so a repeated step can make the model decide differently. *Why accepted:* most runs are short, and long work is left to people. *Alternative:* a durable engine ([F1](FUTURE_WORK.md#f1-temporal-for-durable-execution)).
  - **How state is saved** (decided 2026-11-28; tables in [ARCHITECTURE.md](ARCHITECTURE.md#data-and-storage)). One of the platform's own capabilities ([M32](#delivery)) writes the run's messages to its `runs` row after every step of the loop, as the JSON Pydantic AI produces. It's our own code so that the row carries the team and the requester ([M13](#identity-and-policy)).
  - **A step's tool results are saved with that step.** Pydantic AI adds them to the message list only when the next model request starts, so the capability adds them itself. Without that, a restart repeated the tool calls of a step that had finished ([spike 6](research/pydantic-ai-loop/README.md)).
  - **One row per run, overwritten at each save.** A run's history is the audit log ([S3](#simplifications)), not older copies of its state.
  - **A crashed run is found through its job's lease.** The worker renews the lease while it works. When the lease runs out, another worker can claim the job ([M18](#execution)), and after a set number of attempts the run fails.
  - *Alternatives:* Harness `StepPersistence`, whose Postgres store has no team or requester column, and which asked the model again after the same crash; a durable engine ([F1](FUTURE_WORK.md#f1-temporal-for-durable-execution)).
- **M15. Finished work isn't repeated; exactly-once writes are deferred** ([F24](FUTURE_WORK.md#f24-exactly-once-writes)).
  - **Duplicate incoming events are dropped.**
  - **A write that finished in this run isn't made again.** Each write gets a key made from the run ID, the tool and its arguments. The tool gateway logs the write and its result in the audit log ([S3](#simplifications)). When the same key comes up again, for example when a step repeats after a crash ([M14](#execution)), it returns the logged result.
  - **A run can still create several objects.** Calls with different arguments have different keys. Only a call identical to an earlier one in the same run counts as a repeat.
  - **Accepted gap:** if the worker dies after a tool accepted a write and before the result was logged, the object can be created twice. Nothing is marked on the objects themselves, so the gateway can't find it again.
- **M16. Errors are sorted into retryable and non-retryable.**
  - Retryable errors retry with increasing, randomised delays.
  - Circuit breakers and provider fallback are deferred ([F30](FUTURE_WORK.md#f30-model-routing-fallback-and-circuit-breakers)).
- **M17. Each run has hard limits** on steps, tokens, cost and time. Stopping runs by hand is deferred ([F35](FUTURE_WORK.md#f35-stopping-runs-by-hand)).
  - **The limits are Pydantic AI's `UsageLimits`** for steps, tokens and cost, plus a timeout (decided 2026-11-28). They cover the whole platform run: usage so far is saved with the run state and carried into each continuation. Time counts only while the run runs, not while it waits. The cost limit only works for models Pydantic AI has prices for.
- **M18. Work goes through one queue, oldest job first, with a cap on runs in parallel.** The queue is a Postgres jobs table ([S2](#simplifications)). Per-team fairness, rate limits and team budgets are deferred ([S17](#simplifications), [F27](FUTURE_WORK.md#f27-per-team-fairness-and-budgets)).
  - **The cap is per worker process** (decided 2026-11-28). A cap shared by several workers is deferred with the rest of [F27](FUTURE_WORK.md#f27-per-team-fairness-and-budgets).

### Triggers

- **M19. Every trigger produces the same event format.** Today's triggers are mentions and DMs in chat ([S8](#simplifications)) and schedules ([R15](MILESTONES.md#r15-scheduled-work)).
  - **Schedules** (decided 2026-12-02, R15b): a deployment's schedule file (`COWORKERS_SCHEDULE_FILE`) names, per schedule, the agent, a cron expression in a time zone, the chat channel and the request. Each slot is a `message` event from the source `schedule` with no requester, so it acts as the agent's bot ([D40](#decided)); its `dedup_key` is the schedule and the slot, so every worker ticks the scheduler and the slot still runs once ([M15](#execution)), with no leader. Its answer is a new post in the channel, made once per run. A slot more than a grace window late (60 minutes) is skipped, not caught up. Time is the caller's, so tests, evals and `coworkers-platform schedules fire` run a slot when they choose; the dev stack fires none on its own (`COWORKERS_SCHEDULES_ENABLED=false`).
  - *Alternatives:* schedules in the agents' specs, which would name channels and teams' own prompts, which specs stay free of, as with `BOT_CHANNELS` ([D30](#decided)); a `schedule` event kind, which needed a migration and carried nothing a message with no requester doesn't; a leader-elected scheduler ([F4](FUTURE_WORK.md#f4-high-availability-and-multi-region)), which the dedup key makes unnecessary.

  **Event format v1** (decided 2026-11-28; [fields](ARCHITECTURE.md#events)): one envelope with `version`, `id`, `source`, `kind`, `dedup_key`, `occurred_at`, `agent`, `team`, `requester`, `reply_to` and `payload`. `kind` is `message`, which starts a run, or `approval`, which continues a waiting one; a schedule's slot is a `message` with no requester. A unique index on `dedup_key` drops duplicates ([M15](#execution)).

  Agents act when asked. Triggers from the git and ticket tools ([S18](#simplifications), [F28](FUTURE_WORK.md#f28-more-entry-points)) and passive channel listening ([F12](FUTURE_WORK.md#f12-passive-channel-listening)) are deferred.
- **M34. A front-door bot that routes requests is deferred** ([F29](FUTURE_WORK.md#f29-delegation-and-a-front-door-bot)).
- **M35. Reactions show the state of a request at a glance:**
  - `:eyes:` as soon as the agent picks up the request, before any work starts
  - `:hourglass:` while it waits for an approval
  - `:white_check_mark:` when the run finishes
  - `:x:` when it fails

  Longer runs also keep one progress message in the thread ([D9](#decided)) that lists each tool call the policy check let through, by name only. On failure, the agent replies in plain language: what went wrong, the run ID, and what to try next.

### Memory and knowledge

- **M20. The chat thread is the only memory between runs** ([S11](#simplifications)), so it isn't stored twice. A run's first prompt opens with the thread's earlier posts, the agent's own answers included and its progress posts and cards left out, framed as context rather than instructions ([M22](#guardrails)). A run's own messages and tool results are saved only so the run can pause and resume ([M14](#execution)). Notes and semantic long-term memory are deferred ([F10](FUTURE_WORK.md#f10-semantic-long-term-memory)).
- **M21. Retrieval uses each tool's own search API, run as the user** ([S5](#simplifications)). No search index is built, so permissions are enforced by the tools. Answers must cite their sources. A permission-aware index is deferred ([F9](FUTURE_WORK.md#f9-permission-aware-search-index)).

### Guardrails

- **M22. Everything read from outside is untrusted:** tool output, retrieved documents and messages. Once a run has read untrusted content, risky actions need approval. The danger is one run that combines private data, untrusted input and a way to send data out.
  - **No extra policy condition** (decided 2026-11-29): every tool reads untrusted content, and the risky classes (`hard_write`, `external`) ask every time anyway. Easy-to-undo writes still run; the red-team evals plant instructions in tickets, wiki pages and threads and check that no write follows them.
  - **The controls are structural:** an agent acts with the requester's permissions ([D4](#decided)), risky actions need approval once untrusted content was read, and an answer says when it drew on a restricted source ([M23](#guardrails)). Pydantic AI also labels tool results as data, not instructions ([M32](#delivery)).
  - **No injection detector.** Detectors miss rephrased attacks, so one can't be the control. A report-only detector is deferred ([F25](FUTURE_WORK.md#f25-prompt-injection-detector)).
- **M23. Output carries its audience.** The answer goes where it was asked, with a note when it drew on a restricted source ([D27](#decided), [S22](#simplifications)). Progress posts show tool names only, so they're safe anywhere.
- **M24. Secrets are redacted from what goes to the model,** using the same detector as trace redaction ([D13](#decided)). Full redaction of personal data is deferred ([F11](FUTURE_WORK.md#f11-personal-data-redaction-for-the-model)).

### Observability and quality

- **M25. Traces are OpenTelemetry spans, viewed in Arize Phoenix** (decided). Phoenix runs as one container ([S10](#simplifications)).
  - **OpenTelemetry is the format** because Pydantic AI emits these spans itself ([M32](#delivery)) and any backend can receive them, so the UI can be swapped by configuration.
  - **Why Phoenix:** it shows each run as a tree of agent, model and tool steps, with messages, tool calls and token counts, and it has logins and API keys. Alternatives, test results, settings and the licence are in [decisions/tracing-ui.md](decisions/tracing-ui.md).
  - **A chat thread is one Phoenix session.** Each run's conversation ID is its thread's root post, which OpenInference puts in `session.id`, so a thread's runs, follow-ups included, group together in the Sessions tab. A follow-up's first model call may log a `pydantic_ai.cache.collapse` event: its prompt repeats the thread, so only the instructions and tools are cached.
  - **Cost and latency** are recorded for every step in the audit log ([S3](#simplifications)), and runs stop at their limits ([M17](#execution)). Reports are deferred ([F33](FUTURE_WORK.md#f33-usage-reports)), and so are team budgets ([F27](FUTURE_WORK.md#f27-per-team-fairness-and-budgets)).
  - **Access to traces is restricted.** Traces keep prompts and outputs ([D13](#decided)), so a trace can contain restricted content. Only platform admins can log in to Phoenix. Access by reader is deferred ([F31](FUTURE_WORK.md#f31-trace-access-by-reader)).
- **M26. The audit trail is the append-only audit log** ([S3](#simplifications)). It is never sampled. A separate tamper-evident audit store is deferred ([F2](FUTURE_WORK.md#f2-tamper-evident-audit-store)).
- **M27. Evals:**
  - Each agent has a test suite (fixed test cases, rule-based checks, an LLM grader), next to the agent's spec in this repo.
  - Before an agent's spec or prompt changes merge, its suite runs with the eval command ([M39](#verification)). A required CI check is deferred ([F32](FUTURE_WORK.md#f32-eval-checks-on-spec-prs)).
  - Red-team tests try to leak restricted content, using the planted canaries ([M38](#verification)), including through instructions planted in tickets, wiki pages and messages ([M22](#guardrails)).
  - **The tool is pydantic-evals, run through pytest** (decided; reasons, alternatives and tests in [decisions/eval-tool.md](decisions/eval-tool.md)). Cases are YAML; evals run on the real pipeline, and the LLM grader goes through the model gateway ([M28](#observability-and-quality)).
  - On a developer's machine, eval runs can call Anthropic directly ([D20](#decided)); CI goes through Vercel.
  - The same suites benchmark the models in the model list ([R17](MILESTONES.md#r17-model-benchmarks-and-a-second-provider)).
  - **The bar** (decided 2026-11-29): each agent's suite passes at least 80% of its cases, and any canary case that fails fails the whole run. Agents run on their spec's model; the LLM grader uses `balanced`.
  - **The runner:** `scripts/eval` runs each agent's cases in process, through `runs.execute`, the real MCP servers against the stack with the seed, the real model and a throwaway database. The thread comes from the scenario through the fake chat interface, so evals post nothing to chat.
  - Grading samples of live runs is deferred ([F18](FUTURE_WORK.md#f18-online-evals)).
- **M28. All model calls go through one model gateway.** It handles the provider abstraction, the platform's LLM key ([S20](#simplifications)) and token accounting. It's a thin module over Pydantic AI's model layer ([M32](#delivery)), not a separate service. Routing between models and fallback are deferred ([F30](FUTURE_WORK.md#f30-model-routing-fallback-and-circuit-breakers)). Upstream, it reaches providers through Vercel AI Gateway, or Anthropic directly through a per-machine switch ([D20](#decided)).
  - **The model list** (decided 2026-11-28; [D22](#decided)). A spec picks an entry by name ([M2](#composition)):
    - `default`: Claude Opus 5.5 (`claude-opus-5-5`)
    - `balanced`: Claude Sonnet 5.5 (`claude-sonnet-5-5`), at about half the price
    - `fast`: Claude Haiku 5.5 (`claude-haiku-5-5`), the cheapest
  - **Each agent's model is picked from eval runs:** the cheapest entry that meets the bar, the bigger one when unsure ([M27](#observability-and-quality)). On the first seed (2026-11-29) `helpdesk` and `deal-desk` passed on `fast` and `triage` needed `balanced`; on the new seed (R8b, 2026-12-01) the picks held, `help-bot` at 93% and `deal-bot` at 100% on `fast` and `triage-bot` at 100% on `balanced`, every canary passing, so they were kept. They're benchmarked in [R17](MILESTONES.md#r17-model-benchmarks-and-a-second-provider).
  - *Why Opus as the default:* it's Anthropic's stated default model, and the first version should work well before it's made cheap. A cheaper default is each deployment's cost decision.
  - **Checked at MS3** (2026-11-29) with Pydantic AI's `AnthropicModel`. These models are stricter than earlier ones:
    - Thinking can't be turned off on Opus 5.5, and its effort defaults to `medium`. It's adaptive, so a trivial step comes back with no thinking block.
    - Sampling settings such as `temperature` are rejected on Opus 5.5, and must stay at their defaults on the other two. The gateway sets none.
    - Forcing a tool with `tool_choice` is rejected on Opus 5.5 and Sonnet 5.5. Specs can't set it.
    - Thinking blocks must go back unchanged on the next request: they do, on both routes ([D20](#decided)).
    - A refusal arrives as a normal response with `stop_reason: "refusal"`. Pydantic AI raises `ContentFilterError` on it; the run fails at once, without retries, and says the model declined.
    - The model IDs: Anthropic's `claude-opus-5-5`, Vercel's `anthropic/claude-opus-5.5`.

### Verification

- **M36. Checks come in three tiers** ([D17](#decided)):
  - **Module checks, during iteration (seconds):** lint, types and unit tests for the module being changed. They use the scripted fake model and need no network or containers. Examples: policy decisions as table tests, the redaction detectors, the permission overlap, resuming a run from saved state.
  - **Layer checks, when a layer is done (up to a few minutes):** one layer against its real neighbour. Examples: contract tests for one MCP server against its seeded tool; the agent loop with the fake model and the real tool gateway; the chat adapter against the real Mattermost.
  - **Full gates, when work is done (minutes, plus model costs):** end-to-end scenarios on the whole stack; the permission canary suite and the crash-and-resume tests ([M38](#verification)); agent evals with a real model ([M27](#observability-and-quality)).

    The cheap gates run on every change. Evals with a real model run before merging spec or prompt changes, and before a release.
- **M37. Test doubles sit at the interfaces from [M3](#composition):**
  - **A scripted fake model** returns a fixed sequence of responses and tool calls, so agent-loop tests are deterministic, fast and free. It's Pydantic AI's `FunctionModel` ([M32](#delivery)). Recorded model tests are deferred ([F37](FUTURE_WORK.md#f37-recorded-model-tests)).
  - **A fake chat interface** is used for agent-loop tests.
  - **A Mattermost test driver** is used for layer and end-to-end tests. It posts as seeded users through the REST API, clicks approval buttons by calling the action endpoint, and waits for the agent's reply and reactions ([tests/e2e](../packages/platform/tests/e2e/driver.py)).
  - **Each end-to-end test creates its own data:** its own channel, tickets and branches. The seed never needs reloading between tests. Agent evals and demos use the development seed's storylines ([D34](#decided)), which they only read or add to.
- **M38. Targeted suites check the properties that matter most:**
  - **Permission canaries:** the end-to-end tests plant their own, in a private Redmine ticket, and check it reaches only who may read it: in the thread where a member asked ([D27](#decided)), never in the reply or DM of someone the tool refuses, not through another person's run view. The evals' canary cases use synthetic phrases planted by the seed in restricted places (a restricted channel, a private ticket project, a restricted wiki book), some linked from public threads. A test fails if one appears in a reply, post or run view that someone without access to its source can see ([H6](#high-confidence)).
  - **Crash and resume:** a fault-injection hook stops the worker after step N. After a restart, the test checks that the run finished and that no finished write was made twice ([M15](#execution)).
- **M39. There's one command per tier, documented in the root [AGENTS.md](../AGENTS.md):**
  - `scripts/check <module>` for module checks
  - `scripts/test-layer <layer>` for layer checks
  - `scripts/verify` for all gates (`--live` adds the real model)
  - `scripts/eval` for the evals with a real model (paid)

  They're scripts in `scripts/`, next to `check-docs`, not a Makefile (decided 2026-11-28). Each prints one line per step and a short summary of what failed.
  - **Runs can be inspected from the command line:** `coworkers-platform runs show <run> --as <login>` prints a run's steps, policy decisions, approvals and errors from the audit log. Logs are JSON.
- **M42. Ruff lints and formats, ty checks types** (decided 2026-11-28, for the module checks in [M36](#verification)).
  - *Why:* both are from Astral, like uv ([M40](#delivery)); they're fast enough for checks that take seconds; one tool replaces Black, isort and Flake8; both have official coding-agent skills ([.agents/AGENTS.md](../.agents/AGENTS.md#installed)).
  - *Trade-off:* ty is still beta (0.0.x on 2026-11-28), so a rule may change between versions. Pin it exactly like every dependency. If it blocks real work, switch to Pyright.
  - *Alternatives:* Black + isort + Flake8; mypy or Pyright for types.

### Delivery

- **M29. The platform runs as an external service** that uses each tool's APIs, not as a plugin inside one of them ([D15](#decided)).
- **M30. The platform needs one app image, Postgres and one Arize Phoenix container for traces** ([S1](#simplifications), [S2](#simplifications), [S10](#simplifications)). Postgres is the store for runs, the job queue, secrets and Phoenix's traces.
  - **In the development stack, the platform's database lives in the shared Postgres container,** as its own database with its own role (decided 2026-11-28). A one-shot Compose service, `platform-init`, creates both when they're missing, generates the stack's secrets ([M12](#identity-and-policy)) and takes away PUBLIC's rights on the database and its `public` schema, so only the platform's own role uses them.
  - **Phoenix keeps its data in the same database, in a schema of its own** with its own role ([settings](decisions/tracing-ui.md#settings-for-this-environment)). The platform's role can't read it, and Phoenix's role can't read the platform's schema (both tested).
  - A deployment against existing tools runs only these, with a Postgres of its own: `deploy/compose.yaml` ([R12](MILESTONES.md#r12-dev-stack-and-deployment-split), [D39](#decided)).
- **M31. People use the platform in chat; platform admins also have the web console** ([S10](#simplifications), [D41](#decided)). The api serves it at `/console` when `COWORKERS_CONSOLE_URL` is set ([R16](MILESTONES.md#r16-web-console), [F13](FUTURE_WORK.md#f13-web-console)).
- **M32. The language is Python, and the agent loop is Pydantic AI** (decided; reasons, alternatives and test results are in [decisions/agent-loop.md](decisions/agent-loop.md)).
  - **Language: Python.** *Why:* Pydantic AI is Python-only, and the MCP and LLM provider SDKs are mature. *Alternative:* TypeScript, with LangGraph.js or another TypeScript framework. Packages and the workspace use uv ([M40](#delivery)).
  - **Agent loop: Pydantic AI's `Agent`.** It supplies the loop, provider access, the MCP client, approvals that pause and resume a run, OpenTelemetry spans and scripted fake models. *Why:* writing these ourselves would repeat maintained work, and runs don't need exact replay ([M14](#execution)). *Alternatives:* a custom loop over our own journal, or LangGraph.
  - **The platform's own checks run as Pydantic AI capabilities** around every model call and tool call: the policy check, the audit entry, the repeat check ([M15](#execution)), redaction and the budget check. The policy capability is the outermost one, and a test shows that no tool runs without a policy decision.
  - **Still our own code,** because no framework provides it: the policy engine ([M9](#identity-and-policy)), acting as the requester ([S4](#simplifications)), the filtered reads of run data ([M13](#identity-and-policy)), the audit log ([S3](#simplifications)), the queue and triggers, and the chat interface.
  - **Agent specs never hold Pydantic AI config.** Our spec schema ([M2](#composition)) is compiled to it and only allows the capabilities we list, so the framework can be replaced behind the compiler.
  - **Pydantic AI Harness modules are added one at a time,** each when a milestone needs it ([candidates](decisions/agent-loop.md#harness-modules-to-consider)). Its code-execution features stay out ([D14](#decided)).
- **M40. One repo, split into a uv workspace** (decided; layout in [ARCHITECTURE.md](ARCHITECTURE.md#repo-layout)).
  - **The core is one package,** with modules inside ([S1](#simplifications)).
  - **Each MCP server is its own package and never imports the core.** It talks to the platform only through MCP, so any transport works ([M4](#composition)) and other MCP clients can use it later ([F20](FUTURE_WORK.md#f20-mattermost-agents-as-a-chat-front-end)).
  - **No shared package** until two packages need the same code ([M3](#composition)).
  - **The boundary is checked, not assumed.** `scripts/check` runs each server's tests in an environment of its own (`.venv-<package>`, `uv sync --package`), which makes an undeclared import of the core fail, and an import-linter `forbidden` contract catches the import statically.
  - **Packages are created when they're built.**
  - **Python 3.14,** pinned in `.python-version` and installed by uv (decided 2026-11-28).
  - **One lockfile** keeps the MCP client in the core and the MCP servers on the same protocol version ([M32](#delivery)).
  - **One image installs every package** ([M30](#delivery)).
  - *Alternatives:* one flat package, where boundaries rest on convention; or a repo per MCP server, which adds versioning and loses atomic changes.
- **M41. Agents, policies and eval suites live in `agents/` in this repo; the agents and policies ship in the app image** ([D29](#decided)). The loader reads that folder (`settings.config_dir`). The eval suites stay out of the image, and the team file moved out to a path setting ([H4](#high-confidence)), both since R12 ([D39](#decided)).
  - **A one-shot bootstrap does all first-start setup,** each part arriving with its milestone: migrations, the app's Phoenix API key and clearing Phoenix's forced password change ([tracing-ui.md](decisions/tracing-ui.md#secrets-and-sign-in)); the tools' credentials ([M12](#identity-and-policy)); bot accounts and their tokens ([H3](#high-confidence)). It runs the app image in a bootstrap role ([S1](#simplifications)). [R4](MILESTONES.md#r4-connector-registry-and-agent-resolution) turns the fixed sequence into each connector's own part.
  - **It only creates what's missing,** so a restart changes nothing and `down -v` brings back the defaults ([D18](#decided)).
  - The folder was named after the Gitea config repo it was meant to become, until [R2](MILESTONES.md#r2-rename-to-a-neutral-working-name) renamed it `agents/`.
- **M43. The core package is split into flat modules, one per component, in layers** (decided 2026-11-28; the tree is in [ARCHITECTURE.md](ARCHITECTURE.md#repo-layout)).
  - **One module per component or concern,** each a subpackage named after it ([Components](ARCHITECTURE.md#components)). A change usually stays in one folder, and a module check can target it ([M36](#verification)).
  - **The import name is `<name>_platform`,** `coworkers_platform` under the working name ([D36](#decided)), because `platform` alone would shadow Python's standard module. Code sits in `src/`, so tests import the installed package, not the working directory.
  - **A module's public API is what its `__init__.py` exports.** Other modules import only that.
  - **Imports go down the layers,** never up. Within a layer, imports are allowed if they make no cycle.
    1. Entry points: `cli`, `api`, `evals`, `bootstrap`
    2. `connectors` (R4): each connector's settings, MCP server and setup, which the entry points wire in
    3. `runs`
    4. `agents`
    5. `tool_gateway`, `model_gateway`, `chat`, `rundata`
    6. `policy`, `identity`, `audit`, `secrets`, `events`, `jobs`, `management`
    7. `db`, `telemetry`, `settings`
  - **Execution reaches people through `chat`, below it.** `runs` and `agents` post progress, approval cards and replies through the chat interface ([M3](#composition)), which `chat` defines, with the fake beside it; the chat connector implements it (in `connectors`, since [R10](MILESTONES.md#r10-chat-as-a-connector-type)). `api` runs each bot's intake through the same interface and receives the chat tool's HTTP callbacks, and turns them into events.
  - **The chat adapter posts everything a run says** (decided 2026-11-29): replies, reactions, progress, approval cards and failure notes, as the agent's bot. The model never chooses where to post, so the restricted-source note ([M23](#guardrails)) and the reactions ([M35](#triggers)) happen whatever it does. The Mattermost MCP server gives agents reads of other channels, not posting.
  - **`secrets` registers its values with `telemetry`'s redactor at startup** ([D13](#decided)), so `telemetry` never imports `secrets`.
  - **The tool gateway** ([Components](ARCHITECTURE.md#components)) is `tool_gateway` plus the policy and audit checks that `agents` attaches around each tool call.
  - **Team lookup reads the team file** ([H4](#high-confidence)) and calls no tool, so it never goes through `tool_gateway`.
  - **The layers are checked, not assumed:** an import-linter layers contract runs in the module checks.
  - **Each platform check lives in the module that owns it:** policy in `policy`, the audit entry in `audit`, the repeat check in `tool_gateway`, redaction in `telemetry`, run limits in `agents`. `agents` compiles a spec into a Pydantic AI agent and always attaches these checks itself, in one fixed order with policy outermost ([M32](#delivery)).
  - **`rundata` is how people read run data** ([M13](#identity-and-policy)). It builds on `audit`'s query module and reads the other tables with its own queries. *Trade-off accepted:* it depends on their table schemas, which the import check can't see, so a schema change needs a `rundata` test.
  - **Each table has one module that writes it.** Migrations are one sequence in `db`: numbered SQL files, applied in order by a small runner that records each one. Forward only, no ORM (decided 2026-11-28).
  - **Tests mirror the modules** (`packages/platform/tests/<module>/`), so a module check runs one folder. Fakes shared by several modules ([M37](#verification)) sit in `tests/fakes/`.
  - **Modules are created when they're built.** The `triggers` module came with schedules ([R15](MILESTONES.md#r15-scheduled-work)); the connector registry gets its module in [R4](MILESTONES.md#r4-connector-registry-and-agent-resolution).

---

## Simplifications

Each simplification is decided. It lists what changes, the trade-off accepted, and the way back to the full version.

- **S1. One app with separate modules, not separate services.** One container image; a flag decides whether an instance serves the API or runs jobs. To scale, you run more instances of the same image.
  - *Trade-off:* parts can't be scaled or deployed independently, and they fail together.
  - *Later:* [F3](FUTURE_WORK.md#f3-splitting-into-services).
- **S2. Postgres as the queue and event bus.** An events table and a jobs table. Workers claim jobs with `FOR UPDATE SKIP LOCKED` and are woken by `LISTEN/NOTIFY`.
  - *Trade-off:* a throughput limit, well above what thousands of chat users generate. Timers and versioning of in-flight runs are built by hand.
  - *Later:* [F1](FUTURE_WORK.md#f1-temporal-for-durable-execution).
- **S3. An append-only audit log, kept apart from run state.** Every LLM call, tool call, policy decision and approval is written to the audit log once, by the platform's own checks ([M32](#delivery)). The audit trail, the progress message, cost and latency figures and run inspection all read from it. Crash recovery reads the saved run state instead ([M14](#execution)), so the audit format can change without touching recovery. OpenTelemetry traces stay separate, for debugging. Audit entries follow a versioned schema, and every feature reads them through one query module.
  - *Trade-off:* each step is written twice, to the audit log and to run state. A crash between the two leaves an audit entry for a step that then runs again, and the repeat is logged as a repeat.
  - *Later:* [F2](FUTURE_WORK.md#f2-tamper-evident-audit-store).
- **S4. Tools enforce their own permissions.** Gitea (`Sudo` header) and Redmine (`X-Redmine-Switch-User`) are called as the requesting user, so those tools apply their own rules. The tool gateway names that user on every call, and the MCP server makes the request ([M4](#composition)). Mattermost (channel membership) and BookStack (content permissions) get explicit checks, because they can't act as another user. Each connector declares its strategy, `as_user` or `checked`, and is called with the requester's own account in its tool ([D38](#decided), R11). Hosted tools too ([D42](#decided)).
  - *Trade-off:* the admin token that can act as anyone is very valuable. Only the tool gateway and the server it builds hold it, it's never logged, and it's the first thing to isolate later.
  - *Later:* [F3](FUTURE_WORK.md#f3-splitting-into-services), [F8](FUTURE_WORK.md#f8-secrets-vault-and-rotation).
- **S5. Retrieval without an index.** Agents use each tool's search API, run as the user, so permissions come for free.
  - *Trade-off:* keyword search only, so worse results and higher latency.
  - *Later:* [F9](FUTURE_WORK.md#f9-permission-aware-search-index).
- **S6. Agents are configuration; custom logic lives in connectors.** Every agent is a YAML spec run by one generic agent loop ([D32](#decided)). Custom logic means writing a connector's MCP tool, or a skill later, never agent code.
  - *Trade-off:* complex custom orchestration has to become a tool or a scheduled job.
  - *Later:* none. This holds in production too, and keeps logic behind the tool gateway.
- **S8. No passive listening to channels.** Agents act when asked, or on a schedule ([M19](#triggers)), which adds proactive behaviour first.
  - *Trade-off:* agents won't notice something said in a channel unless someone asks.
  - *Later:* [F12](FUTURE_WORK.md#f12-passive-channel-listening).
- **S9. Simple policy rules instead of OPA or Cedar.** YAML rules (team, agent, tool, risk class → allow, deny or needs approval), read in layers, with deny by default.
  - *Trade-off:* less expressive, and no formal analysis of policies.
  - *Later:* [F5](FUTURE_WORK.md#f5-cedar-or-opa-policy-engine).
- **S10. Chat is the only interface for the people agents work for.** Progress, approvals and replies happen in chat. Platform admins also have the web console ([D41](#decided), R16); traces are viewed in Arize Phoenix ([M25](#observability-and-quality)).
  - *Trade-off:* people see their runs' status only in their threads.
  - *Later:* [F43](FUTURE_WORK.md#f43-run-status-in-mattermost), [F46](FUTURE_WORK.md#f46-requesters-own-runs-in-the-console).
- **S11. The chat thread is the only memory.** No notes table.
  - *Trade-off:* an agent forgets what it learned once the thread ends, and looks it up again in the tools.
  - *Later:* [F10](FUTURE_WORK.md#f10-semantic-long-term-memory).
- **S12. One shared agent account in each tool.** Each agent still has its own chat bot. In the other tools, the acting agent is named in the comment text, revision summary and audit trail. Runs with no requester act as their bot's own, non-admin account instead, made by the bootstrap through this one ([D40](#decided)); in BookStack and Wiki.js, which can't act as the requester, every write is the bot's (R15c).
  - *Trade-off:* permissions in the tools can't differ per agent. Runs with a requester write as that person ([S4](#simplifications)).
  - **The account is an admin in each tool,** because only an admin may act as another user (Redmine, Gitea), see everything to check the requester's own permissions (BookStack), or check channel membership and mint a short-lived token for a search as the requester (Mattermost). Its name is each connector's setting, `COWORKERS_<NAME>__ACCOUNT_LOGIN` (default `coworkers`; BookStack knows it by `ACCOUNT_EMAIL`), and the bootstrap signs in as the tool's admin, `ADMIN_LOGIN`, to make it (R8a). Each token lives only in the secrets store and the worker that builds the servers. A server refuses a call that names no account rather than act as this one ([M4](#composition)).
  - *Later:* [F7](FUTURE_WORK.md#f7-per-agent-accounts-in-gitea-and-redmine).
- **S13. The requester approves.** Whoever started the run approves its actions.
  - *Trade-off:* no team-lead approval for high-risk tools, the owner of the resource being changed can't be the approver, and there's no multi-party approval.
  - *Later:* [F6](FUTURE_WORK.md#f6-richer-approval-routing).
- **S14. No sandbox and no code execution** ([D14](#decided)).
  - *Trade-off:* agents can't run tests or builds.
  - *Later:* [F15](FUTURE_WORK.md#f15-code-execution), and the coding-agent handoff designed in [D16](#decided) ([F21](FUTURE_WORK.md#f21-coding-agent-backends)).
- **S15. No catch-up for events missed while the platform is down.** A mention that arrives during an outage is dropped, and the person asks again. Runs that were already picked up resume ([M14](#execution)).
  - *Trade-off:* a request made during an outage gets no answer. The reactions in [M35](#triggers) make this visible.
  - *Later:* [F23](FUTURE_WORK.md#f23-catch-up-for-missed-events).
- **S16. No Postgres row-level security.** Run data is read through one module that filters by the reader ([M13](#identity-and-policy)).
  - *Trade-off:* a query that skips the module isn't stopped by the database. The permission canaries ([M38](#verification)) catch leaks in what people see.
  - **The web console doesn't change this** (R16): it runs in the api process and reads through the same module, so the database still has one client ([D41](#decided)).
  - *Later:* [F26](FUTURE_WORK.md#f26-postgres-row-level-security).
- **S17. One queue with no per-team fairness or team budgets** ([M18](#execution)). Each run still has hard limits ([M17](#execution)).
  - *Trade-off:* a busy team can delay others, and a team's total spend has no cap.
  - *Later:* [F27](FUTURE_WORK.md#f27-per-team-fairness-and-budgets).
- **S18. Agents start only from chat and schedules** ([M19](#triggers)). No triggers from the git or ticket tools and no message actions.
  - *Trade-off:* people can't assign a ticket or a PR review to an agent. They mention it in chat instead.
  - *Later:* [F28](FUTURE_WORK.md#f28-more-entry-points).
- **S19. The team file is the fallback directory** ([H4](#high-confidence)), used when no connector is named as the directory ([D33](#decided), R11), and by the tests and fakes, which write their own. It's a path setting with no default (R12).
  - *Trade-off:* the file doesn't follow people who join, leave or change teams; each change is a reviewed edit. A directory connector does follow them.
  - *Later:* [R11](MILESTONES.md#r11-identity-mapping-and-the-directory), [F38](FUTURE_WORK.md#f38-team-membership-from-the-company-directory).
- **S20. One LLM key for the platform** ([D12](#decided), [M28](#observability-and-quality)). Every run's model calls use it; cost is still recorded per team, agent and user.
  - *Trade-off:* teams can't bring their own key or provider terms, and a leaked key affects every team.
  - *Later:* [F34](FUTURE_WORK.md#f34-per-team-keys).
- **S21. The platform's MCP servers run inside the worker process, not as services** ([M4](#composition)).
  - *Trade-off:* a server that hangs or crashes takes its worker with it. Every server's code and credential share one process, so a faulty server could read another's credential; that's acceptable while every connector is reviewed code in this repo ([D29](#decided)).
  - *Later:* serve the same server objects over HTTP, one service each. The tools don't change, because identity already travels in call metadata. The gateway then has to authenticate to each server. Hosted vendors' MCP servers are reached over HTTP anyway ([F45](FUTURE_WORK.md#f45-hosted-connectors)).
- **S22. Audience marking is coarse** ([M23](#guardrails), [H8](#high-confidence)): each MCP server marks every object in a result `public` (anyone in the company may read it) or `restricted`, and an unmarked result counts as restricted. If a run read anything restricted, its answer ends with a note saying so ([D27](#decided)). Redmine marks a ticket public when it's not private, has no private notes and is in a public project, which assumes Redmine's Non member role may view a public project's non-private tickets. A late tool result counts as restricted, and so does a failure's text.
  - *Trade-off:* the note shows on answers whose source every reader in the channel could read.
  - *Later:* [F40](FUTURE_WORK.md#f40-precise-audience-check).

**Not simplified, on purpose:** permission enforcement ([D4](#decided)); approvals and trace redaction; reads of run data filtered by the reader ([M13](#identity-and-policy)).

---

## Open questions

None open. Each milestone lists the questions to settle before it starts ([MILESTONES.md](MILESTONES.md)).
