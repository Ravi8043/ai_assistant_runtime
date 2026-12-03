# 06 Workflows

Up: [Code map](../INDEX.md)

`src/assist_runtime/workflows/` holds fixed pipelines for jobs that always follow the same steps. They do not use the agent graph or its tools.

| Command | Folder | Steps |
| --- | --- | --- |
| `jarvis analyze` | [repo_analysis/](../../src/assist_runtime/workflows/repo_analysis) | Scan files, summarize them, write a report |
| `jarvis summarize` | [document_summary/](../../src/assist_runtime/workflows/document_summary) | Load, split, summarize each part, combine, write a report |
| `jarvis ask` | [repo_qa/](../../src/assist_runtime/workflows/repo_qa) | Find evidence, answer, save the answer |

Reports are saved in `artifacts/` inside the workspace.

## Files

| File | What it does |
| --- | --- |
| [base.py](../../src/assist_runtime/workflows/base.py) | `SequentialWorkflow` runs steps in order. `GraphWorkflow` runs a LangGraph graph |
| [state.py](../../src/assist_runtime/workflows/state.py) | `WorkflowState`, passed from step to step |
| [artifacts.py](../../src/assist_runtime/workflows/artifacts.py) | `ArtifactWriter` saves reports |
| `<workflow>/workflow.py` | The list of steps and required inputs |
| `<workflow>/nodes.py` | The code for each step |
| [repo_qa/graph.py](../../src/assist_runtime/workflows/repo_qa/graph.py) | Connects the steps of `ask` |

The `prompts.py` files and [registry.py](../../src/assist_runtime/workflows/registry.py) are not used. Workflow prompts come from [prompt_builder.py](../../src/assist_runtime/runtime/prompt_builder.py).

For `ask`, the CLI updates the index and builds the retriever before the workflow starts. See `ask` in [main.py](../../apps/cli/main.py).

## Add a workflow

1. Copy the layout of `document_summary/`.
2. Write each step as an async function that takes and returns `WorkflowState`.
3. Pass large data between steps through `RuntimeCache`. It returns plain dicts, so rebuild any Pydantic objects after loading.
4. Add a command in `apps/cli/main.py`.
5. Add a test to `tests/test_workflows.py`.

Tests: [test_workflows.py](../../tests/test_workflows.py) covers `analyze` and `ask`. `summarize` has no test yet.
