# Module 03: Memory, Ingestion & RAG Pipeline

**Path**: `src/assist_runtime/memory/`  
**Purpose**: Complete Retrieval-Augmented Generation (RAG) infrastructure. Provides an abstraction-first architecture for document ingestion (text, markdown, python, directories), recursive chunking, text embedding (SentenceTransformers, Ollama), vector storage (persistent ChromaDB), and semantic search context assembly.

---

## Architecture Diagram

```mermaid
graph TD
    subgraph Ingestion Pipeline
        Files[Raw Files / Folders] --> Loaders[DirectoryLoader / TextLoader / PythonLoader / MarkdownLoader]
        Loaders --> RawDoc[RawDocument List]
        RawDoc --> Chunker[RecursiveChunker]
        Chunker --> DocChunks[DocumentChunk List]
        DocChunks --> Embedder[BaseEmbedder: SentenceTransformer / Ollama]
        Embedder --> VectorStore[(ChromaVectorStore)]
    end

    subgraph Retrieval Pipeline
        Query[User Question / Goal] --> Retriever
        Retriever --> Embedder
        Retriever --> VectorStore
        VectorStore --> RetrievedChunks[RetrievedChunk List]
        RetrievedChunks --> ContextBuilder[WorkflowContextBuilder]
        ContextBuilder --> FormattedMarkdown[Structured Context Markdown]
        FormattedMarkdown --> LLMPrompt[LLM Prompt]
    end
```

---

## File Breakdown

### 1. `src/assist_runtime/memory/exceptions.py`
- **Purpose**: Defines the custom exception hierarchy for the memory subsystem.
- **Key Classes**:
  - `MemoryError(Exception)`: Base exception for all memory operations.
  - `MemoryLoadError(MemoryError)`: Raised on file loading, path validation, embedding, or database operational crashes.
- **Dependencies**: Builtin `Exception`.

---

### 2. Schemas (`src/assist_runtime/memory/schemas/`)
- **`document.py`**:
  - `RawDocument(BaseModel)`: Represents an unchunked document loaded from disk. Contains `content` (str) and `metadata` (dict[str, Any], e.g. `source`, `extension`).
- **`chunk.py`**:
  - `DocumentChunk(BaseModel)`: The fundamental unit stored in vector databases. Contains `id` (str), `text` (str), and normalized `metadata` (dict[str, Any]).
- **`retrieved_chunk.py`**:
  - `RetrievedChunk(BaseModel)`: Represents a search match returned by a vector store. Contains `text` (str), `score` (float cosine similarity / distance), and `metadata` (dict[str, Any]).
- **Dependencies**: `pydantic`.

---

### 3. Loaders (`src/assist_runtime/memory/loaders/`)
- **`base.py`**:
  - `BaseLoader(ABC)`: Abstract contract defining `@abstractmethod def load(self, file_path: str) -> list[RawDocument]`.
- **`text_loader.py`**:
  - `TextLoader(BaseLoader)`: Loads raw plaintext files safely with UTF-8 encoding. Validates path existence and returns a `RawDocument` with `metadata={"source": file_path}`.
- **`markdown_loader.py`**:
  - `MarkdownLoader(BaseLoader)`: Reads markdown files (`.md`). Attaches markdown metadata and handles encoding errors.
- **`python_loader.py`**:
  - `PythonLoader(BaseLoader)`: Uses `langchain_community.document_loaders.PythonLoader` to parse Python files into `RawDocument` objects.
- **`directory_loader.py`**:
  - `DirectoryLoader`: Recursively walks directory paths, skips noisy directories (`.git`, `.venv`, `__pycache__`, `node_modules`, `dist`, `build`, `.idea`, `.pytest_cache`), maps extensions to supported loaders (`.py`, `.md`, `.txt`), and aggregates normalized `RawDocument` lists.
- **`validators.py`**:
  - `validate_file_path(file_path: str)`: Raises `MemoryLoadError` if empty, non-existent, or not a regular file.
  - `validate_directory_path(dir_path: str)`: Raises `MemoryLoadError` if empty, non-existent, or not a directory.
- **`exceptions.py`**:
  - Re-exports or specifies loader-specific error boundaries.

---

### 4. Chunkers (`src/assist_runtime/memory/chunkers/`)
- **`base.py`**:
  - `BaseChunker(ABC)`: Abstract contract defining `@abstractmethod def chunk(self, documents: list[RawDocument]) -> list[DocumentChunk]`.
- **`recursive_chunker.py`**:
  - `RecursiveChunker(BaseChunker)`:
    - Initialized with `chunk_size=1000` and `chunk_overlap=200`.
    - Leverages LangChain's `RecursiveCharacterTextSplitter` with separators `["\n\n", "\n", ".", " "]`.
    - Normalizes upstream metadata into clean dictionaries.
    - Generates unique UUIDs (`chunk_{uuid4().hex[:12]}`) for every produced `DocumentChunk`.
- **Dependencies**: `langchain_text_splitters`, `assist_runtime.memory.schemas`.

---

### 5. Embedders (`src/assist_runtime/memory/embedders/`)
- **`base.py`**:
  - `BaseEmbedder(ABC)`: Abstract contract defining `@abstractmethod def embed(self, text: str) -> list[float]` and `@abstractmethod def embed_many(self, texts: list[str]) -> list[list[float]]`.
- **`sentence_transformer.py`**:
  - `SentenceTransformerEmbedder(BaseEmbedder)`:
    - Default model: `"all-MiniLM-L6-v2"`.
    - Local CPU/GPU embedding with batching (`batch_size=32`, `show_progress_bar=False`).
    - Returns dense float vectors as Python lists.
- **`ollama_embedder.py`**:
  - `OllamaEmbedder(BaseEmbedder)`:
    - Default model: `"nomic-embed-text"`.
    - Uses `langchain_ollama.OllamaEmbeddings` for fully local, server-side vectorization.
- **Dependencies**: `sentence_transformers`, `langchain_ollama`.

---

### 6. Vector Store (`src/assist_runtime/memory/vector_store/`)
- **`base.py`**:
  - `BaseVectorStore(ABC)`: Abstract interface defining `add(chunks, embeddings)` and `search(query_embedding, top_k) -> list[RetrievedChunk]`.
- **`chroma.py`**:
  - `ChromaVectorStore(BaseVectorStore)`:
    - Connects to a persistent Chroma database on disk (`persist_directory="./chroma_db"`, `collection_name="assist_memory"`).
    - Automatically disables anonymized telemetry (`Settings(anonymized_telemetry=False)`).
    - `add(chunks: list[DocumentChunk], embeddings: list[list[float]])`: Batch upserts IDs, embeddings, documents, and metadatas.
    - `search(query_embedding: list[float], top_k: int = 5) -> list[RetrievedChunk]`: Queries ChromaDB by vector, computes similarity scores, and wraps output in typed `RetrievedChunk` models.
- **Dependencies**: `chromadb`, `assist_runtime.memory.schemas`.

---

### 7. Retrieval & Context Assembly (`src/assist_runtime/memory/retrieval/`)
- **`retriever.py`**:
  - `Retriever`:
    - Coordinates semantic lookup without touching LLMs.
    - Constructor accepts any `BaseEmbedder` and `BaseVectorStore`.
    - `retrieve(query: str, top_k: int = 5) -> list[RetrievedChunk]`: Embeds query string via `self.embedder.embed(query)` and queries `self.vector_store.search()`.
- **`context_builder.py`**:
  - `WorkflowContextBuilder`:
    - Controls context token footprint (`max_context_chars=12000`).
    - `add_section(header, content)`: Injects custom instructions or rules.
    - `add_retrieved_chunks(chunks, header="Retrieved Context")`: Groups retrieved chunks by `metadata["source"]` file, formats each source under a `## <source>` markdown section, and truncates if character limits are reached.
    - `build() -> str`: Emits a single markdown string ready for LLM prompt injection.
- **Dependencies**: `assist_runtime.memory.schemas.retrieved_chunk`.
