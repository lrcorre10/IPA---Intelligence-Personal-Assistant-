"""Minimal but real tools, each with a Pydantic argument schema.

Every tool is invoked through Layer 2 (:func:`ipa.guardrails.tool_guard.guard_tool_call`)
which enforces the allow-list, validates arguments, and treats return values as
untrusted data. No tool touches the shell, filesystem, or arbitrary code.
"""

from __future__ import annotations

import ast
import logging
import operator
from collections.abc import Callable
from typing import Any, NamedTuple

import httpx
from pydantic import BaseModel, Field

from ipa.config import get_settings
from ipa.guardrails.tool_guard import assert_public_http_url

logger = logging.getLogger(__name__)


# --- calculator --------------------------------------------------------------
class CalculatorArgs(BaseModel):
    """Arguments for the calculator tool."""

    expression: str = Field(description="An arithmetic expression, e.g. '2 * (3 + 4)'.")


_ALLOWED_BINOPS: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.FloorDiv: operator.floordiv,
}
_ALLOWED_UNARY: dict[type[ast.unaryop], Callable[[Any], Any]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _safe_eval(node: ast.AST) -> float:
    """Evaluate an arithmetic AST safely — no names, calls, or attributes."""
    if isinstance(node, ast.Expression):
        return _safe_eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
        if isinstance(node.op, ast.Pow):
            # Bound exponentiation to avoid CPU-DoS via huge powers.
            right = _safe_eval(node.right)
            if abs(right) > 100:
                raise ValueError("Exponent too large.")
        return float(_ALLOWED_BINOPS[type(node.op)](_safe_eval(node.left), _safe_eval(node.right)))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY:
        return float(_ALLOWED_UNARY[type(node.op)](_safe_eval(node.operand)))
    raise ValueError("Unsupported expression.")


def calculator(args: CalculatorArgs) -> str:
    """Evaluate a bounded arithmetic expression."""
    try:
        tree = ast.parse(args.expression, mode="eval")
        result = _safe_eval(tree)
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError) as exc:
        return f"Could not evaluate expression: {exc}"
    return f"{args.expression} = {result}"


# --- http_get ----------------------------------------------------------------
class HttpGetArgs(BaseModel):
    """Arguments for the HTTP GET tool."""

    url: str = Field(description="A public http(s) URL to fetch.")


def http_get(args: HttpGetArgs) -> str:
    """Fetch a public URL with strict SSRF protection and size/time caps."""
    settings = get_settings()
    safe_url = assert_public_http_url(args.url)  # raises ToolGuardError if unsafe
    try:
        with httpx.Client(
            follow_redirects=False,  # redirects could bypass SSRF checks
            timeout=settings.tool_timeout_seconds,
        ) as client:
            response = client.get(safe_url, headers={"User-Agent": "IPA/0.1 (+safe-fetch)"})
            # Cap response size — read at most N bytes.
            body = response.content[: settings.http_tool_max_bytes]
    except httpx.HTTPError as exc:
        return f"HTTP request failed: {exc.__class__.__name__}"

    text = body.decode("utf-8", errors="replace")
    snippet = text[:2000]
    return f"HTTP {response.status_code} from {safe_url}:\n{snippet}"


# --- search_knowledge_base (mock retriever) ----------------------------------
class SearchArgs(BaseModel):
    """Arguments for the knowledge-base search tool."""

    query: str = Field(description="A search query for the internal knowledge base.")


# A tiny in-memory "knowledge base" so the research agent has real, groundable
# context without any external dependency.
_KNOWLEDGE_BASE: dict[str, str] = {
    "opentelemetry": (
        "OpenTelemetry is an open-source observability framework for generating, "
        "collecting, and exporting telemetry data (traces, metrics, logs). The "
        "GenAI semantic conventions define spans like 'chat' with attributes such "
        "as gen_ai.request.model and gen_ai.usage.input_tokens."
    ),
    "langgraph": (
        "LangGraph is a library for building stateful, multi-actor applications "
        "with LLMs. It models computation as a graph of nodes with a shared state "
        "and supports conditional edges, streaming, and recursion limits."
    ),
    "owasp llm": (
        "The OWASP LLM Top 10 lists key risks for LLM applications, including "
        "LLM01 Prompt Injection, LLM02 Insecure Output Handling, and LLM10 "
        "Unbounded Consumption."
    ),
    "guardrails": (
        "Guardrails are layered controls around an LLM: input filtering, tool "
        "sandboxing, and output validation. They reduce prompt injection, data "
        "leakage, and unsafe actions."
    ),
}


def search_knowledge_base(args: SearchArgs) -> str:
    """Return matching knowledge-base snippets for a query (mock retriever)."""
    query = args.query.lower()
    hits = [text for key, text in _KNOWLEDGE_BASE.items() if key in query or query in key]
    if not hits:
        # Fall back to fuzzy keyword overlap.
        terms = set(query.split())
        hits = [text for key, text in _KNOWLEDGE_BASE.items() if terms & set(key.split())]
    if not hits:
        return "No relevant documents found in the knowledge base."
    return "\n\n".join(hits[:3])


# --- registry ----------------------------------------------------------------
class ToolSpec(NamedTuple):
    """A registered tool: its schema, implementation, and untrusted handling."""

    name: str
    schema: type[BaseModel]
    fn: Callable[[Any], str]
    untrusted_label: str | None


TOOLS: dict[str, ToolSpec] = {
    "calculator": ToolSpec("calculator", CalculatorArgs, calculator, None),
    "http_get": ToolSpec("http_get", HttpGetArgs, http_get, "WEB_CONTENT"),
    "search_knowledge_base": ToolSpec(
        "search_knowledge_base", SearchArgs, search_knowledge_base, "RETRIEVED_DOCS"
    ),
}
