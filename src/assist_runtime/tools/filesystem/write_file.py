import os
import shutil
import tempfile
from assist_runtime.tools.base import BaseTool
from assist_runtime.tools.filesystem.inputs import WriteFileInput


class WriteFileTool(BaseTool):
    name = "write_file"
    input_model = WriteFileInput
    risk_level = "write"
    description = 'Writes content to a file at the specified path. Required tool_input: {"file_path": "<file_path>", "content": "<file_content>"}'
    
    def execute(self, input_data: dict, *, approved: bool = False):
        """
        Expects input_data to have the following structure:
        {
            "file_path": "path/to/file.txt",
            "content": "The content to write to the file."
        }
        """
        file_path = input_data.get("file_path")
        content = input_data.get("content")

        if not file_path or content is None:
            raise ValueError("Both 'file_path' and 'content' are required in input_data.")
        if not approved:
            return {"success": False, "error": "File writes require explicit approval", "approval_required": True}

        # Ensure the directory exists
        path = self.resolve_path(file_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_file() and "\r\n" not in content and b"\r\n" in path.read_bytes():
            content = content.replace("\n", "\r\n")
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="", dir=path.parent,
                prefix=f".{path.name}.", suffix=".tmp", delete=False,
            ) as handle:
                temporary_path = handle.name
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            if path.is_file():
                shutil.copymode(path, temporary_path)
            os.replace(temporary_path, path)
        finally:
            if temporary_path and os.path.exists(temporary_path):
                os.unlink(temporary_path)

        return {
            "success": True,
            "message": f"Content successfully written to {path.relative_to(self.resolve_path('.'))}"
        }
