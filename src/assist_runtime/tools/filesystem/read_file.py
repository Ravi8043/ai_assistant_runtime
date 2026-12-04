from pathlib import Path

from assist_runtime.tools.base import BaseTool
from assist_runtime.tools.filesystem.inputs import ReadFileInput
from assist_runtime.tools.filesystem.security import is_sensitive_path



class ReadFileTool(BaseTool):

    name = "read_file"
    input_model = ReadFileInput

    description = 'Reads numbered lines of a file, up to 200 at a time. Required tool_input: {"path": "<file_path>"}. Optional: "start_line", "end_line"'

    def execute(self, input_data: dict):
        
        path_str = input_data.get("path", ".") #default to current directory if no path provided

        path = self.resolve_path(path_str)

        if is_sensitive_path(path):
            return {"success": False, "error": "Reading credential and private-key files is disabled"}

        if not path.exists() or not path.is_file():
            return {"success": False, "error": f"File does not exist or is not a file: {path.name}"}
        if path.stat().st_size > 1_000_000:
            return {"success": False, "error": "File exceeds the 1 MB read limit"}

        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        start = max(1, input_data.get("start_line") or 1)
        if start > max(1, len(lines)):
            return {"success": False, "error": f"The file has only {len(lines)} lines"}
        last = min(input_data.get("end_line") or len(lines), len(lines), start + 199)
        numbered: list[str] = []
        size = 0
        for number in range(start, last + 1):
            line = f"{number}\t{lines[number - 1]}"[:5000]
            size += len(line) + 1
            if numbered and size > 5000:
                break
            numbered.append(line)
        end = start + len(numbered) - 1

        return {
            "success": True,
            "path": str(path.relative_to(self.resolve_path("."))),
            "content": "\n".join(numbered),
            "start_line": start,
            "end_line": end,
            "total_lines": len(lines),
            "truncated": end < len(lines),
            }


# read = ReadFileTool()

# print(read.execute({"path": "./list_dir.py"}))
