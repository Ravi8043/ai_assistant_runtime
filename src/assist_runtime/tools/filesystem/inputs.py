"""The input each built-in tool accepts.

Keep number limits out of these. Groq enforces them itself and rejects the whole
reply, so the tools check them instead.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class ReadFileInput(BaseModel):
    path: str
    line_start: int = 1
    line_end: int | None = None


class ListDirInput(BaseModel):
    path: str = "."


class FindFileInput(BaseModel):
    pattern: str = Field(description="File name pattern, such as *.py")
    path: str = "."


class GrepSearchInput(BaseModel):
    query: str = Field(description="Regular expression")
    path: str = "."
    max_results: int = 100


class EditFileInput(BaseModel):
    path: str
    old_text: str = Field(description="Exact text to replace, without line numbers. Must occur once")
    new_text: str


class WriteFileInput(BaseModel):
    file_path: str
    content: str


class RunCommandInput(BaseModel):
    command: str = Field(description="One program and its arguments")
    cwd: str = "."
    timeout: int | None = Field(default=None, description="Seconds, at most 3600")

    @field_validator("timeout")
    @classmethod
    def _milliseconds(cls, value: int | None) -> int | None:
        """Models often give milliseconds, so read a value over the limit that way."""
        return value // 1000 if value and value > 3600 else value
