"""Configurable model-agnostic LLM facade with timeout, retry and fallback."""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import AsyncIterator, Callable
from typing import Any

from langchain_core.messages import AIMessage, AnyMessage

from assist_runtime.config.settings import RuntimeSettings
from assist_runtime.llm.core.types import LLMResponse
from assist_runtime.llm.providers.groq import GroqClient
from assist_runtime.llm.providers.ollama import OllamaClient
from assist_runtime.llm.retry import is_retryable_error, retry_async
from assist_runtime.llm.timeout import with_timeout

logger = logging.getLogger(__name__)


def _make_provider(
    name: str, model: str | None = None, host: str | None = None, context_tokens: int = 16_384,
) -> Any:
    if name == "ollama":
        return OllamaClient(model=model or "qwen3:8b", host=host, context_tokens=context_tokens)
    if name == "groq":
        return GroqClient(model=model or "qwen/qwen3.8-27b")
    raise ValueError(f"Unsupported LLM provider: {name}")


class UnifiedLLMClient:
    """The existing ``generate(prompt) -> str`` surface remains supported."""

    def __init__(
        self,
        provider: Any | None = None,
        *,
        provider_name: str | None = None,
        model: str | None = None,
        fallback_provider: Any | None = None,
        timeout: float | None = None,
        retries: int | None = None,
        settings: RuntimeSettings | None = None,
    ) -> None:
        settings = settings or RuntimeSettings.from_environment()
        self.provider_name = provider_name or settings.llm_provider
        self.model = model or settings.llm_model
        self.provider = provider if provider is not None else _make_provider(
            self.provider_name, self.model, settings.ollama_host, settings.ollama_context_tokens
        )
        self.fallback_provider = fallback_provider
        if self.fallback_provider is None and settings.fallback_provider:
            self.fallback_provider = _make_provider(
                settings.fallback_provider, host=settings.ollama_host,
                context_tokens=settings.ollama_context_tokens,
            )
        self.timeout = timeout if timeout is not None else settings.llm_timeout_seconds
        self.retries = retries if retries is not None else settings.llm_retries
        # Called with what is happening: "thinking", "text" (a piece of the reply) or "wait" (seconds).
        self.on_event: Callable[[str, str], None] | None = None

    async def generate_result(
        self,
        prompt: str,
        timeout: float | None = None,
        retries: int | None = None,
        **kwargs: Any,
    ) -> LLMResponse:
        deadline = self.timeout if timeout is None else timeout
        attempts = self.retries if retries is None else retries

        async def call(provider: Any) -> LLMResponse:
            async def invoke() -> Any:
                method = getattr(provider, "generate_response", None)
                if method is not None:
                    return await method(prompt, **kwargs)
                content = await provider.generate(prompt, **kwargs)
                return LLMResponse(
                    content=str(content), provider=getattr(provider, "provider_name", self.provider_name),
                    model=getattr(provider, "model", self.model or "unknown"),
                )

            result = await retry_async(
                lambda: with_timeout(invoke(), deadline), retries=attempts
            )
            if isinstance(result, LLMResponse):
                return result
            return LLMResponse(
                content=str(result), provider=getattr(provider, "provider_name", self.provider_name),
                model=getattr(provider, "model", self.model or "unknown"),
            )

        try:
            return await call(self.provider)
        except Exception as primary_error:
            if self.fallback_provider is None or not is_retryable_error(primary_error):
                raise
            logger.warning("Primary LLM provider failed transiently; trying configured fallback")
            return await call(self.fallback_provider)

    async def generate(
        self, prompt: str, timeout: float | None = None,
        retries: int | None = None, **kwargs: Any,
    ) -> str:
        result = await self.generate_result(prompt, timeout=timeout, retries=retries, **kwargs)
        return result.content

    async def chat(self, messages: list[AnyMessage], tools: list[dict[str, Any]]) -> AIMessage:
        """Return the model's next message, which may ask for tool calls."""

        notify = self.on_event

        async def call(provider: Any) -> AIMessage:
            async def attempt() -> AIMessage:
                if notify is None:
                    return await with_timeout(provider.chat(messages, tools), self.timeout)
                notify("thinking", "")
                reply = provider.chat(messages, tools, on_text=lambda text: notify("text", text))
                return await with_timeout(reply, self.timeout)

            return await retry_async(
                attempt, retries=self.retries,
                on_wait=lambda seconds: notify("wait", f"{seconds:.0f}") if notify else None,
            )

        try:
            return await call(self.provider)
        except Exception as primary_error:
            if self.fallback_provider is None or not is_retryable_error(primary_error):
                raise
            logger.warning("Primary LLM provider failed transiently; trying configured fallback")
            return await call(self.fallback_provider)

    async def stream(
        self, prompt: str, timeout: float | None = None,
        retries: int | None = None, **kwargs: Any,
    ) -> AsyncIterator[str]:
        """Stream tokens with bounded retries before the first token is emitted."""
        deadline = self.timeout if timeout is None else timeout
        attempts = self.retries if retries is None else max(1, retries)
        providers = [self.provider]
        if self.fallback_provider is not None:
            providers.append(self.fallback_provider)

        for provider_index, provider in enumerate(providers):
            stream_method = getattr(provider, "astream", None)
            if stream_method is None:
                # A provider can support generation without token streaming. Keep
                # the public stream API useful for both primary and fallback models.
                result = await self._generate_with_provider(
                    provider, prompt, timeout=deadline, retries=attempts, **kwargs
                )
                yield result.content
                return

            for attempt in range(attempts):
                emitted = False
                try:
                    async with asyncio.timeout(deadline):
                        async for token in stream_method(prompt, **kwargs):
                            if token:
                                emitted = True
                                yield str(token)
                    return
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    if emitted:
                        raise
                    retry = is_retryable_error(exc)
                    if retry and attempt + 1 < attempts:
                        delay = min(8.0, 0.5 * (2 ** attempt))
                        await asyncio.sleep(delay + random.uniform(0, delay * 0.25))
                        continue
                    if provider_index + 1 < len(providers) and retry:
                        logger.warning("Primary streaming provider failed before output; using fallback")
                        break
                    raise

    async def aclose(self) -> None:
        for provider in (self.provider, self.fallback_provider):
            close = getattr(provider, "aclose", None)
            if close is not None:
                result = close()
                if asyncio.iscoroutine(result):
                    await result

    async def _generate_with_provider(
        self, provider: Any, prompt: str, *, timeout: float, retries: int, **kwargs: Any
    ) -> LLMResponse:
        async def invoke() -> Any:
            method = getattr(provider, "generate_response", None)
            if method is not None:
                return await method(prompt, **kwargs)
            return await provider.generate(prompt, **kwargs)

        value = await retry_async(
            lambda: with_timeout(invoke(), timeout), retries=retries
        )
        if isinstance(value, LLMResponse):
            return value
        return LLMResponse(
            content=str(value),
            provider=getattr(provider, "provider_name", self.provider_name),
            model=getattr(provider, "model", self.model or "unknown"),
        )
