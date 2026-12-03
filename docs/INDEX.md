# Code map

This is the starting point for anyone, human or coding agent, working on Jarvis. Find the area you need below, open its page, and go from there to the exact file.

## How the docs are organized

```text
README.md                          install and use Jarvis
└── docs/INDEX.md                  you are here: the whole repository at a glance
    ├── ORCHESTRATION.MD           what happens during one chat turn, start to finish
    ├── docs/AGENT_GUIDE.md        rules to keep, and recipes for common changes
    ├── docs/NEXT_PHASE_ROADMAP.md known bugs, limits and deferred work
    └── docs/modules/              one page per code area, listing every file
```

For most changes, read [ORCHESTRATION.MD](../ORCHESTRATION.MD), then the [rules](AGENT_GUIDE.md#rules), then the one module page you need. If something looks broken, check the [known bugs](NEXT_PHASE_ROADMAP.md#known-bugs).

## Code areas

| Folder | Responsible for | Page |
| --- | --- | --- |
| `apps/cli/` | Commands, interactive chat, approval prompt | [07 CLI, settings and tests](modules/07_apps_cli_config_tests.md) |
| `src/assist_runtime/services/` | Running a chat turn, saving conversations | [04 Chat service and runtime](modules/04_runtime_caching_tracing.md) |
| `src/assist_runtime/runtime/` | Startup, prompt context, cache, traces | [04 Chat service and runtime](modules/04_runtime_caching_tracing.md) |
| `src/assist_runtime/graph/` | The agent loop: plan, run tools, reflect, answer | [01 Agent graph](modules/01_graph_orchestration.md) |
| `src/assist_runtime/tools/` | Tools the agent can call, and their safety checks | [05 Tools](modules/05_tools_filesystem.md) |
| `src/assist_runtime/llm/` | Groq and Ollama, retries, parsing JSON replies | [02 LLM](modules/02_llm_core_parsing.md) |
| `src/assist_runtime/memory/` | Loading, chunking, indexing and searching text | [03 Memory and search](modules/03_memory_rag.md) |
| `src/assist_runtime/workflows/` | The `analyze`, `summarize` and `ask` pipelines | [06 Workflows](modules/06_workflows_artifacts.md) |
| `src/assist_runtime/config/` | Settings and logging | [07 CLI, settings and tests](modules/07_apps_cli_config_tests.md) |
| `tests/`, `evals/`, `.github/` | Tests, offline evaluation cases, CI | [07 CLI, settings and tests](modules/07_apps_cli_config_tests.md) |

Skip `build/`, `env003/`, `jarvis_runtime.egg-info/` and `__pycache__/`: they are generated.

## How the areas connect

```mermaid
graph TD
    CLI["apps/cli/"] --> App[runtime/application.py]
    App --> Chat[services/chat_service.py]
    Chat --> Graph["graph/"]
    Chat --> Store[services/conversation_store.py]
    Chat --> Memory["memory/"]
    Graph --> LLM["llm/"]
    Graph --> Tools["tools/"]
    CLI --> Workflows["workflows/"]
    CLI --> Memory
    Workflows --> LLM
    Workflows --> Memory
```

Chat goes through the graph. The `analyze`, `summarize` and `ask` commands do not: they run fixed pipelines in `workflows/`.

## Where to look

| I want to change… | Open |
| --- | --- |
| How the agent plans, or its planning prompt | [graph/nodes/planner.py](../src/assist_runtime/graph/nodes/planner.py) |
| How it decides a task is finished | [graph/nodes/reflection.py](../src/assist_runtime/graph/nodes/reflection.py) |
| The wording and style of answers | [graph/nodes/responder.py](../src/assist_runtime/graph/nodes/responder.py) |
| The order of steps in the agent loop | [graph/builder.py](../src/assist_runtime/graph/builder.py) and [graph/edges/conditions.py](../src/assist_runtime/graph/edges/conditions.py) |
| How much history or tool output a prompt gets | [runtime/context.py](../src/assist_runtime/runtime/context.py) |
| Which tools exist | [tools/bootstrap.py](../src/assist_runtime/tools/bootstrap.py) |
| Which actions need approval | [tools/executor.py](../src/assist_runtime/tools/executor.py) and [tools/filesystem/security.py](../src/assist_runtime/tools/filesystem/security.py) |
| The approval prompt, spinner or commands | [apps/cli/main.py](../apps/cli/main.py) |
| The model, provider or retry behavior | [llm/client.py](../src/assist_runtime/llm/client.py) and [llm/retry.py](../src/assist_runtime/llm/retry.py) |
| Saved conversations | [services/conversation_store.py](../src/assist_runtime/services/conversation_store.py) |
| What gets indexed for search | [memory/loaders/directory_loader.py](../src/assist_runtime/memory/loaders/directory_loader.py) |
| A setting or its default | [config/settings.py](../src/assist_runtime/config/settings.py) |
