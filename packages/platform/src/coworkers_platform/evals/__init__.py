"""Platform-agent evals (M27): suites of cases in ``agents/``, run through the real
pipeline with a real model against the tools and the company data the caller passes in
(``Threads``; for development, the seed's, D34), graded with
pydantic-evals, and held to a bar: each agent passes ``PASS_RATE`` of its cases and every
canary case (M38)."""

from coworkers_platform.evals.cases import CaseSpec, EvalError, Expect, Suite, load_suites
from coworkers_platform.evals.checks import Outcome
from coworkers_platform.evals.runner import (
    PASS_RATE,
    CaseResult,
    EvalEnv,
    SuiteResult,
    Threads,
    run_suite,
)

__all__ = [
    "PASS_RATE",
    "CaseResult",
    "CaseSpec",
    "EvalEnv",
    "EvalError",
    "Expect",
    "Outcome",
    "Suite",
    "SuiteResult",
    "Threads",
    "load_suites",
    "run_suite",
]
