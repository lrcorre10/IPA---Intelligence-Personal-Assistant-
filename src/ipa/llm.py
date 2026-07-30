"""LLM factory.

A single place to construct the chat model so that:

* timeouts and ``max_tokens`` caps (LLM10 — unbounded consumption) are applied
  consistently to every call, and
* tests can monkeypatch ``build_chat_model`` to inject a fake model and run
  without an API key or network.
"""

from __future__ import annotations

from langchain_core.language_models.chat_models import BaseChatModel

from ipa.config import Settings, get_settings


def build_chat_model(
    settings: Settings | None = None, *, temperature: float | None = None
) -> BaseChatModel:
    """Construct the configured OpenAI chat model with safety caps applied.

    Parameters
    ----------
    settings:
        Override settings (defaults to the process singleton).
    temperature:
        Optional per-call temperature override. Guardrail judges use ``0.0``
        for determinism.
    """
    settings = settings or get_settings()
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=settings.model,
        api_key=settings.openai_api_key,
        temperature=settings.temperature if temperature is None else temperature,
        max_tokens=settings.max_tokens,
        timeout=settings.llm_timeout_seconds,
        max_retries=1,
    )
