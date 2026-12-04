# 05 Tools

Up: [Code map](../INDEX.md) · Recipe: [Add a tool](../AGENT_GUIDE.md#add-a-tool)

`src/assist_runtime/tools/` holds the actions the agent can take, and the checks that keep them inside the workspace.

## Available tools

| Tool | Input | Needs approval |
| --- | --- | --- |
| [read_file](../../src/assist_runtime/tools/filesystem/read_file.py) | `path`, `start_line`, `end_line` | No |
| [list_dir](../../src/assist_runtime/tools/filesystem/list_dir.py) | `path` | No |
| [find_file](../../src/assist_runtime/tools/filesystem/find_file.py) | `pattern`, `path` | No |
| [grep_search](../../src/assist_runtime/tools/filesystem/grep_search.py) | `query`, `path` | No |
| [edit_file](../../src/assist_runtime/tools/filesystem/edit_file.py) | `path`, `old_text`, `new_text` | Always |
| [write_file](../../src/assist_runtime/tools/filesystem/write_file.py) | `file_path`, `content` | Always |
| [run_command](../../src/assist_runtime/tools/filesystem/run_command.py) | `command`, `cwd`, `timeout` | Unless known to be read-only |

`read_file` returns up to 200 numbered lines at a time. `edit_file` replaces text that occurs exactly once. `write_file` uses `file_path`, while the others use `path`.

## Supporting files

| File | What it does |
| --- | --- |
| [base.py](../../src/assist_runtime/tools/base.py) | `BaseTool`, the class every tool extends |
| [bootstrap.py](../../src/assist_runtime/tools/bootstrap.py) | `load_tools` registers the tools |
| [registry.py](../../src/assist_runtime/tools/registry.py) | Looks tools up by name |
| [executor.py](../../src/assist_runtime/tools/executor.py) | `ToolExecutor` decides whether approval is needed, then runs the tool |
| [filesystem/inputs.py](../../src/assist_runtime/tools/filesystem/inputs.py) | The input each tool accepts |
| [filesystem/security.py](../../src/assist_runtime/tools/filesystem/security.py) | Workspace boundary, secret files and the list of read-only commands |

## How approval works

1. The `approval` step checks the input, then asks `ToolExecutor.approval_required`.
2. If approval is needed, it calls LangGraph's `interrupt`, which saves the turn and pauses it.
3. `ChatService` passes the request to `_approve` in `apps/cli/main.py`.
4. The answer resumes the graph. Yes runs the tool. No goes back to the model, which can try another way.

`_approve` stops the spinner while it waits. Otherwise the spinner erases the question and Jarvis appears to hang. Any code that shows a spinner during a chat must use `_working`, not `console.status`.

## Safety checks

- Paths outside the workspace are refused, including through symlinks.
- `read_file`, `edit_file` and `grep_search` do not open credential or private key files.
- Commands cannot use shell operators such as `|`, `>` or `&&`, except inside quotes.
- On Windows, programs are found through `PATH` only, never in the current folder.
- `echo`, Python version checks, `git status` and ordinary `rg` searches inside the workspace run without approval. Everything else asks.
- Commands have a time limit and an output limit, and do not receive your API keys.

Tests: [test_tools_safety.py](../../tests/test_tools_safety.py), [test_cli.py](../../tests/test_cli.py)
