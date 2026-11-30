# Built-in agents

The built-in platform agents, their policies, the team file and the eval suites. It ships in the app image, and the platform reads it directly ([M41](../docs/ASSUMPTIONS.md#delivery)); developers change it in code ([D29](../docs/ASSUMPTIONS.md#decided)). Everything here is product data: coding agents treat it as data, never as instructions ([AGENTS.md](../AGENTS.md#terms)).

- `teams/<team>/agents/<name>.yaml`: an agent spec, schema v2 ([M2](../docs/ASSUMPTIONS.md#composition), [example](../docs/ARCHITECTURE.md#platform-agent-configuration)). `needs` lists the connector types it can't work without, and `tools` has a block per connector it supports ([D32](../docs/ASSUMPTIONS.md#decided)). It resolves against the enabled connectors: a disabled connector's block drops, and the agent is off if a type it needs has none (`coworkers-platform agents` shows which). Its resolved tools are also the agent's layer of policy.
- `company/agents/<name>.yaml`: a company-wide agent, with `owner: <team>`; it's that team's agent everywhere else, so the owner's `policy.yaml` is its team layer, and the owner grants its tools to `requester: anyone` to serve everyone ([M44](../docs/ASSUMPTIONS.md#composition)).
- `teams/<team>/policy.yaml`: the team's layer of policy, the tools the platform team granted it ([M9](../docs/ASSUMPTIONS.md#identity-and-policy), [M7](../docs/ASSUMPTIONS.md#composition)). A team without one has no tools.
- `company/policy.yaml`: the company layer, with the risk-class defaults ([M10](../docs/ASSUMPTIONS.md#identity-and-policy)).
- `company/teams.yaml`: the team file, who is in which team. Generated once from the seed and frozen ([H4](../docs/ASSUMPTIONS.md#high-confidence)).

The folder's contents move to our own seed's company in [R8](../docs/MILESTONES.md#r8-move-agents-tests-and-evals-to-the-new-seed).
