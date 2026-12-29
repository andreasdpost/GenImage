import tempfile
import unittest
from pathlib import Path

from genimage.errors import TaskFailedError, TaskTimeoutError
from genimage.models import CreatedTask, TaskDetail, TaskState, UploadedFile
from genimage.services import CharacterImageGenerator, GenerationJob, TaskPoller


class FakeJobs:
    def __init__(self, states):
        self._states = list(states)
        self.created_requests = []

    def create_task(self, request):
        self.created_requests.append(request)
        return CreatedTask("t1")

    def get_task(self, task_id):
        state = self._states.pop(0)
        urls = ("https://x/out.png",) if state is TaskState.SUCCESS else ()
        return TaskDetail(task_id, "nano-banana-pro", state, result_urls=urls, fail_code="501", fail_message="boom")


class FakeUploader:
    def upload_file(self, path):
        return UploadedFile(path.name, "p", f"https://tmp/{path.name}", 1, "image/png")


class FakeDownloader:
    def download(self, url, target_dir, file_stem):
        return target_dir / f"{file_stem}.png"


class TaskPollerTest(unittest.TestCase):
    def test_polls_until_success(self):
        jobs = FakeJobs([TaskState.WAITING, TaskState.GENERATING, TaskState.SUCCESS])
        detail = TaskPoller(jobs, sleep=lambda _: None).wait_for_success("t1")
        self.assertEqual(detail.result_urls, ("https://x/out.png",))

    def test_raises_on_fail(self):
        with self.assertRaises(TaskFailedError):
            TaskPoller(FakeJobs([TaskState.FAIL]), sleep=lambda _: None).wait_for_success("t1")

    def test_raises_on_timeout(self):
        poller = TaskPoller(FakeJobs([TaskState.WAITING] * 3), timeout_seconds=0, sleep=lambda _: None)
        with self.assertRaises(TaskTimeoutError):
            poller.wait_for_success("t1")


class CharacterImageGeneratorTest(unittest.TestCase):
    def test_uploads_reference_and_downloads_result(self):
        jobs = FakeJobs([TaskState.SUCCESS])
        generator = CharacterImageGenerator(
            FakeUploader(), jobs, TaskPoller(jobs, sleep=lambda _: None), FakeDownloader()
        )
        with tempfile.TemporaryDirectory() as tmp:
            result = generator.generate(GenerationJob("hero", (Path("character.png"),)), Path(tmp))

        self.assertEqual(jobs.created_requests[0].input.image_urls, ("https://tmp/character.png",))
        self.assertEqual([f.name for f in result.files], ["t1_0.png"])


if __name__ == "__main__":
    unittest.main()
