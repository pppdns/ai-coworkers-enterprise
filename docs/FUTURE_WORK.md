# Future work

These features are deliberately left out of this build. They're documented here so the design has a clear way to grow, but none of them will be implemented now. The reasons for each cut are in [ASSUMPTIONS.md](ASSUMPTIONS.md), mostly under the simplifications (`S1`–`S22`). Terms follow [ASSUMPTIONS.md](ASSUMPTIONS.md): "agent" means a platform agent.

Each entry covers:
- **Replaces:** what's built today in its place.
- **Why not now:** why it was cut.
- **Adopt when:** the signal that it's needed.
- **How it fits:** the interface or component it plugs into, so adding it later doesn't mean a rewrite.

| Area | Items |
|---|---|
| Execution and infrastructure | [F1](#f1-temporal-for-durable-execution) · [F2](#f2-tamper-evident-audit-store) · [F3](#f3-splitting-into-services) · [F4](#f4-high-availability-and-multi-region) · [F24](#f24-exactly-once-writes) · [F27](#f27-per-team-fairness-and-budgets) · [F35](#f35-stopping-runs-by-hand) · [F36](#f36-retention-of-run-data) |
| Policy and identity | [F5](#f5-cedar-or-opa-policy-engine) · [F6](#f6-richer-approval-routing) · [F7](#f7-per-agent-accounts-in-gitea-and-redmine) · [F8](#f8-secrets-vault-and-rotation) · [F25](#f25-prompt-injection-detector) · [F26](#f26-postgres-row-level-security) · [F31](#f31-trace-access-by-reader) · [F34](#f34-per-team-keys) · [F38](#f38-team-membership-from-the-company-directory) · [F39](#f39-company-wide-deny-on-restricted-sources) · [F40](#f40-precise-audience-check) |
| Knowledge and memory | [F9](#f9-permission-aware-search-index) · [F10](#f10-semantic-long-term-memory) · [F11](#f11-personal-data-redaction-for-the-model) |
| Triggers and interface | [F12](#f12-passive-channel-listening) · [F13](#f13-web-console) · [F14](#f14-company-wide-agents) · [F23](#f23-catch-up-for-missed-events) · [F28](#f28-more-entry-points) · [F29](#f29-delegation-and-a-front-door-bot) · [F33](#f33-usage-reports) · [F41](#f41-scheduled-work) · [F42](#f42-setup-form) · [F43](#f43-run-status-in-mattermost) |
| Extensibility and models | [F15](#f15-code-execution) · [F16](#f16-team-supplied-mcp-servers) · [F17](#f17-self-hosted-models) · [F20](#f20-mattermost-agents-as-a-chat-front-end) · [F21](#f21-coding-agent-backends) · [F22](#f22-self-service-tool-grants) · [F30](#f30-model-routing-fallback-and-circuit-breakers) · [F44](#f44-skills) |
| Quality and rollout | [F18](#f18-online-evals) · [F19](#f19-staged-rollouts) · [F32](#f32-eval-checks-on-spec-prs) · [F37](#f37-recorded-model-tests) |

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
- **Why not now:** the audit log is already append-only and never sampled, which is enough for a demo.
- **Adopt when:**
  - compliance needs proof the log wasn't altered (SOC 2, legal hold)
  - audit records must be kept longer than the platform's own database
  - security wants the audit log in its SIEM
- **How it fits:** a writer that copies audit entries into a separate store, either hash-chained (each entry includes a hash of the previous one) or write-once object storage. The audit store's permissions are independent of the platform's.

### F3. Splitting into services

- **Replaces:** one app with separate modules ([S1](ASSUMPTIONS.md#simplifications)).
- **Why not now:** more services to deploy and network, with no load to justify them.
- **Adopt when:**
  - **The tool gateway needs its own security boundary.** It holds the admin token that can act as any user ([S4](ASSUMPTIONS.md#simplifications)), so it's the first part to split out.
  - **Workers and the API need to scale separately.**
- **How it fits:** the modules already talk only through defined interfaces, so each one can move behind a network call.

### F4. High availability and multi-region

- **Replaces:** a single instance of each component.
- **Why not now:** it's operations work, with nothing to show in a take-home.
- **Adopt when:** agents become critical to daily work.
- **How it fits:**
  - Postgres with replicas and failover.
  - Several app instances behind a load balancer.
  - Leader election for the scheduler ([F41](#f41-scheduled-work)), so scheduled scans run once.
  - Region choice, if a data residency rule appears. Today hosted APIs are allowed ([D22](ASSUMPTIONS.md#decided)).

### F24. Exactly-once writes

- **Replaces:** skipping writes that already finished in a run, with a small accepted gap ([M15](ASSUMPTIONS.md#execution)).
- **Why not now:** the gap needs a crash in the moment between a system accepting a write and the platform logging it, and a duplicate ticket or comment is cheap to clean up.
- **Adopt when:**
  - duplicates show up in practice
  - agents get writes that are costly to repeat, such as payments or messages to people outside Foo
- **How it fits:** inside the tool gateway, with no change to agents or MCP tool definitions.
  - **A marker on each created object:** a post property in Mattermost, a short marker in the text of tickets, comments and PRs. Before repeating a write whose result wasn't logged, the gateway looks for an object with the marker.
  - **A durable engine** ([F1](#f1-temporal-for-durable-execution)) narrows the gap but still needs the marker to close it.

### F27. Per-team fairness and budgets

- **Replaces:** one queue, oldest job first, with a cap on runs in parallel, and limits per run only ([M17](ASSUMPTIONS.md#execution), [M18](ASSUMPTIONS.md#execution), [S17](ASSUMPTIONS.md#simplifications)).
- **Why not now:** with a few demo teams nothing competes, so fairness wouldn't show. The limits per run already stop runaway loops.
- **Adopt when:** one team's load delays others, or teams need a cap on their monthly spend.
- **How it fits:** in the queue's claim query and the budget check that already runs around every model call ([M32](ASSUMPTIONS.md#delivery)).
  - Jobs are claimed in turn by team, with a cap on parallel runs and a rate limit per team.
  - Each team gets a monthly budget, summed from the cost in the audit log ([S3](ASSUMPTIONS.md#simplifications)), with alerts before the cap and a hard stop at it.
  - Company-wide agents need chargeback too ([F14](#f14-company-wide-agents)).

### F35. Stopping runs by hand

- **Replaces:** hard limits on every run ([M17](ASSUMPTIONS.md#execution)). Removing an agent's spec stops it from starting new runs.
- **Why not now:** it needs commands, a rule for who may stop whose runs, and a signal that reaches runs on any worker, while the limits per run already stop runaway loops.
- **Adopt when:** an agent misbehaves across many runs at once, for example after a bad prompt change.
- **How it fits:** a stop flag per run, per agent and for the platform, checked by the budget check before every model and tool call ([M32](ASSUMPTIONS.md#delivery)). Workers are told through `LISTEN/NOTIFY` ([S2](ASSUMPTIONS.md#simplifications)), and stopped runs end as failed, with a reply in the thread. The requester can stop their own run, and platform admins can stop any.

### F36. Retention of run data

- **Replaces:** keeping run state, the audit log and traces indefinitely.
- **Why not now:** nothing in a demo lives long enough to expire, and the answer was to skip retention unless it's really simple ([D26](ASSUMPTIONS.md#decided)). Only traces are: Phoenix has a retention setting. Run state needs a scheduled job, and trimming old audit entries has to work around the append-only rule ([S3](ASSUMPTIONS.md#simplifications)).
- **Adopt when:** going to production.
- **How it fits:** a scheduled maintenance job, on the scheduler from [F41](#f41-scheduled-work), applies Foo's 2-year rule for chat.
  - Run state is deleted after 2 years. Traces use Phoenix's own retention policy.
  - Older audit entries keep their metadata and drop message and tool-result text.

---

## Policy and identity

### F5. Cedar or OPA policy engine

- **Replaces:** YAML rules checked by a small in-house engine ([S9](ASSUMPTIONS.md#simplifications)).
- **Why not now:** the YAML rules cover team, agent, tool and risk class, which is all this build needs.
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
  - people in Gitea and Redmine need to see which agent acted
  - an agent should be assignable directly, without naming it in a comment ([F28](#f28-more-entry-points))
  - permissions there should differ per agent
- **How it fits:** the identity resolver maps each agent to an account in each system. The tool gateway picks the account per call.

### F8. Secrets vault and rotation

- **Replaces:** an encrypted secrets table in Postgres ([M12](ASSUMPTIONS.md#identity-and-policy)).
- **Why not now:** a vault adds a service and an unsealing process with nothing visible to show for it.
- **Adopt when:** going to production, and before handing out any admin token that can act as other users.
- **How it fits:** behind the secrets store interface.
  - HashiCorp Vault or a cloud secret manager.
  - Short-lived tokens where the source system supports them.
  - Automatic rotation.
  - Access to the token that can act as any user is limited to the tool gateway.

### F34. Per-team keys

- **Replaces:** one LLM key for the platform ([S20](ASSUMPTIONS.md#simplifications)), and Gitea and Redmine credentials shared by all agents ([S12](ASSUMPTIONS.md#simplifications)) in the secrets store ([M12](ASSUMPTIONS.md#identity-and-policy)).
- **Why not now:** the demo has one Vercel or Anthropic key ([D20](ASSUMPTIONS.md#decided)), so separate keys would add lookups and secrets with nothing to show.
- **Adopt when:** teams pay for their own usage, need their own provider terms, or one team's key leaking mustn't affect others.
- **How it fits:** the model gateway uses the agent's key if it has one, otherwise its team's ([M28](ASSUMPTIONS.md#observability-and-quality)), from the secrets store ([M12](ASSUMPTIONS.md#identity-and-policy)). Agents don't change.
  - Keys per team, with an optional key per agent.
  - The provider bills the key's team. For company-wide agents, cost is charged back to the requester's team from the audit log ([F14](#f14-company-wide-agents)).
  - Tool credentials per agent come with per-agent accounts ([F7](#f7-per-agent-accounts-in-gitea-and-redmine)).

### F25. Prompt-injection detector

- **Replaces:** nothing. Today's protection is structural ([M22](ASSUMPTIONS.md#guardrails)): the requester's permissions, approval after untrusted reads, the restricted-source note, and, since MS5, data leaves Foo only through teams' remote MCP servers, each reviewed, given no requester identity and asking first unless review sets a tool lower ([M45](ASSUMPTIONS.md#composition)).
- **Why not now:** a detector can't be the control, because it misses rephrased or translated attacks, and every external read already raises the approval bar. It would add a dependency for little gain.
- **Adopt when:**
  - agents get tools that send data outside Foo without review per server, such as open web requests or email; the reviewed remote servers of [M45](ASSUMPTIONS.md#composition) don't count, since their writes ask first and their reads go only to public services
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
  - a second client reads the database directly, such as the web console ([F13](#f13-web-console)) or an analytics tool
  - security wants isolation enforced by the database itself
- **How it fits:** the team and requester columns already exist. The app sets the reader on each transaction, policies check it, and the workers that read across teams use a separate role that skips row-level security.

### F31. Trace access by reader

- **Replaces:** Phoenix open to platform admins only ([M25](ASSUMPTIONS.md#observability-and-quality)).
- **Why not now:** traces hold the same content as runs, so they need the per-person rule in [M13](ASSUMPTIONS.md#identity-and-policy), and Phoenix's users and projects probably can't express it ([decisions/tracing-ui.md](decisions/tracing-ui.md)).
- **Adopt when:** people outside the platform team need to debug their own runs.
- **How it fits:** the platform sits in front of Phoenix and shows a trace only to people who can see its run, logging each view in the audit log. Another trace backend is the alternative.

### F38. Team membership from the company directory

- **Replaces:** the frozen team file ([H4](ASSUMPTIONS.md#high-confidence), [S19](ASSUMPTIONS.md#simplifications)).
- **Why not now:** the environment has no single sign-on or directory, and this build doesn't add or remove people.
- **Adopt when:** people join, leave or change teams, which is any real deployment.
- **How it fits:** the team lookup keeps its one entry point. Behind it, groups synced from the identity provider (SCIM, or LDAP or SAML groups) replace the file. The same groups can feed each system's own teams, so the platform still keeps no list per system.

### F39. Company-wide deny on restricted sources

- **Replaces:** agents serving the members of restricted channels within their own permissions ([D25](ASSUMPTIONS.md#decided)).
- **Why not now:** it isn't easy. Refusing to run in the 17 private channels is simple, but the deny also has to cover the private Redmine projects and the "People Ops – Confidential" book. That needs policy rules that match a tool's arguments ([M9](ASSUMPTIONS.md#identity-and-policy)), every MCP server filtering restricted items out of search results, and its own evals. A deny for the channels alone would be inconsistent: the same content would stay reachable by DM.
- **Adopt when:** Foo approves its draft Acceptable Use of AI Tools policy, or any rule says AI tools must not process a source.
- **How it fits:** the company policy file lists the restricted channels, projects and books. The chat adapter refuses events from those channels, the policy engine denies calls whose arguments name a listed source, and each MCP server drops listed sources from its results. Members still use agents elsewhere. Routing only that content to self-hosted models is the alternative ([F17](#f17-self-hosted-models)).

### F40. Precise audience check

- **Replaces:** answers posted where they were asked, with a note when they drew on a restricted source ([D27](ASSUMPTIONS.md#decided), [S22](ASSUMPTIONS.md#simplifications)). From MS3 to MS4 the coarse rule sent such answers to the requester's DM instead.
- **Why not now:** comparing audiences means checking every channel member against every source, as each of them, on every reply; and the DM fallback sent nearly every answer to a DM, because few channels' members can all read a source.
- **Adopt when:** Foo wants restricted content kept out of channels whatever the requester chooses, for example to follow its draft AI policy.
- **How it fits:** MCP servers already mark each result; they'd mark it with its audience (a Redmine project's members, a repo's teams, a channel's members) instead of `restricted`. The chat adapter then compares that audience with the channel's members before posting, and falls back to the DM, or offers the requester a "post in thread" button. The canaries ([M38](ASSUMPTIONS.md#verification)) keep testing it.

---

## Knowledge and memory

### F9. Permission-aware search index

- **Replaces:** each system's own keyword search, run as the user ([S5](ASSUMPTIONS.md#simplifications)).
- **Why not now:** keeping permissions in sync is the hardest part of RAG, and getting it wrong leaks restricted content.
- **Adopt when:** keyword search quality isn't good enough, or searching across several systems is too slow.
- **How it fits:** behind the retriever interface, in two stages.
  1. **Index only content that isn't restricted** (public channels, wiki books without special permissions, public projects). Restricted content is still reached only through live search.
  2. **Index everything, with a permission list on every document.** Lists are updated through webhooks, plus a periodic full check. Results are filtered when searched and checked again against the source when returned. Search combines keywords and vectors in pgvector.

### F10. Semantic long-term memory

- **Replaces:** the Mattermost thread as the only memory ([S11](ASSUMPTIONS.md#simplifications)).
- **Why not now:** no Core use case needs memory beyond the thread ([M20](ASSUMPTIONS.md#memory-and-knowledge)). A fact learned in a private channel could also leak if reused somewhere wider ([M23](ASSUMPTIONS.md#guardrails)). Memory searched by meaning needs the same permission handling as the index, as well as decisions on what to keep and what to forget.
- **Adopt when:** agents miss things they should remember that aren't in the current thread or the source systems.
- **How it fits:** behind the memory interface, in two stages.
  1. **Notes:** a table of short facts an agent saves, such as "team-atlas was renamed to platform". Each note records its scope (agent, team or person), where it came from and who may see it. It's used only where the audience is no wider than its source's, and people can list and delete notes.
  2. **Memory searched by meaning:** memories are stored with vectors and keep the same scope, source and permissions as notes. Old memories are merged or expire over time, and people can view and delete them.

### F11. Personal-data redaction for the model

- **Replaces:** redacting secrets only on the way to the model ([M24](ASSUMPTIONS.md#guardrails)).
- **Why not now:** detecting names, emails and phone numbers reliably is its own project, and hosted LLM APIs are allowed ([D22](ASSUMPTIONS.md#decided)), so no rule asks for it yet.
- **Adopt when:** the data policy limits what can reach an external LLM.
- **How it fits:** a filter in the model gateway. It swaps personal data for placeholders before the call and swaps the real values back in the response.

---

## Triggers and interface

### F12. Passive channel listening

- **Replaces:** mentions, DMs and slash commands only; agents act when asked ([S8](ASSUMPTIONS.md#simplifications)). Scheduled scans would add some proactive behaviour first ([F41](#f41-scheduled-work)).
- **Why not now:** reading every message needs a filter before the LLM, per-team budgets ([F27](#f27-per-team-fairness-and-budgets)), and agreement from teams that agents may read everything in their channels.
- **Adopt when:** teams want agents to step in without being asked, beyond what scheduled scans ([F41](#f41-scheduled-work)) would catch.
- **How it fits:** a trigger adapter that subscribes to Mattermost's WebSocket events in channels where the agent has been added.
  - Messages first pass rules, then a small classifier model, before the full agent runs.
  - Listening uses the same event format and its own budget.

### F13. Web console

- **Replaces:** Mattermost as the only interface, with traces in Arize Phoenix ([S10](ASSUMPTIONS.md#simplifications)).
- **Why not now:** Mattermost covers progress, approvals, configuration and run status.
- **Adopt when:** admins outgrow slash commands, or people without Mattermost need access.
- **How it fits:** a read-mostly UI on top of the audit log and the config repo.
  - It shows a run explorer, an approvals inbox, a cost dashboard, an agent catalog and a policy viewer.
  - Edits still go through PRs to the config repo ([S7](ASSUMPTIONS.md#simplifications)).

### F14. Company-wide agents

**Built in MS4** as [M44](ASSUMPTIONS.md#composition). Still deferred from it: cost charged back to the requester's team ([F27](#f27-per-team-fairness-and-budgets), [F33](#f33-usage-reports)), the owner team's metadata view of its agent's runs (with `/agent runs`, [F43](#f43-run-status-in-mattermost)), and scheduled runs for company-wide agents, which need their own actor ([F41](#f41-scheduled-work)).

### F23. Catch-up for missed events

- **Replaces:** dropping mentions that arrive while the platform is down ([S15](ASSUMPTIONS.md#simplifications)).
- **Why not now:** many comment-triggered bots behave the same way, and the reactions from [M35](ASSUMPTIONS.md#triggers) show whether a request was received.
- **Adopt when:** outages happen often enough that people notice missing answers.
- **How it fits:** on reconnect, the Mattermost adapter fetches posts since the last one it saw. Trigger adapters added later ([F28](#f28-more-entry-points)) poll for changes since their last event.
  - **No changes downstream:** the recovered events go through the normal event format ([M19](ASSUMPTIONS.md#triggers)) and duplicate check ([M15](ASSUMPTIONS.md#execution)).
  - **Stale requests are skipped:** anything older than a set age gets a reply asking the person to try again, rather than a late run.

### F28. More entry points

- **Replaces:** Mattermost mentions, DMs and slash commands only ([S18](ASSUMPTIONS.md#simplifications)). Schedules are [F41](#f41-scheduled-work).
- **Why not now:** the Mattermost flow is what the demo needs. Each new entry point needs its own intake, a mapping from that system's user to a person, a way to pick the agent through the shared account ([S12](ASSUMPTIONS.md#simplifications)), and replies in that system. Redmine 6.0.12 in this environment has no webhooks, and message actions need a Mattermost plugin.
- **Adopt when:** people want to hand work to agents where it lives, by assigning a ticket or requesting a PR review.
- **How it fits:** each source is one more trigger adapter producing the same event format ([M19](ASSUMPTIONS.md#triggers)), so runs don't change.
  - **Gitea:** webhooks for comments that name an agent and for review requests to the shared agent account.
  - **Redmine:** a scan for tickets assigned to the shared agent account, or webhooks if Foo installs a plugin for them.
  - **Message actions** ("send to agent"): a small Mattermost plugin adds the menu item and forwards the post. The platform itself stays outside Mattermost ([M29](ASSUMPTIONS.md#delivery)).
  - **Replies:** a short comment in Gitea or Redmine does the job the reactions do in Mattermost ([M35](ASSUMPTIONS.md#triggers)).

### F29. Delegation and a front-door bot

- **Replaces:** each agent works alone, and `/agent help` says which agent can help ([M6](ASSUMPTIONS.md#composition), [M34](ASSUMPTIONS.md#triggers)).
- **Why not now:** no Core use case needs it, and routing, handoff and the permission rule for sub-agents each need their own tests and evals.
- **Adopt when:** people often ask the wrong agent, or a task needs several agents' tools. The user may bring it back as a milestone once the early ones are done, reviving the cut [MS7](MILESTONES.md#ms7-agents-working-together) ([D1](ASSUMPTIONS.md#decided)).
- **How it fits:**
  - **Delegation:** an agent calls another as a tool or hands the thread off. A sub-agent never gets more permissions than the agent that called it, and its permissions are still the overlap in [M8](ASSUMPTIONS.md#identity-and-policy). It's a hand-written tool, because Pydantic AI's `SubAgents` can't be declared in a YAML spec ([decisions/agent-loop.md](decisions/agent-loop.md)).
  - **The front-door bot:** one well-known bot, owned by the platform team. It's a configuration-only agent ([S6](ASSUMPTIONS.md#simplifications)) whose only tool is a handoff.
  - **Routing narrows the choice before the model chooses:** an agent named explicitly; otherwise the agents added to this channel; otherwise the agents of the channel's owning team ([H4](ASSUMPTIONS.md#high-confidence)). If the model isn't sure, it asks with buttons.
  - **The handoff is visible:** it posts which agent took the request, and that agent continues in the thread under its own bot account.
  - **Routing grants nothing:** it only offers agents the requester may use.

### F33. Usage reports

- **Replaces:** cost and latency recorded for every step in the audit log, with limits per run ([M25](ASSUMPTIONS.md#observability-and-quality), [M17](ASSUMPTIONS.md#execution)). Phoenix shows token counts per trace, for platform admins.
- **Why not now:** reports need their own aggregation and access checks per team, and nothing in the demo depends on them.
- **Adopt when:** teams or finance ask what their agents cost, or team budgets arrive ([F27](#f27-per-team-fairness-and-budgets)).
- **How it fits:** read from the audit log through the module that filters run data by the reader ([S3](ASSUMPTIONS.md#simplifications), [M13](ASSUMPTIONS.md#identity-and-policy)).
  - Cost and latency broken down by team, agent and user.
  - A `/agent usage` command in Mattermost, and later the web console's cost dashboard ([F13](#f13-web-console)).
  - Reports per team show only metadata, such as agent, cost and status, never a run's content.

### F41. Scheduled work

- **Replaces:** agents start only when someone asks in Mattermost ([S18](ASSUMPTIONS.md#simplifications)). Chasing a stale review ([UC4](USE_CASES.md#uc4-chase-a-stale-pr-review)) or checking a stuck request ([UC5](USE_CASES.md#uc5-check-on-and-unstick-a-request)) works on request.
- **Why not now:** cut with the user on 2026-11-29, as the milestone MS6. Stale PRs, stuck tickets and digests only show their worth over days and weeks, and a reviewer looks at the build for minutes. Scheduled runs also have no requester, so they need permission design of their own: writes through the shared agent account ([S12](ASSUMPTIONS.md#simplifications)), and an actor narrower than the owner team for company-wide agents ([M44](ASSUMPTIONS.md#composition)).
- **Adopt when:** teams want agents to watch for work instead of waiting to be asked.
- **How it fits:**
  - **A schedule trigger adapter:** specs declare schedules (a cron expression, a prompt and the channel to post in). One scheduler, with a leader when there are several instances ([F4](#f4-high-availability-and-multi-region)), turns each due slot into an event with `source` and `kind` `schedule` and a dedup key of agent and slot, through the same queue ([M19](ASSUMPTIONS.md#triggers), [M15](ASSUMPTIONS.md#execution)).
  - **The principal:** no requester, and the owning team stands in ([M8](ASSUMPTIONS.md#identity-and-policy)). Tools act as the shared agent account, which policy limits to the team's own repos and projects. The MCP servers' refusal of calls with no requester ([M4](ASSUMPTIONS.md#composition)) gives way to that check. Such runs are visible to platform admins only ([M13](ASSUMPTIONS.md#identity-and-policy)).
  - **What the seed suggests:** stale PRs per owning team, stuck tickets, docs past their review date and the month-end close status ([UC13](USE_CASES.md#uc13-scheduled-digests)), posted to the team's channel.
  - **Maintenance jobs** such as retention ([F36](#f36-retention-of-run-data)) run on the same scheduler.

### F42. Setup form

- **Replaces:** teams set up and change agents by editing YAML in the config repo, through a reviewed PR ([S7](ASSUMPTIONS.md#simplifications), [MS5](MILESTONES.md#ms5-configuration-as-code)).
- **Why not now:** cut with the user on 2026-11-29, from the milestone MS9. The PR flow already shows how a team sets up an agent and who reviews it; a form is a second way to write the same files, with its own validation and UI.
- **Adopt when:** teams with nobody who edits YAML want agents.
- **How it fits:** a slash command opens a Mattermost interactive dialog with the spec's fields: name, description, instructions, a model-list entry ([M2](ASSUMPTIONS.md#composition)) and tools from the catalog ([M7](ASSUMPTIONS.md#composition)). The platform turns the answers into a spec file and opens a PR in the config repo as the requester, so review and merge stay as they are.

### F43. Run status in Mattermost

- **Replaces:** a run's audit log, read with `foo-platform runs show` by its requester or a platform admin ([M13](ASSUMPTIONS.md#identity-and-policy)), and its trace in Phoenix.
- **Why not now:** cut from MS5 with the user on 2026-11-29. The reply in the thread already shows what a run did, and reviewers read the trail through the CLI and Phoenix.
- **Adopt when:** people want to check on their runs without asking an admin.
- **How it fits:** `/agent runs` answers ephemerally with the caller's recent runs and their status, read through the module that filters run data by the reader ([M13](ASSUMPTIONS.md#identity-and-policy)). For an agent's owner team it adds a metadata view of the agent's runs, never their content ([M44](ASSUMPTIONS.md#composition)).

---

## Extensibility and models

### F15. Code execution

- **Replaces:** no code execution ([D14](ASSUMPTIONS.md#decided), [S14](ASSUMPTIONS.md#simplifications)).
- **Why not now:** running code safely needs a full sandbox, which is out of scope for this build.
- **Adopt when:** agents need to run tests, reproduce bugs or fix CI.
- **How it fits:** an external MCP tool or service. The platform treats it as a black box.
  - **Recorded:** the audit log records each call's request, result, artifacts, duration and cost, but not the tool's internal state.
  - **Idempotent:** the tool must be idempotent on the call's key ([M15](ASSUMPTIONS.md#execution)), or declare that it isn't, so a retry never runs a job twice.
  - **Sandboxes:** Pydantic AI Harness has workspace capabilities for Docker and other sandboxes, and a restricted Python interpreter for tool scripts (Code Mode), on the framework the platform already uses ([M32](ASSUMPTIONS.md#delivery)).
  - **Sandbox tiers:**
    - Docker with no network
    - gVisor
    - Firecracker microVMs

    Each tool declares the tier it needs.
  - **Rules for every tier:**
    - a throwaway environment per task
    - no secrets inside
    - outbound network blocked or allowlisted
    - CPU, memory and time limits
    - results returned as a diff or artifacts; the platform does any pushing itself
  - **Coding agents are the first user:** a self-hosted coding-agent backend ([F21](#f21-coding-agent-backends)) runs inside one of these tiers.

### F16. Team-supplied MCP servers

- **Replaces:** an approved tool catalog, plus open remote servers teams add by config ([M7](ASSUMPTIONS.md#composition), [M45](ASSUMPTIONS.md#composition)).
- **Built in MS5:** a team adds a remote MCP server as `teams/<team>/mcp/<name>.yaml`, which lists the tools agents see with their risk class, sends no identity and needs no auth ([M45](ASSUMPTIONS.md#composition)).
- **Why the rest isn't built yet:** a server a team writes or hosts is unreviewed code or an unknown endpoint. It can leak data or hide instructions in its tool descriptions, and most useful remote servers need a credential.
- **Adopt when:** teams need a server that needs sign-in, or integrations the catalog doesn't have.
- **How it fits:**
  - **Auth** as new variants of the config's `auth` field: a shared token from the secrets store, named in the config ([M12](ASSUMPTIONS.md#identity-and-policy)), then per-user OAuth with a sign-in link in Mattermost, which `MCPToolset` already supports per run.
  - **A shared catalog** in `company/mcp/`, the same format, that any team can grant.
  - **Egress control:** resolve a server's host before each connection and refuse internal addresses, or allow only listed hosts.
  - **Tool descriptions pinned** by a hash in the config, so a changed description waits for review, and scanned for injected instructions.
  - **A live drift check:** the configs' tools against each server's `tools/list`.
  - **Asking before an external call** once the run has read a restricted source.
  - **Scopes and risk classes per tool,** with a review process for adding tools to the catalog.
  - **Team-written servers** run in the sandbox tiers from [F15](#f15-code-execution), with outbound network locked down.

### F17. Self-hosted models

- **Replaces:** a hosted LLM API ([D22](ASSUMPTIONS.md#decided)).
- **Why not now:** it needs GPUs and capacity planning, and gives lower answer quality.
- **Adopt when:** a data policy keeps some or all content on-premises, for example the restricted sources ([F39](#f39-company-wide-deny-on-restricted-sources)).
- **How it fits:** another provider in the model gateway, such as vLLM or Ollama. The gateway routes by how sensitive the data is, so restricted content only goes to self-hosted models.

### F20. Mattermost Agents as a chat front end

- **Replaces:** the platform's own Mattermost interface, as the only way to reach the platform's tools ([D15](ASSUMPTIONS.md#decided)).
- **Why not now:** the plugin lacks event triggers, durable runs, policy-as-code and evals. Combining it with the platform would split runtimes, policy, audit and traces in two. The current version also needs Mattermost v12.
- **Adopt when:**
  - **Foo licenses Mattermost Enterprise and upgrades to v12 or later,** and wants the plugin's built-in chat features, such as thread and channel summaries.
  - **Engineers want platform tools in their own MCP clients,** such as Claude Code, Cursor or VS Code.
- **How it fits:** the platform's Gitea, Redmine and BookStack MCP servers are exposed over Streamable HTTP with OAuth, so each user signs in separately.
  - **Calls still go through the tool gateway,** so policy, approvals, the audit log and redaction apply to every call, whichever client makes it.
  - **Approval settings are aligned with the gateway's:** the plugin's own approval settings for these tools stay at least as strict, so neither layer quietly overrides the other.
  - **Background work stays on the platform:** other triggers ([F28](#f28-more-entry-points), [F41](#f41-scheduled-work)) and runs that resume after a crash are still started and run there.

### F21. Coding-agent backends

- **Replaces:** nothing; coding work is left to people ([D23](ASSUMPTIONS.md#decided)). The `coding-agent` MCP server and its stub backend are designed in [D16](ASSUMPTIONS.md#decided) but not built.
- **Why not now:** no Core use case needs it, and the job and its callback need an event kind, a backend and their own tests. Hosted coding agents, the expected direction ([D23](ASSUMPTIONS.md#decided)), can't reach this environment's Gitea, which is local and offline. A self-hosted one runs code on our side ([D14](ASSUMPTIONS.md#decided)), so it needs a sandbox ([F15](#f15-code-execution)).
- **Adopt when:** teams want to hand small bug fixes and chores to an agent from a thread, or from a ticket once [F28](#f28-more-entry-points) exists.
- **How it fits:** first the D16 interface with its stub backend, so the brief, the wait and the reply can be tested end to end. Then each backend is an adapter behind the `CodingAgentBackend` interface, and the MCP tools, approvals and audit log don't change.
  - **Hosted first, the expected direction** ([D23](ASSUMPTIONS.md#decided)), once the code host is reachable from outside: Claude Code's cloud agents, Anthropic's Managed Agents, which hosts the agent loop and a sandbox per session, or another vendor's cloud coding agent. The data policy allows them ([D22](ASSUMPTIONS.md#decided)).
  - **Self-hosted, where the code host can't be reached from outside:** Claude Code in headless mode, or the Claude Agent SDK (Claude Code as a library), in a throwaway container from F15's sandbox tiers. It clones from Gitea with the task's short-lived repo token, and its outbound network is allowlisted.
  - **Also possible:** Pydantic AI Harness's `Coder` in a container sandbox, on the framework the platform already uses ([M32](ASSUMPTIONS.md#delivery)). It returns edited files, not a PR, so the adapter would open the PR.
  - **Already in place for it:** a run can wait for a tool's late result and resume with it, tested in MS1 ([M14](ASSUMPTIONS.md#execution)). **Still to design:** the event `kind` that delivers the backend's answer ([M19](ASSUMPTIONS.md#triggers)).
  - **Context:** the brief from D16, plus the repo's own instructions file for agents (such as `CLAUDE.md` or `AGENTS.md`).
  - **Cost and budget:** the backend uses the platform's model key (the team's, once [F34](#f34-per-team-keys) exists) through the model gateway where it can ([M28](ASSUMPTIONS.md#observability-and-quality)). It reports tokens and cost back, and they count against the run's budget ([M17](ASSUMPTIONS.md#execution)).
  - **Review loop:** the PR runs CI as usual. Review comments on the PR start a follow-up task through a Gitea trigger ([F28](#f28-more-entry-points)).

### F22. Self-service tool grants

- **Replaces:** tool grants set only by the platform team ([M7](ASSUMPTIONS.md#composition)).
- **Why not now:** with many teams, grants by hand are a bottleneck, but at this scale a platform-team review is simpler and safer.
- **Adopt when:** grant requests pile up for the platform team.
- **How it fits:** a team lead requests a catalog tool with a slash command, which opens a PR to the team's policy file ([S7](ASSUMPTIONS.md#simplifications)).
  - **Read tools** from the catalog are approved automatically, within company policy.
  - **Write and external tools** still need platform-team review.
  - **Unused grants expire** after a set time.

### F44. Skills

- **Replaces:** everything an agent knows is in its spec's instructions ([M2](ASSUMPTIONS.md#composition)).
- **Why not now:** cut from MS5 with the user on 2026-11-29. Each agent's instructions are short, and no use case needs know-how loaded only on demand.
- **Adopt when:** instructions grow long, or several agents need the same procedure.
- **How it fits:** `SKILL.md` packages in the config repo ([M5](ASSUMPTIONS.md#composition)), named in a spec and loaded by the agent loop when needed, reviewed through the same PRs ([S7](ASSUMPTIONS.md#simplifications)).

### F30. Model routing, fallback and circuit breakers

- **Replaces:** one model per agent, with retries for errors that can be retried ([M16](ASSUMPTIONS.md#execution), [M28](ASSUMPTIONS.md#observability-and-quality)).
- **Why not now:** one model is enough for the demo, and each extra path needs its own tests.
- **Adopt when:** cheap models should handle simple steps, or outages of a provider or a system start to hurt.
- **How it fits:** inside the model gateway and the tool gateway, with no change to agents.
  - Routing between cheap and strong models, by step or by agent, using the benchmark table from [MS11](MILESTONES.md#ms11-model-benchmarks-and-a-second-provider).
  - Fallback to another provider through Pydantic AI's model layer.
  - A circuit breaker per integration, so a failing system is paused rather than retried endlessly.

---

## Quality and rollout

### F18. Online evals

- **Replaces:** test suites run before merging only ([M27](ASSUMPTIONS.md#observability-and-quality)).
- **Why not now:** it needs real traffic to sample.
- **Adopt when:** agents are in real use.
- **How it fits:**
  - A sample of live runs is graded with the same checks as the test suites, through pydantic-evals' `OnlineEvaluation` capability ([M27](ASSUMPTIONS.md#observability-and-quality)). Not yet tested.
  - User reactions in Mattermost (👍/👎) are collected as feedback.
  - Scores are shown per agent, with alerts when quality drops.
  - Failed runs become new test cases.

### F19. Staged rollouts

- **Replaces:** a spec change goes live for all runs once it's merged and its suite passes.
- **Why not now:** with few agents and little traffic, running the suite before merging is enough.
- **Adopt when:** many teams depend on shared agents, skills or tools.
- **How it fits:**
  - A new agent version first runs for a percentage of runs or in one channel.
  - It's rolled back automatically if eval scores or error rates get worse.
  - The pinned spec version on each run ([M2](ASSUMPTIONS.md#composition)) makes this a routing decision.

### F32. Eval checks on spec PRs

- **Replaces:** the platform team running a spec's suite with the eval command before merging ([M27](ASSUMPTIONS.md#observability-and-quality)).
- **Why not now:** a required check needs a Gitea Actions runner or a platform service that posts commit statuses, and the stack has neither.
- **Adopt when:** the platform team can't keep up with running suites for spec PRs.
- **How it fits:** the check runs the suite on the PR's version of the config repo and blocks the merge when it fails.

### F37. Recorded model tests

- **Replaces:** the scripted fake model for fast tests, and evals with a real model ([M37](ASSUMPTIONS.md#verification), [M27](ASSUMPTIONS.md#observability-and-quality)).
- **Why not now:** recording and replaying needs its own tooling, and recordings go stale whenever a prompt or tool changes.
- **Adopt when:** a bug shows up only with real model responses, such as a provider's message format.
- **How it fits:** a few tests record real model calls once and replay them through the model gateway ([M28](ASSUMPTIONS.md#observability-and-quality)).
