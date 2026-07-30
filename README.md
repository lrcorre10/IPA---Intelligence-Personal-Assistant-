# IPA — Intelligent Personal Assistant

[![CI](https://github.com/your-username/ipa/actions/workflows/ci.yml/badge.svg)](https://github.com/your-username/ipa/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12-blue)
![License](https://img.shields.io/badge/license-MIT-green)

> A production-shaped chatbot: a **LangGraph multi-agent core**, wrapped in **three distinct guardrail layers**, instrumented end-to-end with **OpenTelemetry**, and runnable with a single `docker compose up`.

Clone it, add one API key, and you get a working chat UI **and** a Jaeger trace
explorer — no other manual steps.

---

## Architecture

```
Client
  │  POST /chat
  ▼
┌─────────────────────────── FastAPI ───────────────────────────┐
│  Layer 1 — input guard   (length · PII · injection · scope)    │
│        │ (allowed + sanitized prompt)                          │
│        ▼                                                       │
│  LangGraph                                                     │
│    supervisor ──► research | tools | general                  │
│                     │ Layer 2 wraps every tool call            │
│                     │ (allow-list · arg-schema · SSRF ·        │
│                     │  untrusted-output handling)              │
│        ▼                                                       │
│  Layer 3 — output guard  (PII · toxicity · grounding · format) │
└────────────────────────────┬──────────────────────────────────┘
                             ▼
                      guarded answer
```

Every stage emits OpenTelemetry spans (`invoke_agent` → `chat` → `execute_tool`)
with **guardrail-verdict attributes**, exported to an **OTel Collector → Jaeger**.

## Quickstart

```bash
git clone <this-repo> && cd ipa
cp .env.example .env
# edit .env and paste your OPENAI_API_KEY
docker compose up --build
```

Then open:

- **Chat UI** → http://localhost:8003
- **Traces (Jaeger)** → http://localhost:16686  (search the `ipa` service)

That's the whole setup. `OPENAI_API_KEY` is the only value you must provide;
everything else has working defaults.

## The three guardrail layers

| Layer | File | Runs | Does |
|-------|------|------|------|
| **1 — Input** | `guardrails/input_guard.py` | before the graph | length cap, **Presidio PII** redaction, heuristic + optional LLM **prompt-injection** check, on-topic/scope check. On block: a safe canned reply + an OTEL event — the agents are never called. |
| **2 — Tool** | `guardrails/tool_guard.py` | inside the graph | wraps **every** tool call: allow-list, **Pydantic arg validation**, **SSRF** protection on the HTTP tool, and treats tool return values as **untrusted data** (LLM01). Emits an `execute_tool` span with the verdict. |
| **3 — Output** | `guardrails/output_guard.py` | after the graph | **PII redaction**, toxicity check, **LLM-as-judge grounding/hallucination** check against retrieved context, output-format validation. May rewrite or replace the answer. |

The policy itself (blocked topics, allow-listed tools, thresholds, PII entities)
lives in one declarative place: `guardrails/policies.py`.

## Observability

- OpenTelemetry tracing/metrics with an OTLP exporter (`OTEL_EXPORTER_OTLP_ENDPOINT`).
- **OpenLLMetry** (`traceloop-sdk`) auto-instruments LLM calls so they emit
  **GenAI semantic-convention** spans: `gen_ai.request.model`,
  `gen_ai.usage.input_tokens` / `output_tokens`, `gen_ai.response.finish_reasons`.
  These conventions are still experimental in 2026, so we set
  `OTEL_SEMCONV_STABILITY_OPT_IN=gen_ai_latest_experimental`.
- Each guardrail verdict is attached as span attributes
  (`guardrail.<layer>.allowed`, `.reason`, `.categories`) so you can see *why* a
  request was blocked directly in the trace.
- **Trace privacy:** raw prompts/responses are **not** captured on spans by
  default. Content capture is opt-in via `IPA_TRACE_CAPTURE_CONTENT` and, when
  on, only records content that has passed Layer-3 redaction.

## Security

Built explicitly against the **OWASP LLM Top 10**. See **[SECURITY.md](SECURITY.md)**
for the full control→risk mapping. Highlights:

- **LLM01 Prompt Injection** — tool/RAG output is wrapped as labeled untrusted
  data, control tokens stripped; it can never alter system instructions.
- **LLM02 Insecure Output Handling** — the UI renders model text with
  `textContent` (never `innerHTML`) and the app sends a strict CSP with a
  per-response script nonce.
- **SSRF / tool sandboxing** — the HTTP tool enforces an http/https allow-list,
  resolves hostnames and blocks private/loopback/link-local ranges (incl. the
  cloud metadata IP `169.254.169.254`), rejects `localhost`, follows no
  redirects, and caps size + timeout.
- **LLM10 Unbounded Consumption** — per-IP rate limiting, max body size, max
  input length, per-call LLM/tool timeouts, `max_tokens` cap, and the LangGraph
  `recursion_limit`.

The demo `/chat` is **unauthenticated by design** — the limits above are what
protect it. SECURITY.md outlines how to add auth for production.

## Run the tests and evals

```bash
make install      # pip install -e ".[dev]"
make test         # pytest — runs fully offline (no API key needed)
make lint         # ruff
make typecheck    # mypy
make eval         # python evals/run_eval.py — guardrail pass rates per category
```

The test suite avoids the LLM and runs offline (`IPA_USE_LLM_JUDGE=false`),
so CI needs no secrets.

## Project structure

```
.
├── src/ipa/
│   ├── api/              # FastAPI app, schemas, rate limiter
│   ├── agents/           # LangGraph: state, supervisor, nodes, tools, graph
│   ├── guardrails/       # Layers 1–3, policies, PII, shared types
│   ├── observability/    # OpenTelemetry + OpenLLMetry bootstrap
│   ├── web/index.html    # single-file static chat UI (no build step)
│   ├── config.py         # pydantic-settings
│   ├── llm.py            # chat-model factory (caps + mockable)
│   └── pipeline.py       # Layer 1 → graph → Layer 3 orchestration
├── tests/                # guardrails, security, agents, api
├── evals/                # labeled dataset + run_eval.py
├── otel/                 # collector config
├── Dockerfile            # multi-stage, non-root, slim
├── docker-compose.yml    # app + otel-collector + jaeger
└── SECURITY.md           # OWASP LLM Top 10 mapping
```

## License

MIT — see [LICENSE](LICENSE).
