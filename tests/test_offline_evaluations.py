from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

from assist_runtime.memory.retrieval.context_builder import WorkflowContextBuilder
from assist_runtime.memory.schemas.retrieved_chunk import RetrievedChunk
from assist_runtime.workflows.repo_qa.nodes import answer


def test_offline_evaluation_set_covers_required_agent_behaviors():
    cases = json.loads((Path(__file__).resolve().parents[1] / "evals" / "offline_cases.json").read_text(encoding="utf-8"))
    assert {case["category"] for case in cases} == {
        "planning", "tool_selection", "failure_recovery", "grounded_rag"
    }
    assert all(case.get("expected") for case in cases)


def test_rag_abstains_when_no_evidence_is_retrieved():
    llm_client = MagicMock()
    llm_client.generate = AsyncMock(return_value="An unsupported guess")
    state = {
        "goal": "What exact database password does this repository use?",
        "workflow_id": "offline-grounded-eval",
        "metadata": {"llm_client": llm_client, "retrieved_chunks_ref": None},
        "step_outputs": {},
    }
    result = asyncio.run(answer(state))
    text = result["step_outputs"]["answer"].lower()
    assert "couldn't find sufficiently relevant" in text
    llm_client.generate.assert_not_awaited()


def test_retrieval_context_includes_file_and_line_citations():
    builder = WorkflowContextBuilder(max_context_tokens=500)
    builder.add_retrieved_chunks([
        RetrievedChunk(
            id="citation",
            text="class RuntimeSettings: ...",
            score=0.9,
            metadata={"relative_path": "src/config.py", "line_start": 10, "line_end": 24},
        )
    ])
    context = builder.build()
    assert "src/config.py:10-24" in context
    assert "class RuntimeSettings" in context
