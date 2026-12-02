# Jarvis Architecture Index

Jarvis is a local, single-user CLI agent. The application layer owns resource lifetimes; services handle persistence and recovery; LangGraph coordinates one turn at a time; workflows implement repeatable repository and document tasks.

## Runtime topology

```mermaid
graph TD
    CLI --> Runtime[Application runtime]
    Runtime --> Chat[ChatService]
    Chat --> History[(conversations.sqlite3)]
    Chat --> Graph[LangGraph per-turn execution]
    Graph --> Checkpoints[(checkpoints.sqlite3)]
    Graph --> Context[ContextManager]
    Context --> Cache[(JSON artifact cache)]
    Chat --> ConversationRAG[Conversation retrieval]
    CLI --> RepositoryIndexer
    RepositoryIndexer --> Manifest[(SQLite index manifest)]
    RepositoryIndexer --> FTS[(SQLite FTS5)]
    RepositoryIndexer --> Chroma[(Optional Chroma vectors)]
```

Conversation history and execution checkpoints are separate stores. Each chat turn gets a new execution ID and a checkpoint thread. The runtime closes the SQLite checkpointer and LLM clients after each CLI session. Completed checkpoint threads are removed after the assistant response is durable; interrupted approval checkpoints remain available for resume.

The agent graph is `memory → planner → tool_router → tool_executor → reflection → planner/responder/error_handler`. The memory node resolves its compact context reference. Services own business logic; graph nodes validate inputs, invoke services, and return structured state updates.

## Key packages

| Package | Responsibility |
| --- | --- |
| `config` | Validated runtime settings, platform data paths, private local-data directories, logging |
| `services` | SQLite conversation and execution history; chat orchestration and recovery |
| `graph` | Typed plan/state, node factories, approval interrupts, bounded iteration routing |
| `runtime` | Per-node context selection, JSON artifact cache, prompt construction, redacted traces |
| `tools` | Tool registry and async-compatible execution boundary; workspace-scoped file tools and argv command runner |
| `memory` | Loaders, structure-aware chunking, embedding adapters, Chroma storage, SQLite FTS5, hybrid retrieval, citations |
| `workflows` | Repository analysis, document summaries, repository Q&A, and atomic run-scoped artifacts |
| `apps/cli` | REPL, one-shot chat, session management, indexing, repository Q&A, and existing workflows |

## Persistence and context

The data directory contains:

- `conversations.sqlite3`: conversations, messages, summaries, and execution status.
- `checkpoints.sqlite3`: LangGraph execution state only.
- `cache/`: bounded JSON artifacts referenced by ID from graph state.
- `indexes/`: repository manifest, FTS5 indexes, and the optional Chroma persistence directory.
- `logs/`: rotating application logs and structured workflow traces.

Conversation turns load the maintained summary, a bounded recent window, and selectively retrieved messages. Planner, router, executor, reflection, and responder receive different context sections and budgets. Large tool outputs remain in the cache; nodes retrieve selected details through stable references. Token counts use `tiktoken` when available and a character-based fallback otherwise.

## Repository and conversation retrieval

Repository indexing supports Python, Markdown, JavaScript, TypeScript, Java, Kotlin, Go, Rust, JSON, text, and common configuration formats. It hashes files, chunks code and Markdown around structure, records source lines, skips ignored and secret files, and removes stale chunks. SQLite FTS5 remains usable without semantic dependencies. When configured and installed, Chroma adds semantic retrieval; reciprocal-rank fusion combines both result sets.

Conversation memory is indexed by conversation ID. It shares retrieval abstractions with repository RAG while keeping namespaces and deletion independent. Retrieval context removes duplicate chunks, applies token budgets, and includes file/line citations when available. Repository Q&A abstains when it finds no relevant evidence.

## Tool boundaries

The configured workspace is the boundary for built-in filesystem tools. Symlink targets are resolved before access. Credential files and private keys are excluded from indexing and direct reads are denied. Writes pause for approval and use atomic replacement. Commands run with argv, a timeout, bounded output, filtered environment variables, and process cleanup. Shell operators are rejected; allowlisted read-only commands can run directly, and unknown or mutating operations require an interactive approval. Non-interactive execution fails closed.

## Local development

Install with `python -m pip install -e ".[rag]"`; use `python -m pip install -e ".[dev,rag]"` for tests, linting, type checks, and packaging. The CLI is exposed as `jarvis` or via `python -m apps.cli.main`. See the README for commands and configuration details.

The CI workflow runs lint, targeted type checks, offline tests on Windows and Ubuntu, and a wheel build. The curated offline evaluation set is in `evals/offline_cases.json`.
