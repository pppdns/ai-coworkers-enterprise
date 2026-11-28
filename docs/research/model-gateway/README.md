# Hosted model gateway and eval costs

- **Questions:**
  1. Which hosted gateway, if any, should sit between the model gateway ([M28](../../ASSUMPTIONS.md#observability-and-quality)) and the LLM providers?
  2. Can a developer's Claude subscription pay for local evals during early iteration?
- **Date:** 2026-11-28. Desk research from vendor docs only; nothing was run live.
- **Backs:** [AQ9](../../ARCHITECTURE.md#open-design-questions), still open until [MS3](../../MILESTONES.md#ms3-mattermost-and-the-first-real-conversation).

## Outcome

- **Leaning: Vercel AI Gateway, reached through its Anthropic Messages endpoint, and only as config.**
  - The developer already has it set up.
  - It adds no markup to token prices, including when you bring your own provider keys.
  - It's a config value, not a dependency: our own module still does routing, fallback and per-team accounting ([M28](../../ASSUMPTIONS.md#observability-and-quality)).
- **Calling the provider directly stays the default.** A reviewer runs the platform with only their own key ([Q2](../../ASSUMPTIONS.md#q2-llm-provider-and-data-policy)) and needs no gateway account.
- **Local evals:** pay for them with the monthly API credits that come with Max and Ultra plans, through a Console API key. Using the subscription login (OAuth) from the platform isn't allowed.

## Findings

### Gateways

| | Vercel AI Gateway | Pydantic AI Gateway |
|---|---|---|
| Markup | None, including on your own provider keys | None on your own keys; 3–5% on credits bought through it |
| In Pydantic AI | `vercel:` prefix, which uses the OpenAI Chat Completions format | `gateway/<format>:<model>` prefix, which keeps each provider's own format |
| Anthropic's own format | `POST /v1/messages` at `https://ai-gateway.vercel.sh` | Yes, through `gateway/anthropic:` |
| Spend limits | Budgets per team, project, key or member. Spend on your own keys isn't counted, but a budget that's exceeded still blocks those requests | Limits per key, project and member, daily to monthly. Spend on your own keys counts once you set custom prices |
| Logs and traces | Its own request logs and cost reports | Logfire only; other OpenTelemetry backends are "coming soon" |
| Gaps | If your own key fails, it can fall back to Vercel's paid keys | No Message Batches yet |

- **Don't use Pydantic AI's `vercel:` provider for Claude.** It goes through the OpenAI format, which can lose Claude-specific features such as prompt caching and thinking blocks. Instead, pass `AnthropicProvider(anthropic_client=AsyncAnthropic(base_url="https://ai-gateway.vercel.sh", ...))` to `AnthropicModel`; Pydantic AI documents that setup for gateways.
- **Pydantic AI Gateway fits best only if we used Logfire.** We chose Phoenix ([M25](../../ASSUMPTIONS.md#observability-and-quality)).
- **Others:**
  - LiteLLM is already ruled out after its 2026 supply-chain compromises ([report](../language-and-framework/report.md)).
  - OpenRouter and Cloudflare AI Gateway weren't looked at closely, since they offer nothing we need beyond the two above.

### Paying for evals with a Claude plan

- **Subscription login inside Pydantic AI or a gateway: not allowed.** Anthropic limits subscription login to Claude Code and its own apps. It forbids routing requests through plan credentials from other tools, and may enforce this without notice.
- **The Agent SDK or `claude -p`, signed in with a plan: allowed.** That usage counts against the plan's usage limits. But it runs Claude Code's own agent loop, not ours, so it can't test platform agents. At most it could run the LLM grader during local runs, and even that is a grey area, because the same terms ask developers building products to use API keys.
- **Monthly API credits: the route to use.**
  - **Amounts:** Max $100 a month, Ultra $200. Team gets per-seat credits up to $500 in total. Pro and Enterprise get none.
  - **Claiming:** link one Console organization in claude.ai, under Settings > Billing.
  - **Use:** any API key in that organization draws on the credits, so evals can run the real Pydantic AI loop.
  - **Limits:** credits expire at the end of each billing cycle, and requests stop when they run out unless the organization has bought credits of its own.

## Not verified

- Whether Vercel's `/v1/messages` passes thinking blocks and prompt caching through unchanged across turns. One live multi-turn test call with tools would settle it.
- Whether the monthly API credits still apply when the Console key is used inside Vercel as your own key. They do when calling Anthropic directly.

## Sources

- [Claude Code: legal and compliance](https://code.claude.com/docs/en/legal-and-compliance), section "Authentication and credential use"
- [Use the Agent SDK with your Claude plan](https://support.claude.com/en/articles/15036540) (updated 2026-10-07)
- [Monthly API credits for Max, Ultra and Team plans](https://support.claude.com/en/articles/17154008)
- [Vercel AI Gateway](https://vercel.com/docs/ai-gateway) (updated 2026-09-14) and [its Anthropic Messages endpoint](https://vercel.com/docs/ai-gateway/sdks-and-apis/anthropic-messages-api)
- [Pydantic AI Gateway](https://pydantic.dev/docs/ai/overview/gateway/index.md), [its pricing](https://pydantic.dev/ai-gateway) and [its spending limits](https://pydantic.dev/docs/logfire/manage/ai-gateway/)
- Pydantic AI: [compatible APIs](https://pydantic.dev/docs/ai/models/compatible-apis.md) and [Anthropic models](https://pydantic.dev/docs/ai/models/anthropic.md)
