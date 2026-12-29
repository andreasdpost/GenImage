"""Client-side rate limiting (sliding window)."""

from __future__ import annotations

import time
from collections import deque
from typing import Callable

# kie.ai default limit: 20 new tasks per 10 seconds. Rejected requests
# (HTTP/code 429) are *not* queued.
DEFAULT_MAX_REQUESTS = 20
DEFAULT_WINDOW_SECONDS = 10.0


class SlidingWindowRateLimiter:
    """Lets at most ``max_requests`` calls through per ``window_seconds``.

    ``acquire()`` blocks until a slot in the window becomes free again.
    """

    def __init__(
        self,
        max_requests: int = DEFAULT_MAX_REQUESTS,
        window_seconds: float = DEFAULT_WINDOW_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_requests < 1:
            raise ValueError("max_requests must be >= 1")
        self._max = max_requests
        self._window = window_seconds
        self._clock = clock
        self._sleep = sleep
        self._timestamps: deque[float] = deque()

    def acquire(self) -> None:
        while True:
            now = self._clock()
            while self._timestamps and now - self._timestamps[0] >= self._window:
                self._timestamps.popleft()
            if len(self._timestamps) < self._max:
                self._timestamps.append(now)
                return
            self._sleep(self._timestamps[0] + self._window - now)
