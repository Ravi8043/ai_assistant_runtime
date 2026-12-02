# Module 03: Persistent Memory and RAG

**Path:** `src/assist_runtime/memory/` and `src/assist_runtime/services/conversation_store.py`

Conversation history and graph checkpoints have separate SQLite databases. `SQLiteConversationStore` persists conversation IDs, titles, messages, timestamps, maintained summaries, and execution status. The store protocol allows replacing SQLite later. Conversation retrieval is independently indexed by conversation ID and does not mix with repository content.

## Repository ingestion

`DirectoryLoader` walks a repository while excluding secrets, generated/vendor directories, oversized files, and ignored paths. It supports Markdown, Python, JavaScript, TypeScript, Java, Kotlin, Go, Rust, JSON, text, and common configuration formats. Loaders attach content hashes and relative paths. `RecursiveChunker` splits around Markdown headings, Python symbols, and language declarations; chunks have stable IDs and source line ranges.

`RepositoryIndexer` compares file hashes with a SQLite manifest, skips unchanged inputs, updates changed chunks, removes chunks for deleted files, and maintains SQLite FTS5 lexical records. Semantic vectors are optional: configured embedding adapters support local SentenceTransformers, Ollama, or an OpenAI-compatible endpoint; Chroma persistence is used when installed. Embedding failures retain lexical indexing and are retried on a later index run.

## Retrieval and grounding

`Retriever` combines lexical and semantic rankings and supports metadata filters. Repository and conversation corpora use distinct namespaces behind the same retrieval contract. `WorkflowContextBuilder` deduplicates evidence, enforces a token budget, and preserves source paths and line citations. Repository Q&A abstains when relevant evidence is absent instead of inventing repository facts.

```mermaid
graph LR
    Files --> Loader --> Chunker --> Manifest[SQLite manifest + FTS5]
    Chunker --> Embedder --> Chroma[(Optional Chroma)]
    Question --> Retriever --> ContextBuilder --> GroundedAnswer
    Manifest --> Retriever
    Chroma --> Retriever
```

Use `jarvis index [PATH]` to build/update the repository index. `jarvis ask --repo-path PATH QUESTION` refreshes the index by default, then retrieves cited code context. Chroma and external embedding models are optional; lexical search remains available without them.
