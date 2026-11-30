"""Run limits (M17): Pydantic AI's ``UsageLimits`` for steps, tokens and cost, plus a time
limit. They cover the whole platform run: usage so far travels in the saved conversation,
and time so far in the run's row, so each continuation only gets what's left."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from pydantic_ai.usage import UsageLimits

from coworkers_platform.management import Limits


class LimitError(ValueError):
    pass


@dataclass(frozen=True)
class RunLimits:
    steps: int
    tokens: int
    cost_usd: float
    seconds: float

    def usage_limits(self) -> UsageLimits:
        return UsageLimits(
            request_limit=self.steps,
            total_tokens_limit=self.tokens,
            cost_limit=Decimal(str(self.cost_usd)),
        )


def merge_limits(defaults: RunLimits, spec: Limits) -> RunLimits:
    """The spec's limits, which can only lower the platform's defaults (M17)."""
    merged = {}
    for name in ("steps", "tokens", "cost_usd", "seconds"):
        default, wanted = getattr(defaults, name), getattr(spec, name)
        if wanted is not None and wanted > default:
            raise LimitError(f"limits.{name} = {wanted} is above the platform's {default}")
        merged[name] = default if wanted is None else wanted
    return RunLimits(**merged)
