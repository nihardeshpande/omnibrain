"""Gemini embedding client with batching, retries, and a query cache."""
from __future__ import annotations

from collections import OrderedDict
from typing import Protocol

from google import genai
from google.genai import types

from omnibrain.llm.retry import UpstreamError, call_with_retry

DOCUMENT_TASK = "RETRIEVAL_DOCUMENT"
QUERY_TASK = "RETRIEVAL_QUERY"
EMBEDDING_TIMEOUT_MS = 30_000


class EmbeddingClient(Protocol):
    """Minimal embedding interface consumed by retrieval code."""

    async def embed_query(self, text: str) -> list[float]: ...

    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...


class GeminiEmbedder:
    """Batch Gemini embeddings with bounded retries and an LRU query cache."""

    def __init__(
        self,
        api_key: str,
        model: str,
        dim: int,
        batch_size: int = 32,
        cache_size: int = 256,
        max_attempts: int = 3,
        backoff_max_seconds: int = 8,
        client: object | None = None,
    ) -> None:
        if dim <= 0:
            raise ValueError("embedding dimension must be positive")
        self._model = model
        self._dim = dim
        self._batch_size = max(1, batch_size)
        self._max_attempts = max(1, max_attempts)
        self._backoff_max_seconds = backoff_max_seconds
        self._cache: OrderedDict[str, list[float]] = OrderedDict()
        self._cache_size = max(0, cache_size)
        self._client = client or genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=EMBEDDING_TIMEOUT_MS),
        )

    async def embed_query(self, text: str) -> list[float]:
        key = (text or "").strip()
        if not key:
            raise ValueError("Cannot embed an empty query.")

        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            return list(cached)

        vector = (await self._embed_texts([key], QUERY_TASK))[0]
        if self._cache_size:
            self._cache[key] = list(vector)
            self._cache.move_to_end(key)
            while len(self._cache) > self._cache_size:
                self._cache.popitem(last=False)
        return vector

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if any(not text or not text.strip() for text in texts):
            raise ValueError("Cannot embed empty document text.")
        return await self._embed_texts(list(texts), DOCUMENT_TASK)

    async def _embed_texts(self, texts: list[str], task_type: str) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self._batch_size):
            batch = texts[start:start + self._batch_size]
            vectors.extend(
                await call_with_retry(
                    lambda batch=batch: self._embed_batch(batch, task_type),
                    max_attempts=self._max_attempts,
                    backoff_max_seconds=self._backoff_max_seconds,
                )
            )
        return vectors

    async def _embed_batch(self, batch: list[str], task_type: str) -> list[list[float]]:
        response = await self._client.aio.models.embed_content(
            model=self._model,
            contents=batch,
            config=types.EmbedContentConfig(
                task_type=task_type,
                output_dimensionality=self._dim,
            ),
        )
        embeddings = getattr(response, "embeddings", None) or []
        vectors = [list(embedding.values or []) for embedding in embeddings]

        if len(vectors) != len(batch):
            raise UpstreamError("The embedding provider returned an unexpected result count.")
        for vector in vectors:
            if len(vector) != self._dim:
                raise UpstreamError(
                    "The embedding provider returned a vector with an unexpected dimension."
                )
        return vectors
