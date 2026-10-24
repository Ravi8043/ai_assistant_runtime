# Jarvis Assistant Runtime

A powerful, LangGraph-powered AI Assistant designed to serve as an autonomous coding and system management companion. It leverages reasoning models to plan, execute tools, reflect on outcomes, and synthesize final responses.

## 📚 Documentation Suite

Comprehensive architecture, child module reference, and agent guidelines are available in the [`docs/`](docs/) directory:

- 🗺️ **[Master Architecture Index](docs/INDEX.md)**: High-level overview, system topology, codebase file map, and technology stack.
- 🤖 **[Agent Architecture & Onboarding Guide](docs/AGENT_GUIDE.md)**: **Essential reading for AI agents & contributors**. Mental model, state invariants, cache offloading, and extension playbooks.
- 🚀 **[Next Phase & Remaining Work Roadmap](docs/NEXT_PHASE_ROADMAP.md)**: Technical audit of empty stubs, persistence upgrades, streaming, and phased milestones.
- 📦 **[Modular Subsystem Reference](docs/INDEX.md#2-modular-subsystem-breakdowns-docsmodules)**:
  - [01. Graph Orchestration](docs/modules/01_graph_orchestration.md) (LangGraph state machine & 6 nodes)
  - [02. LLM & Structured Parsing](docs/modules/02_llm_core_parsing.md) (UnifiedLLMClient, Groq, Ollama, reasoning tag parsing)
  - [03. Memory & RAG Pipeline](docs/modules/03_memory_rag.md) (Loaders, chunkers, embedders, persistent ChromaDB)
  - [04. Runtime Services & Tracing](docs/modules/04_runtime_caching_tracing.md) (RuntimeCache, PromptBuilder, WorkflowTracer, SummarizationService)
  - [05. Tool System & Filesystem](docs/modules/05_tools_filesystem.md) (ToolRegistry, ToolExecutor, 6 built-in filesystem tools)
  - [06. Pre-built Workflows & Artifacts](docs/modules/06_workflows_artifacts.md) (SequentialWorkflow, GraphWorkflow, ArtifactWriter)
  - [07. CLI, Configuration & Testing](docs/modules/07_apps_cli_config_tests.md) (Typer CLI, logging setup, test suites)


## Architecture

The orchestration engine uses **LangGraph** to manage a robust state machine workflow:

```mermaid
graph TD
    START --> planner
    planner -- "requires_tools == True" --> tool_router
    planner -- "requires_tools == False" --> responder
    
    tool_router --> tool_executor
    tool_executor --> reflection
    
    reflection -- "objective_met" --> responder
    reflection -- "needs_revision/continue" --> planner
    reflection -- "max_iterations/error" --> error_handler
    
    responder --> END
    error_handler --> END
```

### Core Nodes
- **`planner`**: Evaluates the objective and builds a step-by-step JSON Execution Plan. Handles replanning if feedback is provided.
- **`tool_router`**: Advances the plan and routes to the executor.
- **`tool_executor`**: Safely executes tools, catching exceptions and returning standardized output.
- **`reflection`**: Evaluates the tool's output (or errors) against the objective to decide if the plan succeeded, needs revision, or is finished.
- **`responder`**: Synthesizes the execution context and finalizes a human-readable response.
- **`error_handler`**: Gracefully manages loop terminations or catastrophic failures.

## Capabilities & Tools

Jarvis is equipped with a centralized `ToolRegistry` that can be easily extended. Built-in filesystem and system tools include:

* **`list_dir`**: List contents of a given directory.
* **`read_file`**: Read a file's contents safely with UTF-8 encoding.
* **`write_file`**: Overwrite or create files.
* **`find_file`**: Recursively locate files using glob patterns, automatically bypassing heavy directories (e.g., `.git`, `node_modules`).
* **`grep_search`**: Recursively search inside text files for patterns or RegEx.
* **`run_command`**: Execute system shell commands (e.g., Python scripts, tests) with output truncation and timeouts to protect context limits.

## Smart JSON Parsing

Reasoning models (like DeepSeek, Llama-3, Qwen) often inject `<think>` blocks before their JSON output. The `StructuredOutputParser` actively intercepts and strips these thought sequences before safely extracting the JSON blocks.


* **Service-Oriented Orchestration**: Core business logic has been extracted into dedicated services (e.g., `RepositoryService`, `SummarizationService`), keeping workflow nodes thin and focused entirely on LangGraph orchestration.
* **Lightweight State & Caching**: Massive objects are no longer stuffed into workflow state. `RuntimeCache` saves large payloads (like codebase scans) to disk, passing lightweight string references through the graph.
* **Rich Metadata Extraction**: File summarization utilizes strict Pydantic parsing to extract deep metadata, capturing `exports`, `env_vars`, executable `commands`, `dependencies`, and `side_effects` natively.
* **LLM Resilience**: All LLM calls are hardened with strict timeouts (`asyncio.wait_for`) and 3-attempt exponential backoff retry loops to prevent deadlocks and handle transient failures.
* **Universal Execution Tracing**: `SequentialWorkflow` now compiles internally using `LangGraph`, enabling consistent execution tracing. The new `WorkflowTracer` cleanly logs execution durations and LLM performance.
* **Centralized Prompting**: The `PromptBuilder` isolates all system prompts, keeping prompt templates clean and modular.

## Workflows

The system now supports three foundational orchestrated workflows, all compiled under the LangGraph engine for full tracing and structured execution:

### Repository Analysis
Generates a comprehensive architectural summary of a codebase.
```mermaid
graph TD
    START --> scan_repository
    scan_repository --> summarize_repository
    summarize_repository --> write_artifact
    write_artifact --> END
```

### Document Summary
Ingests large texts and performs a hierarchical map-reduce summarization.
```mermaid
graph TD
    START --> load_documents
    load_documents --> chunk_documents
    chunk_documents --> summarize_chunks
    summarize_chunks --> synthesize_report
    synthesize_report --> write_artifact
    write_artifact --> END
```

### Repository QA (Retrieval)
Answers questions directly grounded in the repository's source code.
```mermaid
graph TD
    START --> retrieve
    retrieve --> answer
    answer --> write_artifact
    write_artifact --> END
```

## Memory & RAG Pipeline

The `memory` package provides a highly modular Retrieval-Augmented Generation (RAG) infrastructure. It is designed to be agnostic to the specific vector store or embedding model, allowing seamless swapping of technologies.

```mermaid
graph TD
    subgraph Data Ingestion
        A[Loaders] --> B[Chunkers]
        B --> C[Embedders]
        C --> D[(Vector Store)]
    end

    subgraph Query & Retrieval
        E[User Query] --> F[Retriever]
        F --> |Embeds Query| C
        F --> |Searches| D
        D --> |Returns| G[Retrieved Chunks]
        G --> H[Context Builder]
        H --> |Formats Context| I[LLM Prompt]
    end
```

**Key Components:**
* **Loaders & Chunkers**: Process raw files into manageable text segments.
* **Embedders**: Interface for embedding models (e.g., OpenAI, Cohere).
* **Vector Store**: Interface for vector databases (e.g., Chroma, Pinecone).
* **Retriever**: Orchestrates the semantic search by embedding queries and querying the database.
* **Context Builder**: Formats the raw retrieved chunks into clean, structured Markdown context strings (respecting token limits) for LLM consumption.

## Running the Assistant

You can invoke the assistant locally using the CLI:

```bash
# Example command
jarvis
```

Ensure your environment variables (like API keys) are configured properly in your `.env` file before executing!
