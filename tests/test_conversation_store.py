from __future__ import annotations

import sqlite3
import asyncio

from assist_runtime.services.conversation_store import SQLiteConversationStore
from assist_runtime.config.settings import RuntimeSettings
from assist_runtime.runtime.cache import RuntimeCache
from assist_runtime.services.chat_service import ChatService


def test_conversations_survive_reopen_and_keep_checkpoint_data_separate(tmp_path):
    history_path = tmp_path / "conversations.sqlite3"
    checkpoint_path = tmp_path / "checkpoints.sqlite3"
    store = SQLiteConversationStore(history_path)
    conversation = store.create()
    first = store.append(conversation.id, "user", "Remember the deployment target is staging.")
    store.append(conversation.id, "assistant", "I will use staging.")
    store.update_summary(conversation.id, "Deployment target: staging.")
    execution_id = store.start_execution(conversation.id, first.content)
    store.update_execution(execution_id, "interrupted")

    # A second service/store instance sees the same history and recovery data.
    restored = SQLiteConversationStore(history_path)
    restored_conversation = restored.get(conversation.id)
    assert restored_conversation is not None
    assert restored_conversation.message_count == 2
    assert restored_conversation.summary == "Deployment target: staging."
    assert restored.messages(conversation.id, limit=1)[0].role == "assistant"
    assert restored.executions(conversation.id, pending_only=True)[0]["id"] == execution_id
    assert restored.list()[0].id == conversation.id

    # The history database owns messages; checkpoint tables stay in another DB.
    sqlite3.connect(checkpoint_path).close()
    with sqlite3.connect(history_path) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "messages" in tables and "conversations" in tables
    assert not any("checkpoint" in name or "writes" in name for name in tables)
    assert history_path != checkpoint_path

    assert restored.delete(conversation.id)
    assert restored.get(conversation.id) is None
    assert restored.executions(conversation.id) == []


def test_schema_migrates_from_v1(tmp_path):
    database = tmp_path / "old.sqlite3"
    with sqlite3.connect(database) as db:
        db.executescript(
            """
            CREATE TABLE conversations (
                id TEXT PRIMARY KEY, title TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE messages (
                id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL, metadata_json TEXT NOT NULL DEFAULT '{}'
            );
            PRAGMA user_version=1;
            """
        )
    store = SQLiteConversationStore(database)
    with sqlite3.connect(database) as db:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        execution_table = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='executions'"
        ).fetchone()
    assert version == 2
    assert execution_table is not None
    assert store.list() == []


def test_chat_service_reuses_persistent_history_across_instances(tmp_path):
    settings = RuntimeSettings(workspace=tmp_path, data_dir=tmp_path / "jarvis-data")
    store_path = settings.conversation_db

    class FakeGraph:
        def __init__(self):
            self.contexts = []

        async def ainvoke(self, state, config):
            self.contexts.append(RuntimeCache.load_json(state["context_ref"]))
            return {"final_response": "remembered", "error": None}

    async def run():
        graph_one = FakeGraph()
        service_one = ChatService(
            graph=graph_one,
            conversation_store=SQLiteConversationStore(store_path),
            settings=settings,
        )
        first_answer = await service_one.chat("The release target is staging.")
        conversation_id = service_one.last_conversation_id
        assert conversation_id

        graph_two = FakeGraph()
        service_two = ChatService(
            graph=graph_two,
            conversation_store=SQLiteConversationStore(store_path),
            settings=settings,
        )
        await service_two.chat("Where should I deploy?", conversation_id=conversation_id)
        return first_answer, graph_two.contexts[0], conversation_id

    first_answer, resumed_context, conversation_id = asyncio.run(run())
    assert first_answer == "remembered"
    assert "The release target is staging." in resumed_context["recent_history"]
    assert "remembered" in resumed_context["recent_history"]
    assert SQLiteConversationStore(store_path).get(conversation_id).message_count == 4
