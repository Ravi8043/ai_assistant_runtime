# How one chat turn works

Up: [Code map](docs/INDEX.md)

This page follows a request from the prompt to the answer. Each step links to the page with the details.

```mermaid
graph TD
    START --> prepare_context
    prepare_context --> agent
    prepare_context -->|another requested tool is waiting| approval
    agent -->|wants a tool| approval
    agent -->|tool call rejected by the provider| prepare_context
    agent -->|has an answer| check
    agent -->|model failed or tool limit reached| error_handler
    approval -->|allowed| run_tool
    approval -->|denied or invalid| prepare_context
    run_tool -->|result or error| prepare_context
    check -->|edited files but ran no command since| prepare_context
    check -->|done| END
    error_handler --> END
```

## Steps

1. **The CLI opens the runtime.** `open_chat_runtime` creates the databases, LLM client, tools and graph, and closes them at the end. ([Chat service and runtime](docs/modules/04_runtime_caching_tracing.md))
2. **`ChatService.chat` prepares the turn.** It saves the user's message, gathers the summary, recent messages and related older messages, and gives the turn its own execution ID.
3. **`prepare_context`** builds the first messages. Later it shortens old tool results so each request stays within the token limit.
4. **`agent`** asks the LLM for a tool call or the final answer. No other step calls the LLM.
5. **`approval`** checks the tool's input. A risky action pauses the graph, and the CLI asks the user. ([Tools](docs/modules/05_tools_filesystem.md))
6. **`run_tool`** runs one tool. The result goes back to the LLM.
7. **`check`** reminds the LLM, once per turn, to test its edits.
8. **`ChatService` finishes up.** It saves the answer, indexes the new messages for later recall, sometimes refreshes the conversation summary, and deletes the turn's checkpoint.

A turn with no tools makes one LLM call. Each tool usually adds one more.

## When something goes wrong

| What happens | Result |
| --- | --- |
| A tool fails, or its input is invalid | The LLM sees the error and can try something else |
| The user denies approval | The LLM is told, and can try another way or explain what is needed |
| The LLM has a temporary failure | The call is retried, then the fallback provider is tried if one is set |
| The provider reports a rate limit | Jarvis waits as long as it asks. If that is over 90 seconds, the turn ends with an error |
| The process stops while waiting for approval | `jarvis sessions resume <id>` asks again |
| The process stops while a tool is running | Resuming reports that the result is unknown. The tool is never run again automatically |

## Limits

| Limit | Default | Set by |
| --- | --- | --- |
| Tool calls per turn, including denied and invalid ones | 25 | `JARVIS_MAX_ITERATIONS` |
| Tokens per LLM request, estimated | 5,000 | `JARVIS_REQUEST_BUDGET_TOKENS` |

## The old loop

`JARVIS_AGENT_LOOP=planner` switches to the previous loop, which plans first and reflects after each tool. It is kept only for comparison.

Next: [Agent graph](docs/modules/01_graph_orchestration.md) covers the files and the state they share.
