# syntax=docker/dockerfile:1

# ----------------------------------------------------------------------------
# Stage 1 — builder: install dependencies into a venv (no secrets, no source key)
# ----------------------------------------------------------------------------
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

# System build deps for spaCy/Presidio wheels.
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

# Create an isolated venv we can copy wholesale into the runtime image.
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Install dependencies first (better layer caching), then the package.
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --upgrade pip \
    && pip install . \
    # Presidio needs a spaCy model; the small one keeps the image lean.
    && python -m spacy download en_core_web_sm

# ----------------------------------------------------------------------------
# Stage 2 — runtime: slim, non-root, no build tools, no secrets
# ----------------------------------------------------------------------------
FROM python:3.12-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH"

# Non-root user.
RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin app

COPY --from=builder /opt/venv /opt/venv
COPY --chown=app:app src /app/src

WORKDIR /app
ENV PYTHONPATH=/app/src

USER app
EXPOSE 8003

# Healthcheck hits /health.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8003/health').status==200 else 1)" || exit 1

CMD ["uvicorn", "ipa.api.app:app", "--host", "0.0.0.0", "--port", "8003"]
