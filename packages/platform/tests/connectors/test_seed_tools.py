"""The development seed's tools (``coworkers_devseed.stack.TOOLS``) carry the registry's names
and types, and each type's primary tool is a registered connector: the seed engine can't import
the platform (D34), so the check lives here."""

from coworkers_devseed import content, stack
from coworkers_platform import connectors


def test_every_seed_tool_is_a_connector_of_its_type() -> None:
    for name, tool in stack.TOOLS.items():
        assert name == tool.connector
        assert name in connectors.BY_NAME, f"{name} isn't in connectors.CONNECTORS"
        assert connectors.BY_NAME[name].type == tool.kind, name
    for kind, name in content.TOOL_OF_TYPE.items():
        assert stack.TOOLS[name].kind == kind
