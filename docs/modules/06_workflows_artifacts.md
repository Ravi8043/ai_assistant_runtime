# Module 06: Workflows, Artifact Writing & Pre-built Pipelines

**Path**: `src/assist_runtime/workflows/`  
**Purpose**: Pre-orchestrated, structured task pipelines compiled directly on the LangGraph engine for deterministic batch jobs. While the main agent graph is an open-ended autonomous loop, workflows provide fixed-topology pipelines for Repository Analysis, Document Summarization, and Repository Q&A, producing formal file artifacts.

---

## Architecture Diagram

```mermaid
graph TD
    subgraph Repo Analysis Workflow (SequentialWorkflow)
        RA_START([START]) --> scan_repository
        scan_repository --> summarize_repository
        summarize_repository --> write_artifact_ra[write_artifact]
        write_artifact_ra --> RA_END([END: repo_analysis.md])
    end

    subgraph Document Summary Workflow (SequentialWorkflow)
        DS_START([START]) --> load_documents
        load_documents --> chunk_documents
        chunk_documents --> summarize_chunks
        summarize_chunks --> synthesize_report
        synthesize_report --> write_artifact_ds[write_artifact]
        write_artifact_ds --> DS_END([END: document_summary.md])
    end

    subgraph Repository QA Workflow (GraphWorkflow)
        QA_START([START]) --> retrieve
        retrieve --> answer
        answer --> write_artifact_qa[write_artifact]
        write_artifact_qa --> QA_END([END: repo_qa.md])
    end
```

---

## File Breakdown

### 1. `src/assist_runtime/workflows/base.py`
- **Purpose**: Foundational abstraction layer for all workflow pipelines.
- **Key Classes**:
  - `WorkflowResult`: Standardized execution return structure containing `success: bool`, `artifacts: list[str]` (file paths on disk), `state: WorkflowState`, and `error: str | None`.
  - `BaseWorkflow(ABC)`: Defines common attributes (`name`, `description`) and abstract `@abstractmethod async def run(self, state: WorkflowState) -> WorkflowResult`. Includes `validate_inputs(state)`.
  - `SequentialWorkflow(BaseWorkflow)`: Takes a list of async step functions, converts them into LangGraph nodes, wires linear edges `START -> step1 -> step2 ... -> END`, and compiles the graph. Handles automatic node-level timing and tracing with `WorkflowTracer`.
  - `GraphWorkflow(BaseWorkflow)`: Wraps an arbitrary pre-compiled LangGraph `StateGraph` into the standard workflow lifecycle, emitting trace events and wrapping output in `WorkflowResult`.
- **Dependencies**: `langgraph.graph.{StateGraph, START, END}`, `assist_runtime.workflows.state`, `assist_runtime.runtime.tracer`.

---

### 2. `src/assist_runtime/workflows/state.py`
- **Purpose**: Defines the universal execution state passed between workflow nodes.
- **Key Classes**:
  - `WorkflowState(BaseModel)`:
    - `workflow_id`: Unique UUID4 token for tracing and caching.
    - `workflow_name`: Identifier (e.g. `"repo_analysis"`, `"document_summary"`, `"repo_qa"`).
    - `goal`: High-level prompt or objective string.
    - `current_step`, `completed_steps`, `pending_steps`, `failed_steps`: Step tracking lists.
    - `step_outputs`: Dict mapping step names to their outputs (e.g. `summary_markdown`, `final_report`, `answer`).
    - `artifacts`: List of absolute paths to generated artifacts written to disk.
    - `started_at`, `completed_at`, `status` (`"pending" | "running" | "completed" | "failed"`), `error`.
    - `metadata`: Arbitrary payload storage (e.g. `llm_client`, `repo_path`, `file_paths`, cache reference tokens).
- **Dependencies**: `pydantic`, `datetime`, `uuid`.

---

### 3. `src/assist_runtime/workflows/artifacts.py`
- **Purpose**: File persistence manager for workflow outputs.
- **Key Classes**:
  - `Artifact(BaseModel)`: First-class output entity with `id`, `name`, `type` (`"markdown" | "json" | "text"`), `path` (absolute path), `workflow_id`, and `created_at`.
  - `ArtifactWriter`:
    - Storage folder: `./artifacts` (configurable).
    - Automatically creates parent directories.
    - `write_markdown(name: str, content: str, workflow_id: str, metadata: dict | None = None) -> Artifact`: Writes content to `<output_dir>/<name>.md` with UTF-8 encoding and returns a typed `Artifact`.
- **Dependencies**: `pydantic`, `pathlib.Path`.

---

### 4. `src/assist_runtime/workflows/registry.py`
- **Purpose**: In-memory registry to look up workflows by name.
- **Key Classes**:
  - `WorkflowRegistry`:
    - `register(workflow: BaseWorkflow)`: Registers workflow; prevents duplicate names.
    - `get(name: str) -> BaseWorkflow | None`: Retrieves workflow instance.
    - `list_workflows() -> list[str]`: Returns registered names.
- **Dependencies**: `assist_runtime.workflows.base.BaseWorkflow`.

---

### 5. Repository Analysis Workflow (`src/assist_runtime/workflows/repo_analysis/`)
- **`workflow.py` (`RepoAnalysisWorkflow`)**:
  - Inherits from `SequentialWorkflow`.
  - Registered steps: `[scan_repository, summarize_repository, write_artifact]`.
  - Requires `repo_path` and `llm_client` in state metadata.
- **`nodes.py`**:
  - `scan_repository(state)`: Runs `RepositoryService.scan_repository(repo_path)` and stores `repo_scan_ref` token in metadata.
  - `summarize_repository(state)`: Calls `SummarizationService.summarize_repository_hierarchy(scan_ref, llm_client)` and records execution duration in `WorkflowTracer`. Stores output markdown in `state.step_outputs["summary_markdown"]`.
  - `write_artifact(state)`: Writes `artifacts/repo_analysis.md` via `ArtifactWriter`.
- **`prompts.py`**:
  - Contains `REPO_ANALYSIS_PROMPT` used for single-pass analysis fallbacks.

---

### 6. Document Summary Workflow (`src/assist_runtime/workflows/document_summary/`)
- **`workflow.py` (`DocumentSummaryWorkflow`)**:
  - Inherits from `SequentialWorkflow`.
  - Registered steps: `[load_documents, chunk_documents, summarize_chunks, synthesize_report, write_artifact]`.
  - Requires `file_paths` and `llm_client` in state metadata.
- **`nodes.py`**:
  - `load_documents(state)`: Ingests files using `MarkdownLoader` or `TextLoader`, saves documents into `RuntimeCache`, passes `loaded_docs_ref`.
  - `chunk_documents(state)`: Splits documents with `RecursiveChunker(chunk_size=2000, chunk_overlap=200)`, caches chunks, passes `chunks_ref`.
  - `summarize_chunks(state)`: Loops through chunks, prompts LLM with `PromptBuilder.build_chunk_summary_prompt()`, collects section summaries, caches output.
  - `synthesize_report(state)`: Combines summaries and calls `PromptBuilder.build_synthesize_report_prompt()` to produce unified markdown report.
  - `write_artifact(state)`: Saves `artifacts/document_summary.md`.
- **`prompts.py`**:
  - Contains `CHUNK_SUMMARY_PROMPT` and `SYNTHESIZE_REPORT_PROMPT`.

---

### 7. Repository QA Workflow (`src/assist_runtime/workflows/repo_qa/`)
- **`workflow.py` (`RepoQAWorkflow`)**:
  - Inherits from `GraphWorkflow`.
  - Uses `compiled_graph=build_repo_qa_graph()`.
  - Requires `goal` (the question) and `llm_client` in metadata.
- **`graph.py`**:
  - Compiles a LangGraph `StateGraph(dict)`:
    - Nodes: `retrieve` -> `answer` -> `write_artifact`.
    - Edges: `START -> retrieve -> answer -> write_artifact -> END`.
- **`nodes.py`**:
  - `retrieve(state)`: Calls `retriever.retrieve(goal, top_k=5)`, saves retrieved chunks to `RuntimeCache`, passes `retrieved_chunks_ref`.
  - `answer(state)`: Uses `WorkflowContextBuilder` to format chunks into markdown headers, prompts LLM via `PromptBuilder.build_repo_qa_prompt()`, saves answer string to `state["step_outputs"]["answer"]`.
  - `write_artifact(state)`: Saves `artifacts/repo_qa.md`.
- **`prompts.py`**:
  - Contains `REPO_QA_PROMPT`.
