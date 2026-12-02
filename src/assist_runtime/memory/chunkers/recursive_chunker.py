from __future__ import annotations

import hashlib
import logging
import re
from typing import Any

from assist_runtime.memory.chunkers.base import BaseChunker
from assist_runtime.memory.exceptions import MemoryLoadError
from assist_runtime.memory.schemas.chunk import DocumentChunk
from assist_runtime.memory.schemas.document import RawDocument

logger = logging.getLogger(__name__)


class RecursiveChunker(BaseChunker):
    """Structure-aware, deterministic chunker with source line attribution."""

    DECLARATION = re.compile(
        r"^\s*(?:(?:export|default|async|public|private|protected|static)\s+)*(?:function|class|interface|type|enum|const|let|var)\s+\w+",
        re.MULTILINE,
    )
    JAVA_DECLARATION = re.compile(
        r"^\s*(?:(?:public|private|protected|static|abstract|final|synchronized|default|native)\s+)*"
        r"(?:class|interface|enum|record)\s+[A-Za-z_$][\w$]*"
        r"|^\s*(?:(?:public|private|protected|static|abstract|final|synchronized)\s+)*"
        r"[\w$<>?,.\[\]]+\s+[A-Za-z_$][\w$]*\s*\([^;]*\)\s*(?:throws\s+[^\{]+)?\s*\{?",
        re.MULTILINE,
    )

    def __init__(self, chunk_size: int = 1000, chunk_overlap: int = 150) -> None:
        if chunk_size < 100 or chunk_overlap < 0 or chunk_overlap >= chunk_size:
            raise ValueError("Require chunk_size >= 100 and 0 <= chunk_overlap < chunk_size")
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    def _sections(self, document: RawDocument) -> list[tuple[int, str, str | None]]:
        lines = document.content.splitlines()
        if not lines:
            return []
        language = str(document.metadata.get("language", ""))
        if language == "markdown":
            starts = [i for i, line in enumerate(lines) if re.match(r"^#{1,6}\s+", line)]
            if not starts or starts[0] != 0:
                starts.insert(0, 0)
            sections = []
            for n, start in enumerate(starts):
                end = starts[n + 1] if n + 1 < len(starts) else len(lines)
                title = lines[start].lstrip("# ").strip() if lines[start].startswith("#") else None
                sections.append((start + 1, "\n".join(lines[start:end]), title))
            return sections
        symbols = document.metadata.get("symbols")
        if language == "python" and isinstance(symbols, list) and symbols:
            symbols = sorted(
                (s for s in symbols if isinstance(s, dict)),
                key=lambda s: int(s.get("line_start", 1)),
            )
            starts = [max(1, int(s.get("line_start", 1))) for s in symbols]
            sections: list[tuple[int, str, str | None]] = []
            preamble_end = starts[0] - 1
            if preamble_end:
                sections.append((1, "\n".join(lines[:preamble_end]), None))
            for i, symbol in enumerate(symbols):
                start = starts[i]
                end = starts[i + 1] - 1 if i + 1 < len(starts) else len(lines)
                text = "\n".join(lines[start - 1:end])
                sections.append((start, text, str(symbol.get("name", "")) or None))
            return sections
        declaration_pattern = None
        if language in {"javascript", "typescript"}:
            declaration_pattern = self.DECLARATION
        elif language == "java":
            declaration_pattern = self.JAVA_DECLARATION
        elif language == "kotlin":
            declaration_pattern = re.compile(
                r"^\s*(?:(?:public|private|protected|internal|open|abstract|data|sealed|override|suspend)\s+)*"
                r"(?:class|interface|object|fun|typealias)\s+\w+",
                re.MULTILINE,
            )
        elif language == "go":
            declaration_pattern = re.compile(
                r"^\s*func\s+(?:\([^)]*\)\s*)?\w+|^\s*type\s+\w+\s+(?:struct|interface)",
                re.MULTILINE,
            )
        elif language == "rust":
            declaration_pattern = re.compile(
                r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:fn|struct|enum|trait|impl|mod)\s+\w+",
                re.MULTILINE,
            )
        if declaration_pattern is not None:
            starts = [m.start() for m in declaration_pattern.finditer(document.content)]
            if starts:
                sections = []
                if starts[0] > 0:
                    preamble = document.content[:starts[0]].strip()
                    if preamble:
                        sections.append((1, preamble, None))
                for i, offset in enumerate(starts):
                    end = starts[i + 1] if i + 1 < len(starts) else len(document.content)
                    text = document.content[offset:end].strip()
                    if text:
                        line_start = document.content.count("\n", 0, offset) + 1
                        sections.append((line_start, text, None))
                return sections
        return [(1, document.content, None)]

    def _split_section(self, text: str, line_start: int, heading: str | None) -> list[tuple[str, int, int]]:
        lines = text.splitlines()
        result: list[tuple[str, int, int]] = []
        current: list[tuple[int, str]] = []
        length = 0

        def flush() -> None:
            nonlocal current, length
            if not current:
                return
            body = "\n".join(line for _, line in current).strip()
            if body:
                if heading:
                    body = f"{heading}\n{body}"
                result.append((body, current[0][0], current[-1][0]))
            overlap: list[tuple[int, str]] = []
            overlap_len = 0
            for item in reversed(current):
                if overlap_len + len(item[1]) + 1 > self.chunk_overlap:
                    break
                overlap.insert(0, item)
                overlap_len += len(item[1]) + 1
            current = overlap
            length = overlap_len

        for offset, line in enumerate(lines):
            number = line_start + offset
            if len(line) > self.chunk_size:
                flush()
                for pos in range(0, len(line), self.chunk_size - self.chunk_overlap):
                    piece = line[pos : pos + self.chunk_size]
                    result.append((f"{heading}\n{piece}" if heading else piece, number, number))
                current = []
                length = 0
                continue
            addition = len(line) + (1 if current else 0)
            if current and length + addition > self.chunk_size:
                flush()
            current.append((number, line))
            length += len(line) + (1 if len(current) > 1 else 0)
        if current:
            flush()
        return result

    @staticmethod
    def _metadata_dict(document: RawDocument) -> dict[str, Any]:
        return dict(document.metadata or {})

    def chunk(self, documents: list[RawDocument]) -> list[DocumentChunk]:
        if documents is None:
            raise MemoryLoadError("Cannot chunk a null document collection")
        chunks: list[DocumentChunk] = []
        for document in documents:
            if not document.content or not document.content.strip():
                continue
            metadata = self._metadata_dict(document)
            source = str(metadata.get("relative_path") or metadata.get("path") or metadata.get("source") or "unknown")
            content_hash = str(metadata.get("content_hash") or hashlib.sha256(document.content.encode()).hexdigest())
            index = 0
            try:
                for line_start, section, heading in self._sections(document):
                    for text, start, end in self._split_section(section, line_start, heading):
                        if not text.strip():
                            continue
                        chunk_metadata = {
                            **metadata,
                            "source": source,
                            "content_hash": content_hash,
                            "line_start": start,
                            "line_end": end,
                            "symbol": heading,
                            "chunk_index": index,
                        }
                        digest = hashlib.sha256(
                            f"{source}\0{content_hash}\0{index}\0{text}".encode("utf-8")
                        ).hexdigest()
                        chunks.append(DocumentChunk(id=f"chk_{digest[:32]}", text=text, metadata=chunk_metadata))
                        index += 1
            except Exception as exc:
                raise MemoryLoadError(f"Failed to chunk document {source}") from exc
        return chunks
