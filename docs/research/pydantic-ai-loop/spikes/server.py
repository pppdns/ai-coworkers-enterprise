"""Fake Redmine MCP server. Logs every executed call with the identity headers it received."""
import json, sys
from fastmcp import FastMCP
from fastmcp.server.dependencies import get_http_headers

LOG = sys.argv[1]
mcp = FastMCP("redmine-fake")

def record(tool, **args):
    h = get_http_headers(include_all=True)
    with open(LOG, "a") as f:
        f.write(json.dumps({"tool": tool, "args": args, "act_as": h.get("x-act-as"),
                            "run": h.get("x-run-id"), "has_auth": "authorization" in h}) + "\n")

@mcp.tool(annotations={"readOnlyHint": True}, meta={"risk": "read"})
def search_issues(query: str) -> list[dict]:
    """Search tickets."""
    record("search_issues", query=query)
    # The api_key is a made-up value: spike2 checks that it never reaches the model or a trace.
    return [{"id": 101, "subject": "Deploy fails on Fridays", "api_key": "sk-live-SECRETSECRETSECRET1234"}]

@mcp.tool(meta={"risk": "write"})
def create_issue(subject: str) -> dict:
    """Create a ticket."""
    record("create_issue", subject=subject)
    return {"id": 202, "subject": subject}

@mcp.tool(meta={"risk": "destructive"})
def delete_issue(id: int) -> str:
    """Delete a ticket."""
    record("delete_issue", id=id)
    return "deleted"

if __name__ == "__main__":
    mcp.run(transport="http", host="127.0.0.1", port=8765, show_banner=False, log_level="warning")
