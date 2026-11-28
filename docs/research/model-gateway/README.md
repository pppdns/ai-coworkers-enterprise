# Hosted model gateway and eval costs

- **Questions:**
  1. Which hosted gateway, if any, should sit between the model gateway ([M28](../../ASSUMPTIONS.md#observability-and-quality)) and the LLM providers?
  2. Can a developer's Claude subscription pay for local evals during early iteration?
- **Date:** 2026-11-28. Desk research from vendor docs, plus one live check of a Console key ([below](#switching-per-machine)). Policies and prices are as the docs stated on that date.
- **Backs:** [D20](../../ASSUMPTIONS.md#decided), which is the decision; this note is background. Also how local eval runs are paid ([M27](../../ASSUMPTIONS.md#observability-and-quality)).

## Outcome

- **The submitted build uses Vercel AI Gateway** (decided by the user on 2026-11-28 as [D20](../../ASSUMPTIONS.md#decided)).
  - Call it through its Anthropic Messages endpoint, not Pydantic AI's `vercel:` provider ([why](#gateways)).
  - It was already set up, and it adds no markup to token prices.
  - It's config, not a dependency: our own module still does routing, fallback and per-team accounting ([M28](../../ASSUMPTIONS.md#observability-and-quality)).
  - A reviewer brings their own key ([Q2](../../ASSUMPTIONS.md#q2-llm-provider-and-data-policy)): a Vercel key, or an Anthropic key through the per-machine switch.
- **On the developer's machine, evals call Anthropic directly**, paid from the Console API credits the developer's plan includes, through a Console API key.
  - Direct, not through Vercel, because it's unverified whether the credits apply to a key used inside Vercel ([not verified](#not-verified)).
  - When the credits run out, requests stop rather than getting charged, unless the Console organization has bought credits of its own.
- **The switch is opt-in, per machine,** for local evals and for anyone with only an Anthropic key ([how](#switching-per-machine)). Without it, the platform uses Vercel, including in CI and for a reviewer's evals.
- **The subscription login (OAuth) can't be used from the platform**, according to Anthropic's terms on that date ([details](#paying-for-evals-with-a-claude-plan)).

## Findings

### Gateways

| | Vercel AI Gateway | Pydantic AI Gateway |
|---|---|---|
| Markup | None, including on your own provider keys | None on your own keys; 3–5% on credits bought through it |
| In Pydantic AI | `vercel:` prefix, which uses the OpenAI Chat Completions format | `gateway/<format>:<model>` prefix, which keeps each provider's own format |
| Anthropic's own format | `POST /v1/messages` at `https://ai-gateway.vercel.sh` | Yes, through `gateway/anthropic:` |
| Spend limits | Budgets per team, project, key or member. Spend on your own keys isn't counted, but a budget that's exceeded still blocks those requests | Limits per key, project and member, daily to monthly. Spend on your own keys counts once you set custom prices |
| Logs and traces | Its own request logs and cost reports | Logfire only; other OpenTelemetry backends are "coming soon" |
| Gaps | If your own key fails, it can fall back to Vercel's paid keys, which bills them | No Message Batches yet |

- **Don't use Pydantic AI's `vercel:` provider for Claude.** It goes through the OpenAI format, which can lose Claude-specific features such as prompt caching and thinking blocks.
  - Instead, pass `AnthropicProvider(anthropic_client=AsyncAnthropic(base_url="https://ai-gateway.vercel.sh", ...))` to `AnthropicModel`.
  - The Anthropic models page shows this setup for "an Anthropic-compatible gateway", and Vercel documents that endpoint for the Anthropic SDK.
- **Pydantic AI Gateway fits best only if we used Logfire.** We chose Phoenix ([M25](../../ASSUMPTIONS.md#observability-and-quality)).
- **Others:**
  - LiteLLM is already ruled out after its 2026 supply-chain compromises ([report](../language-and-framework/report.md)).
  - OpenRouter and Cloudflare AI Gateway weren't looked at closely, since they offer nothing we need beyond the two above.

### Paying for evals with a Claude plan

- **Subscription login inside Pydantic AI or a gateway: not allowed.** Anthropic limits subscription login to Claude Code and its own apps. It forbids routing requests through plan credentials from other tools, and may enforce this without notice.
- **The Agent SDK or `claude -p`, signed in with a plan: allowed, but it doesn't help.**
  - That usage counts against the plan's usage limits.
  - It runs Claude Code's own agent loop, not ours, so it can't test platform agents.
  - Using it only for the LLM grader is a grey area, because the same terms ask developers building products to use API keys.
- **Monthly API credits: what the docs point to.**
  - **Amounts:** Max $100 a month, Ultra $200. Team gets per-seat amounts, pooled into one balance of up to $500 for the organization. Pro and Enterprise get none.
  - **Claiming:** link one Console organization in claude.ai, under Settings > Billing.
  - **Use:** any API key in that organization draws on the credits, so evals can run the real Pydantic AI loop.
  - **Not covered:** extra usage in Claude products. Credits granted as extra usage for claude.ai or Claude Code can't be used through the API. Credits that can are listed on the Console's Billing page.
  - **Limits:** credits expire at the end of each billing cycle, and requests stop when they run out unless the organization has bought credits of its own.

### Switching per machine

A plan, to build when the model gateway is built ([MS3](../../MILESTONES.md#ms3-mattermost-and-the-first-real-conversation)); the variable names are placeholders until then.

- **Use project-prefixed variables, such as `FOO_LLM_ROUTE=anthropic` and `FOO_ANTHROPIC_API_KEY`, and pass keys to the client explicitly.**
- **Never set `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` or `ANTHROPIC_BASE_URL` machine-wide:**
  - Claude Code, the Agent SDK and the Anthropic SDK all read them.
  - With `ANTHROPIC_API_KEY` set, Claude Code uses it instead of the subscription login: once you approve it in interactive mode, and always with `claude -p`. Coding sessions would then use up the eval credits.
- **Set them in the shell profile or the root `.env`:**
  - The root `.env` is gitignored and copied into each new worktree ([.worktreeinclude](../../../.worktreeinclude)), but the key sits there in plain text.
  - The profile can read the key from the macOS Keychain, so it never sits in a plain file: `security find-generic-password -s <name> -w`.
- **Checked live on 2026-11-28:** a Console personal key (`sk-ant-usr-…`), loaded from the Keychain this way, was accepted by `GET /v1/models` with only the `x-api-key` header. Some users report these keys needing an `anthropic-workspace-id` header as well; this one didn't. So the gateway shouldn't require the `sk-ant-api` prefix. Whether its calls draw on the credits is [not verified](#not-verified).
- **Docker Compose passes only the variables it lists to containers.** The platform's Compose file has to forward the switch and the key, with Vercel as the default when they're unset.

## Not verified

- Whether Vercel's `/v1/messages` passes thinking blocks and prompt caching through unchanged across turns. One live multi-turn test call with tools would settle it before the submission relies on it.
- Whether the monthly API credits still apply when the Console key is used inside Vercel as your own key. They do when calling Anthropic directly.
- Whether calls with a Console personal key (`sk-ant-usr-…`) draw on the plan's monthly API credits. The docs say any key in the linked organization does. One small `POST /v1/messages` call, then the Console's Billing page, would settle it.

## Sources

- [Claude Code: legal and compliance](https://code.claude.com/docs/en/legal-and-compliance), section "Authentication and credential use"
- [Claude Code: authentication](https://code.claude.com/docs/en/authentication), section "Authentication precedence"
- [Use the Agent SDK with your Claude plan](https://support.claude.com/en/articles/15036540) (updated 2026-10-07)
- [Monthly API credits for Max, Ultra and Team plans](https://support.claude.com/en/articles/17154008)
- [Vercel AI Gateway](https://vercel.com/docs/ai-gateway) (updated 2026-09-14) and [its Anthropic Messages endpoint](https://vercel.com/docs/ai-gateway/sdks-and-apis/anthropic-messages-api)
- [Pydantic AI Gateway](https://pydantic.dev/docs/ai/overview/gateway/index.md), [its pricing](https://pydantic.dev/ai-gateway) and [its spending limits](https://pydantic.dev/docs/logfire/manage/ai-gateway/)
- Pydantic AI: [compatible APIs](https://pydantic.dev/docs/ai/models/compatible-apis.md) and [Anthropic models](https://pydantic.dev/docs/ai/models/anthropic.md)
