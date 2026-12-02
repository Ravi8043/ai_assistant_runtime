# Module 01: Graph Orchestration

**Path:** `src/assist_runtime/graph/`

The chat graph coordinates a single execution turn. `ChatService` creates the plan context and execution ID; node factories perform planning, validation, tool execution, reflection, and response synthesis.

```mermaid
graph TD
    START --> memory --> planner
    planner -->|tool work| tool_router --> tool_executor --> reflection
    reflection -->|more work| planner
    reflection -->|complete| responder
    planner -->|conversation| responder
    planner -->|error| error_handler
    responder --> END
    error_handler --> END
```

## State and node contracts

- `state.py` defines Pydantic `PlanStep` and `ExecutionPlan` models plus the `GraphState` TypedDict.
- The graph uses replacement semantics for scalar state fields. Nodes return absolute step indexes and iteration counts, not counter deltas.
- `messages` contains only the current turn's compact internal milestones and response. Conversation history lives in SQLite.
- `tool_output_ref` points to JSON in `RuntimeCache`; `tool_output` carries a bounded summary. The responder retrieves selected artifact fields when needed.
- `context_ref` points to a compact conversation context built by `ChatService`. The memory node validates that reference before planning.
- `execution_ledger` records tool status, summaries, errors, and artifact references.

`planner.py` validates the initial plan, advances to pending steps, and requires a revision after a failed tool. `tool_router.py` validates that the step is pending, checks the iteration ceiling, checks tool registration, and validates a tool-specific Pydantic input model. `tool_executor.py` pauses with `langgraph.types.interrupt` for approval and re-raises `GraphInterrupt` as control flow. `reflection.py` evaluates the result and lets the final allowed tool call be reflected before stopping further work.

## Checkpointing and recovery

`builder.build_graph` accepts an injected checkpointer. The application runtime supplies `AsyncSqliteSaver`; library/test construction falls back to `InMemorySaver`. Each user turn has a distinct checkpoint thread. `ChatService` removes completed threads after the conversation response is durable and retains interrupted approval threads.

Recovery resumes an approval interrupt directly. If a crash leaves the checkpoint before `tool_executor`, Jarvis reports an uncertain side effect and will not replay the command. Completed node checkpoints can continue from the next graph node.

`registry.get_compiled_graph` caches graphs by runtime configuration. The CLI uses the lifecycle-managed runtime so the client and persistent checkpointer are closed at session end.

## Validation

`tests/test_graph_integration.py` covers conversation-only turns, tool execution, explicit step advancement, iteration limits, failed-tool replanning, and approval pause/resume. Keep graph nodes thin; add business logic to services and preserve these paths when changing edges.
