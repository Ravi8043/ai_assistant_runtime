from __future__ import annotations

import asyncio
from pathlib import Path

import aiosqlite
import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from assist_runtime.graph.agent import SHORTENED, _tool_definitions, build_agent_graph
from assist_runtime.runtime.cache import RuntimeCache
from assist_runtime.tools.bootstrap import load_tools
from assist_runtime.tools.executor import ToolExecutor

CONFIG = {"configurable": {"thread_id": "test"}, "recursion_limit": 200}
BUG = "def double(n):\n    return n + 2\n"


class FakeLLM:
    """Replies in order, and records what it was sent."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests: list[list] = []

    async def chat(self, messages, tools):
        self.requests.append(list(messages))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, str):
            return AIMessage(reply)
        calls = reply if isinstance(reply, list) else [reply]
        number = len(self.requests)
        return AIMessage("", tool_calls=[
            {"name": name, "args": args, "id": f"call-{number}-{i}"} for i, (name, args) in enumerate(calls)
        ])

    def last_result(self):
        return [m for m in self.requests[-1] if isinstance(m, ToolMessage)][-1].content


def start_state(request="Fix it", max_iterations=25, context_ref=None):
    return {
        "input_text": request, "messages": [], "context_ref": context_ref, "execution_ledger": [],
        "current_iteration": 0, "max_iterations": max_iterations, "error": None, "final_response": None,
    }


def build(workspace: Path, llm, **kwargs):
    registry = load_tools()
    return build_agent_graph(llm, ToolExecutor(registry, workspace=workspace), registry, **kwargs)


def run(workspace: Path, llm, approve=True, state=None, **kwargs):
    """Run one turn, answering every approval. Returns the result and what was approved."""
    asked = []

    async def scenario():
        graph = build(workspace, llm, **kwargs)
        result = await graph.ainvoke(state or start_state(), config=CONFIG)
        while result.get("__interrupt__"):
            asked.append(result["__interrupt__"][0].value["tool"])
            result = await graph.ainvoke(Command(resume=approve), config=CONFIG)
        return result

    return asyncio.run(scenario()), asked


def test_answers_without_tools_and_remembers_the_conversation(tmp_path):
    ref = RuntimeCache.save_json({"recent_history": "user: The target is staging."}, prefix="chat_context")
    llm = FakeLLM("Staging.")
    result, _ = run(tmp_path, llm, state=start_state("Where do I deploy?", context_ref=ref))
    assert result["final_response"] == "Staging."
    assert result["error"] is None
    assert "The target is staging." in llm.requests[0][1].content
    assert llm.requests[0][-1].content == "Where do I deploy?"


def test_reads_edits_and_tests_a_file(tmp_path):
    (tmp_path / "calc.py").write_text(BUG, encoding="utf-8")
    llm = FakeLLM(
        ("read_file", {"path": "calc.py"}),
        ("edit_file", {"path": "calc.py", "old_text": "n + 2", "new_text": "n * 2"}),
        ("run_command", {"command": 'python -c "import calc; print(calc.double(5))"'}),
        "Fixed.",
    )
    result, asked = run(tmp_path, llm)
    assert result["final_response"] == "Fixed."
    assert asked == ["edit_file", "run_command"]
    assert "2\t    return n + 2" in llm.requests[1][-1].content
    assert "stdout: 10" in llm.last_result()
    assert len(llm.requests) == 4


def test_untested_edits_are_questioned_once(tmp_path):
    (tmp_path / "calc.py").write_text(BUG, encoding="utf-8")
    edit = ("edit_file", {"path": "calc.py", "old_text": "n + 2", "new_text": "n * 2"})
    llm = FakeLLM(edit, "Fixed.", "Fixed, but there are no tests.")
    result, _ = run(tmp_path, llm)
    assert result["final_response"] == "Fixed, but there are no tests."
    assert "have not run anything" in llm.requests[-1][-1].content


def test_declined_command_counts_as_an_attempt_to_test(tmp_path):
    llm = FakeLLM(("run_command", {"command": "pytest"}), "You declined the tests.")
    state = start_state()
    state["execution_ledger"] = [{"tool": "edit_file", "target": "a.py", "status": "completed"}]
    result, asked = run(tmp_path, llm, approve=False, state=state)
    assert result["final_response"] == "You declined the tests."
    assert asked == ["run_command"]
    assert "declined" in llm.last_result()


@pytest.mark.parametrize(("call", "reason"), [
    (("read_file", {"path": "missing.py"}), "does not exist"),
    (("read_file", {"path": "../outside.py"}), "outside"),
    (("read_file", {}), "path: Field required"),
    (("read_file", {"path": "a.py", "from_line": 9}), "accepts: path, line_start, line_end"),
    (("open_browser", {}), "no tool named"),
    (("run_command", {"command": "cd src && pytest"}), "Shell operators"),
    (("run_command", {"command": "pytest", "timeout": 0}), "between 1 and 3600"),
    (("edit_file", {"path": "missing.py", "old_text": "a", "new_text": "b"}), "does not exist"),
])
def test_problems_go_back_to_the_model_without_asking_the_user(tmp_path, call, reason):
    llm = FakeLLM(call, "I could not do that.")
    result, asked = run(tmp_path, llm)
    assert reason in llm.last_result()
    assert result["final_response"] == "I could not do that."
    assert asked == []


def test_malformed_tool_input_goes_back_to_the_model(tmp_path):
    llm = FakeLLM("Recovered.")
    bad = AIMessage("", invalid_tool_calls=[{"name": "read_file", "args": "{path", "id": "1", "error": "bad"}])
    first = llm.chat

    async def chat(messages, tools):
        return bad if len(messages) == 2 else await first(messages, tools)

    llm.chat = chat
    assert run(tmp_path, llm)[0]["final_response"] == "Recovered."
    assert "not valid JSON" in llm.last_result()


def test_several_calls_each_run_once(tmp_path):
    writes = [("write_file", {"file_path": f"{n}.txt", "content": str(n)}) for n in range(3)]
    llm = FakeLLM(writes, "Written.", "Written.")
    result, asked = run(tmp_path, llm)
    assert asked == ["write_file"] * 3
    assert sorted(p.name for p in tmp_path.glob("*.txt")) == ["0.txt", "1.txt", "2.txt"]
    assert result["current_iteration"] == 3


def test_tool_limit_covers_waiting_calls_and_reports_changes(tmp_path):
    writes = [("write_file", {"file_path": f"{n}.txt", "content": str(n)}) for n in range(4)]
    result, asked = run(tmp_path, FakeLLM(writes), state=start_state(max_iterations=2))
    assert asked == ["write_file"] * 2
    assert "limit of 2 tool calls" in result["final_response"]
    assert "0.txt, 1.txt" in result["final_response"]
    assert "3.txt" not in result["final_response"]


def test_model_failure_is_reported(tmp_path):
    result, _ = run(tmp_path, FakeLLM(RuntimeError("no connection")))
    assert "no connection" in result["final_response"]
    assert result["error"]


def test_long_conversations_stay_within_the_budget(tmp_path):
    (tmp_path / "big.py").write_text("\n".join("value = 12345678" for _ in range(400)), encoding="utf-8")
    read = ("read_file", {"path": "big.py"})
    write = ("write_file", {"file_path": "new.py", "content": "x = 1\n" * 1000})
    llm = FakeLLM(read, read, write, write, read, read, "Done.", "Done.")
    result, _ = run(tmp_path, llm, request_budget_tokens=4000)
    assert result["final_response"] == "Done."

    def size(request):
        return sum(len(str(m.content)) + len(str(getattr(m, "tool_calls", ""))) for m in request)

    assert max(map(size, llm.requests)) < 4000 * 3
    last = llm.requests[-1]
    assert last[1].content == "Fix it"
    assert any(m.content == SHORTENED for request in llm.requests for m in request)
    assert any("write_file new.py: completed" in str(m.content) for m in last)
    # Every remaining tool result still follows the call that asked for it.
    calls = {call["id"] for m in last if isinstance(m, AIMessage) for call in m.tool_calls}
    assert {m.tool_call_id for m in last if isinstance(m, ToolMessage)} == calls


def test_turn_resumes_after_a_restart_without_repeating_tools(tmp_path):
    database = str(tmp_path / "checkpoints.sqlite3")
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    async def scenario():
        async with aiosqlite.connect(database) as connection:
            graph = build(
                workspace, FakeLLM([("list_dir", {}), ("write_file", {"file_path": "a.txt", "content": "a"})]),
                checkpointer=AsyncSqliteSaver(connection),
            )
            assert (await graph.ainvoke(start_state(), config=CONFIG)).get("__interrupt__")
        async with aiosqlite.connect(database) as connection:
            graph = build(workspace, FakeLLM("Done.", "Done."), checkpointer=AsyncSqliteSaver(connection))
            return await graph.ainvoke(Command(resume=True), config=CONFIG)

    result = asyncio.run(scenario())
    assert result["final_response"] == "Done."
    assert (workspace / "a.txt").read_text(encoding="utf-8") == "a"
    assert [entry["tool"] for entry in result["execution_ledger"]] == ["list_dir", "write_file"]


async def _interrupt_then_resume(tmp_path, monkeypatch, first_llm, first_loop="tools", crash=False):
    """Stop a turn part-way, reopen Jarvis, and resume. Returns the response and every tool run."""
    from assist_runtime.config.settings import RuntimeSettings
    from assist_runtime.runtime import application

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    ran, asked, turns = [], [], []

    async def execute(self, name, tool_input, *, approved=False):
        ran.append(name)
        # Cancel from outside, like a real stop. LangGraph treats a cancellation raised in here as a failed step.
        turns[0].cancel()
        await asyncio.sleep(60)

    def approve(payload):
        asked.append(payload["tool"])
        if not crash:
            raise asyncio.CancelledError
        return True

    monkeypatch.setattr(ToolExecutor, "aexecute", execute)
    conversation_id = None
    for loop, llm in ((first_loop, first_llm), ("tools", FakeLLM("Should not be asked."))):
        async def aclose():
            pass

        llm.aclose = aclose
        monkeypatch.setattr(application, "UnifiedLLMClient", lambda settings, llm=llm: llm)
        settings = RuntimeSettings(workspace=workspace, data_dir=tmp_path / "data", agent_loop=loop)
        async with application.open_chat_runtime(settings, approval_callback=approve) as service:
            service.conversation_memory = None
            if conversation_id is None:
                turns.append(asyncio.create_task(service.chat("Run the tests")))
                with pytest.raises(asyncio.CancelledError):
                    await turns[0]
                conversation_id = service.last_conversation_id
            else:
                return await service.resume_pending(conversation_id), ran, asked


def test_tool_that_was_running_is_never_repeated(tmp_path, monkeypatch):
    llm = FakeLLM(("run_command", {"command": "pytest"}))
    responses, ran, asked = asyncio.run(_interrupt_then_resume(tmp_path, monkeypatch, llm, crash=True))
    assert "did not replay it" in responses[0]
    assert ran == asked == ["run_command"]


def test_unfinished_turn_from_the_old_loop_is_closed(tmp_path, monkeypatch):
    class PlannerLLM(FakeLLM):
        async def generate(self, prompt):
            return (
                '{"requires_tools": true, "objective": "Test", "steps": [{"step_id": 0, "task": "Run",'
                ' "tool_suggested": "run_command", "tool_input": {"command": "pytest"}}]}'
            )

    responses, ran, asked = asyncio.run(
        _interrupt_then_resume(tmp_path, monkeypatch, PlannerLLM(), first_loop="planner")
    )
    assert responses == ["Execution ended without a recoverable checkpoint."]
    assert ran == []
    assert asked == ["run_command"]


def test_call_rejected_by_the_provider_goes_back_to_the_model(tmp_path):
    class Rejected(Exception):
        body = {"error": {"code": "tool_use_failed", "message": "path is missing"}}

    llm = FakeLLM(Rejected(), "Done.")
    result, _ = run(tmp_path, llm)
    assert result["final_response"] == "Done."
    assert "path is missing" in llm.requests[1][-1].content

    result, _ = run(tmp_path, FakeLLM(*[Rejected()] * 3), state=start_state(max_iterations=3))
    assert "limit of 3 tool calls" in result["error"]


def test_number_limits_are_not_in_the_tool_definitions():
    definitions = str(_tool_definitions(load_tools()))
    assert "minimum" not in definitions and "maximum" not in definitions


def test_each_tool_is_reported_as_it_runs(tmp_path):
    events = []
    llm = FakeLLM(("read_file", {"path": "a.py"}), ("list_dir", {}), "Done.")
    (tmp_path / "a.py").write_text(BUG, encoding="utf-8")
    run(tmp_path, llm, on_event=lambda kind, text: events.append((kind, text)))
    assert events == [
        ("tool", "read_file a.py"), ("done", "read_file a.py"), ("tool", "list_dir ."), ("done", "list_dir ."),
    ]
