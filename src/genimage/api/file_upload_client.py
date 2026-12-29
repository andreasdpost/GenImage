"""Client for the file upload API (host ``kieai.redpandaai.co``)."""

from __future__ import annotations

from pathlib import Path

from ..models import UploadedFile
from . import mappers
from .transport import HttpTransport


class FileUploadClient:
    """Uploads local files so they can be used as reference images.

    kie.ai deletes uploaded files after 24 hours.
    """

    STREAM_UPLOAD_PATH = "/api/file-stream-upload"
    URL_UPLOAD_PATH = "/api/file-url-upload"

    def __init__(self, transport: HttpTransport, upload_path: str = "genimage/references") -> None:
        self._transport = transport
        self._upload_path = upload_path

    def upload_file(self, path: Path) -> UploadedFile:
        """Uploads a local file as a multipart stream."""
        with path.open("rb") as file:
            data = self._transport.post_multipart(
                self.STREAM_UPLOAD_PATH,
                fields={"uploadPath": self._upload_path, "fileName": path.name},
                file_name=path.name,
                file=file,
            )
        return mappers.uploaded_file_from_json(data)

    def upload_from_url(self, url: str) -> UploadedFile:
        """Lets kie.ai download a publicly accessible file itself."""
        data = self._transport.post_json(
            self.URL_UPLOAD_PATH, {"fileUrl": url, "uploadPath": self._upload_path}
        )
        return mappers.uploaded_file_from_json(data)
