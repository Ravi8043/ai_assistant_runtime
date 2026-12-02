from __future__ import annotations

import importlib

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
    assert context.params["prompt"] == ("Remember", "the", "staging", "target")
