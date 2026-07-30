# Claude Code build prompt — IPA (Intelligent Personal Assistant)

Paste everything below into Claude Code (in an empty directory) as a single message. Use current stable versions of all libraries and pin them in `pyproject.toml`.

---

You are scaffolding a **portfolio-grade** repository called **IPA — Intelligent Personal Assistant**: a chatbot built on a LangGraph multi-agent core, protected by three distinct guardrail layers, fully instrumented with OpenTelemetry, and runnable with a single `docker compose up`. Everything (code, comments, README, commit messages) must be in **English**.

The non-negotiable success criterion: a stranger can `git clone`, copy `.env.example` to `.env`, paste their `OPENAI_API_KEY`, run `docker compose up`, and have a working chatbot plus a Jaeger trace UI — with **no other manual steps**.

## Tech stack (use current stable versions, pin them)

- Python 3.12  
- LangGraph \+ LangChain (OpenAI provider)  
- FastAPI \+ Uvicorn, Pydantic v2, pydantic-settings  
- OpenTelemetry SDK \+ OTLP exporter, plus OpenLLMetry (`traceloop-sdk`) for automatic GenAI span instrumentation  
- Microsoft Presidio (analyzer \+ anonymizer) for PII detection/redaction  
- pytest, ruff, mypy, pre-commit  
- Docker \+ docker-compose  
- No separate UI framework: a minimal static chat page (HTML \+ vanilla JS, no build step) is served directly by FastAPI

## Architecture to implement

Request flow: `Client → FastAPI /chat → Layer 1 (input guard) → LangGraph (supervisor + agents, Layer 2 wraps tool calls) → Layer 3 (output guard) → Response`. OpenTelemetry instruments every stage and exports to an OTEL Collector → Jaeger.

### LangGraph core (`src/ipa/agents/`)

- A typed `State` (TypedDict / Pydantic) holding messages, the chosen route, scratch tool results, and guardrail verdicts.  
- A **supervisor** node that routes each turn to one specialized agent: `research` (web/RAG-style lookup with a mock or simple retriever), `tools` (a safe calculator \+ one example HTTP tool), and `general` (open-domain chat). Keep tools minimal but real.  
- Compile the graph with `StateGraph`, conditional edges from the supervisor, and a clean entry/exit. Stream tokens where possible.

### Three guardrail layers (`src/ipa/guardrails/`) — make them genuinely different

- **Layer 1 — `input_guard.py` (pre-graph):** length check, PII detection (Presidio), heuristic \+ lightweight LLM prompt-injection/jailbreak check, and an on-topic/scope check. On block, short-circuit with a safe canned response and an OTEL event — never call the agents.  
- **Layer 2 — `tool_guard.py` (in-graph):** a wrapper applied to every tool invocation that validates arguments against the tool's Pydantic schema and enforces a tool allow-list. The HTTP tool must apply concrete SSRF protection: allow only `http`/`https` schemes; resolve the hostname and reject private, loopback, and link-local ranges (RFC 1918, `127.0.0.0/8`, `::1`, `169.254.0.0/16`, including the cloud metadata IP `169.254.169.254`); reject `localhost`; disable redirect-following; and cap response size and timeout. It must also treat the tool's *return value* as untrusted (see Security requirements). Emits an `execute_tool` span with the verdict.  
- **Layer 3 — `output_guard.py` (post-graph):** PII redaction on the final answer, toxicity check, an LLM-as-judge **grounding/hallucination** check against retrieved context, and output-format validation. May rewrite or replace the answer.  
- `policies.py`: central, declarative config (blocked topics, allow-listed tools, thresholds) so reviewers see the policy in one place.

### Observability (`src/ipa/observability/telemetry.py`)

- Initialize OpenTelemetry tracing \+ metrics with an OTLP exporter pointed at the collector via `OTEL_EXPORTER_OTLP_ENDPOINT`.  
- Initialize OpenLLMetry so LLM calls emit GenAI semantic-convention spans (`gen_ai.request.model`, `gen_ai.usage.input_tokens`/`output_tokens`, `gen_ai.response.finish_reasons`). Set `OTEL_SEMCONV_STABILITY_OPT_IN=gen_ai_latest_experimental` since these conventions are still experimental in 2026\.  
- Wrap the request with a top-level `invoke_agent` span; agent LLM calls produce child `chat` spans; tools produce `execute_tool` spans. Add custom span attributes for each guardrail verdict so a reviewer can see *why* a request was blocked directly in the trace.  
- Instrument FastAPI automatically.  
- Do **not** capture raw prompts/responses on spans by default — OpenLLMetry content capture must be opt-in via an env flag (default off) and, when on, only record content that has already passed Layer 3 redaction. This keeps PII out of traces.

### API \+ UI (`src/ipa/api/`, `src/ipa/web/`)

- `POST /chat` (accepts a message \+ optional session id, returns the guarded answer; support SSE streaming) and `GET /health`.  
- `GET /` serves a single-file static chat page (`src/ipa/web/index.html`, plain HTML \+ vanilla JS, no build step) that calls `/chat` and streams the reply. Mount it via `StaticFiles` or return it with `HTMLResponse`.  
- The UI must render model output as **text, not HTML** (use `textContent` / escape it, never `innerHTML` on model output) and the app must send a strict `Content-Security-Policy` header — LLM output is untrusted (OWASP LLM02).  
- The API must enforce: a max request body size, a max input message length, per-IP rate limiting, a timeout on every LLM and tool call, and the LangGraph `recursion_limit` to bound tool-call loops. These protect against cost/DoS abuse since `/chat` has no auth in the demo.  
- Disable debug mode and never leak stack traces to the client (generic error responses). Send security headers (`X-Content-Type-Options: nosniff`, CSP) and use a restrictive CORS policy (explicit origins, not `*`).  
- Pydantic request/response schemas in `schemas.py`.

## Infrastructure & DX

- `config.py`: all settings via `pydantic-settings`, read from env. Only `OPENAI_API_KEY` is required from the user; everything else has sane defaults.  
- `.env.example`: `OPENAI_API_KEY=`, the OTLP endpoint, model name, and guardrail thresholds — all with working defaults except the key. **`.env` must be listed in both `.gitignore` and `.dockerignore`** — never commit or bake the API key into an image.  
- `Dockerfile`: multi-stage, non-root user, slim final image, no secrets in layers.  
- `docker-compose.yml`: three services — `app` (the API, which also serves the chat UI at `/`), `otel-collector` (config in `otel/otel-collector-config.yaml`), and `jaeger` (all-in-one, UI on 16686). App depends on the collector; collector exports traces to Jaeger. Harden the app service: `security_opt: [no-new-privileges:true]`, drop Linux capabilities, and read-only root filesystem where feasible.  
- `Makefile`: `make up`, `make down`, `make test`, `make lint`, `make fmt`, `make typecheck`.  
- `.pre-commit-config.yaml`: ruff (lint+format) and mypy.  
- `.github/workflows/ci.yml`: install, ruff, mypy, pytest on push/PR.

## Security requirements (mandatory — this is the threat model)

Build the project explicitly against the **OWASP LLM Top 10**. Implement *and* document each control below.

- **Secrets:** `.env` listed in `.gitignore` and `.dockerignore`; never log the API key; no secrets in image layers, build args, or commits.  
- **Untrusted model output (LLM02 — insecure output handling):** the UI renders model text via `textContent` / escaping, never `innerHTML`; the app sends a strict `Content-Security-Policy`. Treat anything the model emits as untrusted.  
- **Indirect prompt injection (LLM01):** treat tool return values and any retrieved/RAG content as **data, not instructions**. Before passing them back to the model, wrap them in clearly delimited, labeled blocks, strip/escape control tokens, and ensure retrieved content can never alter system instructions or tool selection.  
- **SSRF & tool sandboxing:** the HTTP tool enforces an `http`/`https` scheme allow-list; resolves hostnames and blocks private, loopback, and link-local ranges including the cloud metadata IP `169.254.169.254`; rejects `localhost`; follows no redirects; caps response size and timeout. All tools run under a strict allow-list — no shell, no filesystem access, no arbitrary code execution.  
- **Unbounded consumption / cost-DoS (LLM10):** per-IP rate limiting, max request-body size, max input-message length, timeouts on every LLM and tool call, an enforced `max_tokens` cap, and the LangGraph `recursion_limit`. The demo `/chat` is unauthenticated **by design** — these limits are what protect it; document how you would add auth (API key / OAuth) for production.  
- **Trace privacy:** no raw prompts/responses on spans by default; content capture is opt-in via env flag and only records content that has passed Layer 3 redaction.  
- **Transport & headers:** debug off, generic error responses (never leak stack traces), `X-Content-Type-Options: nosniff`, CSP, and restrictive CORS (explicit origins, not `*`).  
- **Container:** non-root user, `no-new-privileges:true`, dropped Linux capabilities, read-only root filesystem where feasible.  
- **`SECURITY.md`:** ship a `SECURITY.md` that maps every control above to the relevant OWASP LLM Top 10 item in a short table, states the unauthenticated-demo caveat, and outlines the path to a production-hardened deployment. This turns "I added guardrails" into "I have a threat model."

## Tests (`tests/`)

- `test_guardrails.py`: each layer blocks what it should and passes what it should (injection string blocked, PII redacted, ungrounded answer flagged, disallowed tool rejected).  
- `test_security.py`: SSRF attempts to private/metadata IPs are rejected; tool return values containing injection text don't override behavior; oversized/over-length requests are refused.  
- `test_agents.py`: supervisor routes representative prompts to the right agent; mock the LLM so tests run without an API key.  
- `test_api.py`: `/health` returns 200; `/chat` returns a guarded response.

## Evaluation (`evals/`)

- `eval_dataset.jsonl`: \~15 labeled cases (safe, injection attempt, PII, off-topic, tool-requiring, hallucination-prone).  
- A small `evals/run_eval.py` that runs the dataset through the pipeline and prints pass rates per guardrail. Keep it dependency-light.

## README.md (this sells the project)

Write a crisp README with: a one-line pitch, an architecture diagram description (the three-layer pipeline \+ OTel), a **Quickstart** that is exactly `clone → cp .env.example .env → add OPENAI_API_KEY → docker compose up → open the chat UI at localhost:8000 and the traces in Jaeger at localhost:16686`, a short section on each guardrail layer, a note on the OTel GenAI semantic conventions used, a **Security** section linking to `SECURITY.md` and naming the OWASP LLM Top 10 items addressed, how to run tests and evals, and a project-structure tree. Add badges (CI, Python version, license). Keep it skimmable — a reviewer should grasp the whole design in 60 seconds.

## Final checks before you finish

- Confirm `docker compose up` works end-to-end with only the OpenAI key set.  
- Confirm a chat request produces a trace in Jaeger with `invoke_agent` → `chat` → `execute_tool` spans and guardrail-verdict attributes.  
- Run `make lint`, `make typecheck`, `make test` and make sure they pass.  
- Confirm the security controls work: an SSRF attempt to `169.254.169.254` is blocked, model output is not rendered as HTML, and rate limiting/size caps reject abusive requests.  
- Add an MIT `LICENSE`, a `SECURITY.md` (OWASP LLM Top 10 mapping), and a sensible `.gitignore` / `.dockerignore` with `.env` excluded.

Build the full repository now, file by file, and end with a summary of how to run it.  
