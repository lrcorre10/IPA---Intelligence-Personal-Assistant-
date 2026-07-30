"""Supervisor routing and graph-execution tests (offline, no API key)."""

from __future__ import annotations

import pytest

from ipa.agents.graph import run_turn
from ipa.agents.nodes import route_message


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        ("What is 23 * 19?", "tools"),
        ("calculate 100 / 4", "tools"),
        ("Please fetch https://example.com for me", "tools"),
        ("What is OpenTelemetry?", "research"),
        ("Tell me about LangGraph", "research"),
        ("Hi there, how are you today?", "general"),
    ],
)
def test_supervisor_routes_correctly(prompt: str, expected: str) -> None:
    assert route_message(prompt) == expected


def test_run_turn_research_returns_context() -> None:
    result = run_turn("What is OpenTelemetry?")
    assert result.route == "research"
    assert result.context  # retrieved knowledge-base text present
    assert result.answer


def test_run_turn_tools_calculator() -> None:
    result = run_turn("What is 6 * 7?")
    assert result.route == "tools"
    # The sanitized tool output flows into the context for grounding.
    assert "42" in result.context


def test_run_turn_general() -> None:
    result = run_turn("Hello!")
    assert result.route == "general"
    assert result.answer


def test_offline_answer_has_no_untrusted_markers() -> None:
    # The internal [BEGIN/END ... UNTRUSTED DATA ...] delimiters must never leak
    # into a user-facing answer, even in the offline-template path.
    result = run_turn("What is OpenTelemetry?")
    assert "UNTRUSTED DATA" not in result.answer
    assert "[BEGIN" not in result.answer
    assert "[END" not in result.answer
