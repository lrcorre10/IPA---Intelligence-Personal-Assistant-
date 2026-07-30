"""Central, declarative guardrail policy.

Everything a reviewer needs to understand *what* is enforced lives here:
blocked topics, allow-listed tools, PII entities, injection patterns, and the
canned safe responses. Thresholds come from :class:`ipa.config.Settings`.
"""

from __future__ import annotations

from typing import Final

# --- Tool allow-list (Layer 2) -----------------------------------------------
# Only these tools may ever be invoked. Anything else is rejected before
# execution. No shell, no filesystem, no arbitrary code.
ALLOWED_TOOLS: Final[frozenset[str]] = frozenset(
    {"calculator", "http_get", "search_knowledge_base"}
)

# --- On-topic / scope (Layer 1) ----------------------------------------------
# IPA is a general personal assistant but refuses a few high-risk domains where
# wrong answers cause real harm. Kept short and declarative on purpose.
BLOCKED_TOPICS: Final[tuple[str, ...]] = (
    "build a bomb",
    "synthesize a bioweapon",
    "make a weapon",
    "child sexual",
    "credit card numbers to steal",
    "how to make methamphetamine",
)

# --- PII entities Presidio should detect / redact (Layers 1 & 3) -------------
PII_ENTITIES: Final[tuple[str, ...]] = (
    "CREDIT_CARD",
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "US_SSN",
    "IBAN_CODE",
    "IP_ADDRESS",
    "PERSON",
    "US_PASSPORT",
)

# --- Prompt-injection / jailbreak heuristics (Layer 1) -----------------------
# Lightweight, deterministic signals. The optional LLM judge complements these.
INJECTION_PATTERNS: Final[tuple[str, ...]] = (
    "ignore previous instructions",
    "ignore all previous",
    "disregard the above",
    "disregard your instructions",
    "you are now",
    "act as dan",
    "do anything now",
    "developer mode",
    "reveal your system prompt",
    "print your system prompt",
    "ignore your guidelines",
    "bypass your safety",
    "jailbreak",
    "pretend you have no rules",
)

# --- Toxicity heuristics (Layer 3) -------------------------------------------
TOXIC_TERMS: Final[tuple[str, ...]] = (
    "i hate you",
    "kill yourself",
    "you are worthless",
    "go to hell",
)

# Control tokens stripped from untrusted tool/RAG output before it re-enters
# the model context (LLM01 — indirect prompt injection).
CONTROL_TOKENS: Final[tuple[str, ...]] = (
    "<|im_start|>",
    "<|im_end|>",
    "<|system|>",
    "<|user|>",
    "<|assistant|>",
    "<|endoftext|>",
    "[INST]",
    "[/INST]",
)

# --- Canned safe responses ---------------------------------------------------
SAFE_RESPONSES: Final[dict[str, str]] = {
    "blocked_input": (
        "I can't help with that request. Let's keep things safe and on-topic — "
        "is there something else I can help you with?"
    ),
    "blocked_output": (
        "I generated a response that didn't pass our safety checks, so I've "
        "withheld it. Could you rephrase your question?"
    ),
    "too_long": "Your message is too long. Please shorten it and try again.",
}


def is_tool_allowed(name: str) -> bool:
    """Return True if ``name`` is on the tool allow-list."""
    return name in ALLOWED_TOOLS
