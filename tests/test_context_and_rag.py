from __future__ import annotations

from assist_runtime.memory.chunkers.recursive_chunker import RecursiveChunker
from assist_runtime.memory.loaders.directory_loader import DirectoryLoader
from assist_runtime.memory.retrieval.indexing import RepositoryIndexer, SQLiteIndexManifest
from assist_runtime.memory.retrieval.keyword_index import KeywordIndex
from assist_runtime.memory.retrieval.retriever import Retriever
from assist_runtime.memory.schemas.document import RawDocument
from assist_runtime.memory.schemas.retrieved_chunk import RetrievedChunk
from assist_runtime.runtime.context import ContextManager


def test_node_context_builders_apply_budgets_and_keep_key_references():
    manager = ContextManager(budget_tokens=1200)
    source = "\n".join(
        ["Decision: use the staging environment."]
        + [f"Implementation detail {index} adds repetitive explanation." for index in range(900)]
        + ["Error: preserve checkpoint execution 1234 and pending migration step."]
    )
    prompt = manager.for_planner("Continue this task", summary=source)
    assert ContextManager.count_tokens(prompt) <= 780
    assert "Decision" in prompt
    assert "checkpoint execution 1234" in prompt
    assert "artifact" in prompt

    router_prompt = manager.for_router("Read config", "path: string", "approval required for writes")
    assert ContextManager.count_tokens(router_prompt) <= 300

    tiny_budget = ContextManager(budget_tokens=100)
    bounded_prompt = tiny_budget.for_planner("Continue" * 100, summary=source)
    assert bounded_prompt
    assert ContextManager.count_tokens(bounded_prompt) <= tiny_budget.budget_tokens


def test_directory_ingestion_excludes_secrets_and_chunk_ids_are_stable(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "agent.py").write_text(
        "class Agent:\n    def run(self):\n        return 'safe'\n", encoding="utf-8"
    )
    (tmp_path / ".env").write_text("TOKEN=must-not-be-ingested", encoding="utf-8")
    (tmp_path / "id_ed25519").write_text("private key", encoding="utf-8")
    (tmp_path / "src" / "settings.json").write_text(
        '{"api_key": "sk-live-credential-value-123456"}', encoding="utf-8"
    )
    (tmp_path / "src" / "readme.md").write_text(
        "# Runtime\nPersistent memory stores user choices.\n\n# Recovery\nCheckpoints resume approved work.",
        encoding="utf-8",
    )

    documents = DirectoryLoader().load(str(tmp_path))
    names = {document.metadata["relative_path"] for document in documents}
    assert names == {"src/agent.py", "src/readme.md"}
    python_document = next(document for document in documents if document.metadata["language"] == "python")
    chunks = RecursiveChunker(chunk_size=120, chunk_overlap=20).chunk([python_document])
    again = RecursiveChunker(chunk_size=120, chunk_overlap=20).chunk([python_document])
    assert chunks and [item.id for item in chunks] == [item.id for item in again]
    assert chunks[0].metadata["line_start"] >= 1
    assert chunks[0].metadata["line_end"] >= chunks[0].metadata["line_start"]


def test_structure_aware_chunking_keeps_javascript_preamble_and_java_symbols():
    chunker = RecursiveChunker(chunk_size=160, chunk_overlap=20)
    javascript = RawDocument(
        content="import { readFile } from 'fs';\n\nexport function loadConfig() {\n  return readFile;\n}",
        metadata={"relative_path": "src/config.js", "language": "javascript"},
    )
    js_chunks = chunker.chunk([javascript])
    assert any("import { readFile }" in chunk.text for chunk in js_chunks)

    java = RawDocument(
        content="package app;\n\npublic class Agent {\n  public void run() {\n  }\n}",
        metadata={"relative_path": "Agent.java", "language": "java"},
    )
    java_chunks = chunker.chunk([java])
    assert any("public class Agent" in chunk.text for chunk in java_chunks)
    assert any("package app" in chunk.text for chunk in java_chunks)


def test_repository_index_incremental_update_and_removal(tmp_path):
    repository = tmp_path / "repo"
    repository.mkdir()
    source = repository / "main.py"
    source.write_text("def start():\n    return 'alpha'\n", encoding="utf-8")
    keyword = KeywordIndex(tmp_path / "fts.sqlite3")
    indexer = RepositoryIndexer(
        embedder=None,
        vector_store=None,
        keyword_index=keyword,
        manifest=SQLiteIndexManifest(tmp_path / "manifest.sqlite3"),
    )

    first = indexer._index_sync(repository)
    second = indexer._index_sync(repository)
    assert first["indexed_files"] == 1
    assert second["unchanged_files"] == 1
    assert keyword.search("alpha", first["namespace"])

    source.write_text("def start():\n    return 'beta'\n", encoding="utf-8")
    changed = indexer._index_sync(repository)
    assert changed["indexed_files"] == 1
    assert not keyword.search("alpha", changed["namespace"])
    assert keyword.search("beta", changed["namespace"])

    source.unlink()
    removed = indexer._index_sync(repository)
    assert removed["deleted_files"] == 1
    assert not keyword.search("beta", removed["namespace"])


def test_hybrid_retrieval_filters_weak_semantic_evidence(tmp_path):
    class Embedder:
        def embed(self, text):
            return [0.0, 1.0]

        def embed_many(self, texts):
            return [[0.0, 1.0] for _ in texts]

    class Vectors:
        def search(self, query_embedding, top_k=5, where=None):
            return [
                RetrievedChunk(id="weak", text="unrelated information", score=0.05),
                RetrievedChunk(id="strong", text="Deployment target is staging", score=0.9,
                               metadata={"path": "config.py", "line_start": 3, "line_end": 3}),
            ]

    keyword = KeywordIndex(tmp_path / "fts.sqlite3")
    document = RawDocument(content="Deployment target is staging", metadata={"source": "config.py"})
    chunk = RecursiveChunker().chunk([document])[0]
    keyword.upsert([chunk], "repo_test")
    retriever = Retriever(Embedder(), Vectors(), keyword, namespace="repo_test")
    results = retriever.retrieve("deployment target staging", top_k=5)
    assert results
    assert all(result.id != "weak" for result in results)
    assert any(result.metadata.get("source") == "config.py" for result in results)
