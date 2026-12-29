"""Uploads reference images and remembers their URLs."""

from __future__ import annotations

from pathlib import Path

from ..api import FileUploadClient


class ReferenceUploader:
    """Uploads each local file only once per run.

    In a scene, all prompts usually use the same character; without a cache the
    image would be uploaded again for every prompt. The URLs are valid for 24 h,
    which is enough for a batch run.
    """

    def __init__(self, client: FileUploadClient) -> None:
        self._client = client
        self._urls_by_path: dict[Path, str] = {}

    def url_for(self, path: Path) -> str:
        key = path.resolve()
        if key not in self._urls_by_path:
            self._urls_by_path[key] = self._client.upload_file(path).download_url
        return self._urls_by_path[key]

    def urls_for(self, paths: tuple[Path, ...]) -> tuple[str, ...]:
        return tuple(self.url_for(p) for p in paths)
