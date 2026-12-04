"""Local Ollama chat provider adapter."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

import ollama

from assist_runtime.llm.core.base import BaseLLM
from assist_runtime.llm.core.types import LLMResponse, TokenUsage
from assist_runtime.llm.streaming import collect_reply


class OllamaClient(BaseLLM):
    provider_name = "ollama"

    def __init__(self, model: str = "qwen3:8b", host: str | None = None, context_tokens: int = 16_384) -> None:
        from langchain_ollama import ChatOllama

        self.model = model
        self.context_tokens = context_tokens
        self.tool_client = ChatOllama(
            model=model, base_url=host, num_ctx=context_tokens, temperature=0.2, reasoning=False
        )
        self.client = ollama.AsyncClient(host=host) if host else ollama.AsyncClient()

    @staticmethod
    def _field(value: Any, name: str, default: Any = None) -> Any:
        return value.get(name, default) if isinstance(value, dict) else getattr(value, name, default)

    async def generate_response(
        self, prompt: str, temperature: float = 0.7, **kwargs: Any
    ) -> LLMResponse:
        response = await self.client.chat(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            options={"temperature": temperature, "num_ctx": self.context_tokens},
        )
        message = self._field(response, "message", {})
        content = self._field(message, "content", "")
        prompt_tokens = int(self._field(response, "prompt_eval_count", 0) or 0)
        completion_tokens = int(self._field(response, "eval_count", 0) or 0)
        return LLMResponse(
            content=str(content), provider="ollama", model=self.model,
            usage=TokenUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            ),
            finish_reason=self._field(response, "done_reason"),
        )

    async def chat(
        self, messages: list[Any], tools: list[dict[str, Any]], on_text: Callable[[str], None] | None = None,
    ) -> Any:
        model = self.tool_client.bind_tools(tools)
        if on_text is not None:
            return await collect_reply(model.astream(messages), on_text)
        return await model.ainvoke(messages)

    async def generate(self, prompt: str, temperature: float = 0.7, **kwargs: Any) -> str:
        return (await self.generate_response(prompt, temperature=temperature, **kwargs)).content

    async def astream(self, prompt: str, temperature: float = 0.7, **kwargs: Any) -> AsyncIterator[str]:
        stream = await self.client.chat(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            options={"temperature": temperature, "num_ctx": self.context_tokens},
            stream=True,
        )
        async for response in stream:
            message = self._field(response, "message", {})
            token = self._field(message, "content", "")
            if token:
                yield str(token)

    async def aclose(self) -> None:
        close = getattr(self.client, "_client", None)
        if close is not None and hasattr(close, "aclose"):
            await close.aclose()
