from __future__ import annotations

from pathlib import Path

from assist_runtime.memory.loaders.base import BaseLoader
from assist_runtime.memory.loaders.text_loader import TextLoader
from assist_runtime.memory.schemas.document import RawDocument


class MarkdownLoader(BaseLoader):
    """Lightweight UTF-8 markdown loader; heading structure is preserved."""

    def load(self, file_path: str) -> list[RawDocument]:
        return TextLoader().load(file_path)
