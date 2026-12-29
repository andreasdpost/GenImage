"""Client for the market jobs API (``/api/v1/jobs``)."""

from __future__ import annotations

from ..models import (
    CreatedTask,
    CreateTaskRequest,
    GeminiOmniTaskRequest,
    GrokVideoTaskRequest,
    MiniMaxH3TaskRequest,
    TaskDetail,
    Veo3TaskRequest,
)
from . import mappers
from .transport import HttpTransport


class JobsClient:
    """Creates tasks and queries their status.

    Uses the same endpoints for Nano Banana Pro, Veo 3.1 and Gemini Omni.
    """

    CREATE_TASK_PATH = "/api/v1/jobs/createTask"
    RECORD_INFO_PATH = "/api/v1/jobs/recordInfo"

    def __init__(self, transport: HttpTransport) -> None:
        self._transport = transport

    def create_task(
        self,
        request: CreateTaskRequest
        | Veo3TaskRequest
        | GeminiOmniTaskRequest
        | GrokVideoTaskRequest
        | MiniMaxH3TaskRequest,
    ) -> CreatedTask:
        data = self._transport.post_json(
            self.CREATE_TASK_PATH, mappers.create_task_request_to_json(request)
        )
        return mappers.created_task_from_json(data)

    def get_task(self, task_id: str) -> TaskDetail:
        data = self._transport.get(self.RECORD_INFO_PATH, params={"taskId": task_id})
        return mappers.task_detail_from_json(data)
