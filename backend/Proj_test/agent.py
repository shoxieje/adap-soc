
import json

from dotenv import load_dotenv

from typing import Annotated, TypedDict, Sequence

from langchain_core.messages import (
    SystemMessage,
    HumanMessage,
    AIMessage,
    ToolMessage,
    BaseMessage
)

from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI

from langgraph.graph.message import add_messages
from langgraph.graph import START, END, StateGraph
from langgraph.prebuilt import ToolNode

from registration import run_registration_test


load_dotenv()


# =====================================
# AGENT STATE
# =====================================

class AgentState(TypedDict):
    messages: Annotated[Sequence[BaseMessage], add_messages]


# =====================================
# TOOLS
# =====================================

@tool
def start_registration_test(case_id: str) -> str:
    """Run the simulated registration checks for a case in mock_cases.json."""

    result = run_registration_test(case_id)
    return json.dumps(result, ensure_ascii=False)


tools = [start_registration_test]


# =====================================
# LLM
# =====================================

model = ChatGoogleGenerativeAI(
    model="gemini-3.8-flash",
    temperature=0
).bind_tools(tools)


# =====================================
# AGENT NODE
# =====================================

SYSTEM_PROMPT = SystemMessage(
    content="""
    You are a local registration testing assistant.

    Use start_registration_test when the user asks to run a simulated
    registration test for a case_id from the mock dataset. If no case_id is
    provided, ask the user to provide one. Report the returned checks,
    decision, and profile/customer IDs. Do not claim that a test passed unless
    the tool result confirms it.
    """
)


def our_agent(state: AgentState) -> AgentState:

    messages = [
        SYSTEM_PROMPT,
        *state["messages"]
    ]

    response = model.invoke(messages)

    return {
        "messages": [response]
    }


# =====================================
# ROUTING
# =====================================

def should_call_tool(state: AgentState) -> str:

    last_message = state["messages"][-1]

    if isinstance(last_message, AIMessage):
        if last_message.tool_calls:
            return "tools"

    return "end"


def should_continue(state: AgentState) -> str:

    last_message = state["messages"][-1]

    if isinstance(last_message, ToolMessage):
        if last_message.name == "start_registration_test":
            return "end"

    return "agent"


# =====================================
# GRAPH
# =====================================

graph = StateGraph(AgentState)

graph.add_node("agent", our_agent)
graph.add_node("tools", ToolNode(tools))

graph.add_edge(START, "agent")

graph.add_conditional_edges(
    "agent",
    should_call_tool,
    {
        "tools": "tools",
        "end": END
    }
)

graph.add_conditional_edges(
    "tools",
    should_continue,
    {
        "agent": "agent",
        "end": END
    }
)

app = graph.compile()


# =====================================
# EXPORT
# =====================================

def get_agent():
    return app