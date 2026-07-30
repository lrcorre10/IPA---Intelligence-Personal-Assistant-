"""Compile the LangGraph graph and expose a single ``run_turn`` entry point."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache

from langchain_core.messages import HumanMessage
from langgraph.graph import END, START, StateGraph

from ipa.agents.nodes import (
    general_node,
    research_node,
    supervisor_node,
    supervisor_router,
    tools_node,
)
from ipa.agents.state import AgentState
from ipa.config import get_settings
from ipa.observability.telemetry import get_tracer

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def build_graph():  # type: ignore[no-untyped-def]
    """Build and compile the supervisor graph. Cached per process."""
    graph = StateGraph(AgentState)

    graph.add_node("supervisor", supervisor_node)
    graph.add_node("research", research_node)
    graph.add_node("tools", tools_node)
    graph.add_node("general", general_node)

    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges(
        "supervisor",
        supervisor_router,
        {"research": "research", "tools": "tools", "general": "general"},
    )
    for agent in ("research", "tools", "general"):
        graph.add_edge(agent, END)

    return graph.compile()


@dataclass
class TurnResult:
    """The outcome of running one turn through the graph (pre-Layer-3)."""

    answer: str
    route: str
    context: str


def run_turn(message: str) -> TurnResult:
    """Run a single user message through the graph.

    Wraps execution in an ``invoke_agent`` span. The LangGraph ``recursion_limit``
    bounds tool-call loops (LLM10). Returns the raw agent answer and the
    retrieved context; Layer 3 runs separately on the result.
    """
    settings = get_settings()
    app = build_graph()
    tracer = get_tracer()

    with tracer.start_as_current_span("invoke_agent") as span:
        initial: AgentState = {"messages": [HumanMessage(content=message)]}
        final_state = app.invoke(
            initial,
            config={"recursion_limit": settings.recursion_limit},
        )
        route = str(final_state.get("route", "general"))
        answer = str(final_state.get("answer", "")).strip()
        context = "\n\n".join(final_state.get("tool_results", []) or [])

        span.set_attribute("agent.route", route)
        span.set_attribute("agent.has_context", bool(context))

    return TurnResult(answer=answer, route=route, context=context)
