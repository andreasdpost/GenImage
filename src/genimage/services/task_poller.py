"""Polls until a task reaches a final state."""

from __future__ import annotations

import time
from typing import Callable

from ..api import JobsClient
from ..errors import TaskFailedError, TaskTimeoutError
from ..models import TaskDetail, TaskState


class TaskPoller:
    """Queries ``recordInfo`` at fixed intervals.

    For production server setups kie.ai recommends ``callBackUrl`` instead;
    for a local script, polling is the simpler choice.
    """

    def __init__(
        self,
        jobs_client: JobsClient,
        interval_seconds: float = 5.0,
        timeout_seconds: float = 600.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._jobs = jobs_client
        self._interval = interval_seconds
        self._timeout = timeout_seconds
        self._sleep = sleep
        self._clock = clock

    def wait_for_success(self, task_id: str) -> TaskDetail:
        """Blocks until ``SUCCESS``.

        Raises:
            TaskFailedError: The task ended with ``FAIL``.
            TaskTimeoutError: Not finished after ``timeout_seconds``.
        """
        deadline = self._clock() + self._timeout
        while True:
            detail = self._jobs.get_task(task_id)
            if detail.state is TaskState.SUCCESS:
                return detail
            if detail.state is TaskState.FAIL:
                raise TaskFailedError(task_id, detail.fail_code, detail.fail_message)
            if self._clock() >= deadline:
                raise TaskTimeoutError(f"Task {task_id} not finished after {self._timeout}s")
            self._sleep(self._interval)
