"""Groq chat provider adapter."""

from __future__ import annotations

from typing import Any, AsyncIterator

from assist_runtime.llm.core.base import BaseLLM
from assist_runtime.llm.core.types import LLMResponse, TokenUsage


class GroqClient(BaseLLM):
    provider_name = "groq"

    def __init__(self, model: str = "openai/gpt-oss-120b") -> None:
        from langchain_groq import ChatGroq

        self.model = model
        self.client = ChatGroq(model=model)
        # Retries happen in llm/retry.py, where waiting does not use up the time limit.
        self.tool_client = ChatGroq(model=model, max_retries=0)

    @staticmethod
    def _response(message: Any, model: str) -> LLMResponse:
        content = message.content
        usage = getattr(message, "usage_metadata", None) or {}
        metadata = getattr(message, "response_metadata", None) or {}
        return LLMResponse(
            content=content if isinstance(content, str) else str(content),
            provider="groq",
            model=model,
            usage=TokenUsage(
                prompt_tokens=int(usage.get("input_tokens", 0)),
                completion_tokens=int(usage.get("output_tokens", 0)),
                total_tokens=int(usage.get("total_tokens", 0)),
            ),
            finish_reason=metadata.get("finish_reason"),
        )

    async def generate_response(
        self, prompt: str, temperature: float = 0.7, **kwargs: Any
    ) -> LLMResponse:
        message = await self.client.ainvoke(prompt, config={"metadata": kwargs}, temperature=temperature)
        return self._response(message, self.model)

    async def chat(self, messages: list[Any], tools: list[dict[str, Any]]) -> Any:
        return await self.tool_client.bind_tools(tools).ainvoke(messages, temperature=0.2)

    async def generate(self, prompt: str, temperature: float = 0.7, **kwargs: Any) -> str:
        return (await self.generate_response(prompt, temperature=temperature, **kwargs)).content

    async def astream(self, prompt: str, temperature: float = 0.7, **kwargs: Any) -> AsyncIterator[str]:
        async for chunk in self.client.astream(prompt, temperature=temperature, config={"metadata": kwargs}):
            content = getattr(chunk, "content", "")
            if content:
                yield content if isinstance(content, str) else str(content)
