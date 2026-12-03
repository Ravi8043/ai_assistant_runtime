"""Cancellable bounded exponential retries for transient provider failures."""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Callable
from typing import Any


def _is_stray_tool_call(exc: BaseException) -> bool:
    """Groq rejects a completion with a 400 when the model emits an unrequested tool call.

    The request itself is valid, so sampling again normally succeeds.
    """
    body = getattr(exc, "body", None)
    error = body.get("error") if isinstance(body, dict) else None
    return isinstance(error, dict) and error.get("code") == "tool_use_failed"


def is_retryable_error(exc: BaseException) -> bool:
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError, ConnectionError, OSError)):
        return True
    if _is_stray_tool_call(exc):
        return True
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(getattr(exc, "response", None), "status_code", None)
    return status in {408, 409, 425, 429, 500, 502, 503, 504}


async def retry_async(
    fn: Callable[[], Any],
    retries: int = 3,
    backoff: float = 0.5,
    max_backoff: float = 8.0,
    jitter: float = 0.25,
    retry_if: Callable[[BaseException], bool] = is_retryable_error,
) -> Any:
    attempts = max(1, retries)
    for attempt in range(attempts):
        try:
            return await fn()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if attempt + 1 >= attempts or not retry_if(exc):
                raise
            delay = min(max_backoff, backoff * (2**attempt))
            delay += random.uniform(0.0, min(jitter, delay)) if jitter else 0.0
            await asyncio.sleep(delay)
    raise RuntimeError("retry loop exited unexpectedly")


def retry_sync(
    fn: Callable[[], Any],
    retries: int = 3,
    backoff: float = 0.5,
    max_backoff: float = 8.0,
    jitter: float = 0.25,
    retry_if: Callable[[BaseException], bool] = is_retryable_error,
) -> Any:
    """Synchronous equivalent for blocking adapters called from worker threads."""
    attempts = max(1, retries)
    for attempt in range(attempts):
        try:
            return fn()
        except Exception as exc:
            if attempt + 1 >= attempts or not retry_if(exc):
                raise
            delay = min(max_backoff, backoff * (2**attempt))
            delay += random.uniform(0.0, min(jitter, delay)) if jitter else 0.0
            time.sleep(delay)
    raise RuntimeError("retry loop exited unexpectedly")
