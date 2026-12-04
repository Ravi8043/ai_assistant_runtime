"""Lifecycle-managed application resources for the local CLI runtime."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator, Callable
from typing import Any

import aiosqlite

from assist_runtime.config.settings import RuntimeSettings, ensure_private_directory, secure_local_file
from assist_runtime.graph.agent import build_agent_graph
from assist_runtime.graph.builder import build_graph
from assist_runtime.llm.client import UnifiedLLMClient
from assist_runtime.llm.parsing.structured import StructuredOutputParser
from assist_runtime.memory.embedders.factory import create_embedder
from assist_runtime.memory.retrieval.indexing import ConversationMemoryService
from assist_runtime.memory.retrieval.keyword_index import KeywordIndex
from assist_runtime.runtime.cache import RuntimeCache
from assist_runtime.services.chat_service import ChatService
from assist_runtime.services.conversation_store import SQLiteConversationStore
from assist_runtime.tools.bootstrap import load_tools
from assist_runtime.tools.executor import ToolExecutor


@asynccontextmanager
async def open_chat_runtime(
    settings: RuntimeSettings | None = None,
    approval_callback: Callable[[dict[str, Any]], Any] | None = None,
    on_event: Callable[[str, str], None] | None = None,
) -> AsyncIterator[ChatService]:
    """Open the conversation store and async SQLite checkpoint saver once."""
    settings = settings or RuntimeSettings.from_environment()
    ensure_private_directory(settings.data_dir)
    ensure_private_directory(settings.checkpoint_db.parent)
    conversation_store = SQLiteConversationStore(settings.conversation_db)
    RuntimeCache.cleanup()
    keyword_index = KeywordIndex(settings.index_dir / "conversation_fts.sqlite3")
    conversation_vectors = None
    try:
        from assist_runtime.memory.vector_store.chroma import ChromaVectorStore

        conversation_vectors = ChromaVectorStore(
            collection_name="jarvis_conversation_memory",
            persist_directory=settings.index_dir / "chroma",
        )
    except Exception:
        # Keyword memory remains available when optional RAG dependencies are
        # not installed; installing the rag extra enables semantic retrieval.
        conversation_vectors = None
    conversation_memory = ConversationMemoryService(
        create_embedder(settings), conversation_vectors, keyword_index
    )

    # Limit type reconstruction from persisted graph checkpoints to types that
    # are part of this graph's state schema.
    from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    serde = JsonPlusSerializer(
        allowed_msgpack_modules=[
            ("assist_runtime.graph.state", "PlanStep"),
            ("assist_runtime.graph.state", "ExecutionPlan"),
            ("assist_runtime.runtime.context", "ExecutionContext"),
        ]
    )
    os.environ.setdefault("LANGGRAPH_STRICT_MSGPACK", "true")
    llm_client = UnifiedLLMClient(settings=settings)
    llm_client.on_event = on_event
    tool_registry = load_tools()
    tool_executor = ToolExecutor(tool_registry, workspace=settings.workspace)
    async with aiosqlite.connect(str(settings.checkpoint_db)) as connection:
        checkpointer = AsyncSqliteSaver(connection, serde=serde)
        if settings.checkpoint_db.exists():
            secure_local_file(settings.checkpoint_db)
        if settings.agent_loop == "tools":
            graph = build_agent_graph(
                llm_client=llm_client,
                tool_executor=tool_executor,
                tool_registry=tool_registry,
                request_budget_tokens=settings.request_budget_tokens,
                checkpointer=checkpointer,
                on_event=on_event,
            )
        else:
            graph = build_graph(
                llm_client=llm_client,
                tool_executor=tool_executor,
                tool_registry=tool_registry,
                parser=StructuredOutputParser(),
                max_iterations=settings.max_iterations,
                checkpointer=checkpointer,
            )
        service = ChatService(
            graph=graph,
            conversation_store=conversation_store,
            settings=settings,
            approval_callback=approval_callback,
            llm_client=llm_client,
            conversation_memory=conversation_memory,
            checkpoint_store=checkpointer,
        )
        try:
            yield service
        finally:
            await llm_client.aclose()
