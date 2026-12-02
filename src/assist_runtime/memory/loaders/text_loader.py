from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from assist_runtime.memory.exceptions import MemoryLoadError
from assist_runtime.memory.loaders.base import BaseLoader
from assist_runtime.memory.loaders.validators import validate_file_path
from assist_runtime.memory.schemas.document import RawDocument

logger = logging.getLogger(__name__)


class TextLoader(BaseLoader):
    def load(self, file_path: str) -> list[RawDocument]:
        validate_file_path(file_path)
        path = Path(file_path)
        try:
            content = path.read_text(encoding="utf-8", errors="strict")
            return [RawDocument(content=content, metadata={
                "source": str(path.resolve()),
                "path": str(path.resolve()),
                "extension": path.suffix.lower(),
                "content_hash": hashlib.sha256(content.encode("utf-8")).hexdigest(),
            })]
        except (OSError, UnicodeError) as exc:
            logger.exception("Could not load text file: %s", path)
            raise MemoryLoadError(f"Failed to process text file: {path}") from exc
