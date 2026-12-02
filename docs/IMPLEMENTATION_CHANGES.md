# Jarvis Runtime Implementation Record

**Date:** 2026-12-02  
**Target:** local, single-user CLI agent on Python 3.11+

This records the production-hardening work completed in this change set and the follow-up work that remains. The implementation keeps the existing LangGraph chat loop and `analyze`, `summarize`, and `ask` workflows.

## Changes implemented

### 1. Persistent conversations and execution recovery

- Added a `ConversationStore` abstraction and versioned SQLite implementation for conversations, messages, summaries, execution IDs, status, and timestamps.
- Kept conversational history and LangGraph checkpoint tables in separate databases under the platform application data directory.
- Added `jarvis sessions list/show/resume/delete`, `jarvis index`, and one-shot conversation continuation with `--conversation-id`. A REPL keeps one conversation ID for its lifetime.
- Created a new execution ID per turn. Completed checkpoints are cleaned up after the answer is stored. Approval pauses are checkpointed; restart recovery resumes from durable state and does not replay an uncertain in-flight side effect.
- Configured an explicit LangGraph serializer allowlist. The runtime owns an `aiosqlite` connection and passes the serializer to `AsyncSqliteSaver` directly, matching the installed saver API.

### 2. Bounded context and graph execution

- Added centralized token counting, model context-window and output-reserve settings, hard per-node budgets, and distinct context builders for planning, routing, execution, reflection, response, and summary updates.
- Compression selects important decisions, errors, pending work, and artifact references instead of blindly truncating conversation and execution context.
- Kept graph state compact with a structured execution ledger and references to bounded JSON artifacts in `RuntimeCache`.
- Replaced ineffective counter deltas with explicit iteration and step updates. Plans and tool inputs are validated, failed tool results are propagated, and the graph enforces iteration and plan limits.
- Restored the memory node and added approval interrupts that can pause and resume from SQLite checkpoints.

### 3. Repository and conversation RAG

- Fixed the recursive Python loader and added repository ingestion for Python, Markdown, JavaScript, TypeScript, Java, Kotlin, Go, Rust, JSON, text, and common configuration formats.
- Added structure-aware chunking, stable content-derived chunk IDs, file hashes, metadata, and source line ranges.
- Added exclusions for secrets, generated paths, ignored paths, oversized files, symlink escapes, and credential-like content inside otherwise ordinary source files.
- Added a SQLite indexing manifest and FTS5 keyword index. Reindexing skips unchanged files, updates changed chunks, and removes stale chunks.
- Completed the Chroma adapter for persistent upsert, metadata filtering, search, and deletion. Local Chroma is optional; semantic retrieval can be combined with lexical ranking, and lexical search remains available without embeddings.
- Kept repository and conversation indexes separately namespaced. Repository Q&A refreshes its index and abstains when relevant evidence is missing. Retrieval context deduplicates evidence and includes file and line citations.

### 4. Runtime, LLMs, tools, and CLI

- Added validated environment-backed settings for workspace, data paths, provider/model choice, retries, timeouts, budgets, and command limits. Groq remains the default; Ollama and eligible-provider fallback are supported.
- Added typed LLM responses while retaining the existing text API, transient-only retries with capped exponential backoff and jitter, timeout enforcement, provider fallback, and a streaming client API.
- Made built-in filesystem tools workspace-bound, with resolved-path/symlink checks, sensitive-file protections, bounded outputs, and approved atomic writes.
- Replaced shell-string execution with argv-based processes, a conservative read-only allowlist, approval for unknown or mutating commands, output limits, timeouts, filtered child environments, and process-tree cleanup.
- Made the tool executor support asynchronous tools and offload legacy synchronous tools. Added structured tool-result validation and safe failure propagation.
- Reworked cache serialization to atomic JSON references with bounded age/size cleanup, and repaired trace serialization/redaction, logging rotation, workflow lifecycle handling, repository summarization interfaces, and collision-safe artifact writes.
- Fixed CLI command routing so the variadic chat prompt no longer consumes registered session/workflow commands.

### 5. Packaging, documentation, and verification

- Aligned runtime and optional RAG/dev dependencies, console entry point, package metadata, and Python version requirements.
- Added Windows/Ubuntu CI for Ruff, mypy, offline tests, and wheel packaging, plus offline evaluation fixtures for planning, tool selection, recovery, and grounded RAG.
- Updated the README, onboarding guide, architecture index, module guides, and roadmap.
- Added tests for persistence/migration, context budgets, incremental and hybrid RAG, actual Chroma persistence/filter/update/delete, tool boundaries and timeouts, graph iteration/replanning/approval, SQLite checkpoint restart recovery, runtime database separation, CLI routing, cache/tracing/artifacts, and mocked LLM resilience.

## Verification results

- `python -m pytest tests -q`: **35 passed, 1 skipped**. The skipped test requires symlink creation, which was unavailable in this Windows environment.
- `ruff check src apps tests`: passed.
- `mypy`: passed for the seven configured core modules.
- Wheel build: `jarvis_runtime-0.2.0-py3-none-any.whl` built successfully.
- CLI root/session help and session listing were exercised. Provider and embedding calls were mocked or left offline; no live Groq/Ollama evaluation was run.

## Remaining work

### Planned follow-up

- Stream generated answer tokens through graph execution to the CLI. The CLI currently shows a live progress indicator while a turn runs; the LLM streaming API is available but is not wired through the graph.
- Add an OS-level or container sandbox for commands. Current controls use argv execution, workspace checks, a conservative command allowlist, and approval; they do not create filesystem or network namespaces.
- Add provider-specific live quality evaluations and acceptance thresholds. Current evaluation fixtures are offline and validate behavior without making provider calls.
- Add and benchmark a concrete reranker. Retrieval currently exposes an optional reranker interface and uses hybrid ranking by default.
- Add migration/export tooling if the local SQLite stores need to move to a shared database. Multi-user authentication, remote APIs, and cross-machine conversation sync remain outside this local CLI scope.

### Additional verification to expand

- Exercise embedding-provider retry behavior with mocked timeout/rate-limit responses and a live opt-in provider check.
- Add more end-to-end cancellation and interrupted-command recovery cases, including OS process-tree behavior on each supported platform.
- Run optional-dependency CI with the `rag` extra across Windows and Linux, including Chroma version compatibility and model-download failure paths.
- Measure context quality, retrieval recall, and latency on representative repositories and long conversations; adjust budgets from those results.

See [NEXT_PHASE_ROADMAP.md](NEXT_PHASE_ROADMAP.md) for the maintained follow-up list and [INDEX.md](INDEX.md) for the current architecture map.
