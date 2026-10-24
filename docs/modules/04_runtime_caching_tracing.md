# Module 04: Runtime Infrastructure, Services, Caching & Tracing

**Path**: `src/assist_runtime/runtime/` & `src/assist_runtime/services/`  
**Purpose**: Shared runtime infrastructure that powers both the dynamic LangGraph agent state machine and the batch workflows. Solves memory bloat via disk-backed caching, isolates prompts, logs structured execution traces, and runs complex multi-phase repository summarization.

---

## Architecture Diagram

```mermaid
graph TD
    subgraph State Bloat Protection
        LargeData[Large File List / Chunks / AST] --> RuntimeCache
        RuntimeCache --> Disk[".runtime/cache/{ref_id}.json | .pkl"]
        RuntimeCache --> LightRef["ref_id string (e.g. repo_scan_3f81a)"]
        LightRef --> GraphState[GraphState / WorkflowState]
    end

    subgraph Observability
        Nodes[Workflow Nodes / Graph Nodes] --> WorkflowTracer
        WorkflowTracer --> LogFile[".runtime/logs/workflow_traces.jsonl"]
    end

    subgraph Chat Facade
        UserCLI[apps/cli/main.py] --> ChatService
        ChatService --> ExecutionContext
        ChatService --> CompiledGraph[LangGraph Compiled Engine]
    end
```

---

## File Breakdown

### 1. `src/assist_runtime/services/chat_service.py`
- **Purpose**: High-level conversational service facade used by the CLI REPL and one-shot commands.
- **Key Classes**:
  - `ChatService`:
    - Generates a persistent session `thread_id = str(uuid4())`.
    - Retrieves the compiled agent graph from `get_compiled_graph()`.
    - **`async def chat(self, message: str) -> str`**:
      - Assembles the initial `GraphState` dict with `ExecutionContext()`, `HumanMessage(content=message)`, and zeroed iteration counts.
      - Invocates `self.graph.ainvoke(state, config={"configurable": {"thread_id": self.thread_id}})`.
      - Extracts and returns `result.get("final_response", "No response generated.")`.
- **Dependencies**: `uuid`, `langchain_core.messages`, `assist_runtime.graph.registry`, `assist_runtime.graph.state`, `assist_runtime.runtime.context`.

---

### 2. `src/assist_runtime/runtime/cache.py`
- **Purpose**: Manages off-state disk payload storage to prevent LangGraph state serialization bloat and context memory limits.
- **Key Classes**:
  - `RuntimeCache`:
    - Storage path: `.runtime/cache/`.
    - `save_json(data: Any, prefix: str = "obj") -> str`: Dumps arbitrary JSON-serializable payloads to disk, returns a reference token (e.g. `repo_scan_4a8d9b1c`).
    - `load_json(ref_id: str) -> Any`: Retrieves parsed JSON from a reference token.
    - `save_pickle(data: Any, prefix: str = "obj") -> str`: Serializes complex Python objects (such as `list[RawDocument]` or `list[DocumentChunk]`) to `.pkl` and returns a reference token.
    - `load_pickle(ref_id: str) -> Any`: Unpickles objects on demand in downstream nodes.
- **Dependencies**: `json`, `pickle`, `uuid`, `os`.
- **Gotchas**: Files in `.runtime/cache` persist across runs unless cleared.

---

### 3. `src/assist_runtime/runtime/context.py`
- **Purpose**: Execution context tracking active environment variables and file pointers.
- **Key Classes**:
  - `ExecutionContext(dataclass)`:
    - `current_working_directory: Path = Path.cwd`: Default execution folder.
    - `active_repo_path: Path | None`: Target repository if specified.
    - `active_file_path: Path | None`: Currently focused file pointer.
- **Dependencies**: `dataclasses`, `pathlib.Path`.

---

### 4. `src/assist_runtime/runtime/prompt_builder.py`
- **Purpose**: Centralized prompt catalog for batch workflows and summarization. Isolates prompt engineering from orchestration logic.
- **Key Static Methods**:
  - `build_file_summary_prompt(file_path: str, code_content: str) -> str`: Emits strict JSON extraction instructions capturing `purpose`, `exposed_commands`, `architectural_constraints`, and `sub_modules`.
  - `build_module_summary_prompt(module_name: str, context: str) -> str`: Emits markdown synthesis instructions for folder-level domain summaries.
  - `build_repo_analysis_prompt(context: str) -> str`: Instructions for Principal Architect master production runbooks.
  - `build_chunk_summary_prompt(chunk_text: str) -> str`: Document section summarization template.
  - `build_synthesize_report_prompt(summaries: str) -> str`: Map-reduce final report synthesizer.
  - `build_repo_qa_prompt(context: str, question: str) -> str`: Question answering template grounded in code context.
- **Dependencies**: Pure string formatting.

---

### 5. `src/assist_runtime/runtime/tracer.py`
- **Purpose**: Lightweight observability framework logging lifecycle events, execution times, and LLM usage.
- **Key Classes**:
  - `WorkflowTracer`:
    - Storage path: `.runtime/logs/workflow_traces.jsonl`.
    - `on_workflow_start(workflow_name, workflow_id, metadata)`: Emits timestamped start record.
    - `on_workflow_complete(workflow_id, success, error)`: Emits status and errors.
    - `on_node_start(workflow_id, node_name)`: Emits step entry.
    - `on_node_complete(workflow_id, node_name, duration_ms)`: Emits step latency.
    - `on_llm_call(workflow_id, prompt_tokens=0, completion_tokens=0, duration_ms=0.0)`: Records model call metrics.
- **Dependencies**: `time`, `json`, `os`.

---

### 6. `src/assist_runtime/runtime/services/repository_service.py`
- **Purpose**: Fast low-level filesystem traversal for repository scanning.
- **Key Classes**:
  - `RepositoryService`:
    - `scan_repository(repo_path: str) -> str`:
      - Walks directories while filtering `.git`, `__pycache__`, `node_modules`, `env`, `venv`.
      - Collects `path` (relative), `absolute_path`, `size` (bytes), and `ext`.
      - Caches full file metadata dictionary via `RuntimeCache.save_json()` with prefix `repo_scan`.
      - Returns the cache reference ID string.
- **Dependencies**: `os`, `assist_runtime.runtime.cache.RuntimeCache`.

---

### 7. `src/assist_runtime/runtime/services/summarization_service.py`
- **Purpose**: Multi-tier hierarchical codebase summarizer and architectural extractor.
- **Key Classes & Models**:
  - Domain models:
    - `ExposedCommand`: CLI or script commands found in code.
    - `ImportEntry`: Internal vs external module dependencies.
    - `FileSummary`: Purpose, commands, exports, imports, env vars, ports, side effects, importance score.
    - `ModuleSummary`: Directory mandate, commands, dependencies, ASCII tree.
    - `RepositorySummary`: Full codebase architecture blueprint.
  - `SummarizationService`:
    - `summarize_repository_hierarchy(scan_ref_id: str, llm_client) -> str`:
      1. Loads scan payload from `RuntimeCache`.
      2. Ranks files by importance heuristic (entrypoints, configurations, core services score higher than test files or mocks).
      3. Concurrently summarizes top files using a semaphore limit.
      4. Aggregates file summaries into directory module summaries.
      5. Generates the final repository architecture runbook.
      6. Includes robust fallback generation if an individual LLM parse fails.
- **Dependencies**: `asyncio`, `hashlib`, `json`, `pydantic`, `assist_runtime.runtime.cache`, `assist_runtime.runtime.prompt_builder`, `assist_runtime.runtime.tracer`.
