"""Incremental repository and conversation-memory indexing services."""

from __future__ import annotations

import asyncio
import builtins
import hashlib
import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from assist_runtime.config.settings import RuntimeSettings, ensure_private_directory, secure_local_file
from assist_runtime.memory.chunkers.recursive_chunker import RecursiveChunker
from assist_runtime.memory.embedders.base import BaseEmbedder
from assist_runtime.memory.loaders.directory_loader import DirectoryLoader
from assist_runtime.memory.retrieval.keyword_index import KeywordIndex
from assist_runtime.memory.retrieval.retriever import Retriever
from assist_runtime.memory.schemas.document import RawDocument
from assist_runtime.memory.vector_store.base import BaseVectorStore

logger = logging.getLogger(__name__)


class SQLiteIndexManifest:
    """Tracks indexed content hashes and chunk IDs for safe incremental updates."""

    def __init__(self, path: str | Path | None = None) -> None:
        if path is None:
            path = RuntimeSettings.from_environment().index_dir / "manifest.sqlite3"
        self.path = Path(path).expanduser().resolve()
        ensure_private_directory(self.path.parent)
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS indexed_files(
                namespace TEXT NOT NULL, path TEXT NOT NULL, content_hash TEXT NOT NULL,
                chunk_ids TEXT NOT NULL, indexed_at TEXT NOT NULL,
                semantic_hash TEXT NOT NULL DEFAULT '',
                PRIMARY KEY(namespace,path)
            )""")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(indexed_files)")}
            if "semantic_hash" not in columns:
                db.execute("ALTER TABLE indexed_files ADD COLUMN semantic_hash TEXT NOT NULL DEFAULT ''")
        secure_local_file(self.path)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=10000")
        return connection

    def get(self, namespace: str, path: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM indexed_files WHERE namespace=? AND path=?", (namespace, path)).fetchone()
        if not row:
            return None
        result = dict(row)
        result["chunk_ids"] = json.loads(result["chunk_ids"])
        return result

    def list(self, namespace: str) -> dict[str, list[str]]:
        with self._connect() as db:
            rows = db.execute("SELECT path,chunk_ids FROM indexed_files WHERE namespace=?", (namespace,)).fetchall()
        return {row["path"]: json.loads(row["chunk_ids"]) for row in rows}

    def set(
        self, namespace: str, path: str, content_hash: str,
        chunk_ids: builtins.list[str], semantic_hash: str = "",
    ) -> None:
        with self._connect() as db:
            db.execute(
                """INSERT INTO indexed_files(namespace,path,content_hash,chunk_ids,indexed_at,semantic_hash)
                   VALUES(?,?,?,?,?,?) ON CONFLICT(namespace,path) DO UPDATE SET
                   content_hash=excluded.content_hash,chunk_ids=excluded.chunk_ids,
                   indexed_at=excluded.indexed_at,semantic_hash=excluded.semantic_hash""",
                (namespace, path, content_hash, json.dumps(chunk_ids),
                 datetime.now(timezone.utc).isoformat(), semantic_hash),
            )

    def delete(self, namespace: str, path: str) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM indexed_files WHERE namespace=? AND path=?", (namespace, path))


class RepositoryIndexer:
    def __init__(
        self,
        embedder: BaseEmbedder | None,
        vector_store: BaseVectorStore | None,
        keyword_index: KeywordIndex,
        manifest: SQLiteIndexManifest | None = None,
        chunker: RecursiveChunker | None = None,
    ) -> None:
        self.embedder = embedder
        self.vector_store = vector_store
        self.keyword_index = keyword_index
        self.manifest = manifest or SQLiteIndexManifest()
        self.chunker = chunker or RecursiveChunker(chunk_size=1200, chunk_overlap=120)

    async def index_repository(self, repository_path: str | Path) -> dict[str, Any]:
        return await asyncio.to_thread(self._index_sync, Path(repository_path).expanduser().resolve())

    def _index_sync(self, root: Path) -> dict[str, Any]:
        if not root.is_dir():
            raise ValueError(f"Repository path is not a directory: {root}")
        namespace = "repo_" + hashlib.sha256(str(root).encode()).hexdigest()[:20]
        previous = self.manifest.list(namespace)
        seen: set[str] = set()
        indexed = skipped = deleted = semantic_failures = 0

        for document in DirectoryLoader().iter_load(str(root)):
            path = str(document.metadata.get("relative_path") or document.metadata.get("path"))
            content_hash = str(document.metadata.get("content_hash") or hashlib.sha256(document.content.encode()).hexdigest())
            seen.add(path)
            old = self.manifest.get(namespace, path)
            if old and old["content_hash"] == content_hash and (
                old.get("semantic_hash") == content_hash or self.embedder is None or self.vector_store is None
            ):
                skipped += 1
                continue

            chunks = self.chunker.chunk([document])
            # Keep lexical search useful even when the local embedding model is
            # unavailable or an external provider is temporarily down.
            self.keyword_index.upsert(chunks, namespace)
            semantic_hash = content_hash if self.embedder is None or self.vector_store is None else ""
            if chunks and self.embedder is not None and self.vector_store is not None:
                try:
                    vectors: list[list[float]] = []
                    for start in range(0, len(chunks), 64):
                        vectors.extend(self.embedder.embed_many([chunk.text for chunk in chunks[start : start + 64]]))
                    self.vector_store.upsert(chunks, vectors)
                    semantic_hash = content_hash
                except Exception:
                    semantic_failures += 1
                    logger.exception("Semantic indexing failed for %s; lexical index is available", path)
            new_ids = [chunk.id for chunk in chunks]
            if old:
                obsolete = [chunk_id for chunk_id in old["chunk_ids"] if chunk_id not in set(new_ids)]
                if self.vector_store is not None:
                    self.vector_store.delete(obsolete)
                self.keyword_index.delete(obsolete, namespace)
            self.manifest.set(namespace, path, content_hash, new_ids, semantic_hash)
            indexed += 1

        for path, old_ids in previous.items():
            if path not in seen:
                if self.vector_store is not None:
                    self.vector_store.delete(old_ids)
                self.keyword_index.delete(old_ids, namespace)
                self.manifest.delete(namespace, path)
                deleted += 1
        return {
            "repository": str(root), "namespace": namespace,
            "indexed_files": indexed, "unchanged_files": skipped, "deleted_files": deleted,
            "semantic_failures": semantic_failures,
        }


class ConversationMemoryService:
    """Semantic/keyword memory isolated from repository collections."""

    def __init__(
        self,
        embedder: BaseEmbedder | None,
        vector_store: BaseVectorStore | None,
        keyword_index: KeywordIndex,
        chunker: RecursiveChunker | None = None,
    ) -> None:
        self.embedder = embedder
        self.vector_store = vector_store
        self.keyword_index = keyword_index
        self.chunker = chunker or RecursiveChunker(chunk_size=1200, chunk_overlap=120)

    def index_messages(self, conversation_id: str, messages: list[Any]) -> None:
        namespace = f"conversation_{conversation_id}"
        for message in messages:
            document = RawDocument(
                content=message.content,
                metadata={
                    "source": f"conversation:{conversation_id}",
                    "conversation_id": conversation_id,
                    "message_id": message.id,
                    "role": message.role,
                    "created_at": message.created_at.isoformat(),
                    "language": "text",
                    "content_hash": hashlib.sha256(message.content.encode()).hexdigest(),
                },
            )
            chunks = self.chunker.chunk([document])
            if not chunks:
                continue
            self.keyword_index.upsert(chunks, namespace)
            if self.embedder and self.vector_store:
                try:
                    vectors = self.embedder.embed_many([chunk.text for chunk in chunks])
                    self.vector_store.upsert(chunks, vectors)
                except Exception:
                    logger.exception("Semantic conversation indexing failed; lexical memory remains available")

    def retrieve(self, conversation_id: str, query: str, top_k: int = 5) -> list[Any]:
        namespace = f"conversation_{conversation_id}"
        if self.embedder and self.vector_store:
            try:
                return Retriever(
                    self.embedder, self.vector_store, self.keyword_index, namespace=namespace
                ).retrieve(query, top_k=top_k, filters={"conversation_id": conversation_id})
            except Exception:
                logger.exception("Semantic conversation retrieval failed; falling back to FTS5")
        return self.keyword_index.search(query, namespace, top_k=top_k)

    def delete_conversation(self, conversation_id: str) -> None:
        namespace = f"conversation_{conversation_id}"
        if self.vector_store and hasattr(self.vector_store, "delete_where"):
            self.vector_store.delete_where({"conversation_id": conversation_id})
        self.keyword_index.delete_namespace(namespace)
