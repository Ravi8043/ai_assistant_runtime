from __future__ import annotations

import hashlib
from typing import Any

from assist_runtime.memory.schemas.retrieved_chunk import RetrievedChunk
from assist_runtime.runtime.context import ContextManager


class WorkflowContextBuilder:
    """Build token-bounded evidence context with stable source citations."""

    def __init__(self, max_context_chars: int | None = None, max_context_tokens: int = 3000) -> None:
        self.max_context_tokens = max_context_tokens
        if max_context_chars is not None:
            self.max_context_tokens = min(max_context_tokens, max(100, max_context_chars // 4))
        self._sections: list[tuple[str, str]] = []
        self._chunks: list[RetrievedChunk] = []
        self._manager = ContextManager(self.max_context_tokens)

    def add_section(self, header: str, content: str) -> "WorkflowContextBuilder":
        self._sections.append((header, content))
        return self

    def add_retrieved_chunks(
        self, chunks: list[RetrievedChunk], header: str = "Retrieved Evidence"
    ) -> "WorkflowContextBuilder":
        self._chunks.extend(chunks)
        self._sections.append(("_retrieved_header", header))
        return self

    def build(self) -> str:
        parts: list[str] = []
        used = 0
        seen: set[str] = set()
        header = next((value for key, value in self._sections if key == "_retrieved_header"), "Retrieved Evidence")
        for chunk in self._chunks:
            digest = hashlib.sha256(chunk.text.strip().encode("utf-8")).hexdigest()
            if digest in seen:
                continue
            seen.add(digest)
            metadata: dict[str, Any] = chunk.metadata or {}
            source = str(metadata.get("relative_path") or metadata.get("path") or metadata.get("source") or "unknown source")
            start, end = metadata.get("line_start"), metadata.get("line_end")
            location = f"{source}:{start}-{end}" if start and end else source
            block = f"[{location}]\n{chunk.text.strip()}"
            tokens = ContextManager.count_tokens(block)
            if used + tokens > self.max_context_tokens:
                continue
            parts.append(block)
            used += tokens
        if parts:
            content = f"## {header}\n" + "\n\n".join(parts)
            parts = [content]
            used = ContextManager.count_tokens(content)
        for title, content in self._sections:
            if title == "_retrieved_header" or not content:
                continue
            rendered = f"## {title}\n{content.strip()}"
            tokens = ContextManager.count_tokens(rendered)
            if used + tokens <= self.max_context_tokens:
                parts.append(rendered)
                used += tokens
        return "\n\n".join(parts)
