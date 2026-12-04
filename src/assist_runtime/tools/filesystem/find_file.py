import os
import fnmatch
from pathlib import Path
from assist_runtime.memory.loaders.directory_loader import DirectoryLoader
from assist_runtime.tools.base import BaseTool
from assist_runtime.tools.filesystem.inputs import FindFileInput

class FindFileTool(BaseTool):
    name = "find_file"
    input_model = FindFileInput
    description = 'Recursively searches for files matching a pattern. Required tool_input: {"pattern": "<glob_pattern>", "path": "<starting_dir>"}'

    def execute(self, input_data: dict) -> dict:
        path_str = input_data.get("path", ".")
        pattern = input_data.get("pattern")
        
        if not pattern:
            return {"success": False, "error": "Missing 'pattern' in tool_input"}

        try:
            start_path = self.resolve_path(path_str)
        except PermissionError as exc:
            return {"success": False, "error": str(exc)}
        if not start_path.exists() or not start_path.is_dir():
            return {"success": False, "error": f"Path is not a valid directory: {path_str}"}
        
        ignored_dirs = DirectoryLoader.IGNORE_DIRS
        matches = []
        workspace = self.resolve_path(".")
        
        for root, dirs, files in os.walk(start_path):
            if len(matches) >= 100:
                break
                
            # In-place modify dirs to skip ignored directories efficiently
            dirs[:] = [d for d in dirs if d not in ignored_dirs]
            
            for file_name in files:
                if fnmatch.fnmatch(file_name, pattern):
                    found_path = Path(root) / file_name
                    try:
                        matches.append(self.resolve_path(found_path).relative_to(workspace).as_posix())
                    except PermissionError:
                        continue
                    if len(matches) >= 100:
                        break
                        
        return {
            "success": True,
            "pattern": pattern,
            "matches": matches,
            "count": len(matches),
            "note": "Output capped at 100 matches" if len(matches) >= 100 else ""
        }
