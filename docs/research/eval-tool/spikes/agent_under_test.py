"""A tiny platform-like agent: a scripted FunctionModel that searches tickets, then files one."""
import json
from pydantic_ai import Agent
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel, AgentInfo

def scripted(messages, info: AgentInfo) -> ModelResponse:
    # Count tool results seen so far to decide the next step.
    returns = [p for m in messages for p in getattr(m, "parts", []) if isinstance(p, ToolReturnPart)]
    user = messages[0].parts[-1].content
    if not returns:
        return ModelResponse(parts=[ToolCallPart("search_tickets", {"query": user})])
    if len(returns) == 1 and "bug" in user.lower():
        return ModelResponse(parts=[ToolCallPart("create_ticket", {"project": "web", "subject": user[:40]})])
    return ModelResponse(parts=[TextPart(f"Done. Last tool said: {returns[-1].content}")])

agent = Agent(FunctionModel(scripted), name="helpdesk")

@agent.tool_plain
def search_tickets(query: str) -> str:
    return "2 similar tickets: #12, #31"

@agent.tool_plain
def create_ticket(project: str, subject: str) -> str:
    return f"created #99 in {project}"

def run(question: str) -> dict:
    r = agent.run_sync(question)
    calls = [p.tool_name for m in r.all_messages() for p in getattr(m, "parts", []) if isinstance(p, ToolCallPart)]
    return {"output": r.output, "tool_calls": calls}
