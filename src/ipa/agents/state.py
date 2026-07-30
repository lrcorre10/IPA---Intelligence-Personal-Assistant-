"""Typed graph state shared across the supervisor and agents."""

from __future__ import annotations

from typing import Annotated, Literal

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from typing_extensions import TypedDict

Route = Literal["research", "tools", "general"]


class AgentState(TypedDict, total=False):
    """State threaded through the LangGraph graph.

    Attributes
    ----------
    messages:
        Conversation messages (reduced with LangGraph's ``add_messages``).
    route:
        The agent the supervisor selected for this turn.
    tool_results:
        Scratch space holding sanitized, untrusted tool/RAG output. Used as the
        grounding context for Layer 3.
    answer:
        The final assistant answer produced by the selected agent.
    guardrail_verdicts:
        Map of layer name -> serialized verdict, surfaced in the API response.
    """

    messages: Annotated[list[AnyMessage], add_messages]
    route: Route
    tool_results: list[str]
    answer: str
    guardrail_verdicts: dict[str, dict[str, object]]
