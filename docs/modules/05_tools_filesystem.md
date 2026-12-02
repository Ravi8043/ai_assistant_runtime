# Module 05: Tool Registry and Workspace Safety

**Path:** `src/assist_runtime/tools/`

`ToolRegistry` owns tool definitions and their input schemas. `ToolExecutor` validates inputs, injects the configured workspace, supports async tools, and offloads legacy synchronous tools so they do not block the event loop. Tool failures return structured failure results to the graph for reflection and replanning.

Built-in file tools resolve paths against the configured workspace and verify the resolved target to prevent `..` and symlink escapes. Direct access to credential files, private keys, and secret material is denied. Directory listings and search results are bounded; repository indexing applies a separate secret and generated-file exclusion policy.

Writes use atomic replacement and pause for human approval. Non-interactive sessions fail closed for operations requiring approval. Approval state is checkpointed so a paused action can be resumed without silently repeating work.

The command tool passes an argv vector to a child process, never constructs a shell command string, applies a timeout and output limit, filters inherited environment values, and terminates the process tree on cancellation. Shell operators are rejected. Only narrowly allowlisted read-only commands run without approval; unknown or mutating commands require an interactive user approval.

```mermaid
graph LR
    Planner --> Router[Schema and policy validation]
    Router --> Executor
    Executor --> FileTools[Workspace-confined file tools]
    Executor --> Command[Argv process runner]
    Router --> Approval[Checkpointed approval interrupt]
```

Add new tools with explicit Pydantic input schemas, bounded output, clear side-effect classification, and a test for invalid input and authorization behavior.
