"""Creates tasks, with rate limiting and retries on code 429."""

from __future__ import annotations

import time
from typing import Callable

from ..api import JobsClient
from ..errors import KieApiError
from ..models import (
    CreatedTask,
    CreateTaskRequest,
    GeminiOmniTaskRequest,
    GrokVideoTaskRequest,
    MiniMaxH3TaskRequest,
    Veo3TaskRequest,
)
from .rate_limiter import SlidingWindowRateLimiter

RATE_LIMITED_CODE = 429


class TaskSubmitter:
    """Sends ``createTask`` while respecting the rate limit.

    Because kie.ai does not retry rejected requests, a 429 is resent with
    exponential backoff. Other errors are passed through.
    """

    def __init__(
        self,
        jobs: JobsClient,
        rate_limiter: SlidingWindowRateLimiter,
        max_retries: int = 4,
        initial_backoff_seconds: float = 10.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._jobs = jobs
        self._limiter = rate_limiter
        self._max_retries = max_retries
        self._backoff = initial_backoff_seconds
        self._sleep = sleep

    def submit(
        self,
        request: CreateTaskRequest
        | Veo3TaskRequest
        | GeminiOmniTaskRequest
        | GrokVideoTaskRequest
        | MiniMaxH3TaskRequest,
    ) -> CreatedTask:
        attempt = 0
        while True:
            self._limiter.acquire()
            try:
                return self._jobs.create_task(request)
            except KieApiError as error:
                if error.code != RATE_LIMITED_CODE or attempt >= self._max_retries:
                    raise
                self._sleep(self._backoff * 2**attempt)
                attempt += 1
