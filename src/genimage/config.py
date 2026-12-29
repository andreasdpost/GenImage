"""Configuration (API key, base URLs)."""

from __future__ import annotations

import os
from dataclasses import dataclass

from .errors import KieError

API_KEY_ENV_VAR = "KIE_API_KEY"


@dataclass(frozen=True)
class KieConfig:
    """Connection settings.

    Attributes:
        api_key: Bearer token from the kie.ai dashboard.
        api_base_url: Base URL for tasks and account.
        upload_base_url: Base URL of the file upload API (different host!).
        timeout_seconds: HTTP timeout per request.
    """

    api_key: str
    api_base_url: str = "https://api.kie.ai"
    upload_base_url: str = "https://kieai.redpandaai.co"
    timeout_seconds: float = 60.0

    @classmethod
    def from_env(cls) -> "KieConfig":
        """Reads the API key from the ``KIE_API_KEY`` environment variable."""
        api_key = os.environ.get(API_KEY_ENV_VAR, "").strip()
        if not api_key:
            raise KieError(f"Environment variable {API_KEY_ENV_VAR} is not set")
        return cls(api_key=api_key)
