"""Defensive structured-output extraction and Pydantic validation."""

from __future__ import annotations

import json
import re
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


class StructuredOutputParser:
    MAX_RESPONSE_CHARS = 1_000_000

    @staticmethod
    def _balanced_json(text: str) -> str | None:
        start = next((i for i, char in enumerate(text) if char in "{["), None)
        if start is None:
            return None
        opening = text[start]
        closing = "}" if opening == "{" else "]"
        depth = 0
        quoted = escaped = False
        for index in range(start, len(text)):
            char = text[index]
            if quoted:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    quoted = False
                continue
            if char == '"':
                quoted = True
            elif char == opening:
                depth += 1
            elif char == closing:
                depth -= 1
                if depth == 0:
                    return text[start : index + 1]
        return None

    def parse(self, text: str) -> dict[str, Any] | list[Any] | None:
        if not isinstance(text, str) or not text or len(text) > self.MAX_RESPONSE_CHARS:
            return None
        clean = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
        clean = re.sub(r"<think>.*$", "", clean, flags=re.DOTALL | re.IGNORECASE).strip()
        candidates = [clean]
        candidates.extend(re.findall(r"```(?:json)?\s*(.*?)\s*```", clean, flags=re.DOTALL | re.IGNORECASE))
        balanced = self._balanced_json(clean)
        if balanced:
            candidates.append(balanced)
        for candidate in candidates:
            try:
                value = json.loads(candidate.strip())
            except (json.JSONDecodeError, TypeError):
                continue
            if isinstance(value, (dict, list)):
                return value
        return None

    def parse_model(self, text: str, model: type[T]) -> T | None:
        parsed = self.parse(text)
        if not isinstance(parsed, dict):
            return None
        try:
            return model.model_validate(parsed)
        except ValidationError:
            return None
