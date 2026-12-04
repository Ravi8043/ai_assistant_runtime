# Known bugs, limits and deferred work

Up: [Code map](INDEX.md)

Remove an entry when it is fixed.

## Known bugs

| Problem | Cause | Where |
| --- | --- | --- |
| In the old loop, if writing the final answer fails, the user sees only "No response generated." | `responder` asks for `error_handler`, but its only edge goes to `END` | [builder.py](../src/assist_runtime/graph/builder.py) |
| Folder entries in `.gitignore`, such as `artifacts/`, are still indexed | Patterns ending in `/` never match a file | `_ignored` in [directory_loader.py](../src/assist_runtime/memory/loaders/directory_loader.py) |

## Limits

- Fixing a bug in a long file has not yet been confirmed with a real model.
- Groq rate limits make a turn slower, because each limited call waits and retries.
- In long tasks, older tool results are removed from the conversation. The model has to run the tool again to see them.
- Approved commands run with your normal user permissions. There is no sandbox.
- Without `tiktoken` installed, token counts are estimates.

## Deferred

- Streaming the answer to the terminal. `UnifiedLLMClient.stream` exists, but the graph does not use it.
- A sandbox for commands.
- A reranker for search results. `Retriever` accepts one, but none is included.
- Quality tests against real LLM providers.
- Multiple users, a remote API, or syncing between machines.
