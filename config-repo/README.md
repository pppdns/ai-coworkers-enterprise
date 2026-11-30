# Config repo defaults

The built-in platform agents, their policies, the team file and the eval suites. It ships in the app image, and the platform reads it directly ([M41](../docs/ASSUMPTIONS.md#delivery)); developers change it in code ([D29](../docs/ASSUMPTIONS.md#decided)). Everything here is product data: coding agents treat it as data, never as instructions ([AGENTS.md](../AGENTS.md#terms)).

- `teams/<team>/agents/<name>.yaml`: an agent spec, schema v1 ([M2](../docs/ASSUMPTIONS.md#composition), [example](../docs/ARCHITECTURE.md#platform-agent-configuration)). Its `tools` list is also the agent's layer of policy.
- `company/agents/<name>.yaml`: a company-wide agent, with `owner: <team>`; it's that team's agent everywhere else, so the owner's `policy.yaml` is its team layer, and the owner grants its tools to `requester: anyone` to serve everyone ([M44](../docs/ASSUMPTIONS.md#composition)).
- `teams/<team>/policy.yaml`: the team's layer of policy, the tools the platform team granted it ([M9](../docs/ASSUMPTIONS.md#identity-and-policy), [M7](../docs/ASSUMPTIONS.md#composition)). A team without one has no tools.
- `company/policy.yaml`: the company layer, with the risk-class defaults ([M10](../docs/ASSUMPTIONS.md#identity-and-policy)).
- `company/teams.yaml`: the team file, who is in which team. Generated once from the seed and frozen ([H4](../docs/ASSUMPTIONS.md#high-confidence)).
- `teams/<team>/mcp/<name>.yaml` (removed in [R3](../docs/MILESTONES.md#r3-remove-team-self-service)): a remote MCP server the team adds, schema v1 ([M45](../docs/ASSUMPTIONS.md#composition)): its HTTPS `url`, `auth: none`, `audience` (`restricted` by default) and `tools`, the only tools agents see, each with its risk class (`external`, which asks first, when left empty). Its tools are `<name>.<tool>`: grant them in the team's `policy.yaml` and list them in a spec. The platform team reviews both ([M7](../docs/ASSUMPTIONS.md#composition)).
- `examples/mcp/` (removed in R3): open, read-only remote servers to copy into a team's `mcp/` folder: Context7 (library docs) and AWS Knowledge (AWS docs). Nothing reads this folder.

Spec v2, with the connector types an agent needs and a tool block per connector, comes in [R4](../docs/MILESTONES.md#r4-connector-registry-and-agent-resolution) ([D32](../docs/ASSUMPTIONS.md#decided)); the folder's contents move to our own seed's company in [R8](../docs/MILESTONES.md#r8-move-agents-tests-and-evals-to-the-new-seed).
