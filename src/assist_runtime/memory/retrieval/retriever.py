from __future__ import annotations

import hashlib
import re
from typing import Any, Protocol

from assist_runtime.memory.embedders.base import BaseEmbedder
from assist_runtime.memory.retrieval.keyword_index import KeywordIndex
from assist_runtime.memory.schemas.retrieved_chunk import RetrievedChunk
from assist_runtime.memory.vector_store.base import BaseVectorStore


class Reranker(Protocol):
    def rerank(self, query: str, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]: ...


class Retriever:
    """Semantic, lexical and reciprocal-rank hybrid retrieval."""

    def __init__(
        self,
        embedder: BaseEmbedder | None,
        vector_store: BaseVectorStore | None,
        keyword_index: KeywordIndex | None = None,
        namespace: str = "default",
        reranker: Reranker | None = None,
    ) -> None:
        self.embedder = embedder
        self.vector_store = vector_store
        self.keyword_index = keyword_index
        self.namespace = namespace
        self.reranker = reranker

    @staticmethod
    def preprocess_query(query: str) -> str:
        return re.sub(r"\s+", " ", query).strip()[:2000]

    def retrieve(
        self,
        query: str,
        top_k: int = 5,
        filters: dict[str, Any] | None = None,
    ) -> list[RetrievedChunk]:
        query = self.preprocess_query(query)
        if not query or top_k < 1:
            return []
        vector_results = []
        if self.vector_store is not None and self.embedder is not None:
            try:
                vector_results = self.vector_store.search(
                    self.embedder.embed(query), top_k=max(top_k * 3, top_k), where=filters
                )
            except Exception:
                # A transient or optional semantic backend must not disable
                # the independent SQLite lexical retrieval path.
                if self.keyword_index is None:
                    raise
        vector_results = [chunk for chunk in vector_results if chunk.score >= 0.15]
        lexical_results = (
            self.keyword_index.search(query, self.namespace, top_k=max(top_k * 3, top_k), filters=filters)
            if self.keyword_index else []
        )
        lexical_results = [chunk for chunk in lexical_results if chunk.score >= 0.25]
        if not self.keyword_index:
            ranked = vector_results
        else:
            combined: dict[str, tuple[RetrievedChunk, float]] = {}
            for result_set in (vector_results, lexical_results):
                for rank, chunk in enumerate(result_set, 1):
                    key = chunk.id or hashlib.sha256(chunk.text.encode()).hexdigest()
                    score = 1.0 / (60 + rank)
                    old = combined.get(key)
                    combined[key] = (chunk, score + (old[1] if old else 0.0))
            maximum = 2.0 / 61.0
            ranked = [
                item[0].model_copy(update={"score": min(1.0, item[1] / maximum)})
                for item in sorted(combined.values(), key=lambda item: item[1], reverse=True)
            ]
        if self.reranker:
            ranked = self.reranker.rerank(query, ranked)
        return ranked[:top_k]
