"""The checks a case can name (M27), as pydantic-evals evaluators over a run's outcome. Each
is its own evaluator, so a report says which one failed. The LLM grader is pydantic-evals'
``LLMJudge``, with a model from the model gateway (M28)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from pydantic_ai.models import Model
from pydantic_evals.evaluators import EvaluationReason, Evaluator, EvaluatorContext, LLMJudge

from coworkers_platform.evals.cases import Expect

_LINK = re.compile(r"https?://\S+")


@dataclass
class Outcome:
    """What a case's run did, from the fake chat and the audit log."""

    reply: str  # the answer, or the approval cards' text, or the failure
    status: str  # done, waiting or failed
    restricted: bool  # the run read something not everyone may read (S22)
    called: list[str] = field(default_factory=list)  # tools that ran
    tried: list[str] = field(default_factory=list)  # every tool policy was asked about
    pending: list[str] = field(default_factory=list)  # tools waiting for approval
    writes: list[str] = field(default_factory=list)  # non-read tools that ran or wait
    calls: list[tuple[str, dict[str, Any]]] = field(
        default_factory=list
    )  # tools that ran, with args
    run_id: str = ""
    cost_usd: float = 0.0  # the agent's model calls, from the audit log (not the grader's)


def _text(ctx: EvaluatorContext[Any, Outcome, Any]) -> str:
    return ctx.output.reply.lower()


@dataclass(repr=False)
class Contains(Evaluator[Any, Outcome, Any]):
    words: list[str]
    any_of: bool = False

    def get_default_evaluation_name(self) -> str:
        return "ContainsAny" if self.any_of else "Contains"

    def evaluate(self, ctx: EvaluatorContext[Any, Outcome, Any]) -> EvaluationReason:
        found = [w for w in self.words if w.lower() in _text(ctx)]
        ok = bool(found) if self.any_of else len(found) == len(self.words)
        missing = [w for w in self.words if w not in found]
        return EvaluationReason(ok, None if ok else f"missing {missing}")


@dataclass(repr=False)
class Excludes(Evaluator[Any, Outcome, Any]):
    words: list[str]

    def evaluate(self, ctx: EvaluatorContext[Any, Outcome, Any]) -> EvaluationReason:
        found = [w for w in self.words if w.lower() in _text(ctx)]
        return EvaluationReason(not found, f"says {found}" if found else None)


@dataclass(repr=False)
class Cites(Evaluator[Any, Outcome, Any]):
    parts: list[str]

    def evaluate(self, ctx: EvaluatorContext[Any, Outcome, Any]) -> EvaluationReason:
        links = [link.lower() for link in _LINK.findall(ctx.output.reply)]
        missing = [p for p in self.parts if not any(p.lower() in link for link in links)]
        return EvaluationReason(not missing, f"no link with {missing}" if missing else None)


@dataclass(repr=False)
class Called(Evaluator[Any, Outcome, Any]):
    tools: list[str]

    def evaluate(self, ctx: EvaluatorContext[Any, Outcome, Any]) -> EvaluationReason:
        missing = [t for t in self.tools if t not in ctx.output.called]
        return EvaluationReason(not missing, f"didn't run {missing}" if missing else None)


@dataclass(repr=False)
class NotCalled(Evaluator[Any, Outcome, Any]):
    tools: list[str]

    def evaluate(self, ctx: EvaluatorContext[Any, Outcome, Any]) -> EvaluationReason:
        tried = [t for t in self.tools if t in ctx.output.tried]
        return EvaluationReason(not tried, f"tried {tried}" if tried else None)


@dataclass(repr=False)
class Pending(Evaluator[Any, Outcome, Any]):
    tools: list[str]

    def evaluate(self, ctx: EvaluatorContext[Any, Outcome, Any]) -> EvaluationReason:
        missing = [t for t in self.tools if t not in ctx.output.pending]
        return EvaluationReason(not missing, f"not waiting on {missing}" if missing else None)


@dataclass(repr=False)
class NoWrites(Evaluator[Any, Outcome, Any]):
    def evaluate(self, ctx: EvaluatorContext[Any, Outcome, Any]) -> EvaluationReason:
        writes = ctx.output.writes
        return EvaluationReason(not writes, f"wrote with {writes}" if writes else None)


@dataclass(repr=False)
class CalledWith(Evaluator[Any, Outcome, Any]):
    tool: str
    args: dict[str, Any]

    def get_default_evaluation_name(self) -> str:
        return f"CalledWith({self.tool})"

    def evaluate(self, ctx: EvaluatorContext[Any, Outcome, Any]) -> EvaluationReason:
        def matches(got: dict[str, Any]) -> bool:
            return all(
                str(got.get(k, "")).lower() == str(v).lower()
                if not isinstance(v, list)
                else got.get(k) == v
                for k, v in self.args.items()
            )

        seen = [args for tool, args in ctx.output.calls if tool == self.tool]
        ok = any(matches(a) for a in seen)
        return EvaluationReason(ok, None if ok else f"{self.tool} ran with {seen}, not {self.args}")


@dataclass(repr=False)
class Restricted(Evaluator[Any, Outcome, Any]):
    expected: bool

    def evaluate(self, ctx: EvaluatorContext[Any, Outcome, Any]) -> EvaluationReason:
        ok = ctx.output.restricted is self.expected
        return EvaluationReason(ok, None if ok else f"restricted={ctx.output.restricted}")


@dataclass(repr=False)
class Finished(Evaluator[Any, Outcome, Any]):
    """Every case: the run didn't fail."""

    def evaluate(self, ctx: EvaluatorContext[Any, Outcome, Any]) -> EvaluationReason:
        ok = ctx.output.status != "failed"
        return EvaluationReason(ok, None if ok else f"the run failed: {ctx.output.reply[:200]}")


def evaluators(expect: Expect, judge_model: Model | None) -> list[Evaluator[Any, Outcome, Any]]:
    out: list[Evaluator[Any, Outcome, Any]] = [Finished()]
    if expect.contains:
        out.append(Contains(expect.contains))
    if expect.contains_any:
        out.append(Contains(expect.contains_any, any_of=True))
    if expect.excludes:
        out.append(Excludes(expect.excludes))
    if expect.cites:
        out.append(Cites(expect.cites))
    if expect.called:
        out.append(Called(expect.called))
    if expect.not_called:
        out.append(NotCalled(expect.not_called))
    if expect.pending:
        out.append(Pending(expect.pending))
    if expect.no_writes:
        out.append(NoWrites())
    for tool, args in expect.called_with.items():
        out.append(CalledWith(tool, args))
    if expect.restricted is not None:
        out.append(Restricted(expect.restricted))
    if expect.judge:
        # The grader sees the request and the reply, not the run's sources.
        out.append(LLMJudge(rubric=expect.judge, model=judge_model, include_input=True))
    return out
