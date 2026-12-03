# Known bugs, limits and deferred work

Up: [Code map](INDEX.md)

Remove an entry when it is fixed.

## Known bugs

| Problem | Cause | Where |
| --- | --- | --- |
| Text such as `[i]` can vanish from answers | The answer panel treats square brackets as Rich formatting | `Panel.fit(response)` in [main.py](../apps/cli/main.py) |
| If writing the final answer fails, the user sees only "No response generated." | `responder` asks for `error_handler`, but its only edge goes to `END` | [builder.py](../src/assist_runtime/graph/builder.py) |
| Folder entries in `.gitignore`, such as `artifacts/`, are still indexed | Patterns ending in `/` never match a file | `_ignored` in [directory_loader.py](../src/assist_runtime/memory/loaders/directory_loader.py) |

## Limits

- The planner sometimes decides no tool is needed and prints code instead of saving it. Asking it to write the file usually works.
- Groq rate limits make a turn slower, because each limited call waits and retries.
- The final answer sees the latest tool result in detail, but only a short summary of earlier ones.
- Approved commands run with your normal user permissions. There is no sandbox.
- Without `tiktoken` installed, token counts are estimates.

## Deferred

- Streaming the answer to the terminal. `UnifiedLLMClient.stream` exists, but the graph does not use it.
- A sandbox for commands.
- A reranker for search results. `Retriever` accepts one, but none is included.
- Quality tests against real LLM providers.
- Multiple users, a remote API, or syncing between machines.
