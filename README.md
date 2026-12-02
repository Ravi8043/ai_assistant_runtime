# Jarvis Assistant Runtime

Jarvis is a local, single-user CLI agent built around LangGraph. It plans tool work, runs workspace-scoped tools, checks results, and answers from conversation or repository context. Conversation history, execution checkpoints, caches, indexes, and traces are stored separately on the local machine.

## Install

Requires Python 3.11 or newer.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[rag]"
```

The `rag` extra installs ChromaDB and Sentence Transformers. Jarvis still supports lexical search if semantic dependencies or a model are unavailable. For development and CI, install `python -m pip install -e ".[dev,rag]"`.

Set `GROQ_API_KEY` in the environment or a local `.env` file to use the default Groq provider. Ollama is also supported.

## Use

```powershell
jarvis
jarvis "List the Python modules in src"
jarvis --conversation-id <conversation-id> "Continue the deployment discussion"

jarvis sessions list
jarvis sessions show <conversation-id>
jarvis sessions resume <conversation-id>
jarvis sessions delete <conversation-id>

jarvis index .
jarvis ask "Where is the checkpoint database configured?" --repo-path .
jarvis analyze .
jarvis summarize README.md docs/AGENT_GUIDE.md
```

One-shot requests create a conversation and print its ID. The REPL keeps one conversation for the life of that process. `sessions resume` restores recent messages and the maintained summary, then checks for any interrupted execution.

## Architecture

```mermaid
graph TD
    START --> memory --> planner
    planner -->|tool work| tool_router --> tool_executor --> reflection
    reflection -->|continue or revise| planner
    reflection -->|complete| responder
    planner -->|conversation| responder
    planner -->|invalid or failed| error_handler
    responder --> END
    error_handler --> END
```

Each user turn receives a separate execution ID. The graph state contains a compact plan, an execution ledger, and references to cached artifacts. Tool outputs are stored outside the checkpoint state. SQLite conversation history and LangGraph checkpoints use different database files. A completed execution’s checkpoint is deleted after its response is stored; interrupted approvals remain resumable. Jarvis does not replay a tool when the last checkpoint leaves its side effect uncertain.

Context builders select conversation summaries, recent messages, relevant retrieved messages, plan state, and the result needed by each node. Token budgets use the model tokenizer when `tiktoken` is installed and a conservative estimate otherwise. Repository indexing supports incremental updates, SQLite FTS5 keyword search, and optional Chroma semantic search. Repository and conversation corpora use separate namespaces. Answers include file and line citations and abstain when no sufficiently relevant evidence is found.

## Configuration

Settings are validated at startup and may be set as environment variables or in `.env`:

| Variable | Default | Purpose |
| --- | --- | --- |
| `JARVIS_WORKSPACE` | Current directory | Boundary for built-in file tools and routine commands |
| `JARVIS_DATA_DIR` | `%LOCALAPPDATA%\Jarvis` on Windows; `$XDG_DATA_HOME/jarvis` or `~/.local/share/jarvis` elsewhere | Local conversations, checkpoints, indexes, cache, and logs |
| `JARVIS_LLM_PROVIDER` | `groq` | `groq` or `ollama` |
| `JARVIS_LLM_MODEL` | Provider default | Chat model name |
| `JARVIS_LLM_FALLBACK_PROVIDER` | unset | Optional alternate provider used after transient failures |
| `JARVIS_OLLAMA_HOST` | Ollama default | Optional Ollama server URL |
| `JARVIS_EMBEDDING_PROVIDER` | `sentence_transformer` | `sentence_transformer`, `ollama`, or `openai_compatible` |
| `JARVIS_EMBEDDING_MODEL` | `all-MiniLM-L6-v2` | Embedding model name |
| `JARVIS_EMBEDDING_BASE_URL` | OpenAI embeddings URL | OpenAI-compatible embedding endpoint |
| `JARVIS_MAX_ITERATIONS` | `10` | Maximum tool calls per turn |
| `JARVIS_CONTEXT_BUDGET_TOKENS` | `8000` | Overall prompt-context budget |
| `JARVIS_MODEL_CONTEXT_WINDOW_TOKENS` | `32000` | Model context window used to cap context |
| `JARVIS_AUTO_INDEX_REPOSITORIES` | `true` | Refresh the repository index before `ask` |

Other limits include LLM and embedding retries/timeouts, output size, plan size, summary cadence, and command timeout. Telemetry is disabled in Chroma. Local traces and logs are redacted and rotated.

## Safety and data

- Built-in file tools resolve symlinks and stay inside the configured workspace. Credential and private-key files are excluded from ingestion and denied by the direct file reader.
- Commands run as argv processes without a shell. Shell operators are rejected. Ordinary scoped `rg`, `git status`, and version checks are allowed; unknown or mutating commands require interactive approval. Non-interactive runs deny approval requests.
- File writes require approval and use atomic replacement. Tool output is bounded and cached outside graph state.
- Conversation and checkpoint databases, caches, vector indexes, logs, and traces stay under the local data directory. POSIX data directories use owner-only permissions.
- Groq and hosted embedding providers receive prompt or embedding input when configured. Select Ollama and local embeddings when model processing should remain on the machine.

## Development

```powershell
python -m pytest tests -q
python -m ruff check src apps tests
python -m mypy
python -m build
```

The offline evaluation fixtures are in [`evals/offline_cases.json`](evals/offline_cases.json). Tests use mocked providers and temporary SQLite databases; live provider evaluation is opt-in. See [`docs/INDEX.md`](docs/INDEX.md) for architecture notes, [`docs/AGENT_GUIDE.md`](docs/AGENT_GUIDE.md) for contributor invariants, and [`docs/NEXT_PHASE_ROADMAP.md`](docs/NEXT_PHASE_ROADMAP.md) for scope and deferred work.
