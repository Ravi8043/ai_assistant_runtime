"""Cancellable bounded exponential retries for transient provider failures."""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Callable
from typing import Any

# A longer wait usually means a daily limit, so report it instead.
MAX_REQUESTED_WAIT = 90.0
MAX_TOTAL_REQUESTED_WAIT = 180.0


def _provider_error(exc: BaseException) -> dict[str, Any]:
    """Return the provider's error details. A streamed reply sends them without the outer "error"."""
    body = getattr(exc, "body", None)
    error = body.get("error", body) if isinstance(body, dict) else None
    return error if isinstance(error, dict) else {}


def _is_stray_tool_call(exc: BaseException) -> bool:
    """Groq rejects a completion with a 400 when the model emits an unrequested tool call.

    The request itself is valid, so sampling again normally succeeds.
    """
    return _provider_error(exc).get("code") == "tool_use_failed"


def rejected_tool_call(exc: BaseException) -> str | None:
    """Return why the provider rejected the model's tool call, if that is what happened."""
    return str(_provider_error(exc).get("message")) if _is_stray_tool_call(exc) else None


def is_retryable_error(exc: BaseException) -> bool:
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError, ConnectionError, OSError)):
        return True
    if _is_stray_tool_call(exc):
        return True
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(getattr(exc, "response", None), "status_code", None)
    return status in {408, 409, 425, 429, 500, 502, 503, 504}


def requested_wait(exc: BaseException) -> float | None:
    """Return how many seconds a rate-limited provider asked us to wait."""
    headers = getattr(getattr(exc, "response", None), "headers", None) or {}
    try:
        return float(headers.get("retry-after"))
    except (TypeError, ValueError):
        return None


async def retry_async(
    fn: Callable[[], Any],
    retries: int = 3,
    backoff: float = 0.5,
    max_backoff: float = 8.0,
    jitter: float = 0.25,
    retry_if: Callable[[BaseException], bool] = is_retryable_error,
    on_wait: Callable[[float], None] | None = None,
) -> Any:
    attempts = max(1, retries)
    attempt = 0
    waited = 0.0
    while True:
        try:
            return await fn()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            wait = requested_wait(exc) or 0.0
            if not retry_if(exc) or wait > MAX_REQUESTED_WAIT:
                raise
            delay = min(max_backoff, backoff * (2**attempt))
            delay += random.uniform(0.0, min(jitter, delay)) if jitter else 0.0
            # A wait the provider asked for has its own limit and is not a failed attempt.
            if wait and attempts > 1 and waited + wait <= MAX_TOTAL_REQUESTED_WAIT:
                waited += wait
            else:
                attempt += 1
                if attempt >= attempts:
                    raise
            if wait and on_wait is not None:
                on_wait(wait)
            await asyncio.sleep(max(delay, wait))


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
