"""Typed API error used by the safety baseline (Phase 0/1).

Every error surfaced to a client is one of a fixed set of codes with a
user-safe message. Internal detail (tracebacks, raw SQL errors, secrets)
never leaves the server through this envelope.
"""
from __future__ import annotations


class ApiError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 500,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.retry_after = retry_after