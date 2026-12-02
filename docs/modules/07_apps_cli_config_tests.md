# Module 07: CLI, Configuration, Packaging, and CI

**Paths:** `apps/`, `src/assist_runtime/config/`, `tests/`, `.github/workflows/`, and root packaging files.

The Typer CLI retains `analyze`, `summarize`, `ask`, one-shot prompts, and the interactive REPL. It adds `sessions list/show/resume/delete` and `index`. A REPL keeps one conversation ID; one-shot calls can select a conversation with `--conversation-id`. The lifecycle-managed application runtime opens separate conversation and graph checkpoint databases and closes clients and saver resources reliably.

`RuntimeSettings` validates workspace paths, provider names, URLs, budgets, iteration limits, retry/timeouts, and data paths from environment variables. Groq is the default; Ollama is selectable, and provider fallback is optional. Local conversation data and trace files live below the platform application data directory unless `JARVIS_DATA_DIR` overrides it.

```text
jarvis "Summarize this change" --conversation-id <id>
jarvis sessions list
jarvis sessions show <id>
jarvis sessions resume <id>
jarvis sessions delete <id>
jarvis index [PATH]
jarvis ask --repo-path PATH "Where is the graph built?"
```

Tests use temporary SQLite databases, mocked LLMs, and offline fixtures. CI runs Ruff, targeted mypy checks, the test suite, and a wheel build on Windows and Ubuntu. Repository RAG offline cases are described in `evals/offline_cases.json`; live-provider evaluations remain opt-in. Install with `python -m pip install -e ".[dev,rag]"` during development.
