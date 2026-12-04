from __future__ import annotations

import importlib
import io

from rich.console import Console
from typer.testing import CliRunner


def test_sessions_help_and_commands_do_not_start_chat_or_repl(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path / "jarvis-data"))
    cli = importlib.import_module("apps.cli.main")

    async def unexpected_chat(*args, **kwargs):
        raise AssertionError("help must not invoke one-shot chat")

    async def unexpected_repl(*args, **kwargs):
        raise AssertionError("help must not start the interactive REPL")

    monkeypatch.setattr(cli, "_run_chat", unexpected_chat)
    monkeypatch.setattr(cli, "_run_repl", unexpected_repl)
    result = CliRunner().invoke(cli.app, ["sessions", "--help"], input="exit\n")
    assert result.exit_code == 0, result.output
    assert "Manage saved conversations" in result.output

    sessions = CliRunner().invoke(cli.app, ["sessions", "list"])
    assert sessions.exit_code == 0, sessions.output
    assert "No saved conversations" in sessions.output


def test_one_shot_free_text_prompt_remains_a_variadic_argument(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path / "jarvis-data"))
    cli = importlib.import_module("apps.cli.main")
    from typer.main import get_command

    context = get_command(cli.app).make_context(
        "jarvis", ["Remember", "the", "staging", "target"], resilient_parsing=True
    )
    assert context.invoked_subcommand is None
    # Typer returns a tuple or a list here depending on its version.
    assert list(context.params["prompt"]) == ["Remember", "the", "staging", "target"]


def test_approval_pauses_spinner_and_shows_input_literally(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path / "jarvis-data"))
    cli = importlib.import_module("apps.cli.main")
    output = io.StringIO()
    monkeypatch.setattr(cli, "console", Console(file=output, force_terminal=True, width=100))
    payload = {"tool": "write_file", "input": {"content": "x = a[i];\n", "file_path": "a.cpp"}}
    spinning = []

    def confirm(*args, **kwargs):
        spinning.append(cli._active_status._live.is_started)
        return True

    monkeypatch.setattr(cli.typer, "confirm", confirm)
    with cli._working("working"):
        assert cli._approve(payload) is True
        assert cli._active_status._live.is_started
    assert spinning == [False]
    assert "write_file" in output.getvalue()
    assert "x = a[i];" in output.getvalue()


def test_aborted_approval_is_a_denial(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path / "jarvis-data"))
    cli = importlib.import_module("apps.cli.main")
    monkeypatch.setattr(cli, "console", Console(file=io.StringIO(), force_terminal=True))

    def abort(*args, **kwargs):
        raise cli.typer.Abort()

    monkeypatch.setattr(cli.typer, "confirm", abort)
    assert cli._approve({"tool": "write_file", "input": {"file_path": "a.cpp"}}) is False


def test_answers_with_brackets_are_shown_in_full(monkeypatch, tmp_path):
    cli = importlib.import_module("apps.cli.main")
    output = io.StringIO()
    monkeypatch.setattr(cli, "console", Console(file=output, width=100))

    async def chat(*args, **kwargs):
        return "Use a[i] in [/src/app]", None

    monkeypatch.setattr(cli, "_run_chat", chat)
    result = CliRunner().invoke(cli.app, ["hello"])
    assert result.exit_code == 0, result.output
    assert "Use a[i] in [/src/app]" in output.getvalue()


def test_spinner_shows_the_elapsed_time(monkeypatch):
    cli = importlib.import_module("apps.cli.main")
    output = io.StringIO()
    console = Console(file=output, width=100)
    elapsed = cli._Elapsed("Jarvis is on it…")
    for passed, expected in ((7, "Jarvis is on it… 7s"), (65, "Jarvis is on it… 1m 05s")):
        elapsed.started = cli.time.monotonic() - passed - 0.5
        console.print(elapsed)
        assert expected in output.getvalue()
