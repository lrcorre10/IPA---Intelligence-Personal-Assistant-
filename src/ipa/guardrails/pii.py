"""PII detection and redaction using Microsoft Presidio.

Presidio (analyzer + anonymizer) is loaded lazily and cached. If Presidio or
its spaCy model is unavailable (e.g. a minimal test environment), we fall back
to a small set of high-precision regexes so the guardrail still functions and
the test suite stays dependency-light.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from functools import lru_cache

from ipa.guardrails.policies import PII_ENTITIES

logger = logging.getLogger(__name__)

# spaCy model Presidio should use. Must match what the Dockerfile installs.
# Overridable via env for environments that ship a larger model.
_SPACY_MODEL = os.getenv("IPA_SPACY_MODEL", "en_core_web_sm")

# High-precision fallback patterns (used only if Presidio can't load).
_FALLBACK_PATTERNS: dict[str, re.Pattern[str]] = {
    "EMAIL_ADDRESS": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    "CREDIT_CARD": re.compile(r"\b(?:\d[ -]?){13,16}\b"),
    "US_SSN": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "PHONE_NUMBER": re.compile(r"\b(?:\+?\d{1,2}[ -]?)?(?:\(?\d{3}\)?[ -]?)\d{3}[ -]?\d{4}\b"),
    "IP_ADDRESS": re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
}


@dataclass(frozen=True)
class PiiResult:
    """Outcome of a PII scan."""

    text: str
    entities: list[str]

    @property
    def found(self) -> bool:
        return bool(self.entities)


class _PresidioEngine:
    """Thin wrapper holding the analyzer + anonymizer, or ``None`` if absent."""

    def __init__(self) -> None:
        self.analyzer = None
        self.anonymizer = None
        try:
            from presidio_analyzer import AnalyzerEngine
            from presidio_analyzer.nlp_engine import NlpEngineProvider
            from presidio_anonymizer import AnonymizerEngine

            # Pin the spaCy model to the small one we ship in the image. Without
            # this, Presidio's default config requests ``en_core_web_lg`` and
            # tries to DOWNLOAD it (~400 MB) at first use, which hangs the
            # request. We install ``en_core_web_sm`` in the Dockerfile instead.
            nlp_engine = NlpEngineProvider(
                nlp_configuration={
                    "nlp_engine_name": "spacy",
                    "models": [{"lang_code": "en", "model_name": _SPACY_MODEL}],
                }
            ).create_engine()

            self.analyzer = AnalyzerEngine(nlp_engine=nlp_engine, supported_languages=["en"])
            self.anonymizer = AnonymizerEngine()  # type: ignore[no-untyped-call]
            logger.info("Presidio PII engine loaded (model=%s).", _SPACY_MODEL)
        except Exception:  # pragma: no cover - environment dependent
            logger.warning("Presidio unavailable; using regex PII fallback.", exc_info=True)

    @property
    def available(self) -> bool:
        return self.analyzer is not None and self.anonymizer is not None


@lru_cache(maxsize=1)
def _engine() -> _PresidioEngine:
    return _PresidioEngine()


def scan(text: str) -> PiiResult:
    """Detect PII entities in ``text`` without modifying it.

    Runs Presidio (when available) and always layers the high-precision regex
    backstop on top — Presidio's context-aware recognizers can miss bare
    identifiers (e.g. an SSN with no surrounding cue), so the regexes ensure the
    entities we care about are never silently allowed through.
    """
    found: set[str] = set()
    engine = _engine()
    analyzer = engine.analyzer
    if analyzer is not None:
        results = analyzer.analyze(text=text, entities=list(PII_ENTITIES), language="en")
        found.update(r.entity_type for r in results)
    found.update(_fallback_scan(text).entities)
    return PiiResult(text=text, entities=sorted(found))


def redact(text: str) -> PiiResult:
    """Return ``text`` with detected PII replaced by ``<ENTITY>`` placeholders.

    Presidio anonymizes first (when available); the regex backstop then redacts
    anything Presidio missed.
    """
    found: set[str] = set()
    redacted = text

    engine = _engine()
    analyzer = engine.analyzer
    anonymizer = engine.anonymizer
    if analyzer is not None and anonymizer is not None:
        results = analyzer.analyze(text=redacted, entities=list(PII_ENTITIES), language="en")
        if results:
            anonymized = anonymizer.anonymize(text=redacted, analyzer_results=results)  # type: ignore[arg-type]
            redacted = anonymized.text
            found.update(r.entity_type for r in results)

    backstop = _fallback_redact(redacted)
    redacted = backstop.text
    found.update(backstop.entities)
    return PiiResult(text=redacted, entities=sorted(found))


def _fallback_scan(text: str) -> PiiResult:
    found = [name for name, pat in _FALLBACK_PATTERNS.items() if pat.search(text)]
    return PiiResult(text=text, entities=sorted(found))


def _fallback_redact(text: str) -> PiiResult:
    found: list[str] = []
    redacted = text
    for name, pat in _FALLBACK_PATTERNS.items():
        if pat.search(redacted):
            found.append(name)
            redacted = pat.sub(f"<{name}>", redacted)
    return PiiResult(text=redacted, entities=sorted(found))
