# 07 CLI, settings and tests

Up: [Code map](../INDEX.md)

## Files

| File | What it does |
| --- | --- |
| [apps/cli/main.py](../../apps/cli/main.py) | Every `jarvis` command, the interactive chat and the approval prompt |
| [config/settings.py](../../src/assist_runtime/config/settings.py) | `RuntimeSettings`: every setting, its default and its limits |
| [config/logging.py](../../src/assist_runtime/config/logging.py) | Log file, with credentials hidden |
| [pyproject.toml](../../pyproject.toml) | Dependencies, and the ruff, mypy and pytest configuration |
| [ci.yml](../../.github/workflows/ci.yml) | GitHub checks |
| [offline_cases.json](../../evals/offline_cases.json) | Expected agent behavior, described without calling an LLM |
| [coding.py](../../evals/coding.py), [coding_tasks.toml](../../evals/coding_tasks.toml) | Small coding tasks that measure how well Jarvis fixes real code |
| [RESULTS.md](../../evals/RESULTS.md) | **The scores, task by task, with both loops compared.** Built by [report.py](../../evals/report.py) from [coding_results.json](../../evals/coding_results.json) |

## CLI functions

| Function | Role |
| --- | --- |
| `JarvisGroup` | Tells commands such as `jarvis index` apart from chat text |
| `jarvis` | Entry point for one-shot and interactive chat |
| `_run_repl` | The interactive loop |
| `_working` | The spinner |
| `_approve`, `_describe_operation` | Ask for approval and show what will run |

The version number is in both `pyproject.toml` and the `jarvis` function.

## Settings

Set these as environment variables or in `.env`. Invalid values stop Jarvis at startup.

| Variable | Default | Purpose |
| --- | --- | --- |
| `JARVIS_WORKSPACE` | Current folder | Folder the agent's file tools can touch |
| `JARVIS_DATA_DIR` | `%LOCALAPPDATA%\Jarvis`, or `~/.local/share/jarvis` | Where Jarvis saves its data |
| `JARVIS_LLM_PROVIDER` | `groq` | `groq` or `ollama` |
| `JARVIS_LLM_MODEL` | Provider default | Chat model |
| `JARVIS_LLM_FALLBACK_PROVIDER` | None | Other provider to try after a temporary failure |
| `JARVIS_LLM_TIMEOUT_SECONDS` | `120` | Time limit per LLM call |
| `JARVIS_LLM_RETRIES` | `3` | Attempts per LLM call |
| `JARVIS_OLLAMA_HOST` | Ollama default | Ollama address |
| `JARVIS_EMBEDDING_PROVIDER` | `sentence_transformer` | Or `ollama`, or `openai_compatible` |
| `JARVIS_EMBEDDING_MODEL` | `all-MiniLM-L6-v2` | Embedding model |
| `JARVIS_EMBEDDING_BASE_URL` | `https://api.openai.com/v1` | Address for `openai_compatible` |
| `JARVIS_EMBEDDING_TIMEOUT_SECONDS` | `30` | Time limit for `openai_compatible` |
| `JARVIS_EMBEDDING_RETRIES` | `3` | Attempts per embedding call |
| `JARVIS_OLLAMA_CONTEXT_TOKENS` | `16384` | Context size for Ollama |
| `JARVIS_AGENT_LOOP` | `tools` | `planner` switches to the old loop |
| `JARVIS_REQUEST_BUDGET_TOKENS` | `5000` | Estimated size of each request in the agent loop |
| `JARVIS_MAX_ITERATIONS` | `25` | Tool calls per turn |
| `JARVIS_MAX_PLAN_STEPS` | `20` | Steps in a plan, in the old loop |
| `JARVIS_MAX_TOOL_OUTPUT_CHARS` | `20000` | Output kept from a command |
| `JARVIS_CONTEXT_BUDGET_TOKENS` | `8000` | Context selected for a prompt |
| `JARVIS_MODEL_CONTEXT_WINDOW_TOKENS` | `32000` | Size of the model's context window |
| `JARVIS_RESERVED_OUTPUT_TOKENS` | `2000` | Part of the window kept for the reply |
| `JARVIS_SUMMARY_AFTER_MESSAGES` | `12` | Messages between summary updates |
| `JARVIS_COMMAND_TIMEOUT_SECONDS` | `60` | Default time limit for a command |
| `JARVIS_AUTO_INDEX_REPOSITORIES` | `true` | Update the index before `jarvis ask` |
| `JARVIS_DEBUG` | Off | Detailed logs. Read from the environment only, not `.env` |

API keys use their providers' names: `GROQ_API_KEY` and `OPENAI_API_KEY`.

## Tests

| File | Covers |
| --- | --- |
| [test_agent_loop.py](../../tests/test_agent_loop.py) | The agent loop: tools, approval, limits and resuming |
| [test_graph_integration.py](../../tests/test_graph_integration.py) | The old loop |
| [test_checkpoint_integration.py](../../tests/test_checkpoint_integration.py) | Resuming after a restart |
| [test_cli.py](../../tests/test_cli.py) | Commands and the approval prompt |
| [test_tools_safety.py](../../tests/test_tools_safety.py) | Workspace boundary and command rules |
| [test_llm_resilience.py](../../tests/test_llm_resilience.py) | Retries, rate-limit waits and fallback |
| [test_conversation_store.py](../../tests/test_conversation_store.py) | Saved conversations |
| [test_context_and_rag.py](../../tests/test_context_and_rag.py) | Prompt context, indexing and search |
| [test_chroma_store.py](../../tests/test_chroma_store.py), [test_chroma_vector_store.py](../../tests/test_chroma_vector_store.py) | Semantic search storage |
| [test_workflows.py](../../tests/test_workflows.py) | The `analyze` and `ask` workflows |
| [test_text_loader.py](../../tests/test_text_loader.py) | Text loading |
| [test_runtime_persistence.py](../../tests/test_runtime_persistence.py) | Cache, traces and saved reports |
| [test_coding_tasks.py](../../tests/test_coding_tasks.py) | The coding tasks themselves. Every one must start out unsolved |
| [test_offline_evaluations.py](../../tests/test_offline_evaluations.py) | Evaluation cases, and refusing to answer without evidence |

[conftest.py](../../tests/conftest.py) gives each test its own data folder. `test_new_tools.py` in the repository root is an old manual script with a fixed path, and pytest does not run it.

To run the checks, see [Check your work](../AGENT_GUIDE.md#check-your-work).

## Measure Jarvis on coding tasks

```powershell
python evals/coding.py
```

This asks the real model to solve each task in its own temporary folder, then runs the task's test. It prints the success rate, tokens and time.

| Option | Effect |
| --- | --- |
| Task names, such as `average rename` | Run only those tasks |
| `--loop planner` | Use the old loop |
| `--tokens 8000` | Tokens allowed per minute, and per task. A task that needs more is stopped |
| `--save` | Store the results in `coding_results.json`. Saved tasks that are not rerun keep their old result |
| `--missing` | Run and store only the tasks that have no stored result |

It always uses Groq. A full run uses about 110,000 tokens, and the current Groq key allows 200,000 a day. If the daily limit stops a run, continue later with `--missing`.

Jarvis runs tests and Python code without asking here, and other commands are refused. The folders are not a sandbox. To add a task, follow the notes at the top of `coding_tasks.toml`.
