"""Bounded retries and typed upstream error classification.

Provider failures are normalized into three exception types so API handlers
can map them to stable error codes without inspecting provider internals.
"""
from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from typing import TypeVar

import httpx

T = TypeVar("T")

DEFAULT_RETRY_AFTER_SECONDS = 60


class UpstreamError(Exception):
    """A non-quota upstream failure (network, 5xx, malformed response)."""


class UpstreamQuotaError(UpstreamError):
    """The provider rejected a request because a quota was exhausted."""

    def __init__(self, message: str, retry_after: int | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after or DEFAULT_RETRY_AFTER_SECONDS


class UpstreamTimeoutError(UpstreamError):
    """An upstream call exceeded its deadline."""


def _status_code(exc: BaseException) -> int | None:
    for attr in ("code", "status_code", "status"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    return None


def is_quota_error(exc: BaseException) -> bool:
    """Return True for 429 / RESOURCE_EXHAUSTED style failures."""
    if _status_code(exc) == 429:
        return True
    message = str(exc).lower()
    return "resource_exhausted" in message or "quota" in message or " 429" in message


def is_retryable_error(exc: BaseException) -> bool:
    """Return True when another attempt could plausibly succeed."""
    if isinstance(exc, (asyncio.TimeoutError, httpx.TransportError)):
        return True
    code = _status_code(exc)
    if code is not None and (code == 429 or code >= 500):
        return True
    return is_quota_error(exc)


def classify_upstream_error(exc: BaseException) -> UpstreamError:
    """Convert an arbitrary provider exception into a typed upstream error."""
    if isinstance(exc, UpstreamError):
        return exc
    if isinstance(exc, asyncio.TimeoutError):
        return UpstreamTimeoutError("The upstream request timed out.")
    if is_quota_error(exc):
        retry_after = getattr(exc, "retry_after", None)
        return UpstreamQuotaError("The upstream provider quota was exhausted.", retry_after)
    return UpstreamError("The upstream provider request failed.")


async def call_with_retry(
    func: Callable[[], Awaitable[T]],
    *,
    max_attempts: int = 3,
    backoff_max_seconds: int = 8,
    sleep: Callable[[float], Awaitable[None]] | None = None,
) -> T:
    """Run ``func`` with exponential backoff, then raise a typed error."""
    if sleep is None:
        sleep = asyncio.sleep
    delay = 1.0
    for attempt in range(1, max(1, max_attempts) + 1):
        try:
            return await func()
        except Exception as exc:  # noqa: BLE001 - classified below
            if attempt >= max_attempts or not is_retryable_error(exc):
                raise classify_upstream_error(exc) from exc
            wait = min(delay, float(backoff_max_seconds))
            await sleep(wait + random.uniform(0, wait / 2))
            delay *= 2
    raise UpstreamError("The upstream provider request failed.")
