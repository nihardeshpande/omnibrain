"""Typed retrieval models shared by ingestion and runtime."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Chunk:
    """A page-aware text chunk ready for embedding."""

    document: str
    page: int
    chunk_index: int
    text: str


@dataclass(frozen=True)
class RetrievedChunk:
    """A single vector-store hit."""

    text: str
    page: int
    score: float
    document: str
    kind: str = "doc"


@dataclass(frozen=True)
class ChartCaption:
    """A chart page and the caption used to retrieve it."""

    page: int
    image_path: str
    caption: str
