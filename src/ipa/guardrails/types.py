"""Shared guardrail data types."""

from __future__ import annotations

from pydantic import BaseModel, Field


class GuardrailVerdict(BaseModel):
    """The outcome of evaluating one guardrail layer.

    A verdict is intentionally small and serializable so it can be attached to
    OTEL spans and returned in the API response metadata.
    """

    allowed: bool = Field(description="Whether the request/response may proceed.")
    reason: str | None = Field(default=None, description="Human-readable reason on block.")
    categories: list[str] = Field(
        default_factory=list, description="Triggered policy categories (e.g. 'pii', 'injection')."
    )
    score: float | None = Field(default=None, description="Optional risk score in [0, 1].")
    # The (possibly rewritten/redacted) text this layer produces. For input
    # guards this is the sanitized prompt; for output guards the safe answer.
    transformed_text: str | None = Field(default=None)

    @classmethod
    def allow(cls, text: str | None = None) -> GuardrailVerdict:
        """Convenience constructor for an allowing verdict."""
        return cls(allowed=True, transformed_text=text)

    @classmethod
    def block(
        cls,
        reason: str,
        *,
        categories: list[str] | None = None,
        score: float | None = None,
        safe_response: str | None = None,
    ) -> GuardrailVerdict:
        """Convenience constructor for a blocking verdict."""
        return cls(
            allowed=False,
            reason=reason,
            categories=categories or [],
            score=score,
            transformed_text=safe_response,
        )
