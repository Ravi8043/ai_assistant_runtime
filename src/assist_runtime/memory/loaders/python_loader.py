from __future__ import annotations

import ast
from pathlib import Path

from assist_runtime.memory.exceptions import MemoryLoadError
from assist_runtime.memory.loaders.base import BaseLoader
from assist_runtime.memory.loaders.text_loader import TextLoader
from assist_runtime.memory.schemas.document import RawDocument


class PythonLoader(BaseLoader):
    """Loads Python source as text and extracts safe AST symbol metadata."""

    def load(self, file_path: str) -> list[RawDocument]:
        document = TextLoader().load(file_path)[0]
        definitions: list[dict[str, object]] = []
        try:
            tree = ast.parse(document.content)
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    definitions.append({
                        "name": node.name,
                        "kind": "class" if isinstance(node, ast.ClassDef) else "function",
                        "line_start": node.lineno,
                        "line_end": getattr(node, "end_lineno", node.lineno),
                    })
        except SyntaxError:
            # Incomplete and generated source is still useful for lexical RAG.
            pass
        document.metadata.update({"language": "python", "symbols": definitions})
        return [document]
