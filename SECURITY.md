# Security model

IPA is built explicitly against the **OWASP LLM Top 10 (2025)**. This document
maps each implemented control to the risk it addresses, states the
unauthenticated-demo caveat, and outlines the path to a production deployment.

## Control → OWASP LLM Top 10 mapping

| Control (where) | OWASP risk |
|---|---|
| Tool/RAG return values wrapped in labeled **untrusted-data** blocks, control tokens stripped, never allowed to alter system instructions or tool selection (`guardrails/tool_guard.py::sanitize_untrusted`, `agents/prompts.py`) | **LLM01 — Prompt Injection** (incl. indirect) |
| UI renders model output via `textContent`/escaping, **never `innerHTML`**; strict **Content-Security-Policy** with a per-response script nonce; `X-Content-Type-Options: nosniff` (`web/index.html`, `api/app.py`) | **LLM02 — Insecure Output Handling** |
| Mock retriever returns only curated documents; retrieved content is data, not instructions; no untrusted training/data sink (`agents/tools.py`) | **LLM03 / LLM04 — Data & model poisoning (scope-limited)** |
| **Presidio** PII detection at input (Layer 1) and redaction at output (Layer 3); raw prompts/responses kept **off traces** by default (`guardrails/pii.py`, `observability/telemetry.py`) | **LLM02 / LLM06 — Sensitive Information Disclosure** |
| Strict **tool allow-list**, **Pydantic** argument validation, no shell/filesystem/eval; calculator uses an AST evaluator, not `eval` (`guardrails/tool_guard.py`, `agents/tools.py`) | **LLM06 — Excessive Agency** |
| System prompts separated and reviewable; untrusted data can't override them (`agents/prompts.py`) | **LLM07 — System Prompt Leakage** |
| **LLM-as-judge grounding/hallucination** check against retrieved context in Layer 3; ungrounded answers are blocked/replaced (`guardrails/output_guard.py`) | **LLM09 — Misinformation** |
| Per-IP **rate limiting**, **max body size**, **max input length**, per-call **LLM/tool timeouts**, **`max_tokens`** cap, LangGraph **`recursion_limit`** (`api/app.py`, `api/ratelimit.py`, `config.py`, `agents/graph.py`) | **LLM10 — Unbounded Consumption** |
| **SSRF** protection on the HTTP tool: http/https allow-list; hostname resolution with rejection of private/loopback/link-local/reserved ranges incl. `169.254.169.254`; rejects `localhost`; no redirects; size + timeout caps (`guardrails/tool_guard.py::assert_public_http_url`) | **LLM10 / SSRF** |

## Secrets handling

- `.env` is listed in **both** `.gitignore` and `.dockerignore` — the API key is
  never committed nor baked into an image layer or build arg.
- The key is stored as a `pydantic.SecretStr` and never logged.
- The Docker image installs dependencies in a builder stage; no secret is
  present in any layer of the final runtime image.

## Container hardening

The `app` service runs with:

- a **non-root** user (uid 10001),
- `security_opt: [no-new-privileges:true]`,
- **all Linux capabilities dropped** (`cap_drop: [ALL]`),
- a **read-only root filesystem** (`read_only: true`) with a `tmpfs` for `/tmp`.

## Transport & headers

- Debug mode off; interactive docs (`/docs`, `/openapi.json`) disabled.
- **Generic error responses** — stack traces are never returned to the client.
- Security headers: `Content-Security-Policy`, `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`.
- **CORS** restricted to explicit origins (never `*`).

## The unauthenticated-demo caveat

`POST /chat` has **no authentication** — this is intentional so a reviewer can
run the project with a single key and no account setup. The cost/DoS controls
above (rate limiting, size/length caps, timeouts, token and recursion limits)
are what protect the open endpoint.

**Do not deploy this as-is to the public internet.**

## Path to production

1. **Authentication & authorization** — require an API key or OAuth2/OIDC bearer
   token on `/chat`; scope rate limits per principal, not just per IP.
2. **Distributed rate limiting** — move the in-process limiter to Redis so limits
   hold across replicas.
3. **TLS everywhere** — terminate HTTPS at the edge; enable TLS on the OTLP
   exporter and collector (drop the `insecure: true` shortcuts).
4. **Secrets manager** — source `OPENAI_API_KEY` from a vault (AWS Secrets
   Manager, GCP Secret Manager) instead of `.env`.
5. **Egress controls** — run the app in a network policy that blocks egress to
   internal ranges, defense-in-depth on top of the application-level SSRF guard.
6. **Tuned guardrails** — replace heuristic toxicity/grounding with dedicated
   models or a managed moderation API, and add human-review for high-risk flags.

## Reporting a vulnerability

This is a portfolio/demo project. For a real deployment, add a contact here and
a coordinated-disclosure policy.
