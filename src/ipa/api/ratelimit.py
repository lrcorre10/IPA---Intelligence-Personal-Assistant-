"""A small, dependency-free per-IP fixed-window rate limiter.

Kept in-process and intentionally simple — it protects the unauthenticated demo
``/chat`` endpoint from cost/DoS abuse (LLM10). For a real deployment you would
back this with Redis and add authentication; see SECURITY.md.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict


class RateLimiter:
    """Fixed-window counter keyed by client identifier (e.g. IP)."""

    def __init__(self, max_per_minute: int, *, window_seconds: float = 60.0) -> None:
        self.max_per_minute = max_per_minute
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._hits: dict[str, list[float]] = defaultdict(list)

    def allow(self, key: str, *, now: float | None = None) -> bool:
        """Return True if ``key`` is under its quota for the current window."""
        current = time.monotonic() if now is None else now
        cutoff = current - self.window_seconds
        with self._lock:
            timestamps = [t for t in self._hits[key] if t > cutoff]
            if len(timestamps) >= self.max_per_minute:
                self._hits[key] = timestamps
                return False
            timestamps.append(current)
            self._hits[key] = timestamps
            return True

    def reset(self) -> None:
        """Clear all counters (used by tests)."""
        with self._lock:
            self._hits.clear()
