from __future__ import annotations

from pathlib import Path

from assist_runtime.tools.base import BaseTool
from assist_runtime.tools.filesystem.inputs import EditFileInput
from assist_runtime.tools.filesystem.security import is_sensitive_path
from assist_runtime.tools.filesystem.write_file import WriteFileTool


class EditFileTool(BaseTool):
    name = "edit_file"
    risk_level = "write"
    input_model = EditFileInput
    description = (
        "Replaces text that occurs exactly once in a file. "
        'Required tool_input: {"path": "<file_path>", "old_text": "<exact text>", "new_text": "<replacement>"}'
    )

    def _edited(self, input_data: dict) -> tuple[Path, str]:
        """Return the file and its new content, or raise ValueError with the reason."""
        path = self.resolve_path(input_data["path"])
        old, new = input_data["old_text"], input_data["new_text"]
        if is_sensitive_path(path):
            raise ValueError("Editing credential and private-key files is disabled")
        if not path.is_file():
            raise ValueError(f"File does not exist: {input_data['path']}")
        if not old:
            raise ValueError("old_text is empty. Use write_file to create a file")
        try:
            content = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("The file is not UTF-8 text") from exc

        old, new = old.replace("\r\n", "\n"), new.replace("\r\n", "\n")
        if "\r\n" in content:
            old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
        if old == new:
            raise ValueError("old_text and new_text are the same")
        position = content.find(old)
        if position < 0:
            raise ValueError("old_text was not found. Read the file again and copy the text exactly")
        if content.find(old, position + 1) >= 0:
            raise ValueError("old_text occurs more than once. Include more of the surrounding lines")
        return path, content[:position] + new + content[position + len(old):]

    def check(self, input_data: dict) -> str | None:
        try:
            self._edited(input_data)
        except (ValueError, OSError) as exc:
            return str(exc)
        return None

    def execute(self, input_data: dict, *, approved: bool = False) -> dict:
        try:
            path, content = self._edited(input_data)
        except ValueError as exc:
            return {"success": False, "error": str(exc)}
        writer = WriteFileTool()
        writer.workspace = self.workspace
        return writer.execute({"file_path": str(path), "content": content}, approved=approved)
