"""Client for account information."""

from __future__ import annotations

from .transport import HttpTransport


class AccountClient:
    """Queries the credit balance."""

    CREDIT_PATH = "/api/v1/chat/credit"

    def __init__(self, transport: HttpTransport) -> None:
        self._transport = transport

    def get_credits(self) -> float:
        return float(self._transport.get(self.CREDIT_PATH))
