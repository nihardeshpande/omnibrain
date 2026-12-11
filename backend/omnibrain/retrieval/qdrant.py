"""Async Qdrant REST client used by ingestion and retrieval."""
from __future__ import annotations

import asyncio
from typing import Any

import httpx

RETRY_ATTEMPTS = 2
RETRY_DELAY_SECONDS = 0.25


class QdrantError(Exception):
    """Base error for vector-store failures."""


class CollectionMissingError(QdrantError):
    """The requested collection does not exist."""


class QdrantStore:
    """Small, typed wrapper around the Qdrant REST API."""

    def __init__(
        self,
        url: str,
        api_key: str,
        timeout_seconds: int = 10,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not url:
            raise ValueError("Qdrant URL is required.")
        self._url = url.rstrip("/")
        self._own_client = client is None
        self._client = client or httpx.AsyncClient(
            headers={"api-key": api_key, "Content-Type": "application/json"},
            timeout=httpx.Timeout(timeout_seconds),
        )

    async def aclose(self) -> None:
        if self._own_client:
            await self._client.aclose()

    async def __aenter__(self) -> "QdrantStore":
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.aclose()

    # ------------------------------------------------------------------ HTTP

    async def _send(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        last_error: Exception | None = None
        for attempt in range(RETRY_ATTEMPTS):
            try:
                response = await self._client.request(method, url, **kwargs)
            except httpx.TransportError as exc:
                last_error = exc
            else:
                if response.status_code != 429 and response.status_code < 500:
                    return response
            if attempt + 1 < RETRY_ATTEMPTS:
                await asyncio.sleep(RETRY_DELAY_SECONDS)
        raise QdrantError("The vector store is unavailable.") from last_error

    def _collection_url(self, name: str) -> str:
        return f"{self._url}/collections/{name}"

    @staticmethod
    def _ensure_ok(response: httpx.Response, action: str) -> None:
        if response.status_code >= 300:
            raise QdrantError(
                f"Qdrant {action} failed with status {response.status_code}."
            )

    # ------------------------------------------------------------- operations

    async def ensure_collection(
        self,
        name: str,
        size: int,
        distance: str = "Cosine",
    ) -> bool:
        """Create the collection if missing; verify the vector size if present.

        Returns True when a new collection was created.
        """
        url = self._collection_url(name)
        response = await self._send("GET", url)

        if response.status_code == 200:
            result = response.json().get("result", {})
            vectors = result.get("config", {}).get("params", {}).get("vectors", {})
            existing_size = vectors.get("size") if isinstance(vectors, dict) else None
            if existing_size is not None and existing_size != size:
                raise QdrantError(
                    f"Collection {name} has vector size {existing_size}, expected {size}. "
                    "Re-run ingestion with --recreate."
                )
            return False

        if response.status_code != 404:
            self._ensure_ok(response, "collection check")

        create = await self._send(
            "PUT", url, json={"vectors": {"size": size, "distance": distance}}
        )
        self._ensure_ok(create, "collection create")
        return True

    async def delete_collection(self, name: str) -> None:
        response = await self._send("DELETE", self._collection_url(name))
        if response.status_code not in (200, 202, 404):
            self._ensure_ok(response, "collection delete")

    async def count(self, name: str) -> int:
        response = await self._send(
            "POST",
            f"{self._collection_url(name)}/points/count",
            json={"exact": True},
        )
        if response.status_code == 404:
            raise CollectionMissingError(f"Collection {name} does not exist.")
        self._ensure_ok(response, "count")
        return int(response.json().get("result", {}).get("count", 0))

    async def upsert(self, name: str, points: list[dict[str, Any]]) -> int:
        if not points:
            return 0
        response = await self._send(
            "PUT",
            f"{self._collection_url(name)}/points?wait=true",
            json={"points": points},
        )
        if response.status_code == 404:
            raise CollectionMissingError(f"Collection {name} does not exist.")
        self._ensure_ok(response, "upsert")
        return len(points)

    async def search(
        self,
        name: str,
        vector: list[float],
        top_k: int = 3,
    ) -> list[dict[str, Any]]:
        response = await self._send(
            "POST",
            f"{self._collection_url(name)}/points/search",
            json={"vector": vector, "limit": top_k, "with_payload": True},
        )
        if response.status_code == 404:
            raise CollectionMissingError(f"Collection {name} does not exist.")
        self._ensure_ok(response, "search")
        result = response.json().get("result")
        if not isinstance(result, list):
            raise QdrantError("Qdrant returned an unexpected search response.")
        return result
