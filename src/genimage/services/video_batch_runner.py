"""Runs a video batch plan against the shared market API."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..errors import KieError
from ..scene import BatchItem, BatchPlan
from .image_downloader import ImageDownloader
from .output_files import EXISTING_MODES, existing_outputs, free_stem
from .reference_uploader import ReferenceUploader
from .task_poller import TaskPoller
from .task_submitter import TaskSubmitter


@dataclass(frozen=True)
class VideoBatchItemResult:
    """Outcome of a video prompt or one of its variants."""

    item: BatchItem
    output_stem: str
    task_id: str | None = None
    files: tuple[Path, ...] = ()
    credits: float = 0.0
    error: str | None = None
    skipped: bool = False

    @property
    def succeeded(self) -> bool:
        return self.error is None


class VideoBatchRunner:
    """Submits all video items of a Markdown plan and downloads the MP4 results."""

    def __init__(
        self,
        uploader: ReferenceUploader,
        submitter: TaskSubmitter,
        poller: TaskPoller,
        downloader: ImageDownloader,
        log: Callable[[str], None] = print,
    ) -> None:
        self._uploader = uploader
        self._submitter = submitter
        self._poller = poller
        self._downloader = downloader
        self._log = log

    def run(self, plan: BatchPlan, existing: str = "suffix") -> tuple[VideoBatchItemResult, ...]:
        """``existing`` as in ``BatchRunner.run``: ``suffix``, ``skip`` or ``overwrite``."""
        if not plan.is_valid:
            raise KieError("Plan contains errors; check it with --dry-run first")
        if any(item.media_type != "video" for item in plan.items):
            raise KieError("Video batch contains at least one non-video prompt")
        if existing not in EXISTING_MODES:
            raise ValueError(f"unknown mode for existing files: {existing}")

        results: dict[str, VideoBatchItemResult] = {}
        submitted: list[tuple[BatchItem, str, str, str]] = []
        for item in plan.items:
            for stem in item.output_stems:
                target = stem
                if existing != "overwrite" and existing_outputs(plan.output_dir, stem):
                    if existing == "skip":
                        self._log(f"[{stem}] skipped, video already exists")
                        results[stem] = VideoBatchItemResult(item, stem, skipped=True)
                        continue
                    target = free_stem(plan.output_dir, stem)
                    self._log(f"[{stem}] video already exists, new version: {target}")
                try:
                    urls = self._uploader.urls_for(item.job.reference_images)
                    task_id = self._submitter.submit(item.to_video_request(urls)).task_id
                    self._log(f"[{target}] video task created: {task_id}")
                    submitted.append((item, stem, target, task_id))
                except KieError as error:
                    self._log(f"[{target}] ERROR while creating: {error}")
                    results[stem] = VideoBatchItemResult(item, target, error=str(error))

        for item, stem, target, task_id in submitted:
            results[stem] = self._collect(plan.output_dir, item, target, task_id)

        return tuple(results[stem] for item in plan.items for stem in item.output_stems)

    def _collect(self, output_dir: Path, item: BatchItem, stem: str, task_id: str) -> VideoBatchItemResult:
        try:
            task = self._poller.wait_for_success(task_id)
            urls = task.result_urls
            files = tuple(
                self._downloader.download_video(url, output_dir, stem if len(urls) == 1 else f"{stem}_{n}")
                for n, url in enumerate(urls, start=1)
            )
        except KieError as error:
            self._log(f"[{stem}] ERROR: {error}")
            return VideoBatchItemResult(item, stem, task_id=task_id, error=str(error))
        self._log(f"[{stem}] saved: {', '.join(str(f) for f in files)}")
        return VideoBatchItemResult(
            item,
            stem,
            task_id=task_id,
            files=files,
            credits=task.credits_consumed or 0.0,
        )

