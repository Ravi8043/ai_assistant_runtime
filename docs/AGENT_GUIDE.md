# Agent Architecture & Onboarding Guide

**Audience**: AI Coding Agents & Engineers building or modifying this codebase.  
**Mandate**: Read this document first before adding tools, changing graph topology, modifying workflows, or writing tests.

---

## 1. System Mental Model

The **Jarvis Assistant Runtime** (`assist_runtime`) provides an extensible platform for AI-driven software operations. The project has two distinct modes of execution:

```text
┌─────────────────────────────────────────────────────────────────────────────┐
│                       JARVIS ASSISTANT RUNTIME                               │
├─────────────────────────────────────────┬───────────────────────────────────┤
│    1. Autonomous Agent State Machine     │     2. Structured Batch Workflows  │
│       (Interactive / Non-deterministic) │        (Linear / Deterministic)   │
├─────────────────────────────────────────┼───────────────────────────────────┤
│ • Cyclic LangGraph engine               │ • Sequential & Graph pipelines    │
│ • Step-by-step ExecutionPlan            │ • Fixed multi-step tasks          │
│ • Tool selection & invocation loop      │ • Heavy data processing (RAG)     │
│ • Critical reflection & self-healing    │ • Generates disk-backed artifacts │
│ • Conversational responder              │ • Traced via WorkflowTracer       │
└─────────────────────────────────────────┴───────────────────────────────────┘
```

When building new features, decide whether the capability belongs as a **Tool** (for the autonomous agent to call as part of its plan) or as a **Workflow** (a repeatable, deterministic pipeline producing structured reports).

---

## 2. Critical Architectural Invariants

Whenever you modify or add code, you **MUST** respect these 5 core invariants:

### Invariant 1: Prevent State Bloat via `RuntimeCache`
- **Rule**: Never pass large file trees, full document texts, AST dumps, or embedding arrays directly inside `GraphState` or `WorkflowState`.
- **Reason**: LangGraph checkpoints and serializes state between every node. Storing large payloads causes massive memory spikes, slows execution, and easily exceeds LLM prompt token limits.
- **Pattern**:
  ```python
  from assist_runtime.runtime.cache import RuntimeCache

  # In an upstream node (producer):
  ref_id = RuntimeCache.save_json(large_data_dict, prefix="repo_scan")
  state.metadata["repo_scan_ref"] = ref_id
  return state

  # In a downstream node (consumer):
  ref_id = state.metadata.get("repo_scan_ref")
  large_data = RuntimeCache.load_json(ref_id)
  ```

### Invariant 2: Always Intercept `<think>` Tags and Use `StructuredOutputParser`
- **Rule**: Never call `json.loads(response)` directly on raw LLM outputs.
- **Reason**: Reasoning models (e.g. DeepSeek R1, Qwen 2.5, Llama 3 with thinking) prepend `<think>...</think>` thoughts or wrap responses in markdown fences. Direct parsing will crash.
- **Pattern**:
  ```python
  from assist_runtime.llm.parsing.structured import StructuredOutputParser

  parser = StructuredOutputParser()
  parsed_dict = parser.parse(raw_llm_response)
  if parsed_dict is None:
      # Always provide a graceful fallback!
  ```

### Invariant 3: Centralize Prompts in `PromptBuilder` or Node-Local Constants
- **Rule**: Do not scatter inline multi-line prompt strings throughout random functions.
- **Pattern**: For workflows, place prompt generator functions in `assist_runtime.runtime.prompt_builder.PromptBuilder`. For graph nodes, define top-level constants (e.g., `_PLANNER_PROMPT`) in the respective node file.

### Invariant 4: Graceful Degradation & Error Node Routing
- **Rule**: Graph nodes must **never** let unexpected exceptions crash the Python process.
- **Pattern**: Catch exceptions inside node functions, log them, store the error string in `state["error"]`, and return `{"next_node": "error_handler", "error": str(exc)}`. The `error_handler` node ensures the user receives a polite, coherent explanation.

### Invariant 5: LLM Resilience (Timeouts & Retries)
- **Rule**: All model generation calls must be wrapped with timeouts and retry loops.
- **Pattern**: Use `UnifiedLLMClient.generate(prompt, timeout=300, retries=3)` or wrap custom coroutines with `retry_async(lambda: with_timeout(call(), timeout), retries=3)`.

---

## 3. Step-by-Step Execution Lifecycles

### Lifecycle A: Interactive Chat Request
1. User enters text in CLI: `apps/cli/main.py`.
2. `main.py` passes message to `ChatService.chat(prompt)`.
3. `ChatService` retrieves compiled graph from `get_compiled_graph()`.
4. `START` -> `planner` node:
   - Generates initial plan via `llm_client`.
   - If conversational, sets `next_node="responder"` and `steps=[]`.
   - If tools needed, populates `ExecutionPlan` with `PlanStep`s and sets `next_node="tool_router"`.
5. `planner` -> `route_after_planner`:
   - If `"responder"`, branches to `responder` -> `END`.
   - If `"tool_router"`, branches to `tool_router`.
6. `tool_router` node:
   - Reads `plan.steps[current_step_index]`, validates tool name against `ToolRegistry`.
   - Sets `selected_tool` and `tool_input`.
7. `tool_executor` node:
   - Invokes `tool_executor.execute(selected_tool, tool_input)`.
   - Marks step status as `"completed"`.
   - Sets `tool_output` and increments `current_iteration`.
8. `reflection` node:
   - Checks iteration guard: if `current_iteration >= max_iterations`, routes to `error_handler`.
   - Prompts LLM to evaluate if objective is met or if replanning is needed.
9. `route_after_reflection`:
   - If objective met -> branches to `responder` -> `END`.
   - If more steps / revision needed -> branches back to `planner` (which advances step or revises plan).
   - If failure/limit exceeded -> branches to `error_handler` -> `END`.
10. `responder` node:
    - Synthesizes user prompt, tool outputs, and plan progress into natural markdown text.
    - Sets `final_response` and completes workflow.

### Lifecycle B: Deterministic Batch Workflow
1. User invokes CLI command (e.g. `jarvis analyze .` or `jarvis summarize docs/*.md`).
2. Instantiates workflow class (e.g. `RepoAnalysisWorkflow`).
3. Creates initial `WorkflowState` with input metadata.
4. `workflow.run(state)` invokes compiled `SequentialWorkflow` or `GraphWorkflow`.
5. For each step:
   - `WorkflowTracer.on_node_start(workflow_id, step_name)`.
   - Step executes async logic (reading/writing to `RuntimeCache` as needed).
   - `WorkflowTracer.on_node_complete(workflow_id, step_name, duration_ms)`.
6. Final step calls `ArtifactWriter.write_markdown(name, content, workflow_id)`.
7. File is saved under `./artifacts/<name>.md`.
8. `WorkflowResult(success=True, artifacts=[...], state=...)` is returned to CLI.

---

## 4. Extension Playbooks

### Playbook 1: How to Add a New Tool
Follow this 3-step process to add a new capability for the autonomous agent:

#### Step 1: Create Tool Class
In `src/assist_runtime/tools/` (or `filesystem/` or a new category like `network/`), create your tool file:
```python
from assist_runtime.tools.base import BaseTool

class WeatherCheckTool(BaseTool):
    name = "get_weather"
    description = 'Fetches current weather for a city. Required tool_input: {"city": "<city_name>"}'

    def execute(self, input_data: dict) -> dict:
        city = input_data.get("city")
        if not city:
            return {"success": False, "error": "Missing 'city' argument."}
        
        try:
            # Perform query or action...
            return {"success": True, "city": city, "temperature": "22C", "condition": "Sunny"}
        except Exception as e:
            return {"success": False, "error": str(e)}
```

#### Step 2: Register Tool in Bootstrap
In `src/assist_runtime/tools/bootstrap.py`:
```python
from assist_runtime.tools.your_module import WeatherCheckTool

def load_tools() -> ToolRegistry:
    registry = ToolRegistry()
    # Existing tools...
    registry.register(WeatherCheckTool())
    return registry
```

#### Step 3: Verify Tool
Add a test case in `test_new_tools.py` and run:
```powershell
.\env003\Scripts\python.exe test_new_tools.py
```

---

### Playbook 2: How to Add a New Workflow
Follow this process to add a structured batch pipeline:

#### Step 1: Create Workflow Directory
Create `src/assist_runtime/workflows/<your_workflow>/`:
- `__init__.py`
- `nodes.py`: Async functions taking `WorkflowState` and returning `WorkflowState`.
- `prompts.py`: Prompt templates used by nodes.
- `workflow.py`: Workflow definition.

#### Step 2: Implement Nodes (`nodes.py`)
```python
from assist_runtime.workflows.state import WorkflowState
from assist_runtime.workflows.artifacts import ArtifactWriter

async def step_one(state: WorkflowState) -> WorkflowState:
    # Process logic...
    state.step_outputs["step_one_result"] = "Extracted data"
    return state

async def write_output_artifact(state: WorkflowState) -> WorkflowState:
    content = state.step_outputs.get("step_one_result", "")
    writer = ArtifactWriter()
    artifact = writer.write_markdown("my_workflow_report", content, state.workflow_id)
    state.artifacts.append(artifact.path)
    return state
```

#### Step 3: Define Workflow (`workflow.py`)
```python
from assist_runtime.workflows.base import SequentialWorkflow
from assist_runtime.workflows.my_workflow.nodes import step_one, write_output_artifact

class MyNewWorkflow(SequentialWorkflow):
    name = "my_workflow"
    description = "Executes my custom automated task."

    def __init__(self):
        super().__init__(steps=[step_one, write_output_artifact])

    def validate_inputs(self, state: WorkflowState) -> None:
        if "required_key" not in state.metadata:
            raise ValueError("Missing 'required_key' in state metadata.")
```

#### Step 4: Expose in CLI
In `apps/cli/main.py`:
```python
@app.command()
def my_workflow(target: str = typer.Argument(...)):
    """Run my new workflow."""
    from assist_runtime.workflows.my_workflow.workflow import MyNewWorkflow
    workflow = MyNewWorkflow()
    # Assemble state and run with asyncio.run(workflow.run(state))
```

---

### Playbook 3: How to Modify the Agent State Machine
To alter node connections or add a node to the main LangGraph:

1. **State Definition**: If your node requires new state variables, declare them in `GraphState` inside `src/assist_runtime/graph/state.py`.
2. **Node Factory**: Create `src/assist_runtime/graph/nodes/<your_node>.py` with a factory function `create_<your_node>_node(...) -> Callable[[GraphState], Awaitable[dict]]`.
3. **Graph Builder**: In `src/assist_runtime/graph/builder.py`:
   - Instantiate your node function using its factory.
   - Register it with `graph.add_node("<your_node>", node_fn)`.
   - Connect edges using `graph.add_edge(...)` or `graph.add_conditional_edges(...)`.
4. **Conditional Routing**: If your node decides routing, add a routing function in `src/assist_runtime/graph/edges/conditions.py`.
5. **Integration Test**: Add a test scenario in `tests/test_graph_integration.py` to assert correct state transitions.

---

## 5. Development & Testing Commands

All commands should be run using the repository's virtual environment:

```powershell
# Run the integration test suite (mock LLM, verifies graph cycles)
.\env003\Scripts\python.exe tests/test_graph_integration.py

# Run memory loader tests
.\env003\Scripts\python.exe tests/test_text_loader.py

# Run tool verification script
.\env003\Scripts\python.exe test_new_tools.py

# Run CLI interactive REPL
.\env003\Scripts\python.exe -m apps.cli.main
```
