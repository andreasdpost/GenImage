"""Use case for video tasks (Veo, Gemini Omni, Grok, MiniMax H3)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..api import JobsClient
from ..models import (
    GeminiOmniTaskRequest,
    GrokVideoTaskRequest,
    MiniMaxH3TaskRequest,
    TaskDetail,
    Veo3TaskRequest,
)
from .image_downloader import ImageDownloader
from .task_poller import TaskPoller


@dataclass(frozen=True)
class VideoGenerationResult:
    """Task and locally saved result files of a video job."""

    task: TaskDetail
    files: tuple[Path, ...]


class VeoVideoGenerator:
    """Orchestrates a Veo task via the shared market API."""

    def __init__(
        self,
        jobs: JobsClient,
        poller: TaskPoller,
        downloader: ImageDownloader,
    ) -> None:
        self._jobs = jobs
        self._poller = poller
        self._downloader = downloader

    def generate(
        self,
        request: Veo3TaskRequest,
        output_dir: Path,
        file_stem: str = "veo",
    ) -> VideoGenerationResult:
        created = self._jobs.create_task(request)
        task = self._poller.wait_for_success(created.task_id)
        files = tuple(
            self._downloader.download_video(
                url, output_dir, file_stem if len(task.result_urls) == 1 else f"{file_stem}_{index}"
            )
            for index, url in enumerate(task.result_urls, start=1)
        )
        return VideoGenerationResult(task=task, files=files)


class MiniMaxH3VideoGenerator:
    """Orchestrates MiniMax H3 tasks via the market task infrastructure."""

    def __init__(
        self,
        jobs: JobsClient,
        poller: TaskPoller,
        downloader: ImageDownloader,
    ) -> None:
        self._jobs = jobs
        self._poller = poller
        self._downloader = downloader

    def generate(
        self,
        request: MiniMaxH3TaskRequest,
        output_dir: Path,
        file_stem: str = "minimax_h3",
    ) -> VideoGenerationResult:
        created = self._jobs.create_task(request)
        task = self._poller.wait_for_success(created.task_id)
        files = tuple(
            self._downloader.download_video(
                url, output_dir, file_stem if len(task.result_urls) == 1 else f"{file_stem}_{index}"
            )
            for index, url in enumerate(task.result_urls, start=1)
        )
        return VideoGenerationResult(task=task, files=files)


class GrokVideoGenerator:
    """Orchestrates Grok Imagine Video 1.5 tasks via the market task infrastructure."""

    def __init__(
        self,
        jobs: JobsClient,
        poller: TaskPoller,
        downloader: ImageDownloader,
    ) -> None:
        self._jobs = jobs
        self._poller = poller
        self._downloader = downloader

    def generate(
        self,
        request: GrokVideoTaskRequest,
        output_dir: Path,
        file_stem: str = "grok_video",
    ) -> VideoGenerationResult:
        created = self._jobs.create_task(request)
        task = self._poller.wait_for_success(created.task_id)
        files = tuple(
            self._downloader.download_video(
                url, output_dir, file_stem if len(task.result_urls) == 1 else f"{file_stem}_{index}"
            )
            for index, url in enumerate(task.result_urls, start=1)
        )
        return VideoGenerationResult(task=task, files=files)


class GeminiOmniVideoGenerator:
    """Orchestrates Gemini Omni tasks via the same market task infrastructure."""

    def __init__(
        self,
        jobs: JobsClient,
        poller: TaskPoller,
        downloader: ImageDownloader,
    ) -> None:
        self._jobs = jobs
        self._poller = poller
        self._downloader = downloader

    def generate(
        self,
        request: GeminiOmniTaskRequest,
        output_dir: Path,
        file_stem: str = "gemini_omni",
    ) -> VideoGenerationResult:
        created = self._jobs.create_task(request)
        task = self._poller.wait_for_success(created.task_id)
        files = tuple(
            self._downloader.download_video(
                url, output_dir, file_stem if len(task.result_urls) == 1 else f"{file_stem}_{index}"
            )
            for index, url in enumerate(task.result_urls, start=1)
        )
        return VideoGenerationResult(task=task, files=files)

