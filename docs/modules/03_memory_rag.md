# 03 Memory and search

Up: [Code map](../INDEX.md)

`src/assist_runtime/memory/` makes text searchable. It serves two purposes that never mix: repository search for `jarvis ask`, and recall of earlier messages in a conversation.

```mermaid
graph LR
    Text[Files or messages] --> Load --> Chunk
    Chunk --> Keyword[(SQLite keyword index)]
    Chunk --> Vectors[(Chroma vectors, optional)]
    Question --> Retriever
    Keyword --> Retriever
    Vectors --> Retriever
    Retriever --> Evidence[Evidence with file and line]
```

## Files

| File | What it does |
| --- | --- |
| [loaders/directory_loader.py](../../src/assist_runtime/memory/loaders/directory_loader.py) | Walks a repository. Defines which files are included, ignored or treated as secret |
| [loaders/python_loader.py](../../src/assist_runtime/memory/loaders/python_loader.py) | Loads Python and records its functions and classes |
| [loaders/text_loader.py](../../src/assist_runtime/memory/loaders/text_loader.py), [loaders/markdown_loader.py](../../src/assist_runtime/memory/loaders/markdown_loader.py) | Load plain text and Markdown |
| [loaders/validators.py](../../src/assist_runtime/memory/loaders/validators.py) | Path checks |
| [chunkers/recursive_chunker.py](../../src/assist_runtime/memory/chunkers/recursive_chunker.py) | Splits text at headings and code definitions, keeping line numbers |
| [retrieval/indexing.py](../../src/assist_runtime/memory/retrieval/indexing.py) | `RepositoryIndexer` for code, `ConversationMemoryService` for messages |
| [retrieval/keyword_index.py](../../src/assist_runtime/memory/retrieval/keyword_index.py) | Keyword search with SQLite FTS5 |
| [retrieval/retriever.py](../../src/assist_runtime/memory/retrieval/retriever.py) | Combines keyword and semantic results, and drops weak matches |
| [retrieval/context_builder.py](../../src/assist_runtime/memory/retrieval/context_builder.py) | Turns results into prompt text with `file:line` sources |
| [vector_store/chroma.py](../../src/assist_runtime/memory/vector_store/chroma.py) | Semantic search with Chroma |
| [embedders/factory.py](../../src/assist_runtime/memory/embedders/factory.py) | `create_embedder` picks the embedding provider from settings |
| [embedders/sentence_transformer.py](../../src/assist_runtime/memory/embedders/sentence_transformer.py), [embedders/ollama_embedder.py](../../src/assist_runtime/memory/embedders/ollama_embedder.py), [embedders/openai_compatible.py](../../src/assist_runtime/memory/embedders/openai_compatible.py) | The three embedding providers. The last one needs `OPENAI_API_KEY` |
| [schemas/](../../src/assist_runtime/memory/schemas) | `RawDocument`, `DocumentChunk` and `RetrievedChunk` |

Each subfolder's `base.py` defines the interface its other files implement. `embedders/lazy.py` is not used.

## Things to know

- Reindexing skips unchanged files and removes deleted ones.
- If embeddings fail, keyword search still works, and the next index run tries embeddings again.
- A repository's namespace is built from its path in two places: `_repo_namespace` in the CLI and `RepositoryIndexer._index_sync`. They must match, or searches find nothing.
- Secret file names are listed separately in `directory_loader.py`, `tools/filesystem/security.py`, `repository_service.py` and `summarization_service.py`. Update all four.

Tests: [test_context_and_rag.py](../../tests/test_context_and_rag.py), [test_chroma_store.py](../../tests/test_chroma_store.py), [test_chroma_vector_store.py](../../tests/test_chroma_vector_store.py), [test_text_loader.py](../../tests/test_text_loader.py)
