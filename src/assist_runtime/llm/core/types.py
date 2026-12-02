"""Provider-independent LLM domain types."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class LLMMessage(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str


class TokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class ModelConfig(BaseModel):
    provider: str
    model: str
    temperature: float = 0.2
    max_output_tokens: int | None = None
    context_window_tokens: int = Field(default=8192, ge=256)


class LLMResponse(BaseModel):
    content: str
    provider: str
    model: str
    usage: TokenUsage = Field(default_factory=TokenUsage)
    finish_reason: str | None = None
