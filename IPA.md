# IPA — Intelligent Personal Assistant · Build Plan

> Planning document derived from [`IPA_claude_code_build_prompt.md`](IPA_claude_code_build_prompt.md).
> Goal: a **portfolio-grade** chatbot on a LangGraph multi-agent core, protected by three
> distinct guardrail layers, fully instrumented with OpenTelemetry, runnable via a single
> `docker compose up`. All code, comments, and docs in **English**.

## 1. Definition of Done (non-negotiable)

A stranger can, with **no other manual steps**:

1. `git clone` the repo.
2. `cp .env.example .env` and paste their `OPENAI_API_KEY`.
3. Run `docker compose up`.
4. Chat at `http://localhost:8000` and inspect traces in Jaeger at `http://localhost:16686`.

A single chat request must produce a Jaeger trace with `invoke_agent → chat → execute_tool`
spans carrying guardrail-verdict attributes. `make lint`, `make typecheck`, `make test` all pass.

## 2. Tech Stack (pin current stable versions in `pyproject.toml`)

| Area | Choice |
|------|--------|
| Language | Python 3.12 |
| Agent core | LangGraph + LangChain (OpenAI provider) |
| API | FastAPI + Uvicorn, Pydantic v2, pydantic-settings |
| Telemetry | OpenTelemetry SDK + OTLP exporter, OpenLLMetry (`traceloop-sdk`) |
| PII | Microsoft Presidio (analyzer + anonymizer) |
| Quality | pytest, ruff, mypy, pre-commit |
| Runtime | Docker + docker-compose |
| UI | Single static HTML page + vanilla JS (no build step), served by FastAPI |

## 3. Architecture

```
Client
  → FastAPI /chat
    → Layer 1  (input guard, pre-graph)
      → LangGraph  (supervisor + agents; Layer 2 wraps every tool call)
    → Layer 3  (output guard, post-graph)
  → Response
```

OpenTelemetry instruments every stage → OTEL Collector → Jaeger.

### Target repository layout

```
src/ipa/
  config.py                  # pydantic-settings; only OPENAI_API_KEY required
  agents/
    state.py                 # typed State (messages, route, tool results, verdicts)
    graph.py                 # StateGraph, supervisor, conditional edges
    nodes.py                 # supervisor + research/tools/general nodes
    tools.py                 # safe calculator + one SSRF-safe HTTP tool
    prompts.py
  guardrails/
    input_guard.py           # Layer 1
    tool_guard.py            # Layer 2
    output_guard.py          # Layer 3
    policies.py              # declarative: blocked topics, tool allow-list, thresholds
    pii.py                   # Presidio wrapper
  observability/telemetry.py # OTel + OpenLLMetry init
  api/
    app.py                   # FastAPI app, security headers, CORS, error handling
    schemas.py               # request/response models
    ratelimit.py             # per-IP rate limiting
  web/index.html             # static chat UI
otel/otel-collector-config.yaml
tests/  evals/
```

## 4. Workstreams & Tasks

### WS1 — Config & Scaffolding
- [ ] `pyproject.toml` with pinned deps; ruff + mypy config.
- [ ] `config.py`: all settings via env; only `OPENAI_API_KEY` required, everything else defaulted.
- [ ] `.env.example`: key (blank), OTLP endpoint, model name, guardrail thresholds — working defaults.
- [ ] `.gitignore` **and** `.dockerignore` both exclude `.env`.

### WS2 — LangGraph Core (`agents/`)
- [ ] Typed `State`: messages, chosen route, scratch tool results, guardrail verdicts.
- [ ] **Supervisor** node routing each turn to one of: `research` (mock/simple retriever),
      `tools` (calculator + example HTTP tool), `general` (open-domain chat).
- [ ] Compile with `StateGraph`, conditional edges from supervisor, clean entry/exit.
- [ ] Stream tokens where possible; enforce `recursion_limit`.

### WS3 — Guardrail Layers (`guardrails/`) — must be *genuinely different*
- [ ] **Layer 1 `input_guard.py`** (pre-graph): length check, Presidio PII detection,
      heuristic + lightweight LLM injection/jailbreak check, on-topic/scope check.
      On block → safe canned response + OTel event; agents never called.
- [ ] **Layer 2 `tool_guard.py`** (in-graph): validate args against tool Pydantic schema;
      enforce tool allow-list. HTTP tool SSRF protection (see WS6). Treat tool **return
      values as untrusted** (LLM01). Emit `execute_tool` span with verdict.
- [ ] **Layer 3 `output_guard.py`** (post-graph): PII redaction, toxicity check,
      LLM-as-judge grounding/hallucination check vs retrieved context, output-format
      validation. May rewrite/replace the answer.
- [ ] `policies.py`: central declarative config (blocked topics, allow-listed tools, thresholds).

### WS4 — Observability (`observability/telemetry.py`)
- [ ] Init OTel tracing + metrics, OTLP exporter via `OTEL_EXPORTER_OTLP_ENDPOINT`.
- [ ] Init OpenLLMetry → GenAI spans (`gen_ai.request.model`, `gen_ai.usage.*_tokens`,
      `gen_ai.response.finish_reasons`); set `OTEL_SEMCONV_STABILITY_OPT_IN=gen_ai_latest_experimental`.
- [ ] Span tree: top-level `invoke_agent` → child `chat` (LLM) → `execute_tool` (tools).
- [ ] Custom span attributes for each guardrail verdict.
- [ ] Auto-instrument FastAPI.
- [ ] **Trace privacy**: no raw prompts/responses by default; content capture opt-in via env
      flag, and only records content already passed through Layer 3 redaction.

### WS5 — API & UI (`api/`, `web/`)
- [ ] `POST /chat` (message + optional session id; SSE streaming) and `GET /health`.
- [ ] `GET /` serves `web/index.html` (plain HTML + vanilla JS).
- [ ] UI renders model output as **text** (`textContent`/escape, never `innerHTML`); strict CSP header.
- [ ] Enforce: max body size, max input length, per-IP rate limiting, timeout on every
      LLM/tool call, LangGraph `recursion_limit`, `max_tokens` cap.
- [ ] Debug off; generic errors (no stack traces); `X-Content-Type-Options: nosniff`, CSP,
      restrictive CORS (explicit origins, not `*`).
- [ ] Pydantic request/response schemas in `schemas.py`.

### WS6 — Security (OWASP LLM Top 10) — the threat model
- [ ] **Secrets**: `.env` git/docker-ignored; never log the key; no secrets in image layers/build args.
- [ ] **LLM02 (insecure output handling)**: `textContent`/escaping + strict CSP.
- [ ] **LLM01 (indirect prompt injection)**: wrap tool/retrieved content in delimited, labeled
      blocks; strip/escape control tokens; content can never alter system instructions/tool selection.
- [ ] **SSRF & tool sandboxing**: `http`/`https` scheme allow-list; resolve hostname and reject
      private/loopback/link-local ranges (RFC 1918, `127.0.0.0/8`, `::1`, `169.254.0.0/16` incl.
      metadata IP `169.254.169.254`); reject `localhost`; no redirects; cap response size + timeout.
      All tools under strict allow-list — no shell/fs/arbitrary code.
- [ ] **LLM10 (unbounded consumption / cost-DoS)**: per-IP rate limit, body-size cap, input-length
      cap, timeouts, `max_tokens`, `recursion_limit`. Demo `/chat` is unauth **by design** — document
      the path to API-key/OAuth auth for production.
- [ ] **Transport & headers**: debug off, generic errors, nosniff, CSP, restrictive CORS.
- [ ] **Container**: non-root, `no-new-privileges:true`, drop Linux caps, read-only rootfs where feasible.
- [ ] `SECURITY.md`: table mapping every control → OWASP LLM Top 10 item; unauth-demo caveat;
      production-hardening path.

### WS7 — Infra & DX
- [ ] `Dockerfile`: multi-stage, non-root user, slim final image, no secrets in layers.
- [ ] `docker-compose.yml`: services `app`, `otel-collector` (`otel/otel-collector-config.yaml`),
      `jaeger` (all-in-one, UI on 16686). App depends on collector; collector → Jaeger.
      Harden app: `no-new-privileges`, dropped caps, read-only rootfs where feasible.
- [ ] `Makefile`: `up`, `down`, `test`, `lint`, `fmt`, `typecheck`.
- [ ] `.pre-commit-config.yaml`: ruff (lint+format) + mypy.
- [ ] `.github/workflows/ci.yml`: install → ruff → mypy → pytest on push/PR.

### WS8 — Tests (`tests/`)
- [ ] `test_guardrails.py`: each layer blocks/passes correctly (injection blocked, PII redacted,
      ungrounded answer flagged, disallowed tool rejected).
- [ ] `test_security.py`: SSRF to private/metadata IPs rejected; malicious tool return values don't
      override behavior; oversized/over-length requests refused.
- [ ] `test_agents.py`: supervisor routes representative prompts correctly; **mock the LLM** (no key needed).
- [ ] `test_api.py`: `/health` → 200; `/chat` → guarded response.

### WS9 — Evals (`evals/`)
- [ ] `eval_dataset.jsonl`: ~15 labeled cases (safe, injection, PII, off-topic, tool-requiring,
      hallucination-prone).
- [ ] `run_eval.py`: runs dataset through pipeline, prints pass rates per guardrail. Dependency-light.

### WS10 — README & Final Checks
- [ ] `README.md`: one-line pitch; architecture diagram description (3-layer pipeline + OTel);
      exact Quickstart; per-layer guardrail notes; OTel GenAI semconv note; Security section
      linking `SECURITY.md` + named OWASP items; how to run tests/evals; project tree; badges
      (CI, Python version, license). Skimmable in 60 seconds.
- [ ] MIT `LICENSE`.
- [ ] Final verification (see §6).

## 5. Suggested Build Order

1. WS1 scaffolding → 2. WS2 agent core → 3. WS3 guardrails → 4. WS4 telemetry →
5. WS5 API/UI → 6. WS6 security hardening → 7. WS7 infra → 8. WS8 tests + WS9 evals →
9. WS10 README + final checks.

Rationale: each layer builds on a runnable core; security and infra harden a working app;
tests/evals lock behavior; README ships last against the finished system.

## 6. Acceptance Checklist (run before "done")

- [ ] `docker compose up` works end-to-end with only the OpenAI key set.
- [ ] A chat request yields a Jaeger trace: `invoke_agent → chat → execute_tool` + verdict attributes.
- [ ] `make lint`, `make typecheck`, `make test` pass.
- [ ] SSRF attempt to `169.254.169.254` is blocked.
- [ ] Model output is not rendered as HTML.
- [ ] Rate limiting / size caps reject abusive requests.
- [ ] `LICENSE` (MIT), `SECURITY.md` (OWASP mapping), and `.gitignore`/`.dockerignore` (with `.env`) present.

## 7. Key Risks & Watch-outs

- **Presidio footprint**: pulls spaCy models — pre-download in the Docker build so `compose up`
  needs no manual model fetch.
- **OpenLLMetry semconv churn**: GenAI conventions are experimental in 2026 — the
  `OTEL_SEMCONV_STABILITY_OPT_IN` flag is required for stable attribute names.
- **PII leaking into traces**: content capture must default OFF and only ever record
  post-Layer-3 content.
- **SSRF completeness**: resolve the hostname and check the *resolved IP* (not just the string)
  against all blocked ranges; disable redirect following so a 302 can't bypass the check.
- **Tests must not need a real key**: mock the LLM everywhere in the unit suite.
