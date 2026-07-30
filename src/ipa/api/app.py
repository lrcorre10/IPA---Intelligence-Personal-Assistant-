"""FastAPI application: /chat, /health, and the static chat UI at /.

Security posture (see SECURITY.md):
* max request-body size + max input length + per-IP rate limiting (LLM10)
* strict Content-Security-Policy with a per-response script nonce (LLM02)
* X-Content-Type-Options: nosniff, restrictive CORS (explicit origins)
* generic error responses — never leak stack traces
"""

from __future__ import annotations

import logging
import secrets
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse

from ipa import __version__
from ipa.api.ratelimit import RateLimiter
from ipa.api.schemas import ChatRequest, ChatResponse, HealthResponse
from ipa.config import get_settings
from ipa.observability.telemetry import init_telemetry, instrument_fastapi
from ipa.pipeline import process_message

logger = logging.getLogger(__name__)

_WEB_DIR = Path(__file__).resolve().parent.parent / "web"
_INDEX_HTML = _WEB_DIR / "index.html"


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _security_headers(nonce: str) -> dict[str, str]:
    csp = (
        "default-src 'self'; "
        f"script-src 'self' 'nonce-{nonce}'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "base-uri 'none'; "
        "form-action 'self'; "
        "frame-ancestors 'none'; "
        "object-src 'none'"
    )
    return {
        "Content-Security-Policy": csp,
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
    }


def create_app() -> FastAPI:
    """Application factory."""
    settings = get_settings()
    init_telemetry()

    app = FastAPI(
        title="IPA — Intelligent Personal Assistant",
        version=__version__,
        docs_url=None,  # no interactive docs in the demo (smaller attack surface)
        redoc_url=None,
        openapi_url=None,
    )
    rate_limiter = RateLimiter(settings.rate_limit_per_minute)
    app.state.rate_limiter = rate_limiter

    # --- CORS: explicit origins only, never "*" ------------------------------
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allow_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    # --- Body-size limit (LLM10) ---------------------------------------------
    @app.middleware("http")
    async def limit_body_size(request: Request, call_next: Any) -> Any:
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > settings.max_body_bytes:
                    return JSONResponse(
                        {"detail": "Request body too large."},
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    )
            except ValueError:
                return JSONResponse({"detail": "Invalid Content-Length."}, status_code=400)
        return await call_next(request)

    # --- Generic error handler (no stack traces) -----------------------------
    @app.exception_handler(Exception)
    async def on_unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s", request.url.path)
        return JSONResponse(
            {"detail": "Internal server error."},
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    # --- Routes --------------------------------------------------------------
    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse(status="ok", version=__version__, has_api_key=settings.has_openai_key)

    @app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        nonce = secrets.token_urlsafe(16)
        html = _INDEX_HTML.read_text(encoding="utf-8").replace("__CSP_NONCE__", nonce)
        return HTMLResponse(content=html, headers=_security_headers(nonce))

    @app.post("/chat", response_model=ChatResponse)
    async def chat(payload: ChatRequest, request: Request) -> Any:
        # Per-IP rate limit.
        if not rate_limiter.allow(_client_ip(request)):
            return JSONResponse(
                {"detail": "Rate limit exceeded. Please slow down."},
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        # Input-length cap (defense in depth alongside Layer 1).
        try:
            payload.validate_length()
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=status.HTTP_400_BAD_REQUEST)

        if payload.stream:
            return StreamingResponse(
                _stream_answer(payload.message),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            )

        # Run the (synchronous) pipeline in a worker thread so a slow guard or
        # LLM call never blocks the event loop / other requests.
        import anyio

        result = await anyio.to_thread.run_sync(process_message, payload.message)
        return ChatResponse(
            answer=result.answer,
            blocked=result.blocked,
            route=result.route,
            verdicts=result.verdicts,
        )

    @app.on_event("startup")
    async def _warmup() -> None:
        """Pre-load heavy singletons (spaCy/Presidio, the graph) so the first
        user request doesn't pay a ~10s cold-start."""
        import anyio

        def _load() -> None:
            from ipa.agents.graph import build_graph
            from ipa.guardrails import pii

            pii.scan("warmup")
            build_graph()

        try:
            await anyio.to_thread.run_sync(_load)
            logger.info("Warmup complete.")
        except Exception:  # pragma: no cover - non-fatal
            logger.warning("Warmup failed (non-fatal).", exc_info=True)

    instrument_fastapi(app)
    return app


async def _stream_answer(message: str) -> AsyncIterator[str]:
    """Stream the *guarded* answer as SSE.

    The full answer is computed (so Layer 3 runs on the complete output before
    anything reaches the client), then emitted in word-sized chunks. This avoids
    leaking unguarded model tokens to the browser.
    """
    import anyio

    result = await anyio.to_thread.run_sync(process_message, message)
    for word in result.answer.split(" "):
        yield f"data: {word} \n\n"
    yield "event: done\ndata: [DONE]\n\n"


# Module-level ASGI app for `uvicorn ipa.api.app:app`.
app = create_app()
