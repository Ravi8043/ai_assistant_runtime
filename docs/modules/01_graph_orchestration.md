# Module 01: Graph Orchestration & State Machine

**Path**: `src/assist_runtime/graph/`  
**Purpose**: Core LangGraph orchestration engine that drives autonomous problem solving via a stateful cycle: Planning → Tool Routing → Tool Execution → Critical Reflection → Response Synthesis.

---

## Architecture Diagram

```mermaid
graph TD
    START([START]) --> planner[planner node]
    
    planner -- "requires_tools == True" --> tool_router[tool_router node]
    planner -- "requires_tools == False" --> responder[responder node]
    planner -- "planner error" --> error_handler[error_handler node]
    
    tool_router --> tool_executor[tool_executor node]
    tool_executor --> reflection[reflection node]
    
    reflection -- "objective_met == True" --> responder
    reflection -- "continue / revise plan" --> planner
    reflection -- "max_iterations exceeded" --> error_handler
    
    responder --> END([END])
    error_handler --> END([END])
```

---

## File Breakdown

### 1. `src/assist_runtime/graph/__init__.py`
- **Purpose**: Exposes primary graph registry exports.
- **Key Symbols**: Re-exports `get_compiled_graph` from `registry.py`.
- **Dependencies**: `assist_runtime.graph.registry`.
- **Runtime Role**: Provides a clean import surface for external callers like `ChatService`.

---

### 2. `src/assist_runtime/graph/state.py`
- **Purpose**: Defines all Pydantic models and TypedDict structures representing the agent's memory and execution state during graph execution.
- **Key Symbols**:
  - `PlanStep(BaseModel)`: Represents an atomic task in an execution plan. Contains `step_id` (int), `task` (str), `tool_suggested` (str | None), `tool_input` (dict[str, Any] | None), and `status` (`"pending" | "running" | "completed" | "failed"`).
  - `ExecutionPlan(BaseModel)`: Structured strategy produced by the planner LLM. Contains `objective` (str), `steps` (list[PlanStep]), and `revised_count` (int).
  - `GraphState(TypedDict)`: The centralized state passed between all nodes in the LangGraph runtime.
    - `input_text` (str): User's original prompt.
    - `context` (`ExecutionContext`): Runtime context containing current working directory and active paths.
    - `messages` (list[`AnyMessage`]): Chat message history, reduced via LangGraph's `add_messages`.
    - `current_plan` (`ExecutionPlan | None`): Active plan.
    - `current_step_index` (int): Pointer to current active step.
    - `selected_tool` (str | None): Validated tool name selected for execution.
    - `tool_input` (dict | None): Input arguments extracted for the tool.
    - `tool_output` (dict | str | list | None): Result returned by the tool executor.
    - `current_iteration` (int): Counter tracking the number of tool cycles.
    - `max_iterations` (int): Configured ceiling to prevent infinite loops (default 10).
    - `is_complete` (bool): Completion flag.
    - `next_node` (str | None): State variable read by conditional routing edges.
    - `error` (str | None): Error string if an unrecoverable failure occurs.
    - `final_response` (str | None): Final synthesized text presented to the user.
- **Dependencies**: `pydantic`, `langchain_core.messages`, `langgraph.graph.message`, `assist_runtime.runtime.context`.
- **Gotchas**: When revising a plan in `planner.py`, `current_step_index` uses a negative offset to reset to `0` because LangGraph reducers are additive.

---

### 3. `src/assist_runtime/graph/builder.py`
- **Purpose**: Assembles nodes, static edges, conditional edges, and checkpointing into a compiled `StateGraph`.
- **Key Functions**:
  - `build_graph(llm_client, tool_executor, tool_registry, parser=None, max_iterations=10) -> CompiledGraph`:
    1. Instantiates node functions via factories (`create_planner_node`, `create_tool_router_node`, `create_tool_executor_node`, `create_reflection_node`, `create_responder_node`, `create_error_handler_node`).
    2. Registers all 6 nodes on `StateGraph(GraphState)`.
    3. Adds edges:
       - `START -> planner`
       - `planner -> conditional(route_after_planner) -> {tool_router, responder, error_handler}`
       - `tool_router -> tool_executor`
       - `tool_executor -> reflection`
       - `reflection -> conditional(route_after_reflection) -> {planner, responder, error_handler}`
       - `responder -> END`
       - `error_handler -> END`
    4. Attaches `InMemorySaver` checkpointer and compiles.
- **Dependencies**: `langgraph.graph.{END, START, StateGraph}`, `langgraph.checkpoint.memory.InMemorySaver`, node factories, edge conditions.
- **Gotchas**: Checkpointer is currently in-memory; state resets if the host Python process exits.

---

### 4. `src/assist_runtime/graph/registry.py`
- **Purpose**: Singleton factory managing graph instantiation and caching.
- **Key Functions**:
  - `get_compiled_graph(max_iterations=10, *, force_rebuild=False) -> Any`:
    - Lazily instantiates dependencies (`UnifiedLLMClient`, `load_tools()`, `ToolExecutor`, `StructuredOutputParser`).
    - Caches the compiled graph singleton in `_compiled_graph_cache` to avoid recompilation overhead across queries.
- **Dependencies**: `builder.py`, `assist_runtime.llm.client`, `assist_runtime.tools.bootstrap`, `assist_runtime.tools.executor`.

---

### 5. `src/assist_runtime/graph/edges/__init__.py`
- **Purpose**: Package marker for edge conditions.

---

### 6. `src/assist_runtime/graph/edges/conditions.py`
- **Purpose**: Pure routing functions evaluated by LangGraph after nodes execute.
- **Key Functions**:
  - `route_after_planner(state: GraphState) -> Literal["tool_router", "responder", "error_handler"]`:
    - Reads `state["next_node"]`. Defaults to `"responder"` if unset.
  - `route_after_reflection(state: GraphState) -> Literal["planner", "responder", "error_handler"]`:
    - Reads `state["next_node"]`. Defaults to `"error_handler"` if unset.
- **Dependencies**: `assist_runtime.graph.state`.

---

### 7. `src/assist_runtime/graph/nodes/__init__.py`
- **Purpose**: Package marker for graph nodes.

---

### 8. `src/assist_runtime/graph/nodes/planner.py`
- **Purpose**: The decision engine. Generates initial multi-step execution plans or replans existing execution paths based on reflection feedback.
- **Key Functions**:
  - `create_planner_node(llm_client, parser, tool_registry) -> Callable`:
    - **First invocation (`current_plan is None`)**: Generates initial plan. If conversational, sets `next_node="responder"` and `steps=[]`. If tools are required, parses JSON steps into `ExecutionPlan` and sets `next_node="tool_router"`.
    - **Subsequent invocations (re-entry from reflection)**: Reads `tool_output` and `[REFLECTION]` message history. Prompts LLM for action (`"complete"`, `"continue"`, or `"revise"`).
      - `"complete"`: Sets `next_node="responder"`, `is_complete=True`.
      - `"revise"`: Creates replacement `ExecutionPlan`, increments `revised_count`, resets step index offset, and routes to `"tool_router"`.
      - `"continue"`: Advances `current_step_index` to next pending step and routes to `"tool_router"`.
- **Dependencies**: `assist_runtime.llm.client`, `assist_runtime.llm.parsing.structured`, `assist_runtime.tools.registry`.

---

### 9. `src/assist_runtime/graph/nodes/tool_router.py`
- **Purpose**: Bridges the planner and executor by validating the proposed tool for the current step.
- **Key Functions**:
  - `create_tool_router_node(tool_registry) -> Callable`:
    - Extracts `current_step = plan.steps[current_step_index]`.
    - Validates tool presence in `tool_registry`.
    - Sets `selected_tool` and `tool_input` on state.
    - If tool does not exist, marks step as `"failed"` and routes to `"error_handler"`.
- **Dependencies**: `assist_runtime.tools.registry`.

---

### 10. `src/assist_runtime/graph/nodes/tool_executor.py`
- **Purpose**: Executes the tool selected by `tool_router` and captures outputs.
- **Key Functions**:
  - `create_tool_executor_node(tool_executor) -> Callable`:
    - Calls `tool_executor.execute(selected_tool, tool_input)`.
    - Updates `plan.steps[current_step_index].status = "completed"`.
    - Increments `current_iteration += 1`.
    - Stores output in `state["tool_output"]` and appends an `AIMessage` to `messages`.
- **Dependencies**: `assist_runtime.tools.executor`.

---

### 11. `src/assist_runtime/graph/nodes/reflection.py`
- **Purpose**: Evaluates tool outputs against the original objective and determines the next step.
- **Key Functions**:
  - `create_reflection_node(llm_client, parser, max_iterations=10) -> Callable`:
    - **Iteration Guard**: Checked first. If `current_iteration >= max_iterations`, immediately routes to `"error_handler"`.
    - **LLM Assessment**: Evaluates output against objective. Parses JSON response:
      - `is_objective_met == True`: Sets `next_node="responder"`.
      - `should_revise_plan == True`: Sets `next_node="planner"`.
      - Default / more steps remain: Sets `next_node="planner"`.
- **Dependencies**: `assist_runtime.llm.client`, `assist_runtime.llm.parsing.structured`.

---

### 12. `src/assist_runtime/graph/nodes/responder.py`
- **Purpose**: Synthesizes execution history and tool findings into a final, polished user response.
- **Key Functions**:
  - `create_responder_node(llm_client) -> Callable`:
    - Collects original prompt, conversation messages, plan progress, and final tool outputs into a prompt.
    - Instructs LLM not to dump raw JSON and to answer naturally.
    - Writes result to `state["final_response"]` and sets `state["is_complete"] = True`.
- **Dependencies**: `assist_runtime.llm.client`.

---

### 13. `src/assist_runtime/graph/nodes/error_node.py`
- **Purpose**: Terminal sink for unrecoverable errors and iteration limits.
- **Key Functions**:
  - `create_error_handler_node() -> Callable`:
    - Reads `state["error"]` (e.g. planner failure, missing tool, max iterations).
    - Formats a helpful, polite explanation for the user into `state["final_response"]`.
    - Sets `is_complete = True` and clears `state["error"]`.
- **Dependencies**: `langchain_core.messages.AIMessage`.

---

### 14. `src/assist_runtime/graph/nodes/memory.py`
- **Status**: **Current stub (0 bytes)**.
- **Intended Purpose**: Graph-level memory ingestion and context retrieval. Planned to query `assist_runtime.memory` to inject past conversation turns or semantic snippets into `GraphState["messages"]` prior to the planner node.
