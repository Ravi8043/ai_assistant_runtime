import re
from pathlib import Path
from assist_runtime.memory.loaders.directory_loader import DirectoryLoader
from assist_runtime.tools.base import BaseTool
from assist_runtime.tools.filesystem.inputs import GrepSearchInput
from assist_runtime.tools.filesystem.security import is_sensitive_path

class GrepSearchTool(BaseTool):
    name = "grep_search"
    input_model = GrepSearchInput
    description = 'Searches for text or regex patterns inside files. Required tool_input: {"query": "<text_to_find>", "path": "<starting_dir>"}'

    def execute(self, input_data: dict) -> dict:
        path_str = input_data.get("path", ".")
        query = input_data.get("query")
        
        if not query:
            return {"success": False, "error": "Missing 'query' in tool_input"}

        try:
            start_path = self.resolve_path(path_str)
        except PermissionError as exc:
            return {"success": False, "error": str(exc)}
        if not start_path.exists():
            return {"success": False, "error": f"Path does not exist: {path_str}"}

        if len(query) > 256:
            return {"success": False, "error": "Search pattern exceeds the 256 character limit"}
        try:
            pattern = re.compile(query)
        except re.error as e:
            return {"success": False, "error": f"Invalid regex pattern: {e}"}

        limit = max(1, min(100, input_data.get("max_results", 100)))
        ignored_dirs = DirectoryLoader.IGNORE_DIRS
        ignored_exts = {".exe", ".dll", ".so", ".jpg", ".png", ".pdf", ".zip", ".tar", ".gz", ".pyc"}
        
        matches = []
        root = self.resolve_path(".")
        
        def search_file(file_path: Path):
            if len(matches) >= limit:
                return
            try:
                file_path = self.resolve_path(file_path)
                if is_sensitive_path(file_path):
                    return
                if file_path.stat().st_size > 1_000_000:
                    return
                # Try to read as UTF-8, ignore files that fail decoding (likely binary)
                lines = file_path.read_text(encoding="utf-8", errors="strict").splitlines()
                for i, line in enumerate(lines, 1):
                    if pattern.search(line):
                        matches.append({"file": file_path.relative_to(root).as_posix(), "line_number": i, "content": line.strip()[:500]})
                        if len(matches) >= limit:
                            break
            except (UnicodeDecodeError, PermissionError, OSError):
                pass
                
        def search_dir(current_dir: Path):
            if len(matches) >= limit:
                return
            try:
                for item in current_dir.iterdir():
                    if item.is_dir():
                        if item.name not in ignored_dirs:
                            try:
                                safe_dir = self.resolve_path(item)
                            except PermissionError:
                                continue
                            search_dir(safe_dir)
                    else:
                        try:
                            if item.suffix.lower() not in ignored_exts and item.stat().st_size <= 1_000_000:
                                search_file(item)
                        except OSError:
                            continue
            except (PermissionError, OSError):
                pass
                
        if start_path.is_file():
            search_file(start_path)
        else:
            search_dir(start_path)
            
        return {
            "success": True,
            "query": query,
            "matches": matches,
            "count": len(matches),
            "note": f"Output capped at {limit} matches" if len(matches) >= limit else ""
        }
