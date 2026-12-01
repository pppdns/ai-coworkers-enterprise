"""The development seed's format and its offline check (R5, D34).

Development only: the platform and the MCP servers never import it (an import-linter contract),
so no product code can name the seed's company. The seed itself is in ``dev/seed/``.
"""

from coworkers_devseed.check import Problem, Report, check

__all__ = ["Problem", "Report", "check"]
