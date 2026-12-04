"""Chat service coordinating durable history and isolated graph executions."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any
from uuid import uuid4

from langchain_core.messages import AIMessage
from langgraph.types import Command

from assist_runtime.config.settings import RuntimeSettings
from assist_runtime.graph.registry import get_compiled_graph
from assist_runtime.runtime.cache import RuntimeCache
from assist_runtime.runtime.context import ContextManager, ExecutionContext
from assist_runtime.services.conversation_store import ConversationStore, SQLiteConversationStore

logger = logging.getLogger(__name__)


def _format_messages(messages: list[Any]) -> str:
    return "\n".join(f"{item.role}: {item.content}" for item in messages)


def _execution_config(execution_id: str, max_iterations: int) -> dict[str, Any]:
    return {
        "configurable": {"thread_id": execution_id},
        "recursion_limit": max(25, max_iterations * 5 + 10),
    }


class ChatService:
    """Persistent conversations with per-turn LangGraph checkpoint threads."""

    def __init__(
        self,
        graph: Any | None = None,
        conversation_store: ConversationStore | None = None,
        settings: RuntimeSettings | None = None,
        approval_callback: Callable[[dict[str, Any]], Any] | None = None,
        llm_client: Any | None = None,
        conversation_memory: Any | None = None,
        checkpoint_store: Any | None = None,
    ) -> None:
        self.settings = settings or RuntimeSettings.from_environment()
        self.conversation_store = conversation_store or SQLiteConversationStore(self.settings.conversation_db)
        # The runtime factory supplies a persistent checkpointer. This in-memory
        # fallback preserves the old constructor for library/test integrations.
        self.graph = graph or get_compiled_graph(max_iterations=self.settings.max_iterations)
        self.approval_callback = approval_callback
        self.llm_client = llm_client
        self.conversation_memory = conversation_memory
        self.checkpoint_store = checkpoint_store
        self.last_conversation_id: str | None = None

    async def _approve(self, payload: dict[str, Any]) -> bool:
        if self.approval_callback is None:
            return False
        result = self.approval_callback(payload)
        if asyncio.iscoroutine(result):
            result = await result
        return bool(result)

    async def _handle_interrupts(self, result: dict[str, Any], execution_id: str) -> dict[str, Any]:
        config = _execution_config(execution_id, self.settings.max_iterations)
        while result.get("__interrupt__"):
            interrupts = result["__interrupt__"]
            payload = getattr(interrupts[0], "value", {}) if interrupts else {}
            approved = await self._approve(payload if isinstance(payload, dict) else {})
            result = await self.graph.ainvoke(Command(resume=approved), config=config)
        return result

    async def chat(self, message: str, conversation_id: str | None = None) -> str:
        if not message or not message.strip():
            raise ValueError("Message cannot be empty")
        if conversation_id is None:
            conversation = await asyncio.to_thread(self.conversation_store.create, "New conversation")
            conversation_id = conversation.id
        elif await asyncio.to_thread(self.conversation_store.get, conversation_id) is None:
            raise KeyError(f"Conversation not found: {conversation_id}")

        self.last_conversation_id = conversation_id
        retrieved_memory = ""
        if self.conversation_memory is not None:
            try:
                chunks = await asyncio.to_thread(
                    self.conversation_memory.retrieve, conversation_id, message, 5
                )
                retrieved_memory = "\n\n".join(
                    f"[conversation {conversation_id} | {item.metadata.get('created_at', 'prior')}]\n{item.text}"
                    for item in chunks
                )
            except Exception:
                logger.exception("Conversation memory retrieval failed")
        await asyncio.to_thread(self.conversation_store.append, conversation_id, "user", message)
        history = await asyncio.to_thread(
            self.conversation_store.messages, conversation_id, self.settings.summary_after_messages
        )
        conversation = await asyncio.to_thread(self.conversation_store.get, conversation_id)
        prior = history[:-1] if history and history[-1].role == "user" and history[-1].content == message else history
        memory_payload = {
            "summary": conversation.summary if conversation else "",
            "recent_history": _format_messages(prior[-8:]),
            "retrieved_memory": retrieved_memory,
            "repository_context": "",
        }
        context_ref = RuntimeCache.save_json(memory_payload, prefix="chat_context")
        execution_id = str(uuid4())
        await asyncio.to_thread(
            self.conversation_store.start_execution, conversation_id, message, execution_id
        )
        state = {
            "input_text": message,
            "context": ExecutionContext(current_working_directory=self.settings.workspace),
            "messages": [],
            "current_plan": None,
            "current_step_index": 0,
            "selected_tool": None,
            "tool_input": None,
            "tool_output": None,
            "tool_output_ref": None,
            "context_ref": context_ref,
            "conversation_id": conversation_id,
            "execution_id": execution_id,
            "execution_ledger": [],
            "current_iteration": 0,
            "max_iterations": self.settings.max_iterations,
            "is_complete": False,
            "next_node": None,
            "error": None,
            "final_response": None,
        }
        config = _execution_config(execution_id, self.settings.max_iterations)

        try:
            result = await self.graph.ainvoke(state, config=config)
            result = await self._handle_interrupts(result, execution_id)
            response = str(result.get("final_response") or "No response generated.")
            status = "failed" if result.get("error") else "completed"
            await asyncio.to_thread(self.conversation_store.update_execution, execution_id, status)
            await asyncio.to_thread(
                self.conversation_store.append,
                conversation_id,
                "assistant",
                response,
                {"execution_id": execution_id, "status": status},
            )
            await self._index_recent_messages(conversation_id)
            await self._refresh_summary(conversation_id)
            await self._delete_execution_checkpoint(execution_id)
            return response
        except asyncio.CancelledError:
            await asyncio.to_thread(self.conversation_store.update_execution, execution_id, "interrupted")
            raise
        except Exception as exc:
            logger.exception("Chat execution failed | execution_id=%s", execution_id)
            await asyncio.to_thread(self.conversation_store.update_execution, execution_id, "failed")
            response = f"Jarvis could not complete this request ({type(exc).__name__}). The execution is recorded for diagnosis."
            await asyncio.to_thread(
                self.conversation_store.append, conversation_id, "assistant", response,
                {"execution_id": execution_id, "status": "failed"},
            )
            return response

    async def _refresh_summary(self, conversation_id: str) -> None:
        conversation = await asyncio.to_thread(self.conversation_store.get, conversation_id)
        if not conversation or conversation.message_count < self.settings.summary_after_messages:
            return
        # Summarize on deterministic message-count boundaries; do not add an LLM
        # call to every turn.
        if conversation.message_count % self.settings.summary_after_messages != 0:
            return
        messages = await asyncio.to_thread(
            self.conversation_store.messages, conversation_id, self.settings.summary_after_messages
        )
        prompt = """Update the conversation memory summary. Preserve user preferences, decisions,
open tasks, important facts, constraints, errors and references. Remove duplicate detail.
Do not invent facts. Return a compact plain-text summary.

Existing summary:
{summary}

New messages:
{messages}
""".format(
            summary=conversation.summary or "(none)",
            messages=ContextManager(self.settings.context_budget_tokens).build_memory_update_prompt(
                conversation.summary, _format_messages(messages)
            ),
        )
        try:
            if self.llm_client is None:
                return
            summary = await self.llm_client.generate(prompt)
            if summary.strip():
                await asyncio.to_thread(self.conversation_store.update_summary, conversation_id, summary.strip())
        except Exception:
            # Summary failure cannot invalidate an already-completed turn.
            logger.exception("Conversation summary update failed | conversation_id=%s", conversation_id)

    async def resume_pending(self, conversation_id: str) -> list[str]:
        pending = await asyncio.to_thread(self.conversation_store.executions, conversation_id, True)
        responses: list[str] = []
        for execution in pending:
            execution_id = execution["id"]
            config = _execution_config(execution_id, self.settings.max_iterations)
            try:
                snapshot = await self.graph.aget_state(config)
                interrupts = []
                for task in getattr(snapshot, "tasks", ()):
                    interrupts.extend(getattr(task, "interrupts", ()) or ())
                if interrupts:
                    payload = getattr(interrupts[0], "value", {})
                    approved = await self._approve(payload if isinstance(payload, dict) else {})
                    result = await self.graph.ainvoke(Command(resume=approved), config=config)
                elif {"tool_executor", "run_tool"} & set(getattr(snapshot, "next", ()) or ()):
                    # The last durable checkpoint is before an external side
                    # effect. Its outcome cannot be known, so never replay it.
                    response = (
                        "This execution stopped while a tool was running. Its side effect may have occurred, "
                        "so Jarvis did not replay it. Inspect the workspace, then send a new request to continue."
                    )
                    await asyncio.to_thread(self.conversation_store.update_execution, execution_id, "failed")
                    await asyncio.to_thread(
                        self.conversation_store.append, conversation_id, "assistant", response,
                        {"execution_id": execution_id, "recovery": "uncertain_side_effect_not_replayed"},
                    )
                    responses.append(response)
                    continue
                elif getattr(snapshot, "next", ()):
                    # LangGraph checkpoints each completed node. Continuing
                    # from this snapshot cannot replay the preceding tool.
                    result = await self.graph.ainvoke(None, config=config)
                else:
                    state = getattr(snapshot, "values", {}) or {}
                    response = str(state.get("final_response") or "Execution ended without a recoverable checkpoint.")
                    await asyncio.to_thread(self.conversation_store.update_execution, execution_id, "failed")
                    await asyncio.to_thread(
                        self.conversation_store.append, conversation_id, "assistant", response,
                        {"execution_id": execution_id, "recovery": "checkpoint_unavailable"},
                    )
                    responses.append(response)
                    continue
                result = await self._handle_interrupts(result, execution_id)
                response = str(result.get("final_response") or "Execution resumed without a final response.")
                await asyncio.to_thread(
                    self.conversation_store.update_execution,
                    execution_id,
                    "failed" if result.get("error") else "completed",
                )
                await asyncio.to_thread(
                    self.conversation_store.append, conversation_id, "assistant", response,
                    {"execution_id": execution_id, "resumed": True},
                )
                await self._index_recent_messages(conversation_id)
                await self._delete_execution_checkpoint(execution_id)
                responses.append(response)
            except Exception as exc:
                logger.exception("Could not resume execution %s", execution_id)
                await asyncio.to_thread(self.conversation_store.update_execution, execution_id, "failed")
                responses.append(f"Could not resume execution {execution_id}: {exc}")
        return responses

    async def _delete_execution_checkpoint(self, execution_id: str) -> None:
        if self.checkpoint_store is None:
            return
        try:
            await self.checkpoint_store.adelete_thread(execution_id)
        except Exception:
            logger.exception("Completed checkpoint cleanup failed | execution_id=%s", execution_id)

    async def delete_conversation(self, conversation_id: str) -> bool:
        executions = await asyncio.to_thread(self.conversation_store.executions, conversation_id, False)
        deleted = await asyncio.to_thread(self.conversation_store.delete, conversation_id)
        if not deleted:
            return False
        if self.checkpoint_store is not None:
            for execution in executions:
                try:
                    await self.checkpoint_store.adelete_thread(execution["id"])
                except Exception:
                    logger.exception("Checkpoint cleanup failed for execution %s", execution["id"])
        if self.conversation_memory is not None:
            await asyncio.to_thread(self.conversation_memory.delete_conversation, conversation_id)
        return True

    async def _index_recent_messages(self, conversation_id: str) -> None:
        if self.conversation_memory is None:
            return
        messages = await asyncio.to_thread(self.conversation_store.messages, conversation_id, 2)
        try:
            await asyncio.to_thread(self.conversation_memory.index_messages, conversation_id, messages)
        except Exception:
            # Semantic indexing is recoverable and never invalidates a response.
            logger.exception("Conversation memory indexing failed")
