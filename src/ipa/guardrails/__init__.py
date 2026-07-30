"""Three-layer guardrail system.

* Layer 1 — :mod:`ipa.guardrails.input_guard` (pre-graph)
* Layer 2 — :mod:`ipa.guardrails.tool_guard` (in-graph, wraps tool calls)
* Layer 3 — :mod:`ipa.guardrails.output_guard` (post-graph)

:mod:`ipa.guardrails.policies` holds the declarative policy in one place.
"""

from ipa.guardrails.types import GuardrailVerdict

__all__ = ["GuardrailVerdict"]
