from pathlib import Path

from assist_runtime.tools.base import BaseTool
from assist_runtime.tools.filesystem.security import is_sensitive_path



class ReadFileTool(BaseTool):

    name = "read_file"

    description = 'Reads a file from disk. Required tool_input: {"path": "<file_path>"}'

    def execute(self, input_data: dict):
        
        path_str = input_data.get("path", ".") #default to current directory if no path provided

        path = self.resolve_path(path_str)

        if is_sensitive_path(path):
            return {"success": False, "error": "Reading credential and private-key files is disabled"}

        if not path.exists() or not path.is_file():
            return {"success": False, "error": f"File does not exist or is not a file: {path.name}"}
        if path.stat().st_size > 1_000_000:
            return {"success": False, "error": "File exceeds the 1 MB read limit"}

        content = path.read_text(encoding="utf-8", errors="replace")
        limit = 80_000
        truncated = len(content) > limit
        if truncated:
            content = content[:limit] + "\n[truncated; full file remains available on disk]"

        return {
            "success": True,
            "path": str(path.relative_to(self.resolve_path("."))),
            "content": content,
            "truncated": truncated,
            }


# read = ReadFileTool()

# print(read.execute({"path": "./list_dir.py"}))
