"""Centralized configuration via pydantic-settings.

Every value is read from the environment. Only ``OPENAI_API_KEY`` is required;
everything else has a sane default so the project runs with a single secret.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, populated from environment variables / ``.env``."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Required secret ------------------------------------------------------
    openai_api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias="OPENAI_API_KEY",
        description="OpenAI API key. The only value a user must provide.",
    )

    # --- Model ----------------------------------------------------------------
    model: str = Field(default="gpt-4o-mini", validation_alias="IPA_MODEL")
    max_tokens: int = Field(default=512, ge=1, le=8192, validation_alias="IPA_MAX_TOKENS")
    llm_timeout_seconds: float = Field(
        default=30.0, gt=0, validation_alias="IPA_LLM_TIMEOUT_SECONDS"
    )
    temperature: float = Field(default=0.2, ge=0.0, le=2.0, validation_alias="IPA_TEMPERATURE")

    # --- API limits (cost / DoS protection — OWASP LLM10) ---------------------
    max_input_chars: int = Field(default=4000, ge=1, validation_alias="IPA_MAX_INPUT_CHARS")
    max_body_bytes: int = Field(default=16384, ge=1, validation_alias="IPA_MAX_BODY_BYTES")
    rate_limit_per_minute: int = Field(
        default=20, ge=1, validation_alias="IPA_RATE_LIMIT_PER_MINUTE"
    )
    recursion_limit: int = Field(default=12, ge=1, validation_alias="IPA_RECURSION_LIMIT")
    tool_timeout_seconds: float = Field(
        default=8.0, gt=0, validation_alias="IPA_TOOL_TIMEOUT_SECONDS"
    )
    http_tool_max_bytes: int = Field(
        default=65536, ge=1, validation_alias="IPA_HTTP_TOOL_MAX_BYTES"
    )

    # --- CORS -----------------------------------------------------------------
    # NoDecode disables pydantic-settings' default JSON decoding so a plain
    # comma-separated env value (e.g. "http://a,http://b") is handled by the
    # validator below instead of failing a json.loads() call.
    cors_allow_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:8003"],
        validation_alias="IPA_CORS_ALLOW_ORIGINS",
    )

    # --- Guardrail thresholds -------------------------------------------------
    toxicity_threshold: float = Field(
        default=0.5, ge=0.0, le=1.0, validation_alias="IPA_TOXICITY_THRESHOLD"
    )
    injection_threshold: float = Field(
        default=0.5, ge=0.0, le=1.0, validation_alias="IPA_INJECTION_THRESHOLD"
    )
    grounding_threshold: float = Field(
        default=0.5, ge=0.0, le=1.0, validation_alias="IPA_GROUNDING_THRESHOLD"
    )
    use_llm_judge: bool = Field(default=True, validation_alias="IPA_USE_LLM_JUDGE")

    # --- Observability --------------------------------------------------------
    otel_exporter_otlp_endpoint: str = Field(
        default="http://otel-collector:4317",
        validation_alias="OTEL_EXPORTER_OTLP_ENDPOINT",
    )
    otel_service_name: str = Field(default="ipa", validation_alias="OTEL_SERVICE_NAME")
    trace_capture_content: bool = Field(default=False, validation_alias="IPA_TRACE_CAPTURE_CONTENT")

    @field_validator("cors_allow_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        """Accept a comma-separated string for CORS origins from the env."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @property
    def has_openai_key(self) -> bool:
        """True when a non-empty OpenAI key is configured."""
        return bool(self.openai_api_key.get_secret_value())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings singleton."""
    return Settings()
