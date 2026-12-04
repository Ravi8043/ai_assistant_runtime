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


def _rate_limited(seconds):
    request = httpx.Request("POST", "https://example.test")
    response = httpx.Response(429, request=request, headers={"retry-after": str(seconds)})
    return groq.RateLimitError("slow down", response=response, body=None)


class ChatProvider:
    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)

    async def chat(self, messages, tools):
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _chat(monkeypatch, provider, fallback=None):
    from assist_runtime.llm import retry

    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr(retry.asyncio, "sleep", sleep)
    client = UnifiedLLMClient(provider=provider, fallback_provider=fallback, retries=3, timeout=1)
    return lambda: asyncio.run(client.chat([], [])), waits


def test_chat_waits_as_long_as_the_provider_asks(monkeypatch):
    chat, waits = _chat(monkeypatch, ChatProvider(_rate_limited(42), "answer"))
    assert chat() == "answer"
    assert waits == [42]


def test_chat_reports_a_wait_that_is_too_long(monkeypatch):
    chat, waits = _chat(monkeypatch, ChatProvider(_rate_limited(900)))
    with pytest.raises(groq.RateLimitError):
        chat()
    assert waits == []


def test_chat_retries_malformed_tool_calls_and_uses_the_fallback(monkeypatch):
    response = httpx.Response(400, request=httpx.Request("POST", "https://example.test"))
    malformed = groq.BadRequestError("bad", response=response, body={"error": {"code": "tool_use_failed"}})
    chat, _ = _chat(monkeypatch, ChatProvider(malformed, "second try"))
    assert chat() == "second try"
    chat, _ = _chat(monkeypatch, ChatProvider(_rate_limited(900)), ChatProvider("fallback"))
    assert chat() == "fallback"


def test_ollama_requests_use_the_configured_context_size(monkeypatch):
    from assist_runtime.llm.providers.ollama import OllamaClient

    client = OllamaClient(context_tokens=4096)
    sent = {}

    async def chat(**kwargs):
        sent.update(kwargs)
        return {"message": {"content": "hi"}}

    monkeypatch.setattr(client.client, "chat", chat)
    assert asyncio.run(client.generate("hello")) == "hi"
    assert sent["options"]["num_ctx"] == client.tool_client.num_ctx == 4096


def test_requested_waits_do_not_use_up_the_retries(monkeypatch):
    limits = [_rate_limited(30) for _ in range(4)]
    chat, waits = _chat(monkeypatch, ChatProvider(*limits, "answer"))
    assert chat() == "answer"
    assert waits == [30] * 4

    chat, waits = _chat(monkeypatch, ChatProvider(*[_rate_limited(60) for _ in range(20)]))
    with pytest.raises(groq.RateLimitError):
        chat()
    assert len(waits) == 5


def test_streamed_replies_are_put_back_together(monkeypatch):
    from langchain_core.messages import AIMessageChunk
    from assist_runtime.llm.streaming import collect_reply

    def call(args, name=None, id=None):
        return AIMessageChunk("", tool_call_chunks=[
            {"name": name, "args": args, "id": id, "index": 0, "type": "tool_call_chunk"}
        ])

    async def stream(*chunks):
        for chunk in chunks:
            yield chunk

    heard = []
    reply = asyncio.run(collect_reply(
        stream(AIMessageChunk("Look"), AIMessageChunk("ing"), call('{"path"', "read_file", "1"), call(': "a.py"}')),
        heard.append,
    ))
    assert (heard, reply.text) == (["Look", "ing"], "Looking")
    assert [(c["name"], c["args"]) for c in reply.tool_calls] == [("read_file", {"path": "a.py"})]

    # Input that was cut off must not be repaired and run.
    reply = asyncio.run(collect_reply(stream(call('{"content": "half a fi', "write_file", "1")), heard.append))
    assert reply.tool_calls == []
    assert reply.invalid_tool_calls[0]["name"] == "write_file"


def test_chat_reports_its_progress(monkeypatch):
    class Streaming(ChatProvider):
        async def chat(self, messages, tools, on_text=None):
            reply = await super().chat(messages, tools)
            on_text(reply)
            return reply

    events = []
    client = UnifiedLLMClient(provider=Streaming(_rate_limited(42), "answer"), retries=3, timeout=1)
    client.on_event = lambda kind, text: events.append((kind, text))

    async def sleep(seconds):
        pass

    monkeypatch.setattr("assist_runtime.llm.retry.asyncio.sleep", sleep)
    assert asyncio.run(client.chat([], [])) == "answer"
    assert events == [("thinking", ""), ("wait", "42"), ("thinking", ""), ("text", "answer")]


def test_rejected_tool_calls_are_recognized_in_streamed_replies():
    from assist_runtime.llm.retry import rejected_tool_call

    request = httpx.Request("POST", "https://example.test")
    error = groq.APIError("bad", request, body={"code": "tool_use_failed", "message": "path is missing"})
    assert rejected_tool_call(error) == "path is missing"
    assert rejected_tool_call(groq.APIError("bad", request, body={"code": "other"})) is None
