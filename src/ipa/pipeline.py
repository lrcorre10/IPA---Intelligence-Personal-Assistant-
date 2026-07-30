"""End-to-end request pipeline: Layer 1 → graph → Layer 3.

This is the single function the API calls. It keeps the guardrail orchestration
in one place and attaches every verdict to the top-level span so a reviewer can
see exactly why a request was blocked.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from ipa.agents.graph import run_turn
from ipa.guardrails.input_guard import InputGuard
from ipa.guardrails.output_guard import OutputGuard
from ipa.guardrails.policies import SAFE_RESPONSES
from ipa.guardrails.types import GuardrailVerdict
from ipa.observability.telemetry import get_tracer, record_guardrail_verdict

logger = logging.getLogger(__name__)


@dataclass
class PipelineResult:
    """The guarded answer plus per-layer verdicts for the response metadata."""

    answer: str
    blocked: bool
    route: str | None = None
    verdicts: dict[str, dict[str, object]] = field(default_factory=dict)


def process_message(message: str) -> PipelineResult:
    """Run a user message through all three guardrail layers and the graph."""
    tracer = get_tracer()
    input_guard = InputGuard()
    output_guard = OutputGuard()

    with tracer.start_as_current_span("guarded_chat") as span:
        # --- Layer 1: input guard --------------------------------------------
        input_verdict = input_guard.evaluate(message)
        record_guardrail_verdict(span, "input", input_verdict)
        if not input_verdict.allowed:
            safe = input_verdict.transformed_text or SAFE_RESPONSES["blocked_input"]
            return PipelineResult(
                answer=safe,
                blocked=True,
                verdicts={"input": input_verdict.model_dump(exclude={"transformed_text"})},
            )

        # The (possibly PII-redacted) prompt is what the model actually sees.
        sanitized = input_verdict.transformed_text or message

        # --- Graph (Layer 2 runs inside, around each tool call) --------------
        turn = run_turn(sanitized)
        span.set_attribute("agent.route", turn.route)

        # --- Layer 3: output guard -------------------------------------------
        output_verdict = output_guard.evaluate(turn.answer, context=turn.context)
        record_guardrail_verdict(span, "output", output_verdict)

        verdicts = {
            "input": input_verdict.model_dump(exclude={"transformed_text"}),
            "output": output_verdict.model_dump(exclude={"transformed_text"}),
        }

        if not output_verdict.allowed:
            safe = output_verdict.transformed_text or SAFE_RESPONSES["blocked_output"]
            return PipelineResult(answer=safe, blocked=True, route=turn.route, verdicts=verdicts)

        final_answer = output_verdict.transformed_text or turn.answer
        return PipelineResult(
            answer=final_answer, blocked=False, route=turn.route, verdicts=verdicts
        )


__all__ = ["GuardrailVerdict", "PipelineResult", "process_message"]
