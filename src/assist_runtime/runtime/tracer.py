"""Structured, bounded and redacted JSONL workflow tracing."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

from assist_runtime.config.settings import RuntimeSettings

logger = logging.getLogger(__name__)


class WorkflowTracer:
    MAX_LOG_BYTES = 5 * 1024 * 1024
    BACKUP_COUNT = 3
    _lock = threading.RLock()

    @classmethod
    def _path(cls) -> Path:
        return RuntimeSettings.from_environment().data_dir / "logs" / "workflow_traces.jsonl"

    @classmethod
    def _safe(cls, value: Any, key: str = "") -> Any:
        if any(term in key.lower() for term in ("api_key", "secret", "password", "authorization", "credential")):
            return "[REDACTED]"
        if hasattr(value, "model_dump"):
            value = value.model_dump(mode="json")
        if isinstance(value, dict):
            return {str(k): cls._safe(v, str(k)) for k, v in list(value.items())[:100]}
        if isinstance(value, (list, tuple)):
            return [cls._safe(v) for v in value[:100]]
        if value is None or isinstance(value, (str, int, float, bool)):
            if isinstance(value, str) and len(value) > 2000:
                return value[:2000] + "…[truncated]"
            return value
        return f"<{type(value).__name__}>"

    @classmethod
    def _rotate(cls, path: Path) -> None:
        if not path.exists() or path.stat().st_size < cls.MAX_LOG_BYTES:
            return
        oldest = path.with_suffix(path.suffix + f".{cls.BACKUP_COUNT}")
        oldest.unlink(missing_ok=True)
        for index in range(cls.BACKUP_COUNT - 1, 0, -1):
            source = path.with_suffix(path.suffix + f".{index}")
            target = path.with_suffix(path.suffix + f".{index + 1}")
            if source.exists():
                os.replace(source, target)
        os.replace(path, path.with_suffix(path.suffix + ".1"))

    @classmethod
    def _log_event(cls, event_type: str, payload: dict[str, Any]) -> None:
        try:
            path = cls._path()
            path.parent.mkdir(parents=True, exist_ok=True)
            event = {"timestamp": time.time(), "type": event_type, **cls._safe(payload)}
            encoded = json.dumps(event, ensure_ascii=False, default=str) + "\n"
            with cls._lock:
                cls._rotate(path)
                with path.open("a", encoding="utf-8") as stream:
                    stream.write(encoded)
        except Exception:
            logger.exception("Could not write workflow trace event: %s", event_type)

    @staticmethod
    def on_workflow_start(workflow_name: str, workflow_id: str, metadata: dict[str, Any] | None = None) -> None:
        WorkflowTracer._log_event("workflow_start", {
            "workflow_name": workflow_name, "workflow_id": workflow_id,
            "metadata": metadata or {},
        })

    @staticmethod
    def on_workflow_complete(workflow_id: str, success: bool, error: str | None = None) -> None:
        WorkflowTracer._log_event("workflow_complete", {
            "workflow_id": workflow_id, "success": success, "error": error,
        })

    @staticmethod
    def on_node_start(workflow_id: str, node_name: str) -> None:
        WorkflowTracer._log_event("node_start", {"workflow_id": workflow_id, "node_name": node_name})

    @staticmethod
    def on_node_complete(workflow_id: str, node_name: str, duration_ms: float) -> None:
        WorkflowTracer._log_event("node_complete", {
            "workflow_id": workflow_id, "node_name": node_name, "duration_ms": duration_ms,
        })

    @staticmethod
    def on_llm_call(
        workflow_id: str, prompt_tokens: int = 0, completion_tokens: int = 0,
        duration_ms: float = 0.0, provider: str | None = None, model: str | None = None,
        attempts: int | None = None,
    ) -> None:
        WorkflowTracer._log_event("llm_call", {
            "workflow_id": workflow_id, "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens, "duration_ms": duration_ms,
            "provider": provider, "model": model, "attempts": attempts,
        })
