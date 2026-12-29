"""Response data models for task creation and task queries."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .enums import TaskState


@dataclass(frozen=True)
class CreatedTask:
    """Response of ``createTask``: just the task ID."""

    task_id: str


@dataclass(frozen=True)
class TaskDetail:
    """Response of ``GET /api/v1/jobs/recordInfo``.

    Attributes:
        task_id: ID of the task.
        model: Model used.
        state: Current state.
        result_urls: URLs of the generated images (only on ``SUCCESS``).
            kie.ai keeps them for 14 days.
        fail_code: Error code (only on ``FAIL``).
        fail_message: Error message (only on ``FAIL``).
        credits_consumed: Credits consumed.
        cost_time_seconds: Processing time in seconds.
        created_at: Creation time.
        completed_at: Completion time.
    """

    task_id: str
    model: str
    state: TaskState
    result_urls: tuple[str, ...] = ()
    fail_code: str | None = None
    fail_message: str | None = None
    credits_consumed: float | None = None
    cost_time_seconds: int | None = None
    created_at: datetime | None = None
    completed_at: datetime | None = None
