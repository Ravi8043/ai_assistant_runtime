# Jarvis Assistant Runtime — Master Architecture Index

Welcome to the comprehensive technical documentation for the **Jarvis Assistant Runtime** (`assist_runtime`). This repository implements a local-first, production-grade autonomous agent and workflow runtime powered by **LangGraph**, **Pydantic**, and a modular **Retrieval-Augmented Generation (RAG)** pipeline.

---

## High-Level System Architecture

The runtime operates across two complementary execution paradigms:
1. **Interactive Autonomous Agent Loop**: An open-ended LangGraph state machine where the agent generates structured JSON execution plans, routes through registered tools, reflects on outputs, heals/replans when errors occur, and synthesizes final answers.
2. **Deterministic Batch Workflows**: Fixed-topology LangGraph pipelines that execute structured multi-phase jobs (e.g., Codebase Architecture Analysis, Map-Reduce Document Summarization, Semantic Repository Q&A) and persist first-class markdown artifacts to disk.

```mermaid
graph TD
    User([User / Developer / CLI]) --> MainCLI[apps/cli/main.py]
    
    subgraph Execution Engines
        MainCLI -->|Natural Language Chat / REPL| ChatService[ChatService]
        ChatService --> AgentGraph["Agent State Machine (LangGraph)"]
        
        MainCLI -->|analyze / summarize / ask| Workflows["Pre-built Workflows (LangGraph)"]
    end
    
    subgraph Core Subsystems
        AgentGraph --> ToolSystem["Tool Registry & Executor (6 tools)"]
        AgentGraph --> LLMSystem["LLM Layer (Groq / Ollama / JSON Parser)"]
        
        Workflows --> MemoryPipeline["Memory & RAG (Loaders/Chunkers/Embedders/ChromaDB)"]
        Workflows --> RuntimeServices["Runtime Services (Hierarchical Summarization / Tracing / Cache)"]
    end
    
    subgraph Outputs
        AgentGraph --> ConversationalResponse[Rich Terminal Response]
        Workflows --> ArtifactFiles[".artifacts/*.md Artifacts"]
    end
```

---

## Master Navigation & Documentation Suite

### 1. Core Guides
- **[Agent Architecture & Onboarding Guide](AGENT_GUIDE.md)**: **Mandatory reading for AI coding agents**. Comprehensive mental model, state invariants, cache rules, extension playbooks, and coding conventions.
- **[Next Phase & Remaining Work Roadmap](NEXT_PHASE_ROADMAP.md)**: Thorough audit of stubbed files, functional gaps, persistence upgrades, streaming, and phased development roadmap.

### 2. Modular Subsystem Breakdowns (`docs/modules/`)
Every source file in the repository is documented in detail within the following child modules:

| Subsystem | Document | Files Covered & Scope |
| :--- | :--- | :--- |
| **01. Graph Orchestration** | **[01_graph_orchestration.md](modules/01_graph_orchestration.md)** | `builder.py`, `state.py`, `registry.py`, `edges/conditions.py`, and all 6 nodes (`planner`, `tool_router`, `tool_executor`, `reflection`, `responder`, `error_node`, `memory` stub). |
| **02. LLM & Parsing** | **[02_llm_core_parsing.md](modules/02_llm_core_parsing.md)** | `client.py`, `retry.py`, `timeout.py`, `core/base.py`, `core/types.py`, `parsing/structured.py`, `providers/groq.py`, `providers/ollama.py`. |
| **03. Memory & RAG** | **[03_memory_rag.md](modules/03_memory_rag.md)** | `document.py`, `chunk.py`, `retrieved_chunk.py`, `exceptions.py`, loaders (`text`, `markdown`, `python`, `directory`), `recursive_chunker`, embedders (`sentence_transformer`, `ollama`), `chroma.py`, `retriever.py`, `context_builder.py`. |
| **04. Runtime Infrastructure** | **[04_runtime_caching_tracing.md](modules/04_runtime_caching_tracing.md)** | `cache.py` (disk offloader), `context.py`, `prompt_builder.py`, `tracer.py` (JSONL logger), `services/chat_service.py`, `services/repository_service.py`, `services/summarization_service.py`. |
| **05. Tool System** | **[05_tools_filesystem.md](modules/05_tools_filesystem.md)** | `base.py`, `bootstrap.py`, `executor.py`, `registry.py`, filesystem tools (`list_dir`, `read_file`, `write_file`, `find_file`, `grep_search`, `run_command`). |
| **06. Workflows & Artifacts** | **[06_workflows_artifacts.md](modules/06_workflows_artifacts.md)** | `base.py` (`SequentialWorkflow`, `GraphWorkflow`), `state.py`, `artifacts.py` (`ArtifactWriter`), `registry.py`, `repo_analysis/`, `document_summary/`, `repo_qa/`. |
| **07. Applications & Tests** | **[07_apps_cli_config_tests.md](modules/07_apps_cli_config_tests.md)** | `apps/cli/main.py`, `apps/cli/commands/`, `infra/`, `config/logging.py`, `pyproject.toml`, `requirements.txt`, integration tests, unit tests. |

---

## Codebase Directory Map

```text
assistant_runtime/
├── .env                                  # Environment secrets (e.g. GROQ_API_KEY)
├── .gitignore                            # Source control exclusions
├── ORCHESTRATION.MD                      # Early state-machine blueprint
├── README.md                             # High-level repository overview
├── pyproject.toml                        # Package configuration (jarvis console script)
├── requirements.txt                      # Project pip dependencies
├── test_new_tools.py                     # Manual tool verification script
│
├── apps/                                 # Application entrypoints
│   └── cli/
│       ├── commands/                     # Modular CLI subcommand plugins (future)
│       └── main.py                       # Main Typer executable CLI with REPL & subcommands
│
├── docs/                                 # Comprehensive Documentation Suite
│   ├── INDEX.md                          # Master parent architecture index (this file)
│   ├── AGENT_GUIDE.md                    # Operational manual for AI coding agents
│   ├── NEXT_PHASE_ROADMAP.md             # Unbuilt features, stubs, and technical debt roadmap
│   └── modules/                          # Subsystem child reference files
│       ├── 01_graph_orchestration.md     # LangGraph state machine & 6 nodes
│       ├── 02_llm_core_parsing.md        # UnifiedLLMClient, Groq, Ollama, JSON parser
│       ├── 03_memory_rag.md              # Loaders, chunkers, embedders, ChromaDB
│       ├── 04_runtime_caching_tracing.md # RuntimeCache, PromptBuilder, WorkflowTracer
│       ├── 05_tools_filesystem.md        # ToolRegistry, ToolExecutor, 6 filesystem tools
│       ├── 06_workflows_artifacts.md     # SequentialWorkflow, GraphWorkflow, ArtifactWriter
│       └── 07_apps_cli_config_tests.md   # CLI, logging, dependencies, test suites
│
├── infra/                                # Infrastructure-as-code & containers (stub)
│
├── src/
│   └── assist_runtime/
│       ├── config/                       # Logging & system configurations
│       ├── graph/                        # LangGraph orchestration state machine
│       │   ├── edges/                    # Conditional routing functions
│       │   └── nodes/                    # Planner, router, executor, reflection, responder
│       ├── llm/                          # LLM abstraction, retries, timeouts, parsing
│       ├── memory/                       # RAG pipeline, loaders, chunkers, vector store
│       ├── runtime/                      # Disk cache, execution tracing, prompt builders
│       ├── services/                     # ChatService facade
│       ├── tools/                        # BaseTool, registry, executor, filesystem tools
│       └── workflows/                    # Pre-built batch workflow pipelines
│
└── tests/                                # Test suites
    ├── test_graph_integration.py         # End-to-end integration tests for LangGraph cycles
    └── test_text_loader.py               # Unit test for document loaders
```

---

## Core Technologies

| Layer | Technology | Rationale |
| :--- | :--- | :--- |
| **Orchestration** | LangGraph & LangChain Core | Cyclic state machine with state reducers and conditional edge routing. |
| **CLI & Interface** | Typer & Rich | Interactive command-line experience with colorized formatting and REPL. |
| **Validation** | Pydantic v2 | Strict structural typing for plans, steps, chunks, documents, and artifacts. |
| **LLM Inference** | Groq & Ollama | Ultra-low latency cloud inference via Groq; offline local inference via Ollama. |
| **Vector Indexing** | ChromaDB & SentenceTransformers | Persistent local embeddings (`all-MiniLM-L6-v2`) and vector similarity search. |
| **Text Chunking** | LangChain Text Splitters | Recursive semantic text splitting with metadata preservation. |

---

## Quickstart Guide

### 1. Environment Setup
```powershell
# Create and activate virtual environment
python -m venv env003
.\env003\Scripts\activate

# Install dependencies
pip install -r requirements.txt
pip install -e .
```

### 2. Configure API Keys
Create a `.env` file in the root directory:
```env
GROQ_API_KEY=your_groq_api_key_here
```

### 3. Running the Assistant
```powershell
# Interactive REPL mode
.\env003\Scripts\python.exe -m apps.cli.main

# One-shot natural language query
.\env003\Scripts\python.exe -m apps.cli.main "List all python files in the src directory"

# Run repository architectural analysis
.\env003\Scripts\python.exe -m apps.cli.main analyze .

# Run document summarization
.\env003\Scripts\python.exe -m apps.cli.main summarize README.md ORCHESTRATION.MD

# Run repository Q&A
.\env003\Scripts\python.exe -m apps.cli.main ask "How does the planner node decide to revise a plan?"
```

### 4. Running Tests
```powershell
# Run LangGraph integration smoke tests
.\env003\Scripts\python.exe tests/test_graph_integration.py

# Run memory loader unit tests
.\env003\Scripts\python.exe tests/test_text_loader.py
```
