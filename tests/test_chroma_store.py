from __future__ import annotations

import pytest

from assist_runtime.memory.exceptions import MemoryLoadError
from assist_runtime.memory.schemas.chunk import DocumentChunk
from assist_runtime.memory.vector_store.chroma import ChromaVectorStore


def test_chroma_persistence_upsert_filter_and_delete(tmp_path):
    collection_name = "test_repository"
    first = ChromaVectorStore(collection_name, tmp_path)
    chunks = [
        DocumentChunk(id="chunk-a", text="deployment target staging", metadata={"namespace": "repo-a"}),
        DocumentChunk(id="chunk-b", text="database uses sqlite", metadata={"namespace": "repo-b"}),
    ]
    first.upsert(chunks, [[1.0, 0.0], [0.0, 1.0]])

    restored = ChromaVectorStore(collection_name, tmp_path)
    results = restored.search([1.0, 0.0], top_k=2, where={"namespace": "repo-a"})
    assert [item.id for item in results] == ["chunk-a"]
    assert results[0].text == "deployment target staging"

    updated = chunks[0].model_copy(update={"text": "deployment target production"})
    restored.upsert([updated], [[1.0, 0.0]])
    assert restored.search([1.0, 0.0], where={"namespace": "repo-a"})[0].text == "deployment target production"

    restored.delete(["chunk-b"])
    assert restored.count() == 1
    restored.delete_where({"namespace": "repo-a"})
    assert restored.count() == 0

    with pytest.raises(MemoryLoadError):
        restored.upsert(chunks, [[1.0, 0.0]])


def test_chroma_search_propagates_backend_errors(tmp_path, monkeypatch):
    store = ChromaVectorStore("test_errors", tmp_path)

    def fail(*args, **kwargs):
        raise RuntimeError("backend unavailable")

    monkeypatch.setattr(store.collection, "query", fail)
    with pytest.raises(MemoryLoadError, match="Vector search failed"):
        store.search([1.0, 0.0])
