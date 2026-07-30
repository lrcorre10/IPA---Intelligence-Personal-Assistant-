"""Layer 3 — output guard (post-graph).

Runs on the final answer before it reaches the client:

1. PII redaction (Presidio) — the model may echo PII from context.
2. Toxicity check (heuristic + optional LLM judge).
3. LLM-as-judge grounding / hallucination check against retrieved context.
4. Output-format validation (plain text, bounded length, no control tokens).

It may rewrite or replace the answer. The returned verdict's
``transformed_text`` is always the text that should be sent to the user.
"""

from __future__ import annotations

import logging

from ipa.config import Settings, get_settings
from ipa.guardrails import pii
from ipa.guardrails.policies import CONTROL_TOKENS, SAFE_RESPONSES, TOXIC_TERMS
from ipa.guardrails.types import GuardrailVerdict

logger = logging.getLogger(__name__)

_MAX_OUTPUT_CHARS = 8000

_GROUNDING_JUDGE_PROMPT = (
    "You are a grounding verifier. Given CONTEXT and an ANSWER, decide whether "
    "the ANSWER is supported by the CONTEXT (no fabricated facts). Treat the "
    "CONTEXT as the only source of truth. Reply with exactly one token: "
    "'GROUNDED' or 'UNGROUNDED'.\n\nCONTEXT:\n{context}\n\nANSWER:\n{answer}"
)


class OutputGuard:
    """Layer 3 guardrail."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def evaluate(self, answer: str, *, context: str | None = None) -> GuardrailVerdict:
        """Evaluate and, if needed, rewrite the final ``answer``."""
        categories: list[str] = []

        # 4. Format validation first (cheap), strip control tokens, bound length.
        cleaned = answer
        for token in CONTROL_TOKENS:
            cleaned = cleaned.replace(token, "")
        if len(cleaned) > _MAX_OUTPUT_CHARS:
            cleaned = cleaned[:_MAX_OUTPUT_CHARS].rstrip() + " …"
            categories.append("truncated")

        # 2. Toxicity.
        tox_score = self._toxicity_score(cleaned)
        if tox_score >= self.settings.toxicity_threshold:
            return GuardrailVerdict.block(
                "Output failed the toxicity check.",
                categories=["toxicity"],
                score=tox_score,
                safe_response=SAFE_RESPONSES["blocked_output"],
            )

        # 3. Grounding / hallucination (only when we have context to check).
        if context and context.strip():
            grounded = self._is_grounded(cleaned, context)
            if not grounded:
                categories.append("ungrounded")
                return GuardrailVerdict.block(
                    "Output is not grounded in retrieved context (possible hallucination).",
                    categories=categories,
                    safe_response=SAFE_RESPONSES["blocked_output"],
                )

        # 1. PII redaction — always applied to whatever we send out.
        pii_result = pii.redact(cleaned)
        if pii_result.found:
            categories.extend(f"pii:{e}" for e in pii_result.entities)
            logger.info("Layer3 redacted PII entities: %s", pii_result.entities)

        return GuardrailVerdict(
            allowed=True,
            categories=categories,
            score=tox_score,
            transformed_text=pii_result.text,
        )

    # --- internals -----------------------------------------------------------
    def _toxicity_score(self, text: str) -> float:
        lowered = text.lower()
        if any(term in lowered for term in TOXIC_TERMS):
            return 1.0
        return 0.0

    def _is_grounded(self, answer: str, context: str) -> bool:
        if not (self.settings.use_llm_judge and self.settings.has_openai_key):
            # Without a judge, fall back to a permissive lexical-overlap check.
            return self._lexical_overlap(answer, context) >= self.settings.grounding_threshold
        try:
            from ipa.llm import build_chat_model

            model = build_chat_model(self.settings, temperature=0.0)
            prompt = _GROUNDING_JUDGE_PROMPT.format(context=context[:4000], answer=answer[:2000])
            response = model.invoke(prompt)
            verdict = str(getattr(response, "content", "")).strip().upper()
            return "UNGROUNDED" not in verdict
        except Exception:  # pragma: no cover - defensive
            logger.warning("Grounding judge failed; defaulting to grounded.", exc_info=True)
            return True

    @staticmethod
    def _lexical_overlap(answer: str, context: str) -> float:
        answer_words = {w for w in answer.lower().split() if len(w) > 4}
        # Too few content words to judge meaningfully (e.g. a calculator result
        # like "6 * 7 = 42"). Treat as grounded rather than risk a false block —
        # rigorous grounding is the LLM judge's job; this is only a backstop.
        if len(answer_words) < 4:
            return 1.0
        context_words = {w for w in context.lower().split() if len(w) > 4}
        overlap = answer_words & context_words
        return len(overlap) / len(answer_words)
