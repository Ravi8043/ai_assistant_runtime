# How one chat turn works

Up: [Code map](docs/INDEX.md)

This page follows a request from the prompt to the answer. Each step links to the page with the details.

```mermaid
graph TD
    START --> memory --> planner
    planner -->|needs a tool| tool_router
    planner -->|no tool needed, or done| responder
    planner -->|failed| error_handler
    tool_router -->|valid| tool_executor
    tool_router -->|invalid| error_handler
    tool_executor -->|ran| reflection
    tool_executor -->|approval denied| error_handler
    reflection -->|more to do| planner
    reflection -->|objective met| responder
    reflection -->|tool limit reached| error_handler
    responder --> END
    error_handler --> END
```

## Steps

1. **The CLI opens the runtime.** `open_chat_runtime` creates the databases, LLM client, tools and graph, and closes them at the end. ([Chat service and runtime](docs/modules/04_runtime_caching_tracing.md))
2. **`ChatService.chat` prepares the turn.** It saves the user's message, gathers the summary, recent messages and related older messages, and gives the turn its own execution ID.
3. **`memory`** checks that the saved context can be read.
4. **`planner`** asks the LLM for a plan. Either no tool is needed, or it returns steps that each name a tool and its input.
5. **`tool_router`** checks the next step: the tool exists, the step has not run, and the tool limit is not reached.
6. **`tool_executor`** runs the tool. A risky action pauses the graph first, and the CLI asks the user. ([Tools](docs/modules/05_tools_filesystem.md))
7. **`reflection`** asks the LLM whether the objective is met. If not, control returns to `planner`, which continues or revises the plan.
8. **`responder`** writes the final answer.
9. **`ChatService` finishes up.** It saves the answer, indexes the new messages for later recall, sometimes refreshes the conversation summary, and deletes the turn's checkpoint.

A turn with no tools makes two LLM calls: planner and responder. A turn with one tool makes three, because reflection is added. Each further tool adds two.

## When something goes wrong

| What happens | Result |
| --- | --- |
| A tool runs but fails | Reflection sends it back to the planner, which must revise the plan |
| The user denies approval | The turn ends with an error message |
| The plan or tool input is invalid | The turn ends with an error message |
| The LLM has a temporary failure | The call is retried, then the fallback provider is tried if one is set |
| The process stops while waiting for approval | `jarvis sessions resume <id>` asks again |
| The process stops while a tool is running | Resuming reports that the result is unknown. The tool is never run again automatically |

## Limits

| Limit | Default | Set by |
| --- | --- | --- |
| Tool calls per turn | 10 | `JARVIS_MAX_ITERATIONS` |
| Steps in a plan | 20 | `JARVIS_MAX_PLAN_STEPS` |
| Plan revisions per turn | 5 | `ExecutionPlan` in `graph/state.py` |

Next: [Agent graph](docs/modules/01_graph_orchestration.md) covers each node's file and the state they share.
