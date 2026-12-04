from abc import ABC, abstractmethod
from pathlib import Path

from typing import Any, Dict


class BaseTool(ABC):
    #every tool should have these attributes
    name: str
    description: str
    input_model: Any = None
    risk_level: str = "read"
    workspace: Path | None = None

    def configure_workspace(self, workspace: str | Path) -> None:
        self.workspace = Path(workspace).expanduser().resolve()

    def resolve_path(self, path: str | Path) -> Path:
        from assist_runtime.tools.filesystem.security import resolve_workspace_path

        return resolve_workspace_path(path, self.workspace)

    def check(self, input_data: Dict[str, Any]) -> str | None:
        """Return why this call cannot work, so the user is not asked to approve it."""
        return None

    #this method must be implemented by child classes
    @abstractmethod
    def execute(
        self, 
        input_data: Dict[str, Any]
    ) -> dict:
        """
        All tools must implement this
        """
        pass
