from typing import List
import logging
import math

from langchain_ollama import OllamaEmbeddings

from assist_runtime.memory.embedders.base import BaseEmbedder
from assist_runtime.memory.exceptions import MemoryLoadError
from assist_runtime.llm.retry import retry_sync

logger = logging.getLogger(__name__)


class OllamaEmbedder(BaseEmbedder):

    def __init__(
        self,
        model: str = "nomic-embed-text",
        host: str | None = None,
        retries: int = 3,
    ) -> None:

        self.model_name = model
        self.retries = max(1, retries)

        logger.info(
            f"Initializing Ollama embeddings: {model}"
        )

        self.embedder = OllamaEmbeddings(
            model=model,
            base_url=host,
        )

    @staticmethod
    def _validate(vector: List[float]) -> List[float]:
        result = [float(value) for value in vector]
        if not result or any(not math.isfinite(value) for value in result):
            raise MemoryLoadError("Ollama returned an invalid embedding vector")
        return result

    def embed(
        self,
        text: str,
    ) -> List[float]:

        try:
            vector = retry_sync(lambda: self.embedder.embed_query(text), retries=self.retries)
            return self._validate(vector)
        except Exception as exc:
            raise MemoryLoadError("Ollama embedding request failed") from exc

    def embed_many(
        self,
        texts: List[str],
    ) -> List[List[float]]:

        if not texts:
            return []
        try:
            vectors = retry_sync(lambda: self.embedder.embed_documents(texts), retries=self.retries)
            if len(vectors) != len(texts):
                raise MemoryLoadError("Ollama returned a different number of embeddings than requested")
            return [self._validate(vector) for vector in vectors]
        except Exception as exc:
            raise MemoryLoadError("Ollama batch embedding request failed") from exc
