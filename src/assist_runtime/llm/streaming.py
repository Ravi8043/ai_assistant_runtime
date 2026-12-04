"""Read a model's reply piece by piece, and put it back together."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from typing import Any

from langchain_core.messages import AIMessage


async def collect_reply(chunks: AsyncIterator[Any], on_text: Callable[[str], None]) -> AIMessage:
    """Pass on each piece of text as it arrives, then return the whole message."""
    whole: Any = None
    async for chunk in chunks:
        if text := str(chunk.text):
            on_text(text)
        whole = chunk if whole is None else whole + chunk
    if whole is None:
        raise ConnectionError("The model returned nothing")

    # LangChain repairs tool input that was cut off, which could save half a file. Accept only complete JSON.
    calls: list[Any] = []
    invalid: list[Any] = []
    for call in whole.tool_call_chunks:
        named = {"name": call["name"], "id": call["id"]}
        try:
            args = json.loads(call["args"] or "{}")
            if not isinstance(args, dict):
                raise ValueError("The tool input is not an object")
            calls.append({**named, "args": args, "type": "tool_call"})
        except ValueError as exc:
            invalid.append({**named, "args": call["args"], "error": str(exc), "type": "invalid_tool_call"})
    return AIMessage(
        whole.content, tool_calls=calls, invalid_tool_calls=invalid, usage_metadata=whole.usage_metadata
    )
