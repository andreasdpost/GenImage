"""Downloads generated images to the local disk."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

import requests


class ImageDownloader:
    """Saves a result URL as a file.

    The result URLs are public (no API key needed) and valid for 14 days.
    """

    def __init__(self, timeout_seconds: float = 120.0, session: requests.Session | None = None) -> None:
        self._timeout = timeout_seconds
        self._session = session or requests.Session()

    def download(self, url: str, target_dir: Path, file_stem: str) -> Path:
        return self._download(url, target_dir, file_stem, default_suffix=".png")

    def download_video(self, url: str, target_dir: Path, file_stem: str) -> Path:
        """Saves a video; URLs without a file extension get ``.mp4``."""
        return self._download(url, target_dir, file_stem, default_suffix=".mp4")

    def _download(self, url: str, target_dir: Path, file_stem: str, default_suffix: str) -> Path:
        target_dir.mkdir(parents=True, exist_ok=True)
        suffix = Path(urlparse(url).path).suffix or default_suffix
        target = target_dir / f"{file_stem}{suffix}"
        with self._session.get(url, stream=True, timeout=self._timeout) as response:
            response.raise_for_status()
            with target.open("wb") as file:
                for chunk in response.iter_content(chunk_size=64 * 1024):
                    file.write(chunk)
        return target
