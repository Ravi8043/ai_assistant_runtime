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


def _tool(name, workspace):
    from assist_runtime.tools.bootstrap import load_tools

    tool = load_tools().get_tool(name)
    tool.configure_workspace(workspace)
    return tool


def test_searches_skip_virtual_environments_and_return_relative_paths(tmp_path):
    for folder in (".venv/lib", "env003/lib", "build", "src"):
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / "mod.py").write_text("def execute(): ...", encoding="utf-8")
    found = _tool("grep_search", tmp_path).execute({"query": "def execute", "path": "."})
    assert [match["file"] for match in found["matches"]] == ["src/mod.py"]
    assert _tool("find_file", tmp_path).execute({"pattern": "mod.py", "path": "."})["matches"] == ["src/mod.py"]


@pytest.mark.parametrize("ending", [b"\n", b"\r\n"])
def test_write_file_keeps_line_endings(tmp_path, ending):
    target = tmp_path / "a.py"
    target.write_bytes(b"x = 1" + ending + b"y = 2" + ending)
    _tool("write_file", tmp_path).execute({"file_path": "a.py", "content": "x = 1\ny = 3\n"}, approved=True)
    assert target.read_bytes() == b"x = 1" + ending + b"y = 3" + ending


@pytest.mark.skipif(os.name == "nt", reason="Windows has no executable bit")
def test_write_file_keeps_permissions(tmp_path):
    target = tmp_path / "run.sh"
    target.write_text("echo one", encoding="utf-8")
    target.chmod(0o755)
    _tool("write_file", tmp_path).execute({"file_path": "run.sh", "content": "echo two"}, approved=True)
    assert target.stat().st_mode & 0o777 == 0o755


def test_quoted_arguments_reach_the_program(tmp_path):
    command = 'python -c "print(1 + 1)"'
    assert parse_command(command) == ["python", "-c", "print(1 + 1)"]
    result = asyncio.run(_tool("run_command", tmp_path).aexecute({"command": command}, approved=True))
    assert result["stdout"].strip() == "2"
    assert parse_command('rg "a|b" .') == ["rg", "a|b", "."]
    for command in ('rg "a" . | sort', 'echo "a" > b.txt', "echo 'a' && whoami", 'echo "a' + chr(10) + 'b"'):
        with pytest.raises(ValueError):
            parse_command(command)


def test_quotes_do_not_weaken_command_approval(tmp_path):
    (tmp_path / ".git").mkdir()
    outside = tmp_path.parent / "outside"
    assert command_requires_approval(f'rg token "{outside}"', workspace=tmp_path)
    assert command_requires_approval('rg token "../outside"', workspace=tmp_path)
    # A program inside the repository can call itself git.
    assert command_requires_approval('"tools/git" status', workspace=tmp_path)
    assert not command_requires_approval('rg "def run" .', workspace=tmp_path)


def test_read_file_returns_numbered_ranges(tmp_path):
    (tmp_path / "long.py").write_text("\n".join(f"line {n}" for n in range(1, 364)), encoding="utf-8")
    reader = _tool("read_file", tmp_path)
    first = reader.execute({"path": "long.py"})
    assert first["content"].startswith("1\tline 1\n")
    assert (first["line_end"], first["total_lines"], first["truncated"]) == (200, 363, True)
    part = reader.execute({"path": "long.py", "line_start": 362, "line_end": 900})
    assert part["content"] == "362\tline 362\n363\tline 363"
    assert not part["truncated"]
    assert not reader.execute({"path": "long.py", "line_start": 364})["success"]
    (tmp_path / "empty.py").touch()
    assert reader.execute({"path": "empty.py"})["content"] == ""


@pytest.mark.parametrize("ending", [b"\n", b"\r\n"])
def test_edit_file_replaces_unique_text_and_keeps_the_rest(tmp_path, ending):
    target = tmp_path / "a.py"
    target.write_bytes(ending.join([b"a = 1", b"b = 2", b"c = 3", b""]))
    editor = _tool("edit_file", tmp_path)
    edit = {"path": "a.py", "old_text": "a = 1\nb = 2", "new_text": "a = 1\nb = 5"}
    assert editor.check(edit) is None
    assert editor.execute(edit)["approval_required"]
    assert b"b = 2" in target.read_bytes()
    assert editor.execute(edit, approved=True)["success"]
    assert target.read_bytes() == ending.join([b"a = 1", b"b = 5", b"c = 3", b""])


def test_edit_file_refuses_edits_that_cannot_apply(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\ny = 1\n", encoding="utf-8")
    (tmp_path / ".env").write_text("TOKEN=one", encoding="utf-8")
    editor = _tool("edit_file", tmp_path)
    for path, old, reason in (
        ("a.py", "z = 1", "not found"),
        ("a.py", " = 1", "more than once"),
        ("a.py", "", "empty"),
        ("a.py", "new", "the same"),
        ("missing.py", "x", "does not exist"),
        (".env", "one", "disabled"),
        ("../outside.py", "x", "outside"),
    ):
        edit = {"path": path, "old_text": old, "new_text": "new"}
        assert reason in editor.check(edit), path
    assert not editor.execute({"path": "a.py", "old_text": " = 1", "new_text": "2"}, approved=True)["success"]
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "x = 1\ny = 1\n"


def test_edits_need_approval(tmp_path):
    from assist_runtime.tools.bootstrap import load_tools
    from assist_runtime.tools.executor import ToolExecutor

    (tmp_path / "a.py").write_text("x = 1", encoding="utf-8")
    executor = ToolExecutor(load_tools(), workspace=tmp_path)
    edit = {"path": "a.py", "old_text": "1", "new_text": "2"}
    assert executor.approval_required("edit_file", edit)
    assert not asyncio.run(executor.aexecute("edit_file", edit))["success"]
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "x = 1"


@pytest.mark.skipif(os.name != "nt", reason="Other systems already search only PATH")
def test_programs_come_from_path_and_not_the_current_folder(tmp_path, monkeypatch):
    import shutil
    import sys

    tool = _tool("run_command", tmp_path)
    monkeypatch.setenv("PATH", str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"])
    command = {"command": 'python -c "import sys; print(sys.prefix)"'}
    result = asyncio.run(tool.aexecute(command, approved=True))
    assert result["stdout"].strip().lower() == sys.prefix.lower()

    shutil.copy(Path(os.environ["SYSTEMROOT"]) / "System32" / "whoami.exe", tmp_path / "planted.exe")
    monkeypatch.chdir(tmp_path)
    result = asyncio.run(tool.aexecute({"command": "planted"}, approved=True))
    assert "not found" in result["error"]


def test_inputs_models_often_use_are_accepted(tmp_path):
    from assist_runtime.tools.filesystem.inputs import RunCommandInput

    assert RunCommandInput(command="pytest", timeout=100000).timeout == 100
    assert RunCommandInput(command="pytest", timeout=300).timeout == 300
    (tmp_path / "a.txt").write_text("x\n" * 9, encoding="utf-8")
    result = _tool("grep_search", tmp_path).execute({"query": "x", "max_results": 2})
    assert (result["count"], result["note"]) == (2, "Output capped at 2 matches")
