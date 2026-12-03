from typing import Any
import time
import asyncio
from assist_runtime.config.settings import RuntimeSettings
from assist_runtime.memory.retrieval.context_builder import WorkflowContextBuilder
from assist_runtime.memory.schemas.retrieved_chunk import RetrievedChunk
from assist_runtime.workflows.artifacts import ArtifactWriter
from assist_runtime.runtime.prompt_builder import PromptBuilder
from assist_runtime.runtime.tracer import WorkflowTracer
from assist_runtime.runtime.cache import RuntimeCache

async def retrieve(state: dict[str, Any]) -> dict[str, Any]:
    metadata = state.get("metadata", {})
    retriever = metadata.get("retriever")
    goal = state.get("goal", "")
    workflow_id = state.get("workflow_id", "unknown")
    
    start_time = time.time()
    WorkflowTracer.on_node_start(workflow_id, "retrieve")
    if retriever and goal:
        try:
            chunks = await asyncio.to_thread(retriever.retrieve, goal, top_k=8)
            # Store in cache instead of state bloat
            ref_id = RuntimeCache.save_json(chunks, prefix="retrieved_chunks")
            state.setdefault("metadata", {})["retrieved_chunks_ref"] = ref_id
        except Exception as e:
            WorkflowTracer._log_event("retrieval_error", {"workflow_id": workflow_id, "error": str(e)})
            state.setdefault("metadata", {})["retrieved_chunks_ref"] = None
    else:
        state.setdefault("metadata", {})["retrieved_chunks_ref"] = None
        
    duration = (time.time() - start_time) * 1000
    WorkflowTracer.on_node_complete(workflow_id, "retrieve", duration)
    return state

async def answer(state: dict[str, Any]) -> dict[str, Any]:
    metadata = state.get("metadata", {})
    llm_client = metadata.get("llm_client")
    chunks_ref = metadata.get("retrieved_chunks_ref")
    raw_chunks = RuntimeCache.load_json(chunks_ref) if chunks_ref else []
    chunks = [RetrievedChunk.model_validate(item) for item in (raw_chunks or [])]
    goal = state.get("goal", "")
    workflow_id = state.get("workflow_id", "unknown")
    WorkflowTracer.on_node_start(workflow_id, "answer")
    
    if not llm_client:
        raise ValueError("llm_client missing in state metadata")

    if not chunks:
        answer_text = (
            "I couldn't find sufficiently relevant indexed repository evidence to answer this. "
            "Run `jarvis index <repository>` and ask again, or point me to the relevant file."
        )
        state.setdefault("step_outputs", {})["answer"] = answer_text
        WorkflowTracer.on_node_complete(workflow_id, "answer", 0)
        return state
        
    cb = WorkflowContextBuilder(max_context_tokens=RuntimeSettings.from_environment().context_budget_tokens // 2)
    cb.add_retrieved_chunks(chunks)
    context_str = cb.build()
    
    prompt = PromptBuilder.build_repo_qa_prompt(context=context_str, question=goal)
    
    start_time = time.time()
    answer_text = await llm_client.generate(prompt)
    duration_ms = (time.time() - start_time) * 1000
    
    WorkflowTracer.on_llm_call(workflow_id, duration_ms=duration_ms)
    WorkflowTracer.on_node_complete(workflow_id, "answer", duration_ms)
    
    state.setdefault("step_outputs", {})["answer"] = answer_text
    return state

async def write_artifact(state: dict[str, Any]) -> dict[str, Any]:
    answer_text = state.get("step_outputs", {}).get("answer", "No answer generated.")
    workflow_id = state.get("workflow_id", "unknown")
    
    start_time = time.time()
    WorkflowTracer.on_node_start(workflow_id, "write_artifact")
    
    writer = ArtifactWriter()
    artifact = writer.write_markdown(
        name="repo_qa",
        content=answer_text,
        workflow_id=workflow_id
    )
    
    artifacts = state.get("artifacts", [])
    artifacts.append(artifact.path)
    state["artifacts"] = artifacts
    
    duration = (time.time() - start_time) * 1000
    WorkflowTracer.on_node_complete(workflow_id, "write_artifact", duration)
    return state
