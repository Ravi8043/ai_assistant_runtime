# 01 Agent graph

Up: [Code map](../INDEX.md) · Flow diagram: [How one chat turn works](../../ORCHESTRATION.MD)

`src/assist_runtime/graph/` holds the agent loop. Each node is a function that reads the shared state and returns the fields it changes.

## Files

| File | What it does |
| --- | --- |
| [state.py](../../src/assist_runtime/graph/state.py) | `GraphState`, the shared state, plus `ExecutionPlan` and `PlanStep` |
| [builder.py](../../src/assist_runtime/graph/builder.py) | `build_graph` connects the nodes and compiles the graph |
| [edges/conditions.py](../../src/assist_runtime/graph/edges/conditions.py) | Picks the next node, mostly from `next_node` in the state |
| [registry.py](../../src/assist_runtime/graph/registry.py) | `get_compiled_graph`, an in-memory graph for tests and library use. The CLI does not use it |
| [nodes/memory.py](../../src/assist_runtime/graph/nodes/memory.py) | Checks that the saved conversation context can be read |
| [nodes/planner.py](../../src/assist_runtime/graph/nodes/planner.py) | Creates the plan, then continues or revises it after each tool |
| [nodes/tool_router.py](../../src/assist_runtime/graph/nodes/tool_router.py) | Validates the next step before it runs |
| [nodes/tool_executor.py](../../src/assist_runtime/graph/nodes/tool_executor.py) | Asks for approval if needed, runs the tool and stores the result |
| [nodes/reflection.py](../../src/assist_runtime/graph/nodes/reflection.py) | Judges whether the objective is met |
| [nodes/responder.py](../../src/assist_runtime/graph/nodes/responder.py) | Writes the final answer |
| [nodes/error_node.py](../../src/assist_runtime/graph/nodes/error_node.py) | Turns an error into a message for the user |

## Key state fields

| Field | Meaning |
| --- | --- |
| `current_plan`, `current_step_index` | The plan and the step being worked on |
| `selected_tool`, `tool_input` | What the router approved for execution |
| `tool_output` | A short preview of the latest result |
| `tool_output_ref` | Cache reference to the full result |
| `context_ref` | Cache reference to the conversation context |
| `execution_ledger` | One short entry per tool call |
| `current_iteration`, `max_iterations` | Tool calls made, and the limit |
| `next_node`, `error`, `final_response` | Routing and outcome |

Returned values replace the old ones, so return the new step index, not an increment. The exception is `messages`, which appends.

## What the LLM must return

| Node | Expected JSON | If it cannot be parsed |
| --- | --- | --- |
| `planner`, first call | `requires_tools`, `objective`, `steps` | Answers without tools |
| `planner`, later calls | `action`: `complete`, `continue` or `revise` | Continues the current plan |
| `reflection` | `is_objective_met`, `step_succeeded`, `should_revise_plan`, `reasoning` | Continues the current plan |

JSON that parses but has a missing or invalid `requires_tools` ends the turn with an error. So does any `action` other than `revise` after a failed step.

A successful file write returns only a confirmation, so reflection also receives the tool's input. Without it, the model cannot see what was written and may treat the write as a failure.

Tests: [test_graph_integration.py](../../tests/test_graph_integration.py), [test_checkpoint_integration.py](../../tests/test_checkpoint_integration.py)
