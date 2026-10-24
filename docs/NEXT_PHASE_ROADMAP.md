# Next Phase & Remaining Work Roadmap

**Path**: `docs/NEXT_PHASE_ROADMAP.md`  
**Purpose**: Comprehensive audit of current system limitations, empty stubs, technical debt, and a prioritized phased roadmap for future development of the Jarvis Assistant Runtime.

---

## 1. Codebase Audit: Empty Stubs & Unimplemented Files

During the full codebase analysis, several empty (0-byte) or placeholder files and directories were identified. These represent immediate implementation targets:

| File / Directory | Current Status | Mandate & Required Implementation |
| :--- | :--- | :--- |
| `src/assist_runtime/graph/nodes/memory.py` | **0 bytes (empty)** | **Graph Memory Node**: Should sit between `START` and `planner`. Ingests user input, queries the `Retriever` or vector database for relevant past conversation turns or codebase documentation, and injects context into `state["messages"]`. |
| `src/assist_runtime/llm/core/types.py` | **0 bytes (empty)** | **LLM Domain Types**: Define standardized Pydantic models for `LLMMessage`, `LLMResponse`, `TokenUsage`, `ModelConfig`, and `FinishReason` to eliminate raw string coupling across providers. |
| `src/assist_runtime/llm/prompts/system.py` | **0 bytes (empty)** | **System Prompt Catalog**: Either consolidate agent system prompts here (e.g. Jarvis persona, safety guidelines) or formally deprecate in favor of `PromptBuilder`. |
| `src/assist_runtime/llm/prompts/templates.py` | **0 bytes (empty)** | **Prompt Templates**: Reusable Jinja2 / string formatting templates for few-shot examples and tool calling schemas. |
| `apps/cli/commands/` | **Empty directory** | **Modular CLI Commands**: Extract subcommands from `apps/cli/main.py` (`analyze.py`, `summarize.py`, `ask.py`, `chat.py`) into independent Typer subcommand modules. |
| `infra/` | **Empty directory** | **Deployment Infrastructure**: Dockerfile, `docker-compose.yml` (for local ChromaDB and Ollama services), and GitHub Actions CI workflow definitions. |

---

## 2. Technical Debt & Architectural Gaps

### Gap 1: In-Memory Checkpointer Loses State on Exit
- **Current State**: `src/assist_runtime/graph/builder.py` uses `InMemorySaver()`.
- **Limitation**: As soon as the CLI process exits, the entire conversation thread, plan history, and reflection state are permanently lost.
- **Solution**: Upgrade to persistent SQLite checkpointing using `langgraph-checkpoint-sqlite` (`SqliteSaver.from_conn_string(".runtime/checkpoints.db")`). This will enable persistent multi-turn conversations and workflow resumption across sessions.

### Gap 2: Lack of Real-Time Token Streaming
- **Current State**: `ChatService.chat()` and `apps/cli/main.py` block until the full response is completed before rendering it in a `rich.panel.Panel`.
- **Limitation**: When using complex planning or large LLMs, the user stares at a blank screen for 10-25 seconds with no feedback.
- **Solution**: Implement async token streaming via LangGraph's `.astream_events()` or provider callback handlers, piping tokens into a Rich `Live` display context.

### Gap 3: Synchronous Blocking I/O in Async Loop
- **Current State**: `RunCommandTool` uses synchronous `subprocess.run(...)`, and file loaders use synchronous `Path.read_text(...)`.
- **Limitation**: When `run_command` executes a 45-second test or script, Python's asyncio event loop is completely blocked, preventing concurrent tasks or heartbeat monitors from executing.
- **Solution**: Convert `RunCommandTool` to `asyncio.create_subprocess_shell` or offload to worker threads using `asyncio.to_thread`.

### Gap 4: Missing Tool Sandboxing & Safety Guards
- **Current State**: `RunCommandTool` and `WriteFileTool` have unrestricted access to the host machine.
- **Limitation**: An LLM hallucination or malicious instruction could overwrite critical system files (`rm -rf` or overwriting `pyproject.toml`).
- **Solution**: Implement a path boundary guard (directory jail) preventing writes outside the working repository, and add an interactive confirmation prompt in the CLI for destructive commands (`rm`, `drop`, `delete`).

### Gap 5: Automated Test Coverage Deficit
- **Current State**: Only two test files exist (`tests/test_graph_integration.py` and `tests/test_text_loader.py`).
- **Limitation**: Zero unit tests for:
  - Tools (`read_file`, `write_file`, `list_dir`, `run_command`, `grep_search`, `find_file`).
  - Memory chunkers (`RecursiveChunker` edge cases, metadata normalization).
  - Embedders and vector store (`ChromaVectorStore` add/search).
  - Batch workflows (`RepoAnalysisWorkflow`, `DocumentSummaryWorkflow`, `RepoQAWorkflow`).
- **Solution**: Implement a comprehensive pytest suite in `tests/` with 80%+ code coverage.

---

## 3. Phased Implementation Roadmap

```mermaid
gantt
    title Jarvis Assistant Runtime — Development Roadmap
    dateFormat  YYYY-MM-DD
    section Phase 1: Core Hardening
    Implement memory.py & types.py        :p1_1, 2026-11-01, 7d
    Persistent SQLite Checkpointer        :p1_2, after p1_1, 5d
    Comprehensive Unit Test Suite         :p1_3, after p1_2, 7d
    section Phase 2: CLI & Streaming
    Modularize apps/cli/commands/         :p2_1, after p1_3, 4d
    Real-time token streaming with Rich   :p2_2, after p2_1, 6d
    Multi-turn session management         :p2_3, after p2_2, 5d
    section Phase 3: Tool Expansion
    Async Subprocess & Tool Sandboxing    :p3_1, after p2_3, 6d
    Web Search & Fetch Tools              :p3_2, after p3_1, 7d
    Human-in-the-loop plan confirmation   :p3_3, after p3_2, 5d
    section Phase 4: Infra & Production
    Docker & docker-compose in infra/     :p4_1, after p3_3, 5d
    CI/CD GitHub Actions Pipeline         :p4_2, after p4_1, 4d
    Evaluation Benchmark Harness          :p4_3, after p4_2, 7d
```

---

### Phase 1: Core Hardening & Memory Node (Target: Milestone 0.2.0)
- [ ] **Fill `graph/nodes/memory.py`**:
  - Implement `create_memory_node(retriever: Retriever)`.
  - Connect `START -> memory -> planner` in `builder.py`.
  - Injects semantic memory from previous queries into `GraphState["messages"]`.
- [ ] **Fill `llm/core/types.py`**:
  - Implement `LLMMessage`, `LLMResponse`, `TokenUsage`, `ModelConfig`.
- [ ] **Persistent Checkpointer**:
  - Replace `InMemorySaver` with `SqliteSaver` in `builder.py`.
  - Support resuming previous sessions with `jarvis --thread-id <id>`.
- [ ] **Unit Test Expansion**:
  - Add `tests/test_tools.py` testing all 6 filesystem tools.
  - Add `tests/test_chunkers.py` and `tests/test_chroma.py`.
  - Add `tests/test_workflows.py`.

### Phase 2: CLI Modularization & Token Streaming (Target: Milestone 0.3.0)
- [ ] **Modularize CLI**:
  - Decompose `apps/cli/main.py` into `apps/cli/commands/chat.py`, `analyze.py`, `summarize.py`, `ask.py`.
  - Create standard command plugin loader.
- [ ] **Real-Time Streaming**:
  - Add streaming generator to `UnifiedLLMClient`.
  - Implement Rich `Live` display streaming tokens in the CLI REPL.
- [ ] **Session Commands**:
  - Add `jarvis sessions list`, `jarvis sessions resume <id>`, `jarvis sessions delete <id>`.

### Phase 3: Tool Expansion & Sandboxing (Target: Milestone 0.4.0)
- [ ] **Async Tool Engine**:
  - Refactor `ToolExecutor` and tools to support native async execution (`async def execute(...)`).
  - Convert `RunCommandTool` to `asyncio.create_subprocess_shell`.
- [ ] **Safety Sandboxing**:
  - Path confinement: disallow `write_file` outside `cwd` unless explicitly allowed.
  - Command filter: block or require interactive confirmation for dangerous commands (`rm -rf`, format drives, etc.).
- [ ] **Network Tools**:
  - Add `web_search` tool (e.g. DuckDuckGo / Tavily / Serper).
  - Add `fetch_web_page` tool with HTML-to-Markdown extraction.
- [ ] **Interactive Plan Approval**:
  - Optional flag `--confirm-plan` allowing the user to review and edit the generated `ExecutionPlan` before tools execute.

### Phase 4: Production Infrastructure & Evaluation (Target: Milestone 1.0.0)
- [ ] **Containerization (`infra/`)**:
  - Multi-stage `Dockerfile` with Python 3.11, PyTorch/SentenceTransformers, and pre-cached models.
  - `docker-compose.yml` spinning up Jarvis Runtime, ChromaDB, and an Ollama instance.
- [ ] **CI/CD Pipeline**:
  - GitHub Actions workflow running linting (`ruff`), type checking (`mypy`), and test suite (`pytest`) on every pull request.
- [ ] **Agent Benchmark Suite**:
  - Create benchmark datasets assessing planner accuracy, tool call precision, and reflection self-healing rates across different models (DeepSeek, Qwen 2.5, Claude, GPT-4o).
