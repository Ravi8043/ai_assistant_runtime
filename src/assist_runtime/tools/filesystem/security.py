"""Workspace path validation and conservative command risk classification."""

from __future__ import annotations

import os
import re
import shlex
from pathlib import Path

from assist_runtime.config.settings import RuntimeSettings


class WorkspaceViolation(PermissionError):
    """An operation attempted to cross the configured workspace boundary."""


_SECRET_NAMES = {
    ".env", ".envrc", ".npmrc", ".pypirc", "credentials", "credentials.json",
    "id_rsa", "id_ed25519", "secrets.json", "secrets.yaml", "secrets.yml",
}
_SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".keystore"}


def is_sensitive_path(path: str | Path) -> bool:
    candidate = Path(path)
    name = candidate.name.lower()
    return name in _SECRET_NAMES or name.startswith(".env.") or candidate.suffix.lower() in _SECRET_SUFFIXES


def resolve_workspace_path(path: str | Path, workspace: str | Path | None = None) -> Path:
    root = Path(workspace or RuntimeSettings.from_environment().workspace).expanduser().resolve()
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve(strict=False)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise WorkspaceViolation(f"Path is outside the configured workspace: {path}") from exc
    return resolved


def parse_command(command: str) -> list[str]:
    # No shell runs the command, so operators inside quotes are ordinary text.
    unquoted = re.sub(r""" "[^"]*" | '[^']*' """, "", command, flags=re.VERBOSE)
    if any(token in unquoted for token in (";", "&&", "||", "|", ">", "<", chr(96), "$(")) or re.search(r"[\r\n]", command):
        raise ValueError("Shell operators are not supported; pass one argv-based command")
    try:
        lexer = shlex.shlex(command, posix=True)
        lexer.whitespace_split = True
        lexer.commenters = ""
        if os.name == "nt":
            # Backslashes separate folders on Windows; they do not escape characters.
            lexer.escape = ""
        parts = list(lexer)
    except ValueError as exc:
        raise ValueError(f"Invalid command arguments: {exc}") from exc
    if not parts:
        raise ValueError("Command cannot be empty")
    return parts


def _inside_workspace(path: str, workspace: Path, cwd: Path) -> bool:
    if path == "-":
        return True
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        candidate = cwd / candidate
    try:
        candidate.resolve(strict=False).relative_to(workspace)
        return True
    except ValueError:
        return False


def _safe_rg(arguments: list[str], workspace: Path, cwd: Path) -> bool:
    """Allow ordinary searches without permitting rg's preprocess command hooks."""
    allowed_flags = {
        "-n", "--line-number", "--no-heading", "--fixed-strings", "-F",
        "--ignore-case", "-i", "--hidden", "--files", "--files-with-matches",
        "-l", "--count", "-c", "--no-messages", "--no-ignore-vcs",
    }
    value_flags = {"-g", "--glob", "-t", "--type"}
    positional: list[str] = []
    files_mode = "--files" in arguments
    i = 0
    while i < len(arguments):
        arg = arguments[i]
        if arg == "--":
            positional.extend(arguments[i + 1 :])
            break
        if arg in value_flags:
            if i + 1 >= len(arguments):
                return False
            value = arguments[i + 1]
            if arg in {"-g", "--glob"} and (Path(value).is_absolute() or ".." in Path(value).parts):
                return False
            i += 2
            continue
        if arg.startswith("--glob="):
            glob = arg.partition("=")[2]
            if Path(glob).is_absolute() or ".." in Path(glob).parts:
                return False
            i += 1
            continue
        if arg.startswith("--type="):
            i += 1
            continue
        if arg.startswith("-") and arg not in allowed_flags:
            return False
        if arg in allowed_flags:
            i += 1
            continue
        positional.append(arg)
        i += 1

    paths = positional if files_mode else positional[1:]
    return all(_inside_workspace(path, workspace, cwd) for path in paths)


def _git_repository_is_scoped(workspace: Path, cwd: Path) -> bool:
    candidate = cwd
    while True:
        marker = candidate / ".git"
        if marker.exists():
            # Worktree .git files can point to a common directory elsewhere.
            return marker.is_dir() and _inside_workspace(str(marker), workspace, cwd)
        if candidate == workspace or workspace not in candidate.parents:
            return False
        candidate = candidate.parent


def command_requires_approval(
    command: str,
    workspace: str | Path | None = None,
    cwd: str | Path | None = None,
) -> bool:
    """Return true unless argv is known read-only and remains workspace scoped."""
    try:
        parts = parse_command(command)
        root = Path(workspace or RuntimeSettings.from_environment().workspace).expanduser().resolve()
        working = resolve_workspace_path(cwd or ".", root)
    except (ValueError, PermissionError):
        return True

    executable = Path(parts[0]).name.lower().removesuffix(".exe")
    args = parts[1:]
    # A path can point to any program, whatever its name says.
    if parts[0] != Path(parts[0]).name:
        return True
    if executable in {"cmd", "powershell", "pwsh", "bash", "sh", "wsl"}:
        return True
    if executable == "echo":
        return False
    if executable in {"python", "python3", "py"}:
        return args not in (["--version"], ["-V"], ["-v"])
    if executable == "rg":
        return not _safe_rg(args, root, working)
    if executable == "git":
        if not args or args[0] != "status" or not _git_repository_is_scoped(root, working):
            return True
        safe_status_options = {
            "-s", "--short", "--porcelain", "--branch", "--show-stash",
            "--untracked-files=no", "--untracked-files=all",
        }
        return any(arg not in safe_status_options for arg in args[1:])
    return True
