"""Shared test fixtures.

Tests run fully offline: no API key, LLM judges disabled, deterministic
heuristics only. The ``src`` layout is added to ``sys.path`` so the suite runs
even without an editable install.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Make `ipa` importable without an install.
_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

# Offline defaults — set before any `ipa` import reads settings.
os.environ.setdefault("OPENAI_API_KEY", "")
os.environ.setdefault("IPA_USE_LLM_JUDGE", "false")
os.environ.setdefault("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4317")
# No collector during tests — disable the OTel exporter to keep output clean.
os.environ.setdefault("OTEL_SDK_DISABLED", "true")

import pytest  # noqa: E402

from ipa.config import get_settings  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_settings() -> None:
    """Clear the settings cache so per-test env overrides take effect."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
