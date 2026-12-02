"""Lightweight graph entry node for conversation/retrieval context references."""

from __future__ import annotations

import logging
from typing import Any

from assist_runtime.graph.state import GraphState
from assist_runtime.runtime.cache import RuntimeCache

logger = logging.getLogger(__name__)


def create_memory_node() -> Any:
    """Validate the per-turn context reference before planning begins."""

    async def memory_node(state: GraphState) -> dict[str, Any]:
        ref = state.get("context_ref")
        if not ref:
            return {"context_ref": None}
        try:
            payload = RuntimeCache.load_json(ref)
            if not isinstance(payload, dict):
                logger.warning("Context reference is missing or invalid: %s", ref)
                return {"context_ref": None}
            return {"context_ref": ref}
        except (OSError, ValueError, TypeError):
            logger.exception("Could not load context reference %s", ref)
            return {"context_ref": None}

    return memory_node
