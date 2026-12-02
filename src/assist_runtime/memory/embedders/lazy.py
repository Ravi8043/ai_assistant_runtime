"""Lazy local embedder so a chat startup does not load a model unless needed."""

from __future__ import annotations

from typing import Any

from assist_runtime.memory.embedders.base import BaseEmbedder
from assist_runtime.memory.embedders.sentence_transformer import SentenceTransformerEmbedder


class LazySentenceTransformerEmbedder(BaseEmbedder):
    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        self.model_name = model_name
        self._delegate: SentenceTransformerEmbedder | None = None

    def _get(self) -> SentenceTransformerEmbedder:
        if self._delegate is None:
            self._delegate = SentenceTransformerEmbedder(model_name=self.model_name)
        return self._delegate

    def embed(self, text: str) -> list[float]:
        return self._get().embed(text)

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        return self._get().embed_many(texts)
