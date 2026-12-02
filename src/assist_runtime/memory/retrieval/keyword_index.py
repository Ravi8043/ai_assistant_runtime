"""SQLite FTS5 lexical index for scoped hybrid retrieval."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from assist_runtime.memory.schemas.chunk import DocumentChunk
from assist_runtime.memory.schemas.retrieved_chunk import RetrievedChunk
from assist_runtime.config.settings import ensure_private_directory, secure_local_file


class KeywordIndex:
    STOP_WORDS = {
        "a", "an", "and", "are", "as", "at", "be", "by", "does", "for",
        "from", "how", "i", "in", "is", "it", "me", "of", "on", "or",
        "the", "to", "was", "we", "what", "when", "where", "which", "who",
        "why", "with", "you",
    }

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser().resolve()
        ensure_private_directory(self.path.parent)
        with self._connect() as db:
            db.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS keyword_fts USING fts5(
                id UNINDEXED, namespace UNINDEXED, text, metadata UNINDEXED,
                tokenize='unicode61 remove_diacritics 2'
            )""")
        secure_local_file(self.path)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=10000")
        return connection

    def upsert(self, chunks: list[DocumentChunk], namespace: str) -> None:
        with self._connect() as db:
            for chunk in chunks:
                metadata = {**chunk.metadata, "namespace": namespace}
                db.execute("DELETE FROM keyword_fts WHERE id=? AND namespace=?", (chunk.id, namespace))
                db.execute(
                    "INSERT INTO keyword_fts(id,namespace,text,metadata) VALUES(?,?,?,?)",
                    (chunk.id, namespace, chunk.text, json.dumps(metadata, ensure_ascii=False, default=str)),
                )

    def delete(self, ids: list[str], namespace: str) -> None:
        if not ids:
            return
        marks = ",".join("?" for _ in ids)
        with self._connect() as db:
            db.execute(f"DELETE FROM keyword_fts WHERE namespace=? AND id IN ({marks})", [namespace, *ids])

    def delete_source(self, source: str, namespace: str) -> None:
        with self._connect() as db:
            rows = db.execute("SELECT rowid,metadata FROM keyword_fts WHERE namespace=?", (namespace,)).fetchall()
            rowids = [row["rowid"] for row in rows if json.loads(row["metadata"]).get("source") == source]
            if rowids:
                marks = ",".join("?" for _ in rowids)
                db.execute(f"DELETE FROM keyword_fts WHERE rowid IN ({marks})", rowids)

    def delete_namespace(self, namespace: str) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM keyword_fts WHERE namespace=?", (namespace,))

    def search(
        self, query: str, namespace: str, top_k: int = 10,
        filters: dict[str, Any] | None = None,
    ) -> list[RetrievedChunk]:
        terms = [
            term for term in re.findall(r"[\w./:-]+", query, flags=re.UNICODE)[:24]
            if len(term) > 1 and term.casefold() not in self.STOP_WORDS
        ]
        if not terms:
            return []
        match = " OR ".join('"' + term.replace('"', '""') + '"' for term in terms)
        try:
            with self._connect() as db:
                rows = db.execute(
                    "SELECT id,text,metadata,bm25(keyword_fts) AS rank FROM keyword_fts WHERE keyword_fts MATCH ? AND namespace=? ORDER BY rank LIMIT ?",
                    (match, namespace, max(1, min(top_k * 4, 100))),
                ).fetchall()
        except sqlite3.OperationalError:
            # Some strings (e.g. only punctuation) are not valid FTS queries.
            return []
        found: list[RetrievedChunk] = []
        query_terms = {term.casefold().strip("./:-") for term in terms}
        for position, row in enumerate(rows, 1):
            metadata = json.loads(row["metadata"])
            if filters and any(metadata.get(key) != value for key, value in filters.items()):
                continue
            document_terms = {
                term.casefold().strip("./:-")
                for term in re.findall(r"[\w./:-]+", row["text"], flags=re.UNICODE)
            }
            coverage = len(query_terms & document_terms) / max(1, min(len(query_terms), 5))
            if coverage <= 0:
                continue
            found.append(RetrievedChunk(
                id=row["id"], text=row["text"],
                score=max(0.0, min(1.0, 0.5 * coverage + 0.5 / position)),
                metadata=metadata,
            ))
            if len(found) >= top_k:
                break
        return found
