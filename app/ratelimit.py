"""In-memory sliding-window rate limiter for guest password/token attempts."""
import time
from collections import defaultdict


class RateLimiter:
    def __init__(self, max_attempts: int, window_s: float, now=time.monotonic):
        self.max_attempts = max_attempts
        self.window_s = window_s
        self._now = now
        self._hits: dict[str, list[float]] = defaultdict(list)

    def check(self, key: str) -> bool:
        """Record an attempt. Return True if allowed, False if over the limit."""
        t = self._now()
        cutoff = t - self.window_s
        hits = [h for h in self._hits[key] if h > cutoff]
        if len(hits) >= self.max_attempts:
            self._hits[key] = hits
            return False
        hits.append(t)
        self._hits[key] = hits
        return True

    def reset(self, key: str) -> None:
        self._hits.pop(key, None)
