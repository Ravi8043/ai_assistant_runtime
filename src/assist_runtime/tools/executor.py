"""Async-compatible, policy-aware tool execution boundary."""

from __future__ import annotations

import asyncio
import inspect
import logging
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError

from assist_runtime.config.settings import RuntimeSettings
from assist_runtime.tools.filesystem.security import command_requires_approval
from assist_runtime.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


class ToolApprovalRequired(PermissionError):
    """Raised when an execution requires an interactive approval decision."""


class ToolExecutor:
    def __init__(
        self,
        registry: ToolRegistry,
        workspace: str | Path | None = None,
        approval_callback: Callable[[str, dict[str, Any]], bool] | None = None,
    ) -> None:
        self.registry = registry
        settings = RuntimeSettings.from_environment()
        self.workspace = Path(workspace or settings.workspace).resolve()
        self.approval_callback = approval_callback
        for tool in self.registry.get_all_tools().values():
            configure = getattr(tool, "configure_workspace", None)
            if configure is not None:
                configure(self.workspace)

    def approval_required(self, tool_name: str, input_data: dict[str, Any]) -> bool:
        tool = self.registry.get_tool(tool_name)
        if tool is None:
            return False
        if tool_name == "write_file":
            return True
        if tool_name == "run_command":
            try:
                return command_requires_approval(
                    str(input_data.get("command", "")),
                    workspace=self.workspace,
                    cwd=str(input_data.get("cwd", ".")),
                )
            except ValueError:
                return True
        return getattr(tool, "risk_level", "read") not in {"read", "safe"}

    async def aexecute(
        self, tool_name: str, input_data: dict[str, Any], *, approved: bool = False
    ) -> dict[str, Any]:
        tool = self.registry.get_tool(tool_name)
        if tool is None:
            return {"success": False, "error": f"Tool not found: {tool_name}"}

        input_model = getattr(tool, "input_model", None)
        try:
            if input_model is not None:
                input_data = input_model.model_validate(input_data).model_dump(exclude_none=True)
        except ValidationError as exc:
            return {"success": False, "error": f"Invalid input for {tool_name}: {exc}"}

        if self.approval_required(tool_name, input_data) and not approved:
            if self.approval_callback is None:
                return {"success": False, "error": "Operation was not approved", "approval_required": True}
            if inspect.iscoroutinefunction(self.approval_callback):
                decision = await self.approval_callback(tool_name, input_data)
            else:
                decision = await asyncio.to_thread(self.approval_callback, tool_name, input_data)
            if not decision:
                return {"success": False, "error": "Operation was not approved", "approval_required": True}

        try:
            async_method = getattr(tool, "aexecute", None)
            if async_method is not None:
                if "approved" in inspect.signature(async_method).parameters:
                    result = await async_method(input_data, approved=approved)
                else:
                    result = await async_method(input_data)
            elif inspect.iscoroutinefunction(tool.execute):
                if "approved" in inspect.signature(tool.execute).parameters:
                    result = await tool.execute(input_data, approved=approved)
                else:
                    result = await tool.execute(input_data)
            else:
                if "approved" in inspect.signature(tool.execute).parameters:
                    result = await asyncio.to_thread(tool.execute, input_data, approved=approved)
                else:
                    result = await asyncio.to_thread(tool.execute, input_data)
            if not isinstance(result, dict) or "success" not in result:
                return {"success": False, "error": "Tool returned an invalid result"}
            return result
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Tool execution failed: %s", tool_name)
            return {"success": False, "error": f"{type(exc).__name__}: {exc}"}

    def execute(self, tool_name: str, input_data: dict) -> dict:
        """Synchronous compatibility surface for existing integrations."""
        tool = self.registry.get_tool(tool_name)
        if tool is None:
            return {"success": False, "error": f"Tool not found: {tool_name}"}
        if self.approval_required(tool_name, input_data):
            return {"success": False, "error": "Operation requires explicit approval", "approval_required": True}
        try:
            return tool.execute(input_data)
        except Exception as exc:
            logger.exception("Tool execution failed: %s", tool_name)
            return {"success": False, "error": f"{type(exc).__name__}: {exc}"}
