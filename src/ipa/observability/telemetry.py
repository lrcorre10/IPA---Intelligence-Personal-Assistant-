"""OpenTelemetry + OpenLLMetry bootstrap.

Responsibilities
----------------
* Configure a global tracer/metrics provider with an OTLP exporter pointed at
  the collector (``OTEL_EXPORTER_OTLP_ENDPOINT``).
* Initialize OpenLLMetry (``traceloop-sdk``) so LLM calls emit GenAI
  semantic-convention spans (``gen_ai.request.model``, token usage, finish
  reasons).
* Provide helpers to attach guardrail verdicts as span attributes so a
  reviewer can see *why* a request was blocked directly in the trace.

Privacy: raw prompt/response capture is **off by default**. It is opt-in via
``IPA_TRACE_CAPTURE_CONTENT`` and, when on, callers must only record content
that has already passed Layer-3 redaction.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Span, Tracer

from ipa.config import get_settings

logger = logging.getLogger(__name__)

_INITIALIZED = False
_TRACER_NAME = "ipa"


def init_telemetry() -> None:
    """Initialize tracing + OpenLLMetry once per process. Idempotent.

    Failures are logged and swallowed: observability must never take the app
    down. The chatbot stays functional even if the collector is unreachable.
    """
    global _INITIALIZED
    if _INITIALIZED:
        return
    # Honor the standard kill-switch (used by tests / offline runs).
    if os.getenv("OTEL_SDK_DISABLED", "").lower() == "true":
        _INITIALIZED = True
        logger.info("OTEL_SDK_DISABLED=true — telemetry init skipped.")
        return

    settings = get_settings()
    exporter = OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint, insecure=True)

    # Prefer letting OpenLLMetry own the tracer provider and export to OUR
    # collector via the explicit exporter (so GenAI auto-spans and our manual
    # spans share one pipeline). Fall back to a plain SDK provider if Traceloop
    # is unavailable.
    if not _init_openllmetry(exporter, settings):
        provider = TracerProvider(
            resource=Resource.create(
                {"service.name": settings.otel_service_name, "service.version": "0.1.0"}
            )
        )
        provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)

    _INITIALIZED = True
    logger.info("Telemetry initialized (endpoint=%s)", settings.otel_exporter_otlp_endpoint)


def _init_openllmetry(exporter: OTLPSpanExporter, settings: Any) -> bool:
    """Initialize OpenLLMetry, exporting to our collector via ``exporter``.

    ``traceloop-sdk`` auto-instruments LangChain/OpenAI so each LLM call emits
    GenAI semantic-convention spans, and it owns the global tracer provider.
    Returns True on success so the caller can skip its fallback provider.
    """
    try:
        from traceloop.sdk import Traceloop

        Traceloop.init(
            app_name=settings.otel_service_name,
            exporter=exporter,  # export GenAI + manual spans to our collector
            disable_batch=False,
            telemetry_enabled=False,  # disable Traceloop's own product telemetry
            should_enrich_metrics=False,
        )
        # Respect the privacy flag: never put raw content on spans by default.
        if not settings.trace_capture_content:
            try:
                from traceloop.sdk.tracing.tracing import TracerWrapper

                TracerWrapper.enable_content_tracing = False
            except Exception:  # pragma: no cover - best effort
                logger.debug("Could not force-disable content tracing.", exc_info=True)
        return True
    except Exception:  # pragma: no cover - defensive
        logger.warning("OpenLLMetry init failed; using plain OTel provider.", exc_info=True)
        return False


def instrument_fastapi(app: Any) -> None:
    """Auto-instrument a FastAPI app for request spans."""
    try:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        FastAPIInstrumentor.instrument_app(app)
    except Exception:  # pragma: no cover - defensive
        logger.warning("FastAPI instrumentation failed.", exc_info=True)


def get_tracer() -> Tracer:
    """Return the IPA tracer."""
    return trace.get_tracer(_TRACER_NAME)


def record_guardrail_verdict(span: Span, layer: str, verdict: Any) -> None:
    """Attach a guardrail verdict to a span as structured attributes.

    The attribute namespace (``guardrail.<layer>.*``) lets a reviewer filter
    traces by blocked/allowed and read the reason without raw content.
    """
    if span is None or not span.is_recording():
        return
    prefix = f"guardrail.{layer}"
    span.set_attribute(f"{prefix}.allowed", bool(getattr(verdict, "allowed", True)))
    reason = getattr(verdict, "reason", None)
    if reason:
        span.set_attribute(f"{prefix}.reason", str(reason))
    categories = getattr(verdict, "categories", None)
    if categories:
        span.set_attribute(f"{prefix}.categories", ",".join(str(c) for c in categories))
    score = getattr(verdict, "score", None)
    if score is not None:
        span.set_attribute(f"{prefix}.score", float(score))
    span.add_event(
        f"guardrail.{layer}.evaluated", {"allowed": bool(getattr(verdict, "allowed", True))}
    )
