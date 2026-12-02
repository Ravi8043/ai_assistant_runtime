from typing import Any
from pydantic import BaseModel, Field
from pathlib import Path
from datetime import datetime
from uuid import uuid4
import json
import os
import re
import tempfile
from assist_runtime.config.settings import RuntimeSettings
from assist_runtime.tools.filesystem.security import resolve_workspace_path

class Artifact(BaseModel):
    """First-class workflow output."""
    id: str = Field(default_factory=lambda: str(uuid4()))
    name: str                       # e.g. "repo_analysis"
    type: str                       # "markdown", "json", "text"
    path: str                       # absolute path to file
    workflow_id: str                 # which workflow produced this
    created_at: datetime = Field(default_factory=lambda: datetime.now().astimezone())
    metadata: dict[str, Any] = Field(default_factory=dict)

class ArtifactWriter:
    """Writes artifacts to disk. Configurable output directory."""

    def __init__(self, output_dir: Path | str | None = None):
        workspace = RuntimeSettings.from_environment().workspace
        target = output_dir if output_dir is not None else workspace / "artifacts"
        self.output_dir = resolve_workspace_path(target, workspace)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _safe_name(name: str) -> str:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name).name).strip("._")[:100]
        if not safe:
            raise ValueError("Artifact name must contain a safe filename")
        return safe

    def _write(self, name: str, extension: str, content: str, workflow_id: str,
               artifact_type: str, metadata: dict[str, Any] | None = None) -> Artifact:
        safe_name = self._safe_name(name)
        # Run-scoped paths prevent concurrent workflows from overwriting one another.
        safe_run_id = re.sub(r"[^A-Za-z0-9_-]+", "_", workflow_id).strip("_")[:16] or "run"
        filename = f"{safe_name}-{safe_run_id}-{uuid4().hex[:8]}{extension}"
        path = self.output_dir / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".jarvis-artifact-", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        return Artifact(
            name=safe_name, type=artifact_type, path=str(path.resolve()),
            workflow_id=workflow_id, metadata=metadata or {},
        )

    def write_markdown(
        self,
        name: str,
        content: str,
        workflow_id: str,
        metadata: dict[str, Any] | None = None,
    ) -> Artifact:
        """Write markdown content to disk, return Artifact."""
        return self._write(name, ".md", content, workflow_id, "markdown", metadata)

    def write_json(self, name: str, content: Any, workflow_id: str,
                   metadata: dict[str, Any] | None = None) -> Artifact:
        rendered = json.dumps(content, ensure_ascii=False, indent=2, default=str)
        return self._write(name, ".json", rendered, workflow_id, "json", metadata)

    def write_text(self, name: str, content: str, workflow_id: str,
                   metadata: dict[str, Any] | None = None) -> Artifact:
        return self._write(name, ".txt", content, workflow_id, "text", metadata)
