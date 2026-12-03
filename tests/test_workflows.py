from __future__ import annotations

import asyncio
import json
from pathlib import Path

from assist_runtime.memory.retrieval.indexing import RepositoryIndexer
from assist_runtime.memory.retrieval.keyword_index import KeywordIndex
from assist_runtime.memory.retrieval.retriever import Retriever
from assist_runtime.workflows.repo_analysis.workflow import RepoAnalysisWorkflow
from assist_runtime.workflows.repo_qa.workflow import RepoQAWorkflow
from assist_runtime.workflows.state import WorkflowState


class RecordingLLM:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    async def generate(self, prompt: str, **kwargs) -> str:
        self.prompts.append(prompt)
        return json.dumps({"purpose": "Ships releases", "mandate": "Ships releases", "ports": [8080]})


def _make_repo(tmp_path: Path, monkeypatch) -> Path:
    # Artifacts are written to the workspace; the repository is not the current folder.
    monkeypatch.setenv("JARVIS_WORKSPACE", str(tmp_path))
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "deploy.py").write_text("def deploy():\n    return 'friday release'\n", encoding="utf-8")
    return repo


def test_repo_analysis_sends_source_to_the_model(tmp_path, monkeypatch):
    repo, llm = _make_repo(tmp_path, monkeypatch), RecordingLLM()
    result = asyncio.run(RepoAnalysisWorkflow().run(WorkflowState(
        metadata={"repo_path": str(repo), "llm_client": llm},
    )))
    assert result.success, result.error
    assert "friday release" in llm.prompts[0]
    assert "### pkg" in Path(result.artifacts[0]).read_text(encoding="utf-8")


def test_repo_qa_answers_from_retrieved_evidence(tmp_path, monkeypatch):
    repo, llm = _make_repo(tmp_path, monkeypatch), RecordingLLM()
    index = KeywordIndex(tmp_path / "fts.sqlite3")
    namespace = asyncio.run(RepositoryIndexer(None, None, index).index_repository(repo))["namespace"]
    result = asyncio.run(RepoQAWorkflow().run(WorkflowState(
        goal="When is the friday release?",
        metadata={"llm_client": llm, "retriever": Retriever(None, None, index, namespace=namespace)},
    )))
    assert result.success, result.error
    assert "pkg/deploy.py:1-2" in llm.prompts[0]
