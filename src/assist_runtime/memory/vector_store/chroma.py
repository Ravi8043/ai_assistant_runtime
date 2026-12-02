from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings

from assist_runtime.memory.exceptions import MemoryLoadError
from assist_runtime.memory.schemas.chunk import DocumentChunk
from assist_runtime.memory.schemas.retrieved_chunk import RetrievedChunk
from assist_runtime.memory.vector_store.base import BaseVectorStore
from assist_runtime.config.settings import ensure_private_directory

logger = logging.getLogger(__name__)


def _chroma_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """Chroma metadata values must be scalar; encode structured fields safely."""
    normalized: dict[str, Any] = {}
    for key, value in (metadata or {}).items():
        if value is None:
            continue
        if isinstance(value, (str, int, float, bool)):
            normalized[str(key)] = value
        else:
            normalized[str(key)] = json.dumps(value, ensure_ascii=False, default=str)
    return normalized


class ChromaVectorStore(BaseVectorStore):
    """Persistent local vector store with deterministic upsert and filtering."""

    def __init__(
        self,
        collection_name: str = "assist_memory",
        persist_directory: str | Path | None = None,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        if persist_directory is None:
            from assist_runtime.config.settings import RuntimeSettings

            persist_directory = RuntimeSettings.from_environment().index_dir / "chroma"
        self.collection_name = collection_name
        self.persist_directory = str(Path(persist_directory).expanduser().resolve())
        ensure_private_directory(self.persist_directory)
        try:
            self.client = chromadb.PersistentClient(
                path=self.persist_directory,
                settings=Settings(anonymized_telemetry=False),
            )
            self.collection = self.client.get_or_create_collection(
                name=collection_name,
                metadata={"hnsw:space": "cosine", **(metadata or {})},
            )
        except Exception as exc:
            raise MemoryLoadError(f"Could not initialize Chroma collection '{collection_name}'") from exc

    def add(self, chunks: list[DocumentChunk], embeddings: list[list[float]]) -> None:
        self.upsert(chunks, embeddings)

    def upsert(self, chunks: list[DocumentChunk], embeddings: list[list[float]]) -> None:
        if len(chunks) != len(embeddings):
            raise MemoryLoadError(f"Chunk/embedding count mismatch: {len(chunks)} != {len(embeddings)}")
        if not chunks:
            return
        ids = [chunk.id for chunk in chunks]
        if len(ids) != len(set(ids)):
            raise MemoryLoadError("Duplicate chunk IDs in one vector upsert")
        dimensions = {len(vector) for vector in embeddings}
        if len(dimensions) != 1 or 0 in dimensions:
            raise MemoryLoadError("Embeddings must have one consistent, non-empty dimension")
        try:
            self.collection.upsert(
                ids=ids,
                documents=[chunk.text for chunk in chunks],
                embeddings=embeddings,
                metadatas=[_chroma_metadata(chunk.metadata) for chunk in chunks],
            )
        except Exception as exc:
            logger.exception("Chroma upsert failed for %d chunks", len(chunks))
            raise MemoryLoadError("Vector upsert failed") from exc

    def delete(self, ids: list[str]) -> None:
        if not ids:
            return
        try:
            self.collection.delete(ids=ids)
        except Exception as exc:
            raise MemoryLoadError("Vector deletion failed") from exc

    def delete_where(self, where: dict[str, Any]) -> None:
        try:
            self.collection.delete(where=where)
        except Exception as exc:
            raise MemoryLoadError("Filtered vector deletion failed") from exc

    def search(
        self,
        query_embedding: list[float],
        top_k: int = 5,
        where: dict[str, Any] | None = None,
    ) -> list[RetrievedChunk]:
        if top_k < 1:
            raise ValueError("top_k must be at least 1")
        if not query_embedding:
            raise ValueError("query embedding cannot be empty")
        try:
            result = self.collection.query(
                query_embeddings=[query_embedding],
                n_results=top_k,
                where=where,
                include=["documents", "metadatas", "distances"],
            )
            ids = (result.get("ids") or [[]])[0]
            documents = (result.get("documents") or [[]])[0]
            metadatas = (result.get("metadatas") or [[]])[0]
            distances = (result.get("distances") or [[]])[0]
            found: list[RetrievedChunk] = []
            for index, text in enumerate(documents):
                distance = float(distances[index]) if index < len(distances) else 1.0
                metadata = metadatas[index] if index < len(metadatas) and metadatas[index] else {}
                found.append(RetrievedChunk(
                    id=str(ids[index]) if index < len(ids) else "",
                    text=str(text),
                    score=max(0.0, min(1.0, 1.0 - distance)),
                    metadata=metadata,
                ))
            return found
        except Exception as exc:
            logger.exception("Chroma search failed")
            raise MemoryLoadError("Vector search failed") from exc

    def count(self) -> int:
        return int(self.collection.count())
