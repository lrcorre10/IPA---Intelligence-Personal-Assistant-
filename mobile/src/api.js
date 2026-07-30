// Thin client for the IPA backend.

const trim = (base) => base.replace(/\/$/, '');

/**
 * POST /chat (non-streaming).
 *
 * We deliberately use the non-streaming endpoint: it returns the full guarded
 * payload including `blocked`, `route`, and per-layer `verdicts`, which the
 * streaming endpoint drops. The UI fakes a typewriter reveal locally, so we get
 * the streaming feel without losing the guardrail metadata.
 *
 * @returns {Promise<{answer:string, blocked:boolean, route:string|null, verdicts:object}>}
 */
export async function sendChat(baseUrl, message, { signal } = {}) {
  const res = await fetch(`${trim(baseUrl)}/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, stream: false }),
    signal,
  });

  if (res.status === 429) {
    throw new Error('Rate limit exceeded — slow down a moment and try again.');
  }
  if (!res.ok) {
    let detail = `Server error (${res.status}).`;
    try {
      const body = await res.json();
      if (body?.detail) detail = body.detail;
    } catch {}
    throw new Error(detail);
  }
  return res.json();
}

/** Pull the first blocking guardrail reason out of a verdicts map, if any. */
export function blockingReason(verdicts) {
  if (!verdicts) return null;
  const v = Object.values(verdicts).find((x) => x && x.allowed === false);
  return v?.reason ?? null;
}

/** GET /health — powers the connection indicator. */
export async function checkHealth(baseUrl, { signal } = {}) {
  const res = await fetch(`${trim(baseUrl)}/health`, { method: 'GET', signal });
  if (!res.ok) throw new Error('unhealthy');
  return res.json(); // { status, version, has_api_key }
}
