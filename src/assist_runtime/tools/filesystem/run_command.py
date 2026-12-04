"""Workspace-scoped argv command runner with timeouts and bounded output."""

from __future__ import annotations

import asyncio
import os
import signal
import subprocess
from pathlib import Path
from typing import Any

from assist_runtime.config.settings import RuntimeSettings
from assist_runtime.tools.base import BaseTool
from assist_runtime.tools.filesystem.inputs import RunCommandInput
from assist_runtime.tools.filesystem.security import (
    command_requires_approval,
    parse_command,
    resolve_workspace_path,
)


class RunCommandTool(BaseTool):
    name = "run_command"
    input_model = RunCommandInput
    risk_level = "command"
    description = (
        'Executes one argv-based command in the workspace. Shell operators are disabled. '
        'Required tool_input: {"command": "<command and args>", "cwd": "<working_directory>", "timeout": 60}'
    )

    def check(self, input_data: dict[str, Any]) -> str | None:
        try:
            parse_command(str(input_data.get("command", "")))
        except ValueError as exc:
            return str(exc)
        if not 1 <= input_data.get("timeout", 1) <= 3600:
            return "timeout must be between 1 and 3600 seconds"
        return None

    @staticmethod
    def _on_path(argv: list[str]) -> list[str]:
        """Find the program through PATH, or return an empty list.

        By default Windows looks first beside the running Python and in the current
        folder. That ignores virtual environments and lets a project plant a git.exe.
        """
        if os.name != "nt" or argv[0] != Path(argv[0]).name:
            return argv
        name = argv[0] if argv[0].lower().endswith(".exe") else f"{argv[0]}.exe"
        for folder in os.environ.get("PATH", "").split(os.pathsep):
            if Path(folder).is_absolute() and (Path(folder) / name).is_file():
                return [str(Path(folder) / name), *argv[1:]]
        return []

    @staticmethod
    async def _read_bounded(stream: asyncio.StreamReader, limit: int) -> tuple[str, bool]:
        kept = bytearray()
        truncated = False
        while True:
            block = await stream.read(16_384)
            if not block:
                break
            available = max(0, limit - len(kept))
            if available:
                kept.extend(block[:available])
            if len(block) > available:
                truncated = True
        return kept.decode("utf-8", errors="replace"), truncated

    async def aexecute(self, input_data: dict[str, Any], *, approved: bool = False) -> dict[str, Any]:
        command = str(input_data.get("command", "")).strip()
        if not command:
            return {"success": False, "error": "Missing 'command' in tool_input"}
        try:
            argv = parse_command(command)
            settings = RuntimeSettings.from_environment()
            workspace = getattr(self, "workspace", None) or settings.workspace
            cwd = resolve_workspace_path(input_data.get("cwd", "."), workspace)
            if not cwd.is_dir():
                return {"success": False, "error": "Working directory is not a directory inside the workspace"}
            if command_requires_approval(command, workspace=workspace, cwd=cwd) and not approved:
                return {"success": False, "approval_required": True, "error": "Command requires explicit approval"}
        except (ValueError, PermissionError) as exc:
            return {"success": False, "error": str(exc)}

        try:
            timeout = int(input_data.get("timeout", settings.command_timeout_seconds))
        except (TypeError, ValueError):
            return {"success": False, "error": "timeout must be an integer between 1 and 3600 seconds"}
        if not 1 <= timeout <= 3600:
            return {"success": False, "error": "timeout must be an integer between 1 and 3600 seconds"}
        output_limit = min(settings.max_tool_output_chars, 100_000)

        # Do not pass API keys and unrelated process secrets to child programs.
        env_keys = {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE", "HOME", "VIRTUAL_ENV"}
        env = {key: value for key, value in os.environ.items() if key.upper() in env_keys}
        kwargs: dict[str, Any] = {}
        argv = self._on_path(argv)
        if not argv:
            return {"success": False, "error": f"Program not found: {command.split()[0]}"}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(__import__("subprocess"), "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            kwargs["start_new_session"] = True

        try:
            process = await asyncio.create_subprocess_exec(
                *argv,
                cwd=str(cwd),
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                **kwargs,
            )
            assert process.stdout is not None and process.stderr is not None
            stdout_task = asyncio.create_task(self._read_bounded(process.stdout, output_limit))
            stderr_task = asyncio.create_task(self._read_bounded(process.stderr, output_limit))
            try:
                await asyncio.wait_for(process.wait(), timeout=timeout)
            except asyncio.TimeoutError:
                await self._terminate(process)
                await asyncio.gather(stdout_task, stderr_task, return_exceptions=True)
                return {"success": False, "error": f"Command timed out after {timeout} seconds", "command": argv}
            stdout, stdout_truncated = await stdout_task
            stderr, stderr_truncated = await stderr_task
            return {
                "success": process.returncode == 0,
                "command": argv,
                "cwd": str(cwd),
                "return_code": process.returncode,
                "stdout": stdout,
                "stderr": stderr,
                "stdout_truncated": stdout_truncated,
                "stderr_truncated": stderr_truncated,
            }
        except asyncio.CancelledError:
            if "process" in locals():
                await self._terminate(process)
            raise
        except Exception as exc:
            return {"success": False, "error": f"Execution failed: {type(exc).__name__}: {exc}"}

    @staticmethod
    async def _terminate(process: asyncio.subprocess.Process) -> None:
        if process.returncode is not None:
            return
        try:
            if os.name != "nt" and process.pid:
                os.killpg(process.pid, signal.SIGTERM)
            else:
                await asyncio.to_thread(
                    subprocess.run,
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    capture_output=True,
                    check=False,
                    timeout=5,
                )
            await asyncio.wait_for(process.wait(), timeout=2)
        except (ProcessLookupError, asyncio.TimeoutError, FileNotFoundError, subprocess.SubprocessError):
            try:
                if os.name != "nt" and process.pid:
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
            except ProcessLookupError:
                pass
            await process.wait()

    def execute(self, input_data: dict[str, Any], *, approved: bool = False) -> dict[str, Any]:
        """Synchronous compatibility for older integrations."""
        return asyncio.run(self.aexecute(input_data, approved=approved))
