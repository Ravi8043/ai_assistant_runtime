from pathlib import Path

from assist_runtime.tools.base import BaseTool
from assist_runtime.tools.filesystem.inputs import ListDirInput


class ListDirTool(BaseTool):

    name = "list_dir"
    input_model = ListDirInput

    description = 'List files and folders in a directory. Required tool_input: {"path": "<directory_path>"}'

    def execute(
        self,
        input_data: dict
    ):

        try:

            path_str = input_data.get(
                "path",
                "."
            )

            path = self.resolve_path(path_str)

            if not path.exists():

                return {
                    "success": False,
                    "error": f"Path does not exist: {path}"
                }

            if not path.is_dir():

                return {
                    "success": False,
                    "error": f"Path is not a directory: {path}"
                }

            items = []

            for item in sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
                if len(items) >= 500:
                    break

                items.append({
                    "name": item.name,
                    "type": (
                        "directory"
                        if item.is_dir()
                        else "file"
                    )
                })

            return {
                "success": True,
                "path": str(path.resolve()),
                "content": items,
                "truncated": len(items) >= 500,
            }

        except Exception as error:

            return {
                "success": False,
                "error": str(error)
            }
# list = ListDirTool()

# print(list.execute({"path": "./"}))
