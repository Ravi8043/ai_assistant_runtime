from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path
from typing import TypedDict
from unittest.mock import AsyncMock

import pytest
import aiosqlite
from langgraph.types import Command


def test_async_sqlite_checkpoint_survives_saver_reopen(tmp_path: Path) -> None:
    pytest.importorskip("langgraph.checkpoint.sqlite.aio")
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    from langgraph.graph import END, START, StateGraph

    class State(TypedDict):
        value: str

    async def write_checkpoint(state: State) -> dict[str, str]:
        return {"value": state["value"]}

    async def scenario() -> None:
        database = tmp_path / "checkpoints.sqlite3"
        graph_builder = StateGraph(State)
        graph_builder.add_node("save", write_checkpoint)
        graph_builder.add_edge(START, "save")
        graph_builder.add_edge("save", END)
        config = {"configurable": {"thread_id": "durable-test"}}

        async with AsyncSqliteSaver.from_conn_string(str(database)) as saver:
            graph = graph_builder.compile(checkpointer=saver)
            await graph.ainvoke({"value": "committed"}, config=config)

        async with AsyncSqliteSaver.from_conn_string(str(database)) as saver:
            graph = graph_builder.compile(checkpointer=saver)
            snapshot = await graph.aget_state(config)
            assert snapshot.values["value"] == "committed"
            assert snapshot.next == ()

    asyncio.run(scenario())


def test_sensitive_tool_approval_resumes_after_sqlite_saver_reopen(tmp_path: Path, monkeypatch) -> None:
    pytest.importorskip("langgraph.checkpoint.sqlite.aio")
    from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    from assist_runtime.graph.builder import build_graph
    from assist_runtime.runtime.context import ExecutionContext
    from assist_runtime.tools.bootstrap import load_tools
    from assist_runtime.tools.executor import ToolExecutor

    monkeypatch.setenv("LANGGRAPH_STRICT_MSGPACK", "true")
    serializer = JsonPlusSerializer(
        allowed_msgpack_modules=[
            ("assist_runtime.graph.state", "PlanStep"),
            ("assist_runtime.graph.state", "ExecutionPlan"),
            ("assist_runtime.runtime.context", "ExecutionContext"),
        ]
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    database = tmp_path / "checkpoints.sqlite3"
    registry = load_tools()
    executor = ToolExecutor(registry, workspace=workspace)

    class FakeLLM:
        def __init__(self, responses: list[str]):
            self.generate = AsyncMock(side_effect=responses)

    async def scenario() -> None:
        plan = json.dumps({
            "requires_tools": True,
            "objective": "Write an approved note",
            "steps": [{
                "step_id": 0, "task": "Write the note", "tool_suggested": "write_file",
                "tool_input": {"file_path": "note.txt", "content": "durably approved"},
            }],
        })
        reflection = json.dumps({
            "is_objective_met": True, "step_succeeded": True,
            "should_revise_plan": False, "reasoning": "The approved note is present.",
        })
        config = {"configurable": {"thread_id": "restart-approval"}}
        state = {
            "input_text": "Write an approved note",
            "context": ExecutionContext(current_working_directory=workspace),
            "messages": [], "current_plan": None, "current_step_index": 0,
            "selected_tool": None, "tool_input": None, "tool_output": None,
            "tool_output_ref": None, "context_ref": None, "conversation_id": "test",
            "execution_id": "restart-approval", "execution_ledger": [],
            "current_iteration": 0, "max_iterations": 5, "is_complete": False,
            "next_node": None, "error": None, "final_response": None,
        }
        first_llm = FakeLLM([plan])
        async with aiosqlite.connect(str(database)) as connection:
            saver = AsyncSqliteSaver(connection, serde=serializer)
            graph = build_graph(first_llm, executor, registry, checkpointer=saver)
            paused = await graph.ainvoke(state, config=config)
            assert paused.get("__interrupt__")
            assert not (workspace / "note.txt").exists()

        resumed_llm = FakeLLM([reflection, "The approved note is complete."])
        async with aiosqlite.connect(str(database)) as connection:
            saver = AsyncSqliteSaver(connection, serde=serializer)
            graph = build_graph(resumed_llm, executor, registry, checkpointer=saver)
            resumed = await graph.ainvoke(Command(resume=True), config=config)
            assert resumed["is_complete"] is True
            assert (workspace / "note.txt").read_text(encoding="utf-8") == "durably approved"

    asyncio.run(scenario())


def test_application_runtime_opens_separate_history_and_checkpoint_databases(tmp_path, monkeypatch):
    from assist_runtime.config.settings import RuntimeSettings
    from assist_runtime.runtime import application

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    data_dir = tmp_path / "jarvis-data"
    monkeypatch.setenv("JARVIS_DATA_DIR", str(data_dir))
    monkeypatch.setenv("JARVIS_WORKSPACE", str(workspace))

    class FakeLLM:
        def __init__(self, settings):
            self.settings = settings

        async def aclose(self):
            pass

    monkeypatch.setattr(application, "UnifiedLLMClient", FakeLLM)
    settings = RuntimeSettings(workspace=workspace, data_dir=data_dir)

    async def scenario():
        async with application.open_chat_runtime(settings) as service:
            assert service.checkpoint_store is not None
            await service.graph.aget_state({"configurable": {"thread_id": "store-probe"}})

    asyncio.run(scenario())

    with sqlite3.connect(settings.conversation_db) as database:
        history_tables = {
            row[0] for row in database.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    with sqlite3.connect(settings.checkpoint_db) as database:
        checkpoint_tables = {
            row[0] for row in database.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    assert {"conversations", "messages", "executions"} <= history_tables
    assert {"checkpoints", "writes"} <= checkpoint_tables
    assert not (history_tables & {"checkpoints", "writes"})
    assert not (checkpoint_tables & {"conversations", "messages"})
