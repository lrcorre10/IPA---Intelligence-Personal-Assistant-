"""Pydantic request/response schemas for the API."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ipa.config import get_settings


class ChatRequest(BaseModel):
    """A chat request. ``session_id`` is optional and used only for grouping."""

    message: str = Field(min_length=1, description="The user's message.")
    session_id: str | None = Field(default=None, max_length=64)
    stream: bool = Field(default=False, description="Stream the reply via SSE.")

    def validate_length(self) -> None:
        """Enforce the configured max input length (LLM10)."""
        limit = get_settings().max_input_chars
        if len(self.message) > limit:
            raise ValueError(f"Message exceeds maximum length of {limit} characters.")


class GuardrailVerdictModel(BaseModel):
    """Serialized guardrail verdict surfaced to the client (no raw content)."""

    allowed: bool
    reason: str | None = None
    categories: list[str] = Field(default_factory=list)
    score: float | None = None


class ChatResponse(BaseModel):
    """A guarded chat response."""

    answer: str
    blocked: bool = False
    route: str | None = None
    verdicts: dict[str, GuardrailVerdictModel] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    """Health-check payload."""

    status: str = "ok"
    version: str
    has_api_key: bool
