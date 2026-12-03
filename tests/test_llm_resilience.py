from __future__ import annotations

import asyncio

import groq
import httpx
import pytest

from assist_runtime.llm.client import UnifiedLLMClient
from assist_runtime.llm.core.types import LLMResponse
from assist_runtime.llm.retry import is_retryable_error, retry_async


def test_retry_retries_transient_errors_but_stops_on_permanent_errors():
    async def scenario():
        attempts = 0

        async def transient_then_ok():
            nonlocal attempts
            attempts += 1
            if attempts < 3:
                raise ConnectionError("temporary")
            return "ok"

        assert await retry_async(transient_then_ok, retries=3, backoff=0.001, jitter=0) == "ok"
        assert attempts == 3

        permanent_attempts = 0

        async def permanent():
            nonlocal permanent_attempts
            permanent_attempts += 1
            raise ValueError("invalid request")

        with pytest.raises(ValueError):
            await retry_async(permanent, retries=4, backoff=0.001, jitter=0)
        assert permanent_attempts == 1

    asyncio.run(scenario())


def test_unified_client_falls_back_only_after_transient_failure():
    class Provider:
        model = "primary"

        async def generate_response(self, prompt, **kwargs):
            raise TimeoutError("temporarily unavailable")

    class Fallback:
        model = "fallback"

        async def generate_response(self, prompt, **kwargs):
            return LLMResponse(content="recovered", provider="test", model=self.model)

    client = UnifiedLLMClient(
        provider=Provider(), fallback_provider=Fallback(), retries=1, timeout=1
    )
    result = asyncio.run(client.generate_result("hello"))
    assert result.content == "recovered"


def test_stream_fallback_yields_result_for_non_streaming_provider():
    class Provider:
        model = "primary"

        async def astream(self, prompt, **kwargs):
            raise TimeoutError("temporarily unavailable")
            yield "unreachable"

    class Fallback:
        model = "fallback"

        async def generate(self, prompt, **kwargs):
            return "recovered without token streaming"

    client = UnifiedLLMClient(
        provider=Provider(), fallback_provider=Fallback(), retries=1, timeout=1
    )
    tokens = asyncio.run(_collect(client.stream("hello")))
    assert tokens == ["recovered without token streaming"]


async def _collect(iterator):
    return [token async for token in iterator]


def test_stray_tool_call_is_retried_but_other_bad_requests_are_not():
    def bad_request(code):
        response = httpx.Response(400, request=httpx.Request("POST", "https://example.test"))
        return groq.BadRequestError("bad request", response=response, body={"error": {"code": code}})

    assert is_retryable_error(bad_request("tool_use_failed"))
    assert not is_retryable_error(bad_request("invalid_api_key"))
