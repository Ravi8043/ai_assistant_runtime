"""Validated runtime settings and platform-specific data paths."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


def default_data_dir() -> Path:
    override = os.getenv("JARVIS_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    if os.name == "nt":
        base = Path(os.getenv("LOCALAPPDATA") or os.getenv("APPDATA") or Path.home())
        return base / "Jarvis"
    base = Path(os.getenv("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / "jarvis"


def ensure_private_directory(path: str | Path) -> Path:
    """Create an application-data directory with owner-only permissions on POSIX."""
    directory = Path(path).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        directory.chmod(0o700)
    return directory


def secure_local_file(path: str | Path) -> None:
    """Restrict a local data file to its owner on POSIX systems."""
    if os.name != "nt":
        Path(path).chmod(0o600)


class RuntimeSettings(BaseModel):
    """Settings shared by the CLI, graph, memory and tool services."""

    workspace: Path = Field(default_factory=Path.cwd)
    data_dir: Path = Field(default_factory=default_data_dir)
    llm_provider: Literal["groq", "ollama"] = "groq"
    llm_model: str | None = None
    fallback_provider: Literal["groq", "ollama"] | None = None
    ollama_host: str | None = None
    ollama_context_tokens: int = Field(default=16_384, ge=2048)
    llm_timeout_seconds: int = Field(default=120, ge=1, le=3600)
    llm_retries: int = Field(default=3, ge=1, le=10)
    embedding_provider: Literal["sentence_transformer", "ollama", "openai_compatible"] = "sentence_transformer"
    embedding_model: str = "all-MiniLM-L6-v2"
    embedding_base_url: str = "https://api.openai.com/v1"
    embedding_timeout_seconds: int = Field(default=30, ge=1, le=600)
    embedding_retries: int = Field(default=3, ge=1, le=10)
    agent_loop: Literal["tools", "planner"] = "tools"
    max_iterations: int = Field(default=25, ge=1, le=100)
    max_plan_steps: int = Field(default=20, ge=1, le=100)
    max_tool_output_chars: int = Field(default=20_000, ge=1000)
    request_budget_tokens: int = Field(default=5_000, ge=2000)
    context_budget_tokens: int = Field(default=8_000, ge=1000)
    model_context_window_tokens: int = Field(default=32_000, ge=2048)
    reserved_output_tokens: int = Field(default=2_000, ge=128)
    summary_after_messages: int = Field(default=12, ge=4)
    command_timeout_seconds: int = Field(default=60, ge=1, le=3600)
    auto_index_repositories: bool = True

    @field_validator("workspace", "data_dir", mode="before")
    @classmethod
    def _expand_paths(cls, value: Any) -> Any:
        return Path(value).expanduser().resolve() if value is not None else value

    @field_validator("workspace")
    @classmethod
    def _workspace_must_exist(cls, value: Path) -> Path:
        if not value.exists() or not value.is_dir():
            raise ValueError(f"Configured workspace must be an existing directory: {value}")
        return value

    @field_validator("llm_model", "embedding_model")
    @classmethod
    def _nonempty_model(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Model names cannot be empty")
        return value.strip() if value else value

    @field_validator("embedding_base_url")
    @classmethod
    def _valid_embedding_url(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("Embedding base URL must use http:// or https://")
        return value.rstrip("/")

    @model_validator(mode="after")
    def _fallback_must_differ(self) -> "RuntimeSettings":
        if self.fallback_provider == self.llm_provider:
            raise ValueError("Fallback LLM provider must differ from the primary provider")
        if self.reserved_output_tokens > self.model_context_window_tokens - 512:
            raise ValueError("At least 512 input tokens must remain after reserving output tokens")
        return self

    @classmethod
    def from_environment(cls) -> "RuntimeSettings":
        try:
            from dotenv import load_dotenv

            load_dotenv()
        except ImportError:
            pass

        values: dict[str, Any] = {}
        env_map = {
            "workspace": "JARVIS_WORKSPACE",
            "data_dir": "JARVIS_DATA_DIR",
            "llm_provider": "JARVIS_LLM_PROVIDER",
            "llm_model": "JARVIS_LLM_MODEL",
            "fallback_provider": "JARVIS_LLM_FALLBACK_PROVIDER",
            "ollama_host": "JARVIS_OLLAMA_HOST",
            "ollama_context_tokens": "JARVIS_OLLAMA_CONTEXT_TOKENS",
            "llm_timeout_seconds": "JARVIS_LLM_TIMEOUT_SECONDS",
            "llm_retries": "JARVIS_LLM_RETRIES",
            "embedding_provider": "JARVIS_EMBEDDING_PROVIDER",
            "embedding_model": "JARVIS_EMBEDDING_MODEL",
            "embedding_base_url": "JARVIS_EMBEDDING_BASE_URL",
            "embedding_timeout_seconds": "JARVIS_EMBEDDING_TIMEOUT_SECONDS",
            "embedding_retries": "JARVIS_EMBEDDING_RETRIES",
            "agent_loop": "JARVIS_AGENT_LOOP",
            "max_iterations": "JARVIS_MAX_ITERATIONS",
            "max_plan_steps": "JARVIS_MAX_PLAN_STEPS",
            "max_tool_output_chars": "JARVIS_MAX_TOOL_OUTPUT_CHARS",
            "request_budget_tokens": "JARVIS_REQUEST_BUDGET_TOKENS",
            "context_budget_tokens": "JARVIS_CONTEXT_BUDGET_TOKENS",
            "model_context_window_tokens": "JARVIS_MODEL_CONTEXT_WINDOW_TOKENS",
            "reserved_output_tokens": "JARVIS_RESERVED_OUTPUT_TOKENS",
            "summary_after_messages": "JARVIS_SUMMARY_AFTER_MESSAGES",
            "command_timeout_seconds": "JARVIS_COMMAND_TIMEOUT_SECONDS",
            "auto_index_repositories": "JARVIS_AUTO_INDEX_REPOSITORIES",
        }
        for key, env_name in env_map.items():
            value = os.getenv(env_name)
            if value is not None:
                values[key] = value
        return cls.model_validate(values)

    @property
    def conversation_db(self) -> Path:
        return self.data_dir / "conversations.sqlite3"

    @property
    def checkpoint_db(self) -> Path:
        return self.data_dir / "checkpoints.sqlite3"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def index_dir(self) -> Path:
        return self.data_dir / "indexes"
