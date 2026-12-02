# Future work

Features left out of the platform for now. Each is documented so the design has a clear way to grow. Some are already on the roadmap ([MILESTONES.md](MILESTONES.md)); the rest wait for the signal in their *Adopt when*. The reasons for each cut are in [ASSUMPTIONS.md](ASSUMPTIONS.md), mostly under the simplifications (`S`). Terms follow [ASSUMPTIONS.md](ASSUMPTIONS.md): "agent" means a platform agent.

Each entry covers:
- **Replaces:** what's built today in its place.
- **Why not now:** why it was cut.
- **Adopt when:** the signal that it's needed.
- **How it fits:** the interface or component it plugs into, so adding it later doesn't mean a rewrite.

**On the roadmap:** the rest of [F13](#f13-web-console) the web console (its first part, for platform admins, is [R16](MILESTONES.md#r16-web-console)), and the first [F45](#f45-hosted-connectors) hosted connectors (after [R13](MILESTONES.md#r13-connector-kit-and-the-first-new-connector)).

| Area | Items |
|---|---|
| Execution and infrastructure | [F1](#f1-temporal-for-durable-execution) · [F2](#f2-tamper-evident-audit-store) · [F3](#f3-splitting-into-services) · [F4](#f4-high-availability-and-multi-region) · [F24](#f24-exactly-once-writes) · [F27](#f27-per-team-fairness-and-budgets) · [F35](#f35-stopping-runs-by-hand) · [F36](#f36-retention-of-run-data) |
| Policy and identity | [F5](#f5-cedar-or-opa-policy-engine) · [F6](#f6-richer-approval-routing) · [F7](#f7-per-agent-accounts-in-gitea-and-redmine) · [F8](#f8-secrets-vault-and-rotation) · [F25](#f25-prompt-injection-detector) · [F26](#f26-postgres-row-level-security) · [F31](#f31-trace-access-by-reader) · [F34](#f34-per-team-keys) · [F38](#f38-team-membership-from-the-company-directory) · [F39](#f39-company-wide-deny-on-restricted-sources) · [F40](#f40-precise-audience-check) |
| Knowledge and memory | [F9](#f9-permission-aware-search-index) · [F10](#f10-semantic-long-term-memory) · [F11](#f11-personal-data-redaction-for-the-model) |
| Triggers and interface | [F12](#f12-passive-channel-listening) · [F13](#f13-web-console) · [F23](#f23-catch-up-for-missed-events) · [F28](#f28-more-entry-points) · [F29](#f29-delegation-and-a-front-door-bot) · [F33](#f33-usage-reports) · [F41](#f41-scheduled-work) · [F43](#f43-run-status-in-mattermost) · [F46](#f46-requesters-own-runs-in-the-console) |
| Extensibility and models | [F15](#f15-code-execution) · [F17](#f17-self-hosted-models) · [F20](#f20-mattermost-agents-as-a-chat-front-end) · [F21](#f21-coding-agent-backends) · [F30](#f30-model-routing-fallback-and-circuit-breakers) · [F44](#f44-skills) · [F45](#f45-hosted-connectors) |
| Quality and rollout | [F18](#f18-online-evals) · [F19](#f19-staged-rollouts) · [F32](#f32-eval-checks-on-spec-prs) · [F37](#f37-recorded-model-tests) |

Removed on 2026-11-30 with the move to a fixed, developer-maintained set of agents and connectors ([D29](ASSUMPTIONS.md#decided)): F16 (team-supplied MCP servers), F22 (self-service tool grants) and F42 (setup form). F14 (company-wide agents) was built as [M44](ASSUMPTIONS.md#composition).

---

## Execution and infrastructure

### F1. Temporal for durable execution

- **Replaces:** saved run state and the jobs table ([S2](ASSUMPTIONS.md#simplifications), [M14](ASSUMPTIONS.md#execution)).
- **Why not now:** it adds a cluster to run and operate. Postgres covers the expected load.
- **Adopt when:**
  - run volume nears what Postgres can queue
  - runs need many long timers
  - changing agent logic while thousands of runs are mid-flight becomes painful
  - a model call repeated after a crash is no longer acceptable
- **How it fits:** as a Pydantic AI durable-execution capability ([M32](ASSUMPTIONS.md#delivery)). The agent definition stays; the worker becomes a Temporal workflow, model and tool calls become activities, and approval waits can become signals.
  - **A smaller first step:** the same kind of capability exists for engines that need only Postgres (DBOS, pgtask).
  - **Costs to plan for:** agent and toolset names become fixed, deploys must handle runs in flight, and some engines don't allow toolsets chosen per run.
  - **Writes still need [M15](ASSUMPTIONS.md#execution):** every engine runs the step in flight again after a crash.

### F2. Tamper-evident audit store

- **Replaces:** the audit log in the platform's Postgres ([S3](ASSUMPTIONS.md#simplifications)).
- **Why not now:** the audit log is already append-only and never sampled.
- **Adopt when:**
  - compliance needs proof the log wasn't altered (SOC 2, legal hold)
  - audit records must be kept longer than the platform's own database
  - security wants the audit log in its SIEM
- **How it fits:** a writer that copies audit entries into a separate store, either hash-chained (each entry includes a hash of the previous one) or write-once object storage. The audit store's permissions are independent of the platform's.

### F3. Splitting into services

- **Replaces:** one app with separate modules ([S1](ASSUMPTIONS.md#simplifications)).
- **Why not now:** more services to deploy and network, with no load to justify them.
- **Adopt when:**
  - **The tool gateway needs its own security boundary.** It holds the admin tokens that can act as any user ([S4](ASSUMPTIONS.md#simplifications)), so it's the first part to split out.
  - **Workers and the API need to scale separately.**
- **How it fits:** the modules already talk only through defined interfaces, so each one can move behind a network call.

### F4. High availability and multi-region

- **Replaces:** a single instance of each component.
- **Why not now:** it's operations work that depends on how each company deploys.
- **Adopt when:** agents become critical to daily work.
- **How it fits:**
  - Postgres with replicas and failover.
  - Several app instances behind a load balancer.
  - Region choice, if a data residency rule appears ([D22](ASSUMPTIONS.md#decided)).

### F24. Exactly-once writes

- **Replaces:** skipping writes that already finished in a run, with a small accepted gap ([M15](ASSUMPTIONS.md#execution)).
- **Why not now:** the gap needs a crash in the moment between a tool accepting a write and the platform logging it, and a duplicate ticket or comment is cheap to clean up.
- **Adopt when:**
  - duplicates show up in practice
  - agents get writes that are costly to repeat, such as payments or messages to people outside the company
- **How it fits:** inside the tool gateway, with no change to agents or MCP tool definitions.
  - **A marker on each created object:** a post property in chat, a short marker in the text of tickets, comments and PRs. Before repeating a write whose result wasn't logged, the gateway looks for an object with the marker.
  - **A durable engine** ([F1](#f1-temporal-for-durable-execution)) narrows the gap but still needs the marker to close it.

### F27. Per-team fairness and budgets

- **Replaces:** one queue, oldest job first, with a cap on runs in parallel, and limits per run only ([M17](ASSUMPTIONS.md#execution), [M18](ASSUMPTIONS.md#execution), [S17](ASSUMPTIONS.md#simplifications)).
- **Why not now:** the limits per run already stop runaway loops, and nothing competes until many teams share a deployment.
- **Adopt when:** one team's load delays others, or teams need a cap on their monthly spend.
- **How it fits:** in the queue's claim query and the budget check that already runs around every model call ([M32](ASSUMPTIONS.md#delivery)).
  - Jobs are claimed in turn by team, with a cap on parallel runs and a rate limit per team.
  - Each team gets a monthly budget, summed from the cost in the audit log ([S3](ASSUMPTIONS.md#simplifications)), with alerts before the cap and a hard stop at it.
  - Company-wide agents need chargeback to the requester's team too ([M44](ASSUMPTIONS.md#composition)).

### F35. Stopping runs by hand

- **Replaces:** hard limits on every run ([M17](ASSUMPTIONS.md#execution)). Removing an agent's spec stops it from starting new runs.
- **Why not now:** it needs commands, a rule for who may stop whose runs, and a signal that reaches runs on any worker, while the limits per run already stop runaway loops.
- **Adopt when:** an agent misbehaves across many runs at once, for example after a bad prompt change.
- **How it fits:** a stop flag per run, per agent and for the platform, checked by the budget check before every model and tool call ([M32](ASSUMPTIONS.md#delivery)). Workers are told through `LISTEN/NOTIFY` ([S2](ASSUMPTIONS.md#simplifications)), and stopped runs end as failed, with a reply in the thread. The requester can stop their own run, and platform admins can stop any.

### F36. Retention of run data

- **Replaces:** keeping run state, the audit log and traces indefinitely ([D26](ASSUMPTIONS.md#decided)).
- **Why not now:** only traces have a ready setting (Phoenix's retention). Run state needs a scheduled job, and trimming old audit entries has to work around the append-only rule ([S3](ASSUMPTIONS.md#simplifications)).
- **Adopt when:** before the first production deployment.
- **How it fits:** a scheduled maintenance job, on the scheduler from [F41](#f41-scheduled-work), applies each deployment's retention setting.
  - Run state is deleted after the set period. Traces use Phoenix's own retention policy.
  - Older audit entries keep their metadata and drop message and tool-result text.

---

## Policy and identity

### F5. Cedar or OPA policy engine

- **Replaces:** YAML rules checked by a small in-house engine ([S9](ASSUMPTIONS.md#simplifications)).
- **Why not now:** the YAML rules cover team, agent, tool and risk class, which is all the platform needs.
- **Adopt when:**
  - Policies need attributes or relationships, such as "the resource owner may approve", time windows, or data classification labels.
  - Security wants formal analysis, such as proving that no policy lets team A read team B's data.
- **How it fits:** the policy module's single entry point becomes a `PolicyEngine` interface ([M3](ASSUMPTIONS.md#composition)), so callers don't change. The YAML rules translate directly into Cedar policies.

### F6. Richer approval routing

- **Replaces:** the requester approves every action that asks first ([S13](ASSUMPTIONS.md#simplifications), [M10](ASSUMPTIONS.md#identity-and-policy)).
- **Why not now:** each extra rule adds UI, timeout handling and edge cases.
- **Adopt when:** actions affect resources owned by someone other than the requester, need sign-off from more than one person, or runs ask too often.
- **How it fits:** approval routing becomes a policy output: who approves, how many, and by when.
  - Supports approval by the resource owner, by several people, and delegated while someone is away.
  - Approvals expire and escalate.
  - Approvers can come from outside the original thread.
  - The team lead approves high-risk tools.
  - Each tool gets an approval mode from [D15](ASSUMPTIONS.md#decided): *ask every time*, *run automatically in DMs* or *run automatically everywhere*.
  - The approval card offers *approve similar actions for this run*.

### F7. Per-agent accounts in Gitea and Redmine

- **Replaces:** one shared agent account in each tool ([S12](ASSUMPTIONS.md#simplifications)).
- **Why not now:** it means creating and managing an account for every agent in every tool.
- **Adopt when:**
  - people in the tools need to see which agent acted
  - an agent should be assignable directly, without naming it in a comment ([F28](#f28-more-entry-points))
  - permissions there should differ per agent
- **How it fits:** the identity resolver maps each agent to an account in each connector. The tool gateway picks the account per call.

### F8. Secrets vault and rotation

- **Replaces:** an encrypted secrets table in Postgres ([M12](ASSUMPTIONS.md#identity-and-policy)).
- **Why not now:** a vault adds a service and an unsealing process.
- **Adopt when:** going to production, and before handing out any admin token that can act as other users.
- **How it fits:** behind the secrets store interface.
  - HashiCorp Vault or a cloud secret manager.
  - Short-lived tokens where the tool supports them.
  - Automatic rotation.
  - Access to the token that can act as any user is limited to the tool gateway.

### F34. Per-team keys

- **Replaces:** one LLM key for the platform ([S20](ASSUMPTIONS.md#simplifications)), and tool credentials shared by all agents ([S12](ASSUMPTIONS.md#simplifications)) in the secrets store ([M12](ASSUMPTIONS.md#identity-and-policy)).
- **Why not now:** one key per deployment is enough until teams pay for their own usage.
- **Adopt when:** teams pay for their own usage, need their own provider terms, or one team's key leaking mustn't affect others.
- **How it fits:** the model gateway uses the agent's key if it has one, otherwise its team's ([M28](ASSUMPTIONS.md#observability-and-quality)), from the secrets store ([M12](ASSUMPTIONS.md#identity-and-policy)). Agents don't change.
  - Keys per team, with an optional key per agent.
  - The provider bills the key's team. For company-wide agents, cost is charged back to the requester's team from the audit log ([M44](ASSUMPTIONS.md#composition)).
  - Tool credentials per agent come with per-agent accounts ([F7](#f7-per-agent-accounts-in-gitea-and-redmine)).

### F25. Prompt-injection detector

- **Replaces:** nothing. Today's protection is structural ([M22](ASSUMPTIONS.md#guardrails)): the requester's permissions, approval after untrusted reads, and the restricted-source note.
- **Why not now:** a detector can't be the control, because it misses rephrased or translated attacks, and every risky action already asks first. It would add a dependency for little gain.
- **Adopt when:**
  - agents get tools that send data outside the company without asking, such as open web requests or email
  - security wants alerts on suspected attacks
- **How it fits:** one more capability around tool results ([M32](ASSUMPTIONS.md#delivery)), such as Pydantic AI Harness's `PromptInjectionDefender`: local pattern matching with an optional local classifier, and no model call.
  - **Report-only first:** flagged results go to the audit log and an alert. Blocking is turned on per tool once the false-positive rate is known.
  - **Not a replacement** for the structural controls.

### F26. Postgres row-level security

- **Replaces:** one module that filters run data by the reader, with a team and a requester on its rows ([M13](ASSUMPTIONS.md#identity-and-policy), [S16](ASSUMPTIONS.md#simplifications)).
- **Why not now:**
  - **The platform is the only client of its own tables,** so row-level security would only catch the platform's own missed filters. The permission canaries already test what people see ([M38](ASSUMPTIONS.md#verification)).
  - **A filter by team guards the wrong boundary.** The rule is per person ([D4](ASSUMPTIONS.md#decided)): a teammate mustn't see what a run read from a private source.
  - **Much of the platform reads across teams:** the queue and admin views, and a scheduler ([F41](#f41-scheduled-work)), would need a role that skips it.
- **Adopt when:**
  - a second client reads the database directly, such as an analytics tool, or a web console run apart from the api (R16's runs in the api and reads through the module, [D41](ASSUMPTIONS.md#decided))
  - security wants isolation enforced by the database itself
- **How it fits:** the team and requester columns already exist. The app sets the reader on each transaction, policies check it, and the workers that read across teams use a separate role that skips row-level security.

### F31. Trace access by reader

- **Replaces:** Phoenix open to platform admins only ([M25](ASSUMPTIONS.md#observability-and-quality)).
- **Why not now:** traces hold the same content as runs, so they need the per-person rule in [M13](ASSUMPTIONS.md#identity-and-policy), and Phoenix's users and projects probably can't express it ([decisions/tracing-ui.md](decisions/tracing-ui.md)).
- **Adopt when:** people outside the platform team need to debug their own runs.
- **How it fits:** the platform sits in front of Phoenix and shows a trace only to people who can see its run, logging each view in the audit log. The web console ([F13](#f13-web-console)) is the natural place: since R16 its run page shows each step's trace ID. Another trace backend is the alternative.

### F38. Team membership from the company directory

- **Replaces:** the frozen team file ([H4](ASSUMPTIONS.md#high-confidence), [S19](ASSUMPTIONS.md#simplifications)).
- **On the roadmap in part:** [R11](MILESTONES.md#r11-identity-mapping-and-the-directory) reads teams from a connector named as the directory ([D33](ASSUMPTIONS.md#decided)).
- **Still later:** an identity provider as the directory: groups synced through SCIM, or LDAP or SAML groups, with single sign-on.
- **Adopt when:** a deployment's teams live in its identity provider rather than in one of its tools.
- **How it fits:** one more directory connector behind the team lookup's one entry point. The same groups can feed each tool's own teams, so the platform still keeps no list per tool.

### F39. Company-wide deny on restricted sources

- **Replaces:** agents serving the members of restricted channels within their own permissions ([D25](ASSUMPTIONS.md#decided)).
- **Why not now:** it isn't easy. Refusing to run in private channels is simple, but the deny also has to cover private ticket projects and restricted wiki books. That needs policy rules that match a tool's arguments ([M9](ASSUMPTIONS.md#identity-and-policy)), every MCP server filtering restricted items out of search results, and its own evals. A deny for the channels alone would be inconsistent: the same content would stay reachable by DM.
- **Adopt when:** a company's AI policy says AI tools must not process a source.
- **How it fits:** the company policy file lists the restricted channels, projects and books. The chat connector refuses events from those channels, the policy engine denies calls whose arguments name a listed source, and each MCP server drops listed sources from its results. Members still use agents elsewhere. Routing only that content to self-hosted models is the alternative ([F17](#f17-self-hosted-models)).

### F40. Precise audience check

- **Replaces:** answers posted where they were asked, with a note when they drew on a restricted source ([D27](ASSUMPTIONS.md#decided), [S22](ASSUMPTIONS.md#simplifications)).
- **Why not now:** comparing audiences means checking every channel member against every source, as each of them, on every reply; and a DM fallback sends nearly every answer to a DM, because few channels' members can all read a source.
- **Adopt when:** a company wants restricted content kept out of channels whatever the requester chooses.
- **How it fits:** MCP servers already mark each result; they'd mark it with its audience (a project's members, a repo's teams, a channel's members) instead of `restricted`. The chat connector then compares that audience with the channel's members before posting, and falls back to the DM, or offers the requester a "post in thread" button. The canaries ([M38](ASSUMPTIONS.md#verification)) keep testing it.

---

## Knowledge and memory

### F9. Permission-aware search index

- **Replaces:** each tool's own keyword search, run as the user ([S5](ASSUMPTIONS.md#simplifications)).
- **Why not now:** keeping permissions in sync is the hardest part of RAG, and getting it wrong leaks restricted content.
- **Adopt when:** keyword search quality isn't good enough, or searching across several tools is too slow.
- **How it fits:** behind the retriever interface, in two stages.
  1. **Index only content that isn't restricted** (public channels, wiki books without special permissions, public projects). Restricted content is still reached only through live search.
  2. **Index everything, with a permission list on every document.** Lists are updated through webhooks, plus a periodic full check. Results are filtered when searched and checked again against the source when returned. Search combines keywords and vectors in pgvector.

### F10. Semantic long-term memory

- **Replaces:** the chat thread as the only memory ([S11](ASSUMPTIONS.md#simplifications)).
- **Why not now:** no use case needs memory beyond the thread ([M20](ASSUMPTIONS.md#memory-and-knowledge)). A fact learned in a private channel could also leak if reused somewhere wider ([M23](ASSUMPTIONS.md#guardrails)). Memory searched by meaning needs the same permission handling as the index, and decisions on what to keep and what to forget.
- **Adopt when:** agents miss things they should remember that aren't in the current thread or the tools.
- **How it fits:** behind the memory interface, in two stages.
  1. **Notes:** a table of short facts an agent saves, such as "team-atlas was renamed to platform". Each note records its scope (agent, team or person), where it came from and who may see it. It's used only where the audience is no wider than its source's, and people can list and delete notes.
  2. **Memory searched by meaning:** memories are stored with vectors and keep the same scope, source and permissions as notes. Old memories are merged or expire over time, and people can view and delete them.

### F11. Personal-data redaction for the model

- **Replaces:** redacting secrets only on the way to the model ([M24](ASSUMPTIONS.md#guardrails)).
- **Why not now:** detecting names, emails and phone numbers reliably is its own project, and hosted LLM APIs are allowed ([D22](ASSUMPTIONS.md#decided)).
- **Adopt when:** a company's data policy limits what can reach an external LLM.
- **How it fits:** a filter in the model gateway. It swaps personal data for placeholders before the call and swaps the real values back in the response.

---

## Triggers and interface

### F12. Passive channel listening

- **Replaces:** mentions and DMs only; agents act when asked ([S8](ASSUMPTIONS.md#simplifications)). Scheduled digests add some proactive behaviour first ([M19](ASSUMPTIONS.md#triggers)).
- **Why not now:** reading every message needs a filter before the LLM, per-team budgets ([F27](#f27-per-team-fairness-and-budgets)), and agreement from teams that agents may read everything in their channels.
- **Adopt when:** teams want agents to step in without being asked, beyond what scheduled scans catch.
- **How it fits:** a trigger in the chat connector that subscribes to message events in channels where the agent has been added.
  - Messages first pass rules, then a small classifier model, before the full agent runs.
  - Listening uses the same event format and its own budget.

### F13. Web console

- **Built in part:** [R16](MILESTONES.md#r16-web-console), for platform admins ([D41](ASSUMPTIONS.md#decided)): runs and what they wait on (R16a); agents, connectors and policy (R16b). Still to come: the cost dashboard, and requesters' own runs ([F46](#f46-requesters-own-runs-in-the-console)).
- **Replaces:** chat as the only interface, with traces in Arize Phoenix ([S10](ASSUMPTIONS.md#simplifications)).
- **Adopt when:** admins need to see runs, approvals and costs across agents, or people need run status outside chat.
- **How it fits:** a read-mostly UI on top of the audit log, read through the module that filters run data by the reader ([M13](ASSUMPTIONS.md#identity-and-policy)).
  - It shows a run explorer, an approvals inbox, a cost dashboard, the agent catalog, the enabled connectors and a policy viewer.
  - Agents and policies are still changed in code ([D29](ASSUMPTIONS.md#decided)); the console shows them.
  - Served by the api and read through that module, it isn't a second client of the database, so row-level security still waits ([F26](#f26-postgres-row-level-security), [S16](ASSUMPTIONS.md#simplifications)).

### F23. Catch-up for missed events

- **Replaces:** dropping mentions that arrive while the platform is down ([S15](ASSUMPTIONS.md#simplifications)).
- **Why not now:** many comment-triggered bots behave the same way, and the reactions from [M35](ASSUMPTIONS.md#triggers) show whether a request was received.
- **Adopt when:** outages happen often enough that people notice missing answers.
- **How it fits:** on reconnect, the chat connector fetches posts since the last one it saw. Triggers added later ([F28](#f28-more-entry-points)) poll for changes since their last event.
  - **No changes downstream:** the recovered events go through the normal event format ([M19](ASSUMPTIONS.md#triggers)) and duplicate check ([M15](ASSUMPTIONS.md#execution)).
  - **Stale requests are skipped:** anything older than a set age gets a reply asking the person to try again, rather than a late run.

### F28. More entry points

- **Replaces:** chat mentions and DMs, and schedules ([S18](ASSUMPTIONS.md#simplifications), [M19](ASSUMPTIONS.md#triggers)).
- **Why not now:** each new entry point needs its own intake, a mapping from that tool's user to a person, a way to pick the agent through the shared account ([S12](ASSUMPTIONS.md#simplifications)), and replies in that tool. Redmine 6.0 has no webhooks, and message actions need a chat plugin.
- **Adopt when:** people want to hand work to agents where it lives, by assigning a ticket or requesting a PR review.
- **How it fits:** each source is one more trigger in its connector, producing the same event format ([M19](ASSUMPTIONS.md#triggers)), so runs don't change.
  - **Git tools:** webhooks for comments that name an agent and for review requests to the shared agent account.
  - **Ticket tools:** a scan for tickets assigned to the shared agent account, or webhooks where the tool has them.
  - **Message actions** ("send to agent"): a small chat plugin adds the menu item and forwards the post. The platform itself stays outside the chat tool ([M29](ASSUMPTIONS.md#delivery)).
  - **Replies:** a short comment in the tool does the job the reactions do in chat ([M35](ASSUMPTIONS.md#triggers)).

### F29. Delegation and a front-door bot

- **Replaces:** each agent works alone ([M6](ASSUMPTIONS.md#composition), [M34](ASSUMPTIONS.md#triggers)).
- **Why not now:** no use case needs it yet, and routing, handoff and the permission rule for sub-agents each need their own tests and evals.
- **Adopt when:** people often ask the wrong agent, or a task needs several agents' tools.
- **How it fits:**
  - **Delegation:** an agent calls another as a tool or hands the thread off. A sub-agent never gets more permissions than the agent that called it, and its permissions are still the overlap in [M8](ASSUMPTIONS.md#identity-and-policy). It's a hand-written tool, because Pydantic AI's `SubAgents` can't be declared in a YAML spec ([decisions/agent-loop.md](decisions/agent-loop.md)).
  - **The front-door bot:** one well-known built-in agent whose only tool is a handoff.
  - **Routing narrows the choice before the model chooses:** an agent named explicitly; otherwise the agents added to this channel; otherwise the agents of the channel's owning team ([H4](ASSUMPTIONS.md#high-confidence)). If the model isn't sure, it asks with buttons.
  - **The handoff is visible:** it posts which agent took the request, and that agent continues in the thread under its own bot account.
  - **Routing grants nothing:** it only offers agents the requester may use.

### F33. Usage reports

- **Replaces:** cost and latency recorded for every step in the audit log, with limits per run ([M25](ASSUMPTIONS.md#observability-and-quality), [M17](ASSUMPTIONS.md#execution)). Phoenix shows token counts per trace, for platform admins.
- **Why not now:** reports need their own aggregation and access checks per team.
- **Adopt when:** teams or finance ask what their agents cost, or team budgets arrive ([F27](#f27-per-team-fairness-and-budgets)).
- **How it fits:** read from the audit log through the module that filters run data by the reader ([S3](ASSUMPTIONS.md#simplifications), [M13](ASSUMPTIONS.md#identity-and-policy)).
  - Cost and latency broken down by team, agent and user.
  - A `/agent usage` command in chat, and the web console's cost dashboard ([F13](#f13-web-console)).
  - Reports per team show only metadata, such as agent, cost and status, never a run's content.

### F41. Scheduled work

- **Built in [R15](MILESTONES.md#r15-scheduled-work):** schedules in a deployment's file, each slot a run with no requester that acts as its agent's bot ([M19](ASSUMPTIONS.md#triggers), [D40](ASSUMPTIONS.md#decided)), and the standup bots' digests ([UC13](USE_CASES.md#uc13-scheduled-digests)). What's left is below.
- **Replaces:** nothing scheduled but what a schedule file names; a team's digest is a schedule an operator adds.
- **Why not now:** no need yet beyond the digests.
- **Adopt when:** the platform needs its own recurring jobs, or teams want to manage their schedules.
- **How it fits:**
  - **Maintenance jobs** such as retention ([F36](#f36-retention-of-run-data)) run on the same scheduler, as schedules whose run calls no agent.
  - **Schedules for company-wide agents** ([M44](ASSUMPTIONS.md#composition)): the agent's bot with groups of its own, as for any bot.
  - **Teams' own schedules** in the web console ([F13](#f13-web-console)), stored in the database instead of the file.

### F43. Run status in Mattermost

- **Replaces:** a run's audit log, read with `coworkers-platform runs show` by its requester or a platform admin ([M13](ASSUMPTIONS.md#identity-and-policy)), and its trace in Phoenix.
- **Why not now:** the reply in the thread already shows what a run did. The web console is for platform admins ([D41](ASSUMPTIONS.md#decided)).
- **Adopt when:** people want to check on their runs from chat.
- **How it fits:** `/agent runs` answers ephemerally with the caller's recent runs and their status, read through the module that filters run data by the reader ([M13](ASSUMPTIONS.md#identity-and-policy)). For an agent's owner team it adds a metadata view of the agent's runs, never their content ([M44](ASSUMPTIONS.md#composition)). `/agent help` lists the agents in a channel and what each does.

### F46. Requesters' own runs in the console

- **Replaces:** the web console for platform admins only ([D41](ASSUMPTIONS.md#decided), [R16](MILESTONES.md#r16-web-console)); people see their runs in their threads.
- **Why not now:** no use case needs it: answers and approval cards are in the thread where people asked ([D27](ASSUMPTIONS.md#decided)), and `/agent runs` in chat ([F43](#f43-run-status-in-mattermost)) would cover finding a run.
- **Adopt when:** people want to see what an agent did for them, call by call, or find runs outside chat.
- **How it fits:** small. `rundata.list_runs` and `audit_view` already filter by the reader ([M13](ASSUMPTIONS.md#identity-and-policy)), so the console lets anyone signed in through and shows them their own runs, with a canary that one person never sees another's. The pages would need wording for a requester, and the agent catalog and policy views decided per audience.

---

## Extensibility and models

### F15. Code execution

- **Replaces:** no code execution ([D14](ASSUMPTIONS.md#decided), [S14](ASSUMPTIONS.md#simplifications)).
- **Why not now:** running code safely needs a full sandbox.
- **Adopt when:** agents need to run tests, reproduce bugs or fix CI.
- **How it fits:** an external MCP tool or service. The platform treats it as a black box.
  - **Recorded:** the audit log records each call's request, result, artifacts, duration and cost, but not the tool's internal state.
  - **Idempotent:** the tool must be idempotent on the call's key ([M15](ASSUMPTIONS.md#execution)), or declare that it isn't, so a retry never runs a job twice.
  - **Sandboxes:** Pydantic AI Harness has workspace capabilities for Docker and other sandboxes, and a restricted Python interpreter for tool scripts (Code Mode), on the framework the platform already uses ([M32](ASSUMPTIONS.md#delivery)).
  - **Sandbox tiers:** Docker with no network, gVisor, Firecracker microVMs. Each tool declares the tier it needs.
  - **Rules for every tier:** a throwaway environment per task; no secrets inside; outbound network blocked or allowlisted; CPU, memory and time limits; results returned as a diff or artifacts, and the platform does any pushing itself.
  - **Coding agents are the first user:** a self-hosted coding-agent backend ([F21](#f21-coding-agent-backends)) runs inside one of these tiers.

### F17. Self-hosted models

- **Replaces:** a hosted LLM API ([D22](ASSUMPTIONS.md#decided)).
- **Why not now:** it needs GPUs and capacity planning, and gives lower answer quality.
- **Adopt when:** a data policy keeps some or all content on-premises, for example the restricted sources ([F39](#f39-company-wide-deny-on-restricted-sources)).
- **How it fits:** another provider in the model gateway, such as vLLM or Ollama. The gateway routes by how sensitive the data is, so restricted content only goes to self-hosted models.

### F20. Mattermost Agents as a chat front end

- **Replaces:** the platform's own chat interface, as the only way to reach the platform's tools ([D15](ASSUMPTIONS.md#decided)).
- **Why not now:** the plugin lacks event triggers, durable runs, policy-as-code and evals, and combining it with the platform would split runtimes, policy, audit and traces in two.
- **Adopt when:**
  - **A company wants a chat tool's built-in AI features** alongside the platform's agents.
  - **Engineers want platform tools in their own MCP clients,** such as Claude Code, Cursor or VS Code.
- **How it fits:** the connectors' MCP servers are exposed over Streamable HTTP with OAuth, so each user signs in separately.
  - **Calls still go through the tool gateway,** so policy, approvals, the audit log and redaction apply to every call, whichever client makes it.
  - **Approval settings are aligned with the gateway's,** so neither layer quietly overrides the other.
  - **Background work stays on the platform:** other triggers ([F28](#f28-more-entry-points), [F41](#f41-scheduled-work)) and runs that resume after a crash are still started and run there.

### F21. Coding-agent backends

- **Replaces:** nothing; coding work is left to people ([D23](ASSUMPTIONS.md#decided)). The `coding-agent` MCP server and its stub backend are designed in [D16](ASSUMPTIONS.md#decided) but not built.
- **Why not now:** no use case on the roadmap needs it, and the job and its callback need an event kind, a backend and their own tests. Hosted coding agents can't reach a git tool that's local and offline, as in the development stack. A self-hosted one runs code on our side ([D14](ASSUMPTIONS.md#decided)), so it needs a sandbox ([F15](#f15-code-execution)).
- **Adopt when:** teams want to hand small bug fixes and chores to an agent from a thread, or from a ticket once [F28](#f28-more-entry-points) exists.
- **How it fits:** first the D16 interface with its stub backend, so the brief, the wait and the reply can be tested end to end. Then each backend is an adapter behind the `CodingAgentBackend` interface, and the MCP tools, approvals and audit log don't change.
  - **Hosted first,** once the code host is reachable from outside: Claude Code's cloud agents, Anthropic's Managed Agents, or another vendor's cloud coding agent ([D22](ASSUMPTIONS.md#decided)).
  - **Self-hosted, where the code host can't be reached from outside:** Claude Code in headless mode, or the Claude Agent SDK, in a throwaway container from F15's sandbox tiers. It clones with the task's short-lived repo token, and its outbound network is allowlisted.
  - **Also possible:** Pydantic AI Harness's `Coder` in a container sandbox ([M32](ASSUMPTIONS.md#delivery)). It returns edited files, not a PR, so the adapter would open the PR.
  - **Already in place for it:** a run can wait for a tool's late result and resume with it ([M14](ASSUMPTIONS.md#execution)). **Still to design:** the event `kind` that delivers the backend's answer ([M19](ASSUMPTIONS.md#triggers)).
  - **Context:** the brief from D16, plus the repo's own instructions file for agents (such as `CLAUDE.md` or `AGENTS.md`).
  - **Cost and budget:** the backend uses the platform's model key through the model gateway where it can ([M28](ASSUMPTIONS.md#observability-and-quality)). It reports tokens and cost back, and they count against the run's budget ([M17](ASSUMPTIONS.md#execution)).
  - **Review loop:** the PR runs CI as usual. Review comments on the PR start a follow-up task through a git trigger ([F28](#f28-more-entry-points)).

### F44. Skills

- **Replaces:** everything an agent knows is in its spec's instructions ([M2](ASSUMPTIONS.md#composition)).
- **Why not now:** each agent's instructions are short, and no use case needs know-how loaded only on demand.
- **Adopt when:** instructions grow long, or several agents need the same procedure.
- **How it fits:** `SKILL.md` packages in this repo beside the agent specs ([M5](ASSUMPTIONS.md#composition)), named in a spec and loaded by the agent loop when needed.

### F45. Hosted connectors

- **Replaces:** self-hosted open source tools only ([D30](ASSUMPTIONS.md#decided)).
- **Why not now:** hosted tools need accounts, network and per-user sign-in, which slow down early iteration; the connector shape is settled first on tools that run in the development stack ([R4](MILESTONES.md#r4-connector-registry-and-agent-resolution)–[R13](MILESTONES.md#r13-connector-kit-and-the-first-new-connector)).
- **Adopt when:** the connector kit exists (R13) and a company wants one. Likely first: GitHub and GitLab (git), Slack and Microsoft Teams (chat), Jira and Linear (tickets), Notion and Confluence (docs).
- **How it fits:** each is one connector in the registry, its own small milestone.
  - **Reuse a vendor's MCP server or API where it can act as the requester.** Hosted tools rarely allow an admin to act as another user ([S4](ASSUMPTIONS.md#simplifications)), so most need per-user OAuth: a sign-in link in chat the first time someone uses the connector, a token per person in the secrets store ([M12](ASSUMPTIONS.md#identity-and-policy)), refreshed by the platform. `MCPToolset` supports headers per run.
  - **Tool descriptions are pinned** by a hash in the connector, so a vendor's changed description waits for review, and a live drift check compares the connector's tools with the server's `tools/list`.
  - **Each tool gets a risk class in the connector,** whatever the vendor's server says ([M10](ASSUMPTIONS.md#identity-and-policy)).
  - **No dev seed in a hosted tool:** contract tests run against a vendor's test or sandbox workspace where one exists; otherwise against recorded responses.

### F30. Model routing, fallback and circuit breakers

- **Replaces:** one model per agent, with retries for errors that can be retried ([M16](ASSUMPTIONS.md#execution), [M28](ASSUMPTIONS.md#observability-and-quality)).
- **Why not now:** one model is enough, and each extra path needs its own tests.
- **Adopt when:** cheap models should handle simple steps, or outages of a provider or a tool start to hurt.
- **How it fits:** inside the model gateway and the tool gateway, with no change to agents.
  - Routing between cheap and strong models, by step or by agent, using the benchmark table from [R17](MILESTONES.md#r17-model-benchmarks-and-a-second-provider).
  - Fallback to another provider through Pydantic AI's model layer.
  - A circuit breaker per connector, so a failing tool is paused rather than retried endlessly.

---

## Quality and rollout

### F18. Online evals

- **Replaces:** test suites run before merging only ([M27](ASSUMPTIONS.md#observability-and-quality)).
- **Why not now:** it needs real traffic to sample.
- **Adopt when:** agents are in real use.
- **How it fits:**
  - A sample of live runs is graded with the same checks as the test suites, through pydantic-evals' `OnlineEvaluation` capability ([M27](ASSUMPTIONS.md#observability-and-quality)). Not yet tested.
  - User reactions in chat (👍/👎) are collected as feedback.
  - Scores are shown per agent, with alerts when quality drops.
  - Failed runs become new test cases.

### F19. Staged rollouts

- **Replaces:** a spec change goes live for all runs once it's deployed.
- **Why not now:** with few agents and little traffic, running the suite before merging is enough.
- **Adopt when:** many teams depend on shared agents, skills or tools.
- **How it fits:**
  - A new agent version first runs for a percentage of runs or in one channel.
  - It's rolled back automatically if eval scores or error rates get worse.
  - The pinned spec version on each run ([M2](ASSUMPTIONS.md#composition)) makes this a routing decision.

### F32. Eval checks on spec PRs

- **Replaces:** a developer running a spec's suite with the eval command before merging ([M27](ASSUMPTIONS.md#observability-and-quality)).
- **Why not now:** evals call a real model, so a required check needs CI with a model key and a budget; CI runs only the module checks since [R6](MILESTONES.md#r6-seed-engine-from-empty-tools-to-the-companys-structure); CI with the stack and a model key comes with the first release ([R18](MILESTONES.md#r18-first-public-release)).
- **Adopt when:** contributors change agents' specs or prompts often enough that running suites by hand slips.
- **How it fits:** the check runs the changed agents' suites on the PR and blocks the merge when one fails.

### F37. Recorded model tests

- **Replaces:** the scripted fake model for fast tests, and evals with a real model ([M37](ASSUMPTIONS.md#verification), [M27](ASSUMPTIONS.md#observability-and-quality)).
- **Why not now:** recording and replaying needs its own tooling, and recordings go stale whenever a prompt or tool changes.
- **Adopt when:** a bug shows up only with real model responses, such as a provider's message format.
- **How it fits:** a few tests record real model calls once and replay them through the model gateway ([M28](ASSUMPTIONS.md#observability-and-quality)).
