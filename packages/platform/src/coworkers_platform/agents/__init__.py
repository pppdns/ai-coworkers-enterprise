"""Compiles a spec into a Pydantic AI agent with the platform's checks (M32, S6).

The checks are attached here, always, in one fixed order with the outermost first. Teams never
write Pydantic AI config: the spec schema only names what the compiler allows.
"""

from coworkers_platform.agents.compile import CompiledAgent, CompileError, build
from coworkers_platform.agents.limits import RunLimits, merge_limits
from coworkers_platform.agents.progress import Progress
from coworkers_platform.agents.state import SaveState, SaveStateFn

__all__ = [
    "CompileError",
    "CompiledAgent",
    "Progress",
    "RunLimits",
    "SaveState",
    "SaveStateFn",
    "build",
    "merge_limits",
]
