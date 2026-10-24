# Module 07: Applications, CLI, Configuration, Infrastructure & Testing

**Paths**: `apps/`, `infra/`, `src/assist_runtime/config/`, `tests/`, root configuration  
**Purpose**: User interfaces, CLI entry points, execution environments, test suites, and root packaging configuration for the Jarvis Assistant Runtime.

---

## Architecture Diagram

```mermaid
graph TD
    User([User]) --> CLI["apps/cli/main.py (Typer + Rich)"]
    
    subgraph CLI Commands
        CLI --> REPL["REPL Mode (default loop)"]
        CLI --> OneShot["One-Shot Mode (prompt argument)"]
        CLI --> Analyze["jarvis analyze <repo_path>"]
        CLI --> Summarize["jarvis summarize <files...>"]
        CLI --> Ask["jarvis ask <question> --repo_path"]
    end
    
    REPL --> ChatService[ChatService]
    OneShot --> ChatService
    Analyze --> RepoAnalysisWorkflow[RepoAnalysisWorkflow]
    Summarize --> DocumentSummaryWorkflow[DocumentSummaryWorkflow]
    Ask --> RepoQAWorkflow[RepoQAWorkflow]
```

---

## File Breakdown

### 1. `apps/cli/main.py`
- **Purpose**: Primary executable entrypoint providing a rich CLI interface. Configured as the console script `jarvis` in `pyproject.toml`.
- **Key Commands & Handlers**:
  - `setup_logging(debug_mode=True)`: Called at startup.
  - `@app.callback(invoke_without_command=True) def jarvis(...)`:
    - Handles `--version`: Prints `Jarvis Runtime v0.1.0`.
    - **One-shot mode**: If `prompt` arguments are passed (e.g. `jarvis "what files are here?"`), initializes `ChatService()`, executes `asyncio.run(service.chat(prompt))`, renders response in a Rich `Panel.fit()`, and exits.
    - **REPL mode**: If invoked with no arguments, starts an interactive terminal session (`> ` prompt) in a loop until `exit` or `quit` is typed.
  - `@app.command() def analyze(repo_path: str = ".")`:
    - Executes `RepoAnalysisWorkflow()` on the target path and prints the generated artifact path.
  - `@app.command() def summarize(files: list[str])`:
    - Executes `DocumentSummaryWorkflow()` across the supplied file list and prints the generated artifact path.
  - `@app.command() def ask(question: str, repo_path: str = ".")`:
    - Executes `RepoQAWorkflow()` with `SentenceTransformerEmbedder` and `ChromaVectorStore` to retrieve relevant snippets and print the answer.
- **Dependencies**: `typer`, `rich.console.Console`, `rich.panel.Panel`, `assist_runtime.services.chat_service`, workflows.

---

### 2. `apps/cli/commands/`
- **Status**: **Current stub (empty directory)**.
- **Intended Purpose**: Modular command plugins. As the CLI expands, subcommands (like `analyze`, `summarize`, `ask`, and future tools) should be decoupled from `main.py` into separate command modules in this directory.

---

### 3. `infra/`
- **Status**: **Current stub (empty directory)**.
- **Intended Purpose**: Infrastructure-as-code configurations. Designated for Dockerfiles, `docker-compose.yml` (for hosting local ChromaDB, Ollama containers), and CI/CD workflow manifests.

---

### 4. `src/assist_runtime/config/logging.py`
- **Purpose**: Centralized application logging initialization with dual-environment support.
- **Key Functions**:
  - `setup_logging(debug_mode: bool = False)`:
    - **Dev Mode (`debug_mode=True`)**: Sets root level to `DEBUG`, outputs all logs directly to `sys.stdout` with line numbers and timestamps.
    - **Prod Mode (`debug_mode=False`)**: Sets root level to `INFO`. Directs full logs silently to a `RotatingFileHandler("app.log", maxBytes=5_000_000, backupCount=3)`. Attaches a clean console stream handler that displays only `WARNING` and `ERROR` to the user.
- **Dependencies**: `logging`, `logging.handlers.RotatingFileHandler`, `sys`.

---

### 5. Packaging & Project Metadata

#### a. `pyproject.toml`
- **Build System**: `setuptools>=61.0`, `setuptools.build_meta`.
- **Project Metadata**:
  - Name: `jarvis-runtime`
  - Version: `0.1.0`
  - Requires Python: `>=3.11`
  - Entry points: `jarvis = "apps.cli.main:app"`
- **Package Mapping**: Maps `assist_runtime` to `src/assist_runtime` and `apps` to `apps`.

#### b. `requirements.txt`
- Core dependencies: `fastapi`, `uvicorn`, `typer`, `rich`, `pydantic`, `python-dotenv`, `typing-extensions`.
- LangChain / LangGraph: `langgraph`, `langchain`, `langchain-core`, `langchain-groq`, `langchain-ollama`, `langchain-community`.
- Local LLM: `ollama`.
- Memory & RAG: `sentence-transformers`, `chromadb`.
- Testing: `pytest`.

#### c. `.env` & `.gitignore`
- `.env`: Stores local secrets (specifically `GROQ_API_KEY`).
- `.gitignore`: Ignores `.env`, `env003/`, `.vscode/`, `__pycache__/`, `*.egg-info/`, `.pytest_cache/`, `build/`, `dist/`.

---

### 6. Verification & Test Scripts

#### a. `tests/test_graph_integration.py`
- **Purpose**: Full end-to-end integration test suite verifying the 6-node LangGraph state machine with mock LLMs.
- **Test Cases**:
  - `test_conversational_flow()`: Verifies direct path: `START -> planner -> responder -> END`.
  - `test_tool_execution_flow()`: Verifies tool execution cycle: `START -> planner -> tool_router -> tool_executor -> reflection -> responder -> END`.
  - `test_max_iterations_guard()`: Verifies loop termination guard: loops until `current_iteration >= max_iterations` and routes to `error_handler -> END`.
- **Run Command**:
  ```powershell
  .\env003\Scripts\python.exe tests/test_graph_integration.py
  ```

#### b. `tests/test_text_loader.py`
- **Purpose**: Unit tests for `assist_runtime.memory.loaders.text_loader.TextLoader`.
- **Test Cases**:
  - `test_text_loader_success()`: Creates a temporary `.txt` file, verifies loaded `RawDocument` content and metadata.
  - `test_text_loader_file_not_found()`: Verifies `MemoryLoadError` on non-existent paths.
- **Run Command**:
  ```powershell
  .\env003\Scripts\python.exe tests/test_text_loader.py
  ```

#### c. `test_new_tools.py`
- **Purpose**: Manual developer smoke test for filesystem tools (`find_file`, `grep_search`, `run_command`).
- **Run Command**:
  ```powershell
  .\env003\Scripts\python.exe test_new_tools.py
  ```
