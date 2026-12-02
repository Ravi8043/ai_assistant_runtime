from __future__ import annotations

import pytest

pytest.importorskip("chromadb")

from assist_runtime.memory.schemas.chunk import DocumentChunk
from assist_runtime.memory.vector_store.chroma import ChromaVectorStore


def test_chroma_upsert_filter_update_delete_and_persistence(tmp_path):
    database = tmp_path / "chroma"
    store = ChromaVectorStore(
        collection_name="repository_test",
        persist_directory=database,
    )
    first = DocumentChunk(
        id="chunk-one",
        text="Deployment target is staging.",
        metadata={"namespace": "repo-one", "path": "config.py", "line_start": 4, "line_end": 4},
    )
    unrelated = DocumentChunk(
        id="chunk-two",
        text="The UI uses a local theme.",
        metadata={"namespace": "repo-two", "path": "ui.ts", "line_start": 2, "line_end": 2},
    )
    store.upsert([first, unrelated], [[1.0, 0.0], [0.0, 1.0]])

    scoped = store.search([1.0, 0.0], top_k=5, where={"namespace": "repo-one"})
    assert [chunk.id for chunk in scoped] == ["chunk-one"]
    assert scoped[0].metadata["path"] == "config.py"
    assert scoped[0].metadata["line_start"] == 4

    changed = first.model_copy(update={"text": "Deployment target is production."})
    store.upsert([changed], [[0.9, 0.1]])
    updated = store.search([0.9, 0.1], top_k=1, where={"namespace": "repo-one"})
    assert updated[0].id == "chunk-one"
    assert updated[0].text == "Deployment target is production."

    reopened = ChromaVectorStore(
        collection_name="repository_test",
        persist_directory=database,
    )
    assert reopened.search([0.9, 0.1], top_k=1, where={"namespace": "repo-one"})[0].id == "chunk-one"
    reopened.delete(["chunk-one"])
    assert reopened.search([0.9, 0.1], top_k=5, where={"namespace": "repo-one"}) == []
