"""Adapter for OpenAI-compatible hosted embedding APIs."""

from __future__ import annotations

import math
import os
import random
import time
from typing import Any

from assist_runtime.memory.embedders.base import BaseEmbedder
from assist_runtime.memory.exceptions import MemoryLoadError


class OpenAICompatibleEmbedder(BaseEmbedder):
    def __init__(
        self,
        model: str = "text-embedding-3-small",
        api_key: str | None = None,
        base_url: str = "https://api.openai.com/v1",
        timeout: float = 30.0,
        retries: int = 3,
        batch_size: int = 64,
    ) -> None:
        try:
            import httpx
        except ImportError as exc:
            raise MemoryLoadError("Install the 'httpx' dependency to use external embeddings") from exc
        self._httpx = httpx
        self.model_name = model
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        if not self.api_key:
            raise MemoryLoadError("OPENAI_API_KEY is required for hosted embeddings")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.retries = max(1, retries)
        self.batch_size = max(1, batch_size)

    def embed(self, text: str) -> list[float]:
        return self.embed_many([text])[0]

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        all_vectors: list[list[float]] = []
        for offset in range(0, len(texts), self.batch_size):
            batch = texts[offset : offset + self.batch_size]
            payload = {"model": self.model_name, "input": batch}
            last_error: Exception | None = None
            for attempt in range(self.retries):
                try:
                    response = self._httpx.post(
                        f"{self.base_url}/embeddings",
                        headers={"Authorization": f"Bearer {self.api_key}"},
                        json=payload,
                        timeout=self.timeout,
                    )
                    if response.status_code in {408, 425, 429, 500, 502, 503, 504} and attempt + 1 < self.retries:
                        delay = min(8.0, 0.5 * 2**attempt)
                        time.sleep(delay + random.uniform(0, delay * 0.25))
                        continue
                    response.raise_for_status()
                    body: dict[str, Any] = response.json()
                    items = sorted(body.get("data", []), key=lambda item: item.get("index", 0))
                    vectors = [item["embedding"] for item in items]
                    if len(vectors) != len(batch):
                        raise ValueError("Embedding provider returned a different number of vectors")
                    clean = [[float(value) for value in vector] for vector in vectors]
                    if any(not vector or any(not math.isfinite(value) for value in vector) for vector in clean):
                        raise ValueError("Embedding provider returned invalid vector values")
                    all_vectors.extend(clean)
                    break
                except Exception as exc:
                    last_error = exc
                    status = getattr(getattr(exc, "response", None), "status_code", None)
                    transient_status = status in {408, 425, 429, 500, 502, 503, 504}
                    transient_network = isinstance(
                        exc, (self._httpx.TimeoutException, self._httpx.NetworkError)
                    )
                    if attempt + 1 >= self.retries or not (transient_status or transient_network):
                        raise MemoryLoadError("Hosted embedding request failed") from exc
                    delay = min(8.0, 0.5 * 2**attempt)
                    time.sleep(delay + random.uniform(0, delay * 0.25))
            else:
                raise MemoryLoadError("Hosted embedding retries were exhausted") from last_error
        return all_vectors
