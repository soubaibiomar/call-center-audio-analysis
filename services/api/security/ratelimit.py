"""Per-person and per-address request limits (STEP_38).

A sliding window of one minute, kept in this process's memory. Several API processes would
each keep their own window, so the real limit is the configured value times the number of
processes; a shared store (Redis) is needed before running more than one.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock

WINDOW_SECONDS = 60.0


@dataclass(frozen=True)
class RateLimits:
    reads_per_minute: int = 600
    writes_per_minute: int = 120
    auth_failures_per_minute: int = 30

    def __post_init__(self) -> None:
        for value in (self.reads_per_minute, self.writes_per_minute, self.auth_failures_per_minute):
            if not 1 <= value <= 100_000:
                raise ValueError("Rate limits must be between 1 and 100000 per minute")


class SlidingWindow:
    """Counts events per key over the last minute. Thread-safe."""

    def __init__(self, clock: Callable[[], float] = time.monotonic, max_keys: int = 50_000):
        self.clock, self.max_keys = clock, max_keys
        self.events: dict[str, deque[float]] = {}
        self.lock = Lock()

    def _recent(self, key: str, now: float) -> deque[float]:
        events = self.events.setdefault(key, deque())
        while events and events[0] <= now - WINDOW_SECONDS:
            events.popleft()
        return events

    def retry_after(self, key: str, limit: int) -> int:
        """Seconds to wait before the next event is allowed; 0 when allowed now."""
        with self.lock:
            now = self.clock()
            events = self._recent(key, now)
            if len(events) < limit:
                return 0
            return max(1, int(events[0] + WINDOW_SECONDS - now) + 1)

    def hit(self, key: str, limit: int) -> int:
        """Record one event if allowed. Returns 0 when recorded, else seconds to wait."""
        with self.lock:
            now = self.clock()
            if len(self.events) >= self.max_keys and key not in self.events:
                # Bounded memory: drop keys with no recent event first.
                for stale in [
                    k for k, v in self.events.items() if not v or v[-1] <= now - WINDOW_SECONDS
                ]:
                    del self.events[stale]
                if len(self.events) >= self.max_keys:
                    return int(WINDOW_SECONDS)
            events = self._recent(key, now)
            if len(events) >= limit:
                return max(1, int(events[0] + WINDOW_SECONDS - now) + 1)
            events.append(now)
            return 0


class Limiter:
    """Applies the three limits. Keys never contain a token, only ids and addresses."""

    WRITES = frozenset({"POST", "PUT", "PATCH", "DELETE"})

    def __init__(self, limits: RateLimits, clock: Callable[[], float] = time.monotonic) -> None:
        self.limits = limits
        self.requests = SlidingWindow(clock)
        self.failures = SlidingWindow(clock)

    def blocked_address(self, address: str) -> int:
        return self.failures.retry_after(f"ip:{address}", self.limits.auth_failures_per_minute)

    def failed_auth(self, address: str) -> None:
        self.failures.hit(f"ip:{address}", self.limits.auth_failures_per_minute)

    def request(self, tenant: str, user: str, method: str) -> int:
        write = method.upper() in self.WRITES
        limit = self.limits.writes_per_minute if write else self.limits.reads_per_minute
        return self.requests.hit(f"{'w' if write else 'r'}:{tenant}:{user}", limit)
