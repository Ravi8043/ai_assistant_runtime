from __future__ import annotations

import fnmatch
import logging
import os
from pathlib import Path
import re
from typing import Iterator

from assist_runtime.memory.exceptions import MemoryLoadError
from assist_runtime.memory.loaders.markdown_loader import MarkdownLoader
from assist_runtime.memory.loaders.python_loader import PythonLoader
from assist_runtime.memory.loaders.text_loader import TextLoader
from assist_runtime.memory.loaders.validators import validate_directory_path
from assist_runtime.memory.schemas.document import RawDocument

logger = logging.getLogger(__name__)

_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|passwd|secret)"
    r"\b\s*[\"']?\s*[:=]\s*[\"']([^\"'\s]{12,})[\"']"
)
_PRIVATE_KEY_HEADER = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")
_AWS_ACCESS_KEY = re.compile(r"\bAKIA[0-9A-Z]{16}\b")
_BEARER_CREDENTIAL = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{20,}")


class DirectoryLoader:
    """Recursively ingest supported source while pruning ignored/secrets paths."""

    IGNORE_DIRS = {
        ".git", ".hg", ".svn", ".venv", "venv", "env", "env003", "__pycache__",
        "node_modules", "dist", "build", "target", "coverage", ".idea", ".vscode",
        ".mypy_cache", ".pytest_cache", ".ruff_cache", ".runtime", "chroma_db",
    }
    SECRET_NAMES = {
        ".env", ".envrc", ".npmrc", ".pypirc", "credentials", "credentials.json",
        "id_rsa", "id_ed25519", "known_hosts",
    }
    SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".jks"}
    SUPPORTED_EXTENSIONS = {
        ".py", ".md", ".markdown", ".txt", ".rst", ".js", ".jsx", ".mjs",
        ".cjs", ".ts", ".tsx", ".json", ".jsonc", ".toml", ".yaml", ".yml",
        ".ini", ".cfg", ".sql", ".go", ".rs", ".java", ".kt", ".sh", ".ps1",
        ".html", ".css", ".scss", ".xml", ".proto", ".dockerfile",
    }
    SUPPORTED_FILENAMES = {
        "dockerfile", "makefile", "procfile", "jenkinsfile", "license",
        "readme", "contributing", ".gitignore", ".dockerignore", ".editorconfig",
    }
    MAX_FILE_BYTES = 2 * 1024 * 1024

    def __init__(self, ignore_patterns: list[str] | None = None) -> None:
        self.ignore_patterns = ignore_patterns or []
        self._text_loader = TextLoader()
        self._markdown_loader = MarkdownLoader()
        self._python_loader = PythonLoader()

    def load(self, directory_path: str) -> list[RawDocument]:
        return list(self.iter_load(directory_path))

    def iter_load(self, directory_path: str) -> Iterator[RawDocument]:
        validate_directory_path(directory_path)
        root = Path(directory_path).expanduser().resolve()
        patterns = list(self.ignore_patterns)
        gitignore = root / ".gitignore"
        if gitignore.is_file():
            try:
                patterns.extend(
                    line.strip().lstrip("/")
                    for line in gitignore.read_text(encoding="utf-8", errors="ignore").splitlines()
                    if line.strip() and not line.lstrip().startswith("#")
                )
            except OSError:
                logger.warning("Could not read repository ignore file")

        try:
            for current, dirs, files in os.walk(root, followlinks=False):
                current_path = Path(current)
                dirs[:] = [
                    name for name in dirs
                    if name not in self.IGNORE_DIRS and not name.startswith(".git")
                ]
                for name in files:
                    path = current_path / name
                    if self._ignored(path, root, patterns):
                        continue
                    if path.suffix.lower() not in self.SUPPORTED_EXTENSIONS and path.name.lower() not in self.SUPPORTED_FILENAMES:
                        continue
                    try:
                        resolved = path.resolve(strict=True)
                        resolved.relative_to(root)
                        if resolved.stat().st_size > self.MAX_FILE_BYTES:
                            continue
                        loader = self._loader_for(resolved)
                        document = loader.load(str(resolved))[0]
                        if self._contains_secret(document.content):
                            logger.warning("Skipping source file containing credential-like material: %s", path)
                            continue
                        relative = resolved.relative_to(root).as_posix()
                        document.metadata.update({
                            "path": relative,
                            "relative_path": relative,
                            "source": relative,
                            "repo_root": str(root),
                            "extension": resolved.suffix.lower(),
                            "language": self._language(resolved.suffix.lower()),
                        })
                        yield document
                    except (OSError, ValueError, MemoryLoadError) as exc:
                        logger.warning("Skipping unreadable source file %s: %s", path, exc)
        except OSError as exc:
            raise MemoryLoadError(f"Failed to load repository: {root}") from exc

    def _ignored(self, path: Path, root: Path, patterns: list[str]) -> bool:
        name = path.name.lower()
        if name in self.SECRET_NAMES or name.startswith(".env.") or path.suffix.lower() in self.SECRET_SUFFIXES:
            return True
        if any(part in self.IGNORE_DIRS for part in path.relative_to(root).parts[:-1]):
            return True
        relative = path.relative_to(root).as_posix()
        return any(fnmatch.fnmatch(relative, pattern) or fnmatch.fnmatch(path.name, pattern) for pattern in patterns)

    def _loader_for(self, path: Path):
        if path.suffix.lower() == ".py":
            return self._python_loader
        if path.suffix.lower() in {".md", ".markdown"}:
            return self._markdown_loader
        return self._text_loader

    @staticmethod
    def _contains_secret(content: str) -> bool:
        return any(
            pattern.search(content)
            for pattern in (_SECRET_ASSIGNMENT, _PRIVATE_KEY_HEADER, _AWS_ACCESS_KEY, _BEARER_CREDENTIAL)
        )

    @staticmethod
    def _language(extension: str) -> str:
        return {
            ".py": "python", ".js": "javascript", ".jsx": "javascript",
            ".mjs": "javascript", ".cjs": "javascript", ".ts": "typescript",
            ".tsx": "typescript", ".md": "markdown", ".markdown": "markdown",
            ".json": "json", ".jsonc": "json", ".toml": "toml", ".yaml": "yaml",
            ".yml": "yaml", ".sql": "sql", ".go": "go", ".rs": "rust",
            ".java": "java", ".kt": "kotlin",
        }.get(extension, extension.lstrip("."))
