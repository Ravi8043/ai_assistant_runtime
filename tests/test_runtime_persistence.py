from __future__ import annotations

import json
import os
from datetime import datetime, timezone

import pytest

from assist_runtime.runtime.cache import RuntimeCache
from assist_runtime.runtime.tracer import WorkflowTracer
from assist_runtime.workflows.artifacts import ArtifactWriter


def test_cache_uses_safe_stable_references_and_json_serialization():
    ref = RuntimeCache.save_json({"created": datetime.now(timezone.utc), "payload": [1, "two"]})
    assert RuntimeCache.load_json(ref)["payload"] == [1, "two"]
    assert RuntimeCache.load_pickle(ref)["payload"] == [1, "two"]
    assert RuntimeCache.put_json("stable_reference_123", {"ok": True}) == "stable_reference_123"
    assert RuntimeCache.load_json("stable_reference_123") == {"ok": True}
    with pytest.raises(ValueError):
        RuntimeCache.load_json("../outside")


def test_workflow_traces_redact_secrets_and_serialize_live_objects():
    class LiveClient:
        pass

    WorkflowTracer.on_workflow_start(
        "test", "run-123", {"llm_client": LiveClient(), "api_key": "do-not-log"}
    )
    trace_path = WorkflowTracer._path()
    event = json.loads(trace_path.read_text(encoding="utf-8").splitlines()[-1])
    assert event["workflow_id"] == "run-123"
    assert event["metadata"]["llm_client"] == "<LiveClient>"
    assert event["metadata"]["api_key"] == "[REDACTED]"
    assert "do-not-log" not in trace_path.read_text(encoding="utf-8")


def test_artifacts_are_workspace_scoped_and_collision_safe(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_WORKSPACE", str(tmp_path))
    writer = ArtifactWriter()
    first = writer.write_markdown("../../report", "first", "same-run")
    second = writer.write_markdown("report", "second", "same-run")
    assert first.path != second.path
    assert first.name == "report"
    assert os.path.commonpath([first.path, str(tmp_path)]) == str(tmp_path)
    from pathlib import Path

    assert Path(first.path).read_text(encoding="utf-8") == "first"
    with pytest.raises(PermissionError):
        ArtifactWriter(tmp_path.parent / "outside-artifacts")
