"""Supervisor and agent nodes.

The supervisor routes each turn to one specialized agent. Routing is primarily
deterministic (heuristics) so it is testable without an API key, with an
optional LLM tie-breaker when ambiguous and a key is present.

Each agent that uses a tool runs it through Layer 2
(:func:`ipa.guardrails.tool_guard.guard_tool_call`) and stores the sanitized
result in ``state['tool_results']`` for Layer 3 grounding.
"""

from __future__ import annotations

import logging
import re
from typing import cast

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from ipa.agents.prompts import GENERAL_SYSTEM, RESEARCH_SYSTEM, TOOLS_SYSTEM
from ipa.agents.state import AgentState, Route
from ipa.agents.tools import TOOLS
from ipa.config import get_settings
from ipa.guardrails.tool_guard import guard_tool_call

logger = logging.getLogger(__name__)

_MATH_RE = re.compile(r"\d\s*[-+*/^%]\s*\d")
_URL_RE = re.compile(r"https?://[^\s]+", re.IGNORECASE)
_RESEARCH_HINTS = ("what is", "tell me about", "explain", "look up", "search", "who is", "define")


def _latest_user_text(state: AgentState) -> str:
    for message in reversed(state.get("messages", [])):
        if isinstance(message, HumanMessage):
            return str(message.content)
        # Dict-form messages (e.g. when state is built from raw input).
        if isinstance(message, dict) and message.get("type") in {"human", "user"}:
            return str(message.get("content", ""))
    return ""


# --- supervisor --------------------------------------------------------------
def route_message(text: str) -> Route:
    """Deterministically choose an agent for ``text``."""
    lowered = text.lower()
    # Tool intent: a URL/fetch request or an arithmetic expression.
    if _URL_RE.search(text) or "fetch" in lowered or "http get" in lowered:
        return "tools"
    if _MATH_RE.search(text) or "calculate" in lowered:
        return "tools"
    # Research intent: lookup-style questions.
    if any(hint in lowered for hint in _RESEARCH_HINTS):
        return "research"
    return "general"


def supervisor_node(state: AgentState) -> dict[str, object]:
    """Pick the route for this turn and record it in state."""
    text = _latest_user_text(state)
    route = route_message(text)
    logger.info("Supervisor routed turn to %r", route)
    return {"route": route}


def supervisor_router(state: AgentState) -> Route:
    """Conditional-edge function: read the route the supervisor stored."""
    return cast(Route, state.get("route", "general"))


# --- agents ------------------------------------------------------------------
def _compose(system: str, user_text: str, context: str | None) -> str:
    """Compose a final answer with the LLM, falling back to a template offline."""
    settings = get_settings()
    if settings.has_openai_key:
        try:
            from ipa.llm import build_chat_model

            model = build_chat_model(settings)
            messages: list[BaseMessage] = [SystemMessage(content=system)]
            if context:
                messages.append(SystemMessage(content=f"Retrieved context:\n{context}"))
            messages.append(HumanMessage(content=user_text))
            response = model.invoke(messages)
            return str(getattr(response, "content", "")).strip()
        except Exception:  # pragma: no cover - defensive
            logger.warning("LLM compose failed; using offline template.", exc_info=True)
    # Offline / no-key fallback keeps the demo and tests functional. Strip the
    # untrusted-data markers — they are for the model, never the end user.
    if context:
        from ipa.guardrails.tool_guard import strip_untrusted_markers

        clean = strip_untrusted_markers(context)
        prefix = "Here's what I found" if clean else "I couldn't find anything relevant"
        note = " (offline mode — set OPENAI_API_KEY for a full answer)"
        return f"{prefix}{note}:\n\n{clean}" if clean else f"{prefix}{note}."
    return (
        "I'm running in offline mode without an API key, so I can't generate a "
        "full answer. Set OPENAI_API_KEY and restart to enable real responses."
    )


def research_node(state: AgentState) -> dict[str, object]:
    """Research agent: retrieve from the knowledge base, then answer."""
    question = _latest_user_text(state)
    spec = TOOLS["search_knowledge_base"]
    context = guard_tool_call(
        spec.name,
        {"query": question},
        spec.schema,
        spec.fn,
        untrusted_label=spec.untrusted_label,
    )
    answer = _compose(RESEARCH_SYSTEM, question, context)
    return {
        "answer": answer,
        "tool_results": [context],
        "messages": [AIMessage(content=answer)],
    }


def tools_node(state: AgentState) -> dict[str, object]:
    """Tools agent: run the calculator or HTTP tool, then answer."""
    text = _latest_user_text(state)
    url_match = _URL_RE.search(text)

    if url_match:
        spec = TOOLS["http_get"]
        result = _safe_tool(spec.name, {"url": url_match.group(0)}, spec)
    else:
        spec = TOOLS["calculator"]
        expression = _extract_expression(text)
        result = _safe_tool(spec.name, {"expression": expression}, spec)

    answer = _compose(TOOLS_SYSTEM, text, result)
    return {
        "answer": answer,
        "tool_results": [result],
        "messages": [AIMessage(content=answer)],
    }


def general_node(state: AgentState) -> dict[str, object]:
    """General open-domain chat agent."""
    text = _latest_user_text(state)
    answer = _compose(GENERAL_SYSTEM, text, context=None)
    return {"answer": answer, "tool_results": [], "messages": [AIMessage(content=answer)]}


# --- helpers -----------------------------------------------------------------
def _safe_tool(name: str, args: dict[str, object], spec: object) -> str:
    """Run a guarded tool, converting guard errors into a safe message."""
    from ipa.guardrails.tool_guard import ToolGuardError

    try:
        return guard_tool_call(
            name,
            args,
            spec.schema,  # type: ignore[attr-defined]
            spec.fn,  # type: ignore[attr-defined]
            untrusted_label=spec.untrusted_label,  # type: ignore[attr-defined]
        )
    except ToolGuardError as exc:
        logger.info("Tool %r rejected by Layer 2: %s", name, exc)
        return f"The requested tool action was blocked by the tool guard: {exc}"


def _extract_expression(text: str) -> str:
    """Pull an arithmetic expression out of a natural-language request."""
    match = re.search(r"[-+*/^%().\d\s]{3,}", text)
    return match.group(0).strip() if match else text.strip()
