from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

from assist_runtime.tools.filesystem.read_file import ReadFileTool
from assist_runtime.tools.filesystem.run_command import RunCommandTool
from assist_runtime.tools.filesystem.security import (
    command_requires_approval,
    parse_command,
    resolve_workspace_path,
)
from assist_runtime.tools.filesystem.write_file import WriteFileTool


def test_workspace_paths_reject_escape_and_symlink_escape(tmp_path):
    workspace = tmp_path / "workspace"
    outside = tmp_path / "outside"
    workspace.mkdir()
    outside.mkdir()
    with pytest.raises(PermissionError):
        resolve_workspace_path("../outside/secret.txt", workspace)

    link = workspace / "external"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is unavailable in this environment")
    with pytest.raises(PermissionError):
        resolve_workspace_path(link / "secret.txt", workspace)


def test_builtin_file_tools_are_scoped_and_writes_require_approval(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "notes.txt").write_text("private note", encoding="utf-8")
    (workspace / ".env").write_text("TOKEN=secret", encoding="utf-8")

    reader = ReadFileTool()
    reader.configure_workspace(workspace)
    assert reader.execute({"path": "notes.txt"})["success"]
    assert not reader.execute({"path": ".env"})["success"]
    with pytest.raises(PermissionError):
        reader.execute({"path": "../outside.txt"})

    writer = WriteFileTool()
    writer.configure_workspace(workspace)
    assert writer.execute({"file_path": "out.txt", "content": "safe"})["approval_required"]
    assert writer.execute({"file_path": "out.txt", "content": "safe"}, approved=True)["success"]
    assert (workspace / "out.txt").read_text(encoding="utf-8") == "safe"
    with pytest.raises(PermissionError):
        writer.execute({"file_path": "../outside.txt", "content": "blocked"}, approved=True)


def test_command_policy_allows_scoped_reads_and_prompts_for_unknown_or_dangerous_commands(tmp_path):
    workspace = tmp_path / "repo"
    workspace.mkdir()
    (workspace / ".git").mkdir()
    assert not command_requires_approval("rg -n 'def run' .", workspace=workspace)
    assert not command_requires_approval("python --version", workspace=workspace)
    assert not command_requires_approval("git status --short", workspace=workspace)
    assert command_requires_approval("rg --pre=cat token .", workspace=workspace)
    assert command_requires_approval("rg token ../outside", workspace=workspace)
    assert command_requires_approval("git checkout main", workspace=workspace)
    assert command_requires_approval("powershell -File script.ps1", workspace=workspace)
    assert command_requires_approval("mystery-tool --help", workspace=workspace)
    with pytest.raises(ValueError):
        parse_command("python --version; whoami")


def test_command_execution_is_argv_based_and_bounded():
    async def run():
        tool = RunCommandTool()
        return await tool.aexecute({"command": "python --version", "timeout": 5})

    result = asyncio.run(run())
    assert result["success"] is True
    assert len(result["stdout"]) < 1000
