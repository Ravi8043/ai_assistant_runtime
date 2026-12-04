"""Ask Jarvis to solve small coding tasks, and print how many it solved.

    python evals/coding.py                     run every task
    python evals/coding.py average rename      run only these
    python evals/coding.py --loop planner      use the old loop
    python evals/coding.py --save              also store the results
    python evals/coding.py --missing           run and store only what has no stored result yet
    python evals/report.py                     rebuild RESULTS.md without calling the model

This calls the real model, so it is not part of the tests. Jarvis runs Python code
without asking, but each task has its own temporary folder.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage

FOLDER = Path(__file__).resolve().parent
RESULTS = FOLDER / "coding_results.json"
TEST_FILE = "test_task.py"


def load_tasks() -> list[dict[str, Any]]:
    return tomllib.loads((FOLDER / "coding_tasks.toml").read_text(encoding="utf-8"))["task"]


def _filler(match: re.Match[str]) -> str:
    return "\n".join(
        f"def rule_{match.start()}_{i}(order):\n    return order['amount'] + {i}\n\n" for i in range(int(match[1]))
    )


def create_project(task: dict[str, Any], folder: Path) -> None:
    for name, content in task["files"].items():
        text = re.sub(r"\{\{filler (\d+)\}\}\n", _filler, content.lstrip("\n"))
        (folder / name).write_text(text, encoding="utf-8", newline="\n")
    if not task.get("hidden"):
        (folder / TEST_FILE).write_text(task["test"].lstrip("\n"), encoding="utf-8", newline="\n")


def is_solved(task: dict[str, Any], folder: Path) -> bool:
    """Run the task's own test, replacing any copy Jarvis may have changed."""
    (folder / TEST_FILE).write_text(task["test"].lstrip("\n"), encoding="utf-8", newline="\n")
    # Python can mistake compiled code for current if a file changed within the same second.
    shutil.rmtree(folder / "__pycache__", ignore_errors=True)
    command = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "--rootdir", ".", TEST_FILE]
    try:
        return subprocess.run(command, cwd=folder, capture_output=True, timeout=60).returncode == 0
    except subprocess.TimeoutExpired:
        return False


class OutOfTokens(RuntimeError):
    """Not retried, so it ends the task."""


class Meter:
    """Sits in front of the provider: counts tokens and keeps within the rate limit."""

    def __init__(self, tokens_per_minute: int) -> None:
        self.limit = tokens_per_minute
        self.recent: list[tuple[float, int]] = []
        # A cautious guess for code, replaced by what each request really used.
        self.tokens_per_character = 1 / 3
        self.start_task(None)

    def start_task(self, provider: Any) -> None:
        self.provider = provider
        self.tokens = self.requests = 0
        self.waited = 0.0
        self.blocked: str | None = None

    async def _measure(self, text: str, call: Any) -> Any:
        from assist_runtime.llm.retry import rejected_tool_call, requested_wait

        estimate = int(len(text) * self.tokens_per_character) + 200
        if self.tokens + estimate > self.limit:
            raise OutOfTokens(f"The task would use more than {self.limit} tokens")
        # No 60 seconds may hold more than the limit, so leave the oldest requests time to expire.
        while True:
            now = time.monotonic()
            self.recent = [(when, tokens) for when, tokens in self.recent if now - when < 61]
            if not self.recent or sum(tokens for _, tokens in self.recent) + estimate <= self.limit:
                break
            pause = self.recent[0][0] + 61.1 - now
            self.waited += pause
            await asyncio.sleep(pause)
        used = estimate
        try:
            reply = await call()
            if isinstance(reply, AIMessage):
                assert reply.usage_metadata is not None
                read, used = reply.usage_metadata["input_tokens"], reply.usage_metadata["total_tokens"]
            else:
                read, used = reply.usage.prompt_tokens, reply.usage.total_tokens
            self.tokens_per_character = read / len(text)
            return reply
        except Exception as exc:
            if getattr(exc, "status_code", None) in {401, 403, 404} or (requested_wait(exc) or 0) > 90:
                self.blocked = str(exc)
            elif not rejected_tool_call(exc):
                used = 0
            raise
        finally:
            self.requests += 1
            self.tokens += used
            self.recent.append((time.monotonic(), used))

    async def chat(self, messages: list[Any], tools: list[Any]) -> Any:
        text = json.dumps(tools) + "".join(f"{m.content}{getattr(m, 'tool_calls', '')}" for m in messages)
        return await self._measure(text, lambda: self.provider.chat(messages, tools))

    async def generate_response(self, prompt: str, **kwargs: Any) -> Any:
        return await self._measure(prompt, lambda: self.provider.generate_response(prompt, **kwargs))


def approve(request: dict[str, Any]) -> bool:
    """Allow edits, and commands that run the tests or a Python file. Not pip."""
    command = str(request["input"].get("command", ""))
    return request["tool"] != "run_command" or bool(
        re.match(r"(pytest|python -m pytest|python -c|python [\w./\-]+\.py)\b", command)
    )


async def run_task(task: dict[str, Any], loop: str, meter: Meter) -> dict[str, Any]:
    from assist_runtime.config.settings import RuntimeSettings
    from assist_runtime.runtime.application import open_chat_runtime

    with tempfile.TemporaryDirectory(prefix="jarvis-eval-", ignore_cleanup_errors=True) as temporary:
        project, data = Path(temporary) / "project", Path(temporary) / "data"
        project.mkdir()
        create_project(task, project)
        os.environ.update(JARVIS_WORKSPACE=str(project), JARVIS_DATA_DIR=str(data), JARVIS_AGENT_LOOP=loop)
        async with open_chat_runtime(RuntimeSettings.from_environment(), approve) as service:
            service.conversation_memory = None
            assert service.llm_client is not None
            meter.start_task(service.llm_client.provider)
            service.llm_client.provider = meter
            started = time.monotonic()
            answer = await service.chat(task["prompt"])
            seconds = time.monotonic() - started - meter.waited
            service.llm_client.provider = meter.provider
        return {
            "solved": is_solved(task, project),
            "model": meter.provider.model,
            "tokens": meter.tokens,
            "requests": meter.requests,
            "seconds": round(seconds, 1),
            "answer": answer,
        }


def summary(results: dict[str, dict[str, Any]]) -> str:
    if not results:
        return "No tasks finished."
    rows = results.values()
    solved = sum(row["solved"] for row in rows)
    return (
        f"Solved {solved} of {len(rows)} ({solved / len(rows):.0%}), on average "
        f"{sum(row['tokens'] for row in rows) / len(rows):,.0f} tokens and "
        f"{sum(row['seconds'] for row in rows) / len(rows):.1f} s per task."
    )


async def main() -> None:
    parser = argparse.ArgumentParser(description="Measure how many small coding tasks Jarvis solves.")
    parser.add_argument("tasks", nargs="*", help="Task ids. Runs every task if left out")
    parser.add_argument("--loop", choices=["tools", "planner"], default="tools")
    parser.add_argument("--tokens", type=int, default=8000, help="Limit per minute, and per task")
    parser.add_argument("--save", action="store_true", help=f"Store the results in {RESULTS.name}")
    parser.add_argument("--missing", action="store_true", help="Run and store only tasks with no stored result")
    args = parser.parse_args()
    stored = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    saved = stored.setdefault(args.loop, {})
    tasks = load_tasks()
    if unknown := set(args.tasks) - {task["id"] for task in tasks}:
        parser.error(f"Unknown tasks: {', '.join(sorted(unknown))}")

    # So Jarvis finds the same Python and pytest as this script.
    os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]
    os.environ.pop("JARVIS_LLM_FALLBACK_PROVIDER", None)
    os.environ.update(JARVIS_LLM_PROVIDER="groq", PYTHONDONTWRITEBYTECODE="1")
    from report import write_report

    logging.disable()
    meter = Meter(args.tokens)
    results: dict[str, dict[str, Any]] = {}
    for task in tasks:
        if (args.tasks and task["id"] not in args.tasks) or (args.missing and task["id"] in saved):
            continue
        result = await run_task(task, args.loop, meter)
        if meter.blocked:
            print(f"Stopped at {task['id']}: {meter.blocked}")
            break
        results[task["id"]] = result
        mark = "solved" if result["solved"] else "FAILED"
        print(f"{mark}  {task['id']:20} {result['requests']:3} requests {result['tokens']:6,} tokens", flush=True)
        if not result["solved"]:
            print("        " + " ".join(result["answer"].split())[:300], flush=True)
        if args.save or args.missing:
            saved[task["id"]] = {k: v for k, v in result.items() if k != "answer"}
            RESULTS.write_text(json.dumps(stored, indent=2) + "\n", encoding="utf-8")
            write_report()
    print(summary(results))
    if args.save or args.missing:
        print(f"Stored so far, {len(saved)} of {len(tasks)} tasks: {summary(saved)}")


if __name__ == "__main__":
    asyncio.run(main())
