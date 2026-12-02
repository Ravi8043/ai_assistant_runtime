# Runtime Hardening Status and Next Work

This roadmap records the implemented local-runtime scope and the work intentionally deferred. It replaces the earlier stub inventory, which no longer reflects the current code.

## Implemented in this hardening pass

### Persistent conversations and recovery

- SQLite conversation and message records with IDs, UTC timestamps, titles, summaries, schema migration, CRUD operations, and per-turn execution status.
- Separate conversation and LangGraph checkpoint database files under the platform data directory.
- Session CLI operations for listing, showing, resuming, and deleting conversations; one-shot continuation through `--conversation-id`.
- A fresh execution ID per turn, durable approval interrupts, completed checkpoint cleanup, and conservative handling of uncertain in-flight side effects.

### Bounded context and execution

- Central token counting, model-window/output-reserve settings, node-specific context builders, and semantic selection of important lines when compression is required.
- A compact structured graph state with an execution ledger and cached artifact references for large tool outputs.
- Explicit step/index updates, plan and tool-input validation, failed-tool propagation, plan revision limits, and router-enforced tool-call limits.

### Repository and conversation RAG

- Loaders for Python, Markdown, JavaScript, TypeScript, Java, Kotlin, Go, Rust, JSON, text, and common configuration files; code and Markdown chunking includes source lines.
- Secret, generated-directory, and `.gitignore` exclusion; content hashing; stable chunk IDs; incremental upsert and stale-file deletion.
- SQLite FTS5 keyword search, optional persistent Chroma semantic search, hybrid ranking, metadata filters, duplicate removal, citations, and weak-evidence abstention.
- A CLI `index` command and automatic repository refresh before `ask`; conversation retrieval remains namespaced separately.

### Runtime, tools, and interfaces

- Atomic JSON cache writes and bounded cleanup; redacted rotating traces and logs; private local data directories on POSIX.
- Workspace-bound file tools with symlink checks, sensitive-file filtering, atomic approved writes, and bounded reads/searches.
- Argv command execution with allowlisting, interactive approval for unknown or mutating commands, bounded output, timeout, cancellation, filtered environment, and process-tree cleanup.
- Typed LLM responses, configurable Groq/Ollama selection, transient-only exponential retries with jitter, eligible-provider fallback, and a bounded streaming API.
- Offline tests, CI for Windows and Ubuntu, packaging configuration, and an initial behavior evaluation set.

## Deferred work

These items are outside the local, single-user scope or need production evidence before adding complexity:

- Stream generated answer tokens through each graph node to the CLI. The CLI currently shows a live progress indicator while the turn runs.
- Add an OS-level or container sandbox. Current command policy is argv-based and approval-gated; it does not create a filesystem or network namespace.
- Add multi-user authentication, remote APIs, shared database deployments, or cross-machine conversation sync.
- Add multi-agent orchestration. The current planner/tool/reflection loop is the simpler fit until evaluations show it cannot handle a workload.
- Add a concrete reranker and benchmark whether it improves answer grounding beyond hybrid ranking.
- Run provider-specific quality evaluations and set model-specific acceptance thresholds. Current offline fixtures cover planning, tool selection, failure recovery, and grounded abstention without calling providers.
- Add live checkpoint-database migration tooling when a non-SQLite backend is selected.

## Known operational limits

- If semantic embedding dependencies or a configured model are unavailable, repository indexing still writes FTS5 entries and reports semantic failures. Semantic recall remains unavailable until embeddings work.
- Without `tiktoken`, token budgets use a conservative character-based estimate. Configure `JARVIS_MODEL_CONTEXT_WINDOW_TOKENS` and `JARVIS_CONTEXT_BUDGET_TOKENS` to leave sufficient room for provider output.
- The default Groq provider sends prompts to Groq. Use Ollama and local embeddings for on-device model processing; conversation and indexes remain on the local filesystem.
- This release targets one local process/user. SQLite and local filesystem safeguards are not a multi-tenant security boundary.
