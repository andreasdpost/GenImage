"""Use case: prompt + character reference image(s) -> downloaded image."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..api import FileUploadClient, JobsClient
from ..models import GenerationJob, TaskDetail
from .image_downloader import ImageDownloader
from .task_poller import TaskPoller


@dataclass(frozen=True)
class GenerationResult:
    """Result of a completed job."""

    task: TaskDetail
    files: tuple[Path, ...]


class CharacterImageGenerator:
    """Orchestrates upload, task creation, waiting and download for *one* job.

    Contains no HTTP logic itself; each subtask is delegated to its own class.
    For many prompts see ``BatchRunner``.
    """

    def __init__(
        self,
        uploader: FileUploadClient,
        jobs: JobsClient,
        poller: TaskPoller,
        downloader: ImageDownloader,
    ) -> None:
        self._uploader = uploader
        self._jobs = jobs
        self._poller = poller
        self._downloader = downloader

    def generate(self, job: GenerationJob, output_dir: Path) -> GenerationResult:
        image_urls = tuple(self._uploader.upload_file(p).download_url for p in job.reference_images)
        created = self._jobs.create_task(job.to_request(image_urls))
        task = self._poller.wait_for_success(created.task_id)
        files = tuple(
            self._downloader.download(url, output_dir, f"{task.task_id}_{index}")
            for index, url in enumerate(task.result_urls)
        )
        return GenerationResult(task=task, files=files)
