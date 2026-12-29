"""Runs a ``BatchPlan`` against the real API."""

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
class BatchItemResult:
    """Outcome of one variant of a prompt (one task).

    Attributes:
        item: The executed prompt.
        output_stem: File name of this variant without extension (possibly with a ``-2`` suffix).
        task_id: kie.ai task ID, if created.
        files: Downloaded images.
        credits: Credits consumed.
        error: Error message, if it failed.
        skipped: ``True`` if the image already existed.
    """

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


class BatchRunner:
    """Two phases, so that kie.ai renders all images in parallel:

    1. Create all tasks (upload references, respect the rate limit).
       One task per variant of each prompt.
    2. Wait for each task and download the result.

    A failed task does not abort the batch.
    """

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

    def run(self, plan: BatchPlan, existing: str = "suffix") -> tuple[BatchItemResult, ...]:
        """``existing``: for existing images, ``suffix`` (new file ``-2``, ``-3``, ...),
        ``skip`` or ``overwrite``."""
        if not plan.is_valid:
            raise KieError("Plan contains errors; check it with --dry-run first")
        if existing not in EXISTING_MODES:
            raise ValueError(f"unknown mode for existing files: {existing}")

        results: dict[str, BatchItemResult] = {}
        submitted: list[tuple[BatchItem, str, str, str]] = []
        for item in plan.items:
            for stem in item.output_stems:
                target = stem
                if existing != "overwrite" and existing_outputs(plan.output_dir, stem):
                    if existing == "skip":
                        self._log(f"[{stem}] skipped, image already exists")
                        results[stem] = BatchItemResult(item, stem, skipped=True)
                        continue
                    target = free_stem(plan.output_dir, stem)
                    self._log(f"[{stem}] image already exists, new version: {target}")
                try:
                    urls = self._uploader.urls_for(item.job.reference_images)
                    task_id = self._submitter.submit(item.job.to_request(urls)).task_id
                    self._log(f"[{target}] task created: {task_id}")
                    submitted.append((item, stem, target, task_id))
                except KieError as error:
                    self._log(f"[{target}] ERROR while creating: {error}")
                    results[stem] = BatchItemResult(item, target, error=str(error))

        for item, stem, target, task_id in submitted:
            results[stem] = self._collect(plan.output_dir, item, target, task_id)

        return tuple(results[stem] for item in plan.items for stem in item.output_stems)

    def _collect(self, output_dir: Path, item: BatchItem, stem: str, task_id: str) -> BatchItemResult:
        try:
            task = self._poller.wait_for_success(task_id)
            urls = task.result_urls
            files = tuple(
                self._downloader.download(url, output_dir, stem if len(urls) == 1 else f"{stem}_{n}")
                for n, url in enumerate(urls, start=1)
            )
        except KieError as error:
            self._log(f"[{stem}] ERROR: {error}")
            return BatchItemResult(item, stem, task_id=task_id, error=str(error))
        self._log(f"[{stem}] saved: {', '.join(str(f) for f in files)}")
        return BatchItemResult(item, stem, task_id=task_id, files=files, credits=task.credits_consumed or 0.0)
