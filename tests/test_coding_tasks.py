"""Checks the coding tasks themselves. The model is never called."""

from __future__ import annotations

import asyncio
import importlib.util
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

spec = importlib.util.spec_from_file_location("coding", Path(__file__).parents[1] / "evals" / "coding.py")
assert spec and spec.loader
coding = importlib.util.module_from_spec(spec)
spec.loader.exec_module(coding)


def test_every_task_starts_unsolved(tmp_path):
    tasks = coding.load_tasks()

    def solved(task):
        folder = tmp_path / task["id"]
        folder.mkdir()
        coding.create_project(task, folder)
        return coding.is_solved(task, folder)

    with ThreadPoolExecutor(8) as pool:
        assert [task["id"] for task, done in zip(tasks, pool.map(solved, tasks)) if done] == []
    assert 15 <= len({task["id"] for task in tasks}) == len(tasks) <= 20


def test_meter_waits_for_the_rate_limit_and_stops_expensive_tasks(monkeypatch):
    class Provider:
        async def chat(self, messages, tools):
            return AIMessage("ok", usage_metadata={"input_tokens": 600, "output_tokens": 100, "total_tokens": 700})

    pauses = []

    async def sleep(seconds):
        pauses.append(seconds)
        meter.recent.clear()

    monkeypatch.setattr(coding.asyncio, "sleep", sleep)
    meter = coding.Meter(1000)
    meter.start_task(Provider())
    asyncio.run(meter.chat([AIMessage("x" * 1500)], []))
    assert (meter.tokens, meter.requests, pauses) == (700, 1, [])
    with pytest.raises(coding.OutOfTokens):
        asyncio.run(meter.chat([AIMessage("x" * 1500)], []))

    meter.start_task(Provider())
    asyncio.run(meter.chat([AIMessage("x" * 1500)], []))
    assert len(pauses) == 1 and 60 < pauses[0] < 62


def test_only_tests_and_python_files_run_without_asking():
    def allowed(command):
        return coding.approve({"tool": "run_command", "input": {"command": command}})

    assert all(map(allowed, ["pytest -q", "python -m pytest", "python app.py", 'python -c "print(1)"']))
    assert not any(map(allowed, ["pip install x", "python -m pip install x", "git push", "pytester"]))


def test_results_page_matches_the_stored_results(monkeypatch):
    monkeypatch.syspath_prepend(str(coding.FOLDER))
    import report

    stored = json.loads(coding.RESULTS.read_text(encoding="utf-8"))
    # If this fails, run: python evals/report.py
    assert report.REPORT.read_text(encoding="utf-8") == report.build_report(coding.load_tasks(), stored)
