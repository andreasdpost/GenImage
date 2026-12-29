"""Data model for the file upload API."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class UploadedFile:
    """Result of an upload.

    Note: kie.ai deletes uploaded files after 24 hours.

    Attributes:
        file_name: Stored file name.
        file_path: Storage path at kie.ai.
        download_url: Public URL, usable as a reference image.
        file_size: Size in bytes.
        mime_type: MIME type.
    """

    file_name: str
    file_path: str
    download_url: str
    file_size: int
    mime_type: str
