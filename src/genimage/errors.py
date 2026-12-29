"""Exception hierarchy."""


class KieError(Exception):
    """Base class for all errors in this package."""


class KieApiError(KieError):
    """The API returned ``code != 200``.

    kie.ai responds with HTTP 200 even on errors; the actual status is in
    the ``code`` field of the JSON body (e.g. 401, 402, 422, 429).
    """

    def __init__(self, code: int, message: str) -> None:
        super().__init__(f"kie.ai API error {code}: {message}")
        self.code = code
        self.message = message


class TaskFailedError(KieError):
    """The task ended in the ``fail`` state."""

    def __init__(self, task_id: str, fail_code: str | None, fail_message: str | None) -> None:
        super().__init__(f"Task {task_id} failed ({fail_code}): {fail_message}")
        self.task_id = task_id
        self.fail_code = fail_code
        self.fail_message = fail_message


class TaskTimeoutError(KieError):
    """The task was not finished when the wait time expired."""
