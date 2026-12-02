"""Bounded, atomic JSON artifact cache used by graph state references."""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from assist_runtime.config.settings import RuntimeSettings, ensure_private_directory


class RuntimeCache:
    """Store structured payloads outside graph state and return safe references."""

    DEFAULT_MAX_AGE_SECONDS = 7 * 24 * 60 * 60
    DEFAULT_MAX_BYTES = 512 * 1024 * 1024
    _ref_pattern = re.compile(r"^[A-Za-z0-9_-]{1,160}$")

    @classmethod
    def directory(cls) -> Path:
        return RuntimeSettings.from_environment().cache_dir

    @classmethod
    def _ensure_dir(cls) -> Path:
        directory = cls.directory()
        return ensure_private_directory(directory)

    @classmethod
    def _resolve(cls, ref_id: str) -> Path:
        if not cls._ref_pattern.fullmatch(ref_id):
            raise ValueError("Invalid runtime cache reference")
        return cls._ensure_dir() / f"{ref_id}.json"

    @staticmethod
    def _jsonable(value: Any) -> Any:
        if hasattr(value, "model_dump"):
            return RuntimeCache._jsonable(value.model_dump(mode="json"))
        if isinstance(value, dict):
            return {str(k): RuntimeCache._jsonable(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [RuntimeCache._jsonable(v) for v in value]
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        return str(value)

    @classmethod
    def save_json(cls, data: Any, prefix: str = "obj") -> str:
        directory = cls._ensure_dir()
        safe_prefix = re.sub(r"[^A-Za-z0-9_-]+", "_", prefix).strip("_")[:60] or "obj"
        ref_id = f"{safe_prefix}_{uuid.uuid4().hex}"
        destination = directory / f"{ref_id}.json"
        payload = json.dumps(cls._jsonable(data), ensure_ascii=False, separators=(",", ":"))
        fd, temp_name = tempfile.mkstemp(prefix=f"{safe_prefix}_", suffix=".tmp", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, destination)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        return ref_id

    @classmethod
    def put_json(cls, ref_id: str, data: Any) -> str:
        """Atomically write a deterministic cache key for content-addressed reuse."""
        destination = cls._resolve(ref_id)
        payload = json.dumps(cls._jsonable(data), ensure_ascii=False, separators=(",", ":"))
        fd, temp_name = tempfile.mkstemp(prefix="cache_", suffix=".tmp", dir=destination.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, destination)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        return ref_id

    @classmethod
    def load_json(cls, ref_id: str) -> Any:
        path = cls._resolve(ref_id)
        try:
            with path.open("r", encoding="utf-8") as stream:
                return json.load(stream)
        except FileNotFoundError:
            return None

    @classmethod
    def save_pickle(cls, data: Any, prefix: str = "obj") -> str:
        """Compatibility alias; data is JSON encoded and never unpickled."""
        return cls.save_json(data, prefix=prefix)

    @classmethod
    def load_pickle(cls, ref_id: str) -> Any:
        """Compatibility alias for safe JSON-backed cache references."""
        return cls.load_json(ref_id)

    @classmethod
    def delete(cls, ref_id: str) -> bool:
        try:
            cls._resolve(ref_id).unlink()
            return True
        except FileNotFoundError:
            return False

    @classmethod
    def cleanup(
        cls,
        max_age_seconds: int | None = None,
        max_bytes: int | None = None,
    ) -> int:
        """Remove expired cache entries, then oldest entries over the size cap."""
        directory = cls._ensure_dir()
        age = cls.DEFAULT_MAX_AGE_SECONDS if max_age_seconds is None else max(0, max_age_seconds)
        cap = cls.DEFAULT_MAX_BYTES if max_bytes is None else max(0, max_bytes)
        now = time.time()
        entries = sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime)
        removed = 0
        kept: list[Path] = []
        total = 0
        for path in entries:
            try:
                stat = path.stat()
                if now - stat.st_mtime > age:
                    path.unlink(missing_ok=True)
                    removed += 1
                else:
                    kept.append(path)
                    total += stat.st_size
            except OSError:
                continue
        for path in kept:
            if total <= cap:
                break
            try:
                size = path.stat().st_size
                path.unlink(missing_ok=True)
                total -= size
                removed += 1
            except OSError:
                continue
        return removed
