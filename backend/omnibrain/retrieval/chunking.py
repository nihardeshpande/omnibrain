"""Page-aware chunking with deterministic point IDs.

Mirrors the chunking semantics of the legacy ``chunk.py`` module so page
numbers and chunk boundaries stay stable between the old and new pipelines.
"""
from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterable

from omnibrain.retrieval.models import Chunk

CHUNK_SIZE = 500
CHUNK_OVERLAP = 50

_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "https://omnibrain.local/points")


def chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Split ``text`` into overlapping character chunks."""
    chunks: list[str] = []
    start = 0
    while start < len(text):
        chunks.append(text[start:start + chunk_size])
        start += chunk_size - overlap
    return chunks


def chunk_pages(
    document: str,
    pages: Iterable[tuple[int, str]],
    chunk_size: int = CHUNK_SIZE,
    overlap: int = CHUNK_OVERLAP,
) -> list[Chunk]:
    """Chunk each page separately, preserving the page number."""
    chunks: list[Chunk] = []
    for page_number, page_text in pages:
        for index, text in enumerate(chunk_text(page_text, chunk_size, overlap)):
            if text.strip():
                chunks.append(
                    Chunk(
                        document=document,
                        page=page_number,
                        chunk_index=index,
                        text=text,
                    )
                )
    return chunks


def point_id(chunk: Chunk) -> str:
    """Return a stable UUID for a chunk, so re-ingestion is idempotent."""
    digest = hashlib.sha256(chunk.text.encode("utf-8")).hexdigest()
    key = f"{chunk.document}:{chunk.page}:{chunk.chunk_index}:{digest}"
    return str(uuid.uuid5(_NAMESPACE, key))
