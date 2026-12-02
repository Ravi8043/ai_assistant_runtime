"""Model-independent embedding backend selection."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from assist_runtime.config.settings import RuntimeSettings
from assist_runtime.memory.embedders.base import BaseEmbedder


class LazyEmbedder(BaseEmbedder):
    def __init__(self, factory: Callable[[], BaseEmbedder], model_name: str) -> None:
        self._factory = factory
        self.model_name = model_name
        self._delegate: BaseEmbedder | None = None

    def _get(self) -> BaseEmbedder:
        if self._delegate is None:
            self._delegate = self._factory()
        return self._delegate

    def embed(self, text: str) -> list[float]:
        return self._get().embed(text)

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        return self._get().embed_many(texts)


def create_embedder(settings: RuntimeSettings | None = None) -> BaseEmbedder:
    settings = settings or RuntimeSettings.from_environment()
    if settings.embedding_provider == "sentence_transformer":
        from assist_runtime.memory.embedders.sentence_transformer import SentenceTransformerEmbedder

        return LazyEmbedder(
            lambda: SentenceTransformerEmbedder(model_name=settings.embedding_model),
            settings.embedding_model,
        )
    if settings.embedding_provider == "ollama":
        from assist_runtime.memory.embedders.ollama_embedder import OllamaEmbedder

        model = "nomic-embed-text" if settings.embedding_model == "all-MiniLM-L6-v2" else settings.embedding_model
        return LazyEmbedder(
            lambda: OllamaEmbedder(
                model=model,
                host=settings.ollama_host,
                retries=settings.embedding_retries,
            ),
            model,
        )
    from assist_runtime.memory.embedders.openai_compatible import OpenAICompatibleEmbedder

    model = "text-embedding-3-small" if settings.embedding_model == "all-MiniLM-L6-v2" else settings.embedding_model
    return LazyEmbedder(
        lambda: OpenAICompatibleEmbedder(
            model=model,
            base_url=settings.embedding_base_url,
            timeout=settings.embedding_timeout_seconds,
            retries=settings.embedding_retries,
        ),
        model,
    )
