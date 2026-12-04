# Jarvis Assistant Runtime

Jarvis is a command-line AI agent that runs on your machine for a single user. It reads and edits code, runs tools inside one workspace folder, and uses each result to decide what to do next. It remembers conversations between runs.

**Working on the code?** Start at [docs/INDEX.md](docs/INDEX.md). It maps every part of the repository and links to the page for each one.

## Install

Requires Python 3.11 or newer.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[rag]"
```

The `rag` extra adds semantic search. Without it, Jarvis uses keyword search only.

Jarvis uses Groq by default, so put `GROQ_API_KEY` in your environment or in a `.env` file. To run models locally instead, set `JARVIS_LLM_PROVIDER=ollama`.

## Use

| Command | What it does |
| --- | --- |
| `jarvis` | Start an interactive chat |
| `jarvis "List the Python modules in src"` | Ask once and exit |
| `jarvis -c <id> "Continue"` | Ask once in an existing conversation |
| `jarvis sessions list` | List saved conversations (also `show`, `resume` and `delete`, each with an ID) |
| `jarvis index .` | Build or update the search index for a repository |
| `jarvis ask "Where is the graph built?" --repo-path .` | Answer a question from indexed source code |
| `jarvis analyze .` | Write an architecture summary of a repository |
| `jarvis summarize README.md` | Summarize one or more documents |

Jarvis asks before it changes a file or runs any command that it doesn't recognize as read-only.

## Configure

Settings come from environment variables or `.env`. These are the ones you are most likely to change:

| Variable | Default | Purpose |
| --- | --- | --- |
| `JARVIS_WORKSPACE` | Current folder | The only folder the agent's file tools can touch |
| `JARVIS_LLM_PROVIDER` | `groq` | `groq` or `ollama` |
| `JARVIS_LLM_MODEL` | Provider default | Chat model name |
| `JARVIS_DATA_DIR` | `%LOCALAPPDATA%\Jarvis` on Windows | Conversations, indexes, cache and logs |

The [full settings list](docs/modules/07_apps_cli_config_tests.md#settings) has the rest.

## Privacy

Conversations, indexes and logs stay on your machine. Prompts are sent to Groq unless you use Ollama. Embedding text leaves the machine only if you choose a hosted embedding provider.
