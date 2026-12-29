"""Wires up all components (composition root)."""

from __future__ import annotations

from .api import AccountClient, FileUploadClient, HttpTransport, JobsClient
from .config import KieConfig
from .services import (
    BatchRunner,
    CharacterImageGenerator,
    GeminiOmniVideoGenerator,
    GrokVideoGenerator,
    ImageDownloader,
    MiniMaxH3VideoGenerator,
    ReferenceUploader,
    SlidingWindowRateLimiter,
    TaskPoller,
    TaskSubmitter,
    VideoBatchRunner,
    VeoVideoGenerator,
)


class KieClientFactory:
    """Creates fully configured clients and services from a ``KieConfig``."""

    def __init__(self, config: KieConfig) -> None:
        self._config = config

    def jobs_client(self) -> JobsClient:
        return JobsClient(self._transport(self._config.api_base_url))

    def file_upload_client(self) -> FileUploadClient:
        return FileUploadClient(self._transport(self._config.upload_base_url))

    def account_client(self) -> AccountClient:
        return AccountClient(self._transport(self._config.api_base_url))

    def character_image_generator(self) -> CharacterImageGenerator:
        jobs = self.jobs_client()
        return CharacterImageGenerator(
            uploader=self.file_upload_client(),
            jobs=jobs,
            poller=TaskPoller(jobs),
            downloader=ImageDownloader(),
        )

    def veo_video_generator(self) -> VeoVideoGenerator:
        """Creates the Veo generator on top of the generic task infrastructure."""
        jobs = self.jobs_client()
        return VeoVideoGenerator(
            jobs=jobs,
            poller=TaskPoller(jobs),
            downloader=ImageDownloader(),
        )

    def gemini_omni_video_generator(self) -> GeminiOmniVideoGenerator:
        """Creates the generator for Google Gemini Omni 1.2 Flash video."""
        jobs = self.jobs_client()
        return GeminiOmniVideoGenerator(
            jobs=jobs,
            poller=TaskPoller(jobs),
            downloader=ImageDownloader(),
        )

    def grok_video_generator(self) -> GrokVideoGenerator:
        """Creates the generator for Grok Imagine Video 1.5 Preview."""
        jobs = self.jobs_client()
        return GrokVideoGenerator(
            jobs=jobs,
            poller=TaskPoller(jobs),
            downloader=ImageDownloader(),
        )

    def minimax_h3_video_generator(self) -> MiniMaxH3VideoGenerator:
        """Creates the generator for MiniMax H3 video."""
        jobs = self.jobs_client()
        return MiniMaxH3VideoGenerator(
            jobs=jobs,
            poller=TaskPoller(jobs),
            downloader=ImageDownloader(),
        )

    def video_batch_runner(self) -> VideoBatchRunner:
        """Creates a runner for video scenes from Markdown plans."""
        jobs = self.jobs_client()
        return VideoBatchRunner(
            uploader=ReferenceUploader(self.file_upload_client()),
            submitter=TaskSubmitter(jobs, SlidingWindowRateLimiter()),
            poller=TaskPoller(jobs),
            downloader=ImageDownloader(),
        )

    def batch_runner(self) -> BatchRunner:
        jobs = self.jobs_client()
        return BatchRunner(
            uploader=ReferenceUploader(self.file_upload_client()),
            submitter=TaskSubmitter(jobs, SlidingWindowRateLimiter()),
            poller=TaskPoller(jobs),
            downloader=ImageDownloader(),
        )

    def _transport(self, base_url: str) -> HttpTransport:
        return HttpTransport(base_url, self._config.api_key, self._config.timeout_seconds)
