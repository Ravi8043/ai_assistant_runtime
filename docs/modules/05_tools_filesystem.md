# Module 05: Tool Infrastructure & Built-in Filesystem Tools

**Path**: `src/assist_runtime/tools/`  
**Purpose**: Centralized tool system that empowers the agent to interact safely with the host environment. Contains the abstract tool contract, dynamic registry, execution wrapper, and 6 built-in filesystem/shell utilities.

---

## Architecture Diagram

```mermaid
graph TD
    Planner[Planner Node] -->|Reads descriptions| ToolRegistry
    Planner -->|Selects tool + arguments| ToolRouter[Tool Router Node]
    ToolRouter -->|Validates & packages| ToolExecutor
    ToolExecutor -->|Fetches tool instance| ToolRegistry
    ToolExecutor -->|Calls tool.execute| ActiveTool[Active BaseTool Implementation]
    ActiveTool --> SystemAPI[Filesystem / Subprocess]
    SystemAPI --> StandardOutput[Normalized Output Dictionary]
    StandardOutput --> ToolExecutor
```

---

## File Breakdown

### 1. `src/assist_runtime/tools/base.py`
- **Purpose**: Abstract base interface that every tool in the runtime must implement.
- **Key Classes**:
  - `BaseTool(ABC)`:
    - `name: str`: Tool name identifier used by the planner (e.g., `"read_file"`).
    - `description: str`: Natural language documentation and required JSON schema provided in the planner's system prompt.
    - `@abstractmethod def execute(self, input_data: Dict[str, Any]) -> dict`: The execution entry point. Must always return a dictionary (typically containing `"success": bool`).
- **Dependencies**: `abc`, `typing`.

---

### 2. `src/assist_runtime/tools/registry.py`
- **Purpose**: Centralized in-memory catalog of available tools.
- **Key Classes**:
  - `ToolRegistry`:
    - `register(tool: BaseTool) -> None`: Adds a tool; raises `ValueError` if a tool with the same name already exists.
    - `get_tool(name: str) -> BaseTool | None`: Retrieves tool instance by name.
    - `unregister(name: str) -> None`: Removes tool from registry.
    - `get_all_tools() -> dict[str, BaseTool]`: Returns dictionary mapping names to tool instances.
    - `clear() -> None`: Clears all registered tools.
- **Dependencies**: `assist_runtime.tools.base.BaseTool`.

---

### 3. `src/assist_runtime/tools/executor.py`
- **Purpose**: Safety boundary and execution runner that executes tools by name against the registry.
- **Key Classes**:
  - `ToolExecutor`:
    - Constructor takes `registry: ToolRegistry`.
    - `execute(tool_name: str, input_data: dict) -> dict`: Looks up the tool. If not found, returns `{"success": False, "error": f"Tool not found: {tool_name}"}` without crashing. Otherwise, delegates to `tool.execute(input_data)`.
- **Dependencies**: `assist_runtime.tools.registry.ToolRegistry`.

---

### 4. `src/assist_runtime/tools/bootstrap.py`
- **Purpose**: Factory that pre-registers the standard toolset.
- **Key Functions**:
  - `load_tools() -> ToolRegistry`:
    - Instantiates a fresh `ToolRegistry`.
    - Registers all 6 built-in tools: `ReadFileTool`, `ListDirTool`, `WriteFileTool`, `FindFileTool`, `GrepSearchTool`, and `RunCommandTool`.
    - Returns the populated registry.
- **Dependencies**: All tool classes in `assist_runtime.tools.filesystem.*`.

---

### 5. Built-in Filesystem Tools (`src/assist_runtime/tools/filesystem/`)

#### a. `list_dir.py` (`ListDirTool`)
- **Tool Name**: `list_dir`
- **Description**: Lists files and folders in a directory.
- **Input Schema**: `{"path": "<directory_path>"}` (defaults to `"."`).
- **Behavior**: Verifies path existence and that the target is a directory. Returns list of items with `"name"` and `"type"` (`"directory"` or `"file"`).
- **Output Schema**: `{"success": True, "path": "<resolved_path>", "content": [{"name": "...", "type": "..."}]}`.

#### b. `read_file.py` (`ReadFileTool`)
- **Tool Name**: `read_file`
- **Description**: Reads UTF-8 encoded text from disk.
- **Input Schema**: `{"path": "<file_path>"}`.
- **Behavior**: Expands `~` user paths, verifies existence, reads file with `utf-8` encoding.
- **Output Schema**: `{"success": True, "content": "<file_text>"}`.

#### c. `write_file.py` (`WriteFileTool`)
- **Tool Name**: `write_file`
- **Description**: Writes or overwrites content to a specified file path.
- **Input Schema**: `{"file_path": "<file_path>", "content": "<file_content>"}`.
- **Behavior**: Automatically creates any missing parent directories (`path.parent.mkdir(parents=True, exist_ok=True)`). Writes text encoded in `utf-8`.
- **Output Schema**: `{"success": True, "message": "Content successfully written to <path>"}`.

#### d. `find_file.py` (`FindFileTool`)
- **Tool Name**: `find_file`
- **Description**: Recursively searches for files matching a glob pattern.
- **Input Schema**: `{"pattern": "<glob_pattern>", "path": "<starting_dir>"}`.
- **Behavior**: Uses `os.walk` with in-place directory pruning to bypass heavy/irrelevant folders (`.git`, `node_modules`, `__pycache__`, `env`, `venv`). Capped at 100 matches to prevent context window exhaustion.
- **Output Schema**: `{"success": True, "pattern": "...", "matches": ["..."], "count": int, "note": "..."}`.

#### e. `grep_search.py` (`GrepSearchTool`)
- **Tool Name**: `grep_search`
- **Description**: Searches for text or regex patterns inside files.
- **Input Schema**: `{"query": "<text_to_find>", "path": "<starting_dir>"}`.
- **Behavior**: Compiles regex `query`. Recursively walks directory paths while skipping binary extensions (`.exe`, `.dll`, `.png`, `.zip`, `.pyc`, etc.) and ignored folders (`.git`, `node_modules`, `venv`). Returns file path, line number, and trimmed line content. Capped at 100 matches.
- **Output Schema**: `{"success": True, "query": "...", "matches": [{"file": "...", "line_number": 12, "content": "..."}], "count": int}`.

#### f. `run_command.py` (`RunCommandTool`)
- **Tool Name**: `run_command`
- **Description**: Executes system shell commands on the host environment.
- **Input Schema**: `{"command": "<shell_command>", "cwd": "<working_dir>", "timeout": 60}`.
- **Behavior**:
  - Runs command via `subprocess.run(shell=True, capture_output=True, text=True, timeout=timeout)`.
  - Enforces a 60-second default execution timeout.
  - Truncates `stdout` and `stderr` to 5,000 characters each to prevent massive terminal dumps from blowing up LLM context limits.
- **Output Schema**: `{"success": bool, "command": "...", "cwd": "...", "return_code": 0, "stdout": "...", "stderr": "..."}`.
