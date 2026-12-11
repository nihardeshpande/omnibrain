#!/usr/bin/env python
"""Ingest document chunks and chart captions into Qdrant.

Examples:
    python backend/scripts/ingest.py --all
    python backend/scripts/ingest.py --docs --recreate
    python backend/scripts/ingest.py --charts --dry-run

Ingestion is idempotent: point IDs are deterministic, so re-running overwrites
the same points instead of creating duplicates.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(REPO_ROOT / ".env")

from omnibrain.config import load_settings  # noqa: E402
from omnibrain.llm.embeddings import GeminiEmbedder  # noqa: E402
from omnibrain.retrieval.chunking import chunk_pages, point_id  # noqa: E402
from omnibrain.retrieval.models import ChartCaption, Chunk  # noqa: E402
from omnibrain.retrieval.qdrant import QdrantStore  # noqa: E402

UPSERT_BATCH = 64


def extract_pages(pdf_path: Path) -> list[tuple[int, str]]:
    import fitz

    with fitz.open(pdf_path) as document:
        return [(index + 1, page.get_text()) for index, page in enumerate(document)]


def load_doc_chunks(source_dir: Path) -> list[Chunk]:
    pdfs = sorted(source_dir.glob("*.pdf"))
    if not pdfs:
        raise FileNotFoundError(f"No PDF files found in {source_dir}")
    chunks: list[Chunk] = []
    for pdf in pdfs:
        chunks.extend(chunk_pages(pdf.stem, extract_pages(pdf)))
    return chunks


def doc_points(chunks: list[Chunk], vectors: list[list[float]]) -> list[dict]:
    return [
        {
            "id": point_id(chunk),
            "vector": vector,
            "payload": {
                "kind": "doc",
                "document": chunk.document,
                "page": chunk.page,
                "chunk_index": chunk.chunk_index,
                "text": chunk.text,
            },
        }
        for chunk, vector in zip(chunks, vectors)
    ]


def load_captions(data_dir: Path) -> list[ChartCaption]:
    captions_path = data_dir / "charts" / "captions.json"
    if not captions_path.exists():
        raise FileNotFoundError(f"Chart captions not found: {captions_path}")

    raw = json.loads(captions_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("captions.json must contain a list of chart entries.")

    captions: list[ChartCaption] = []
    for entry in raw:
        page = int(entry["page"])
        image_path = str(entry["image_path"])
        caption = str(entry["caption"]).strip()
        if not caption:
            raise ValueError(f"Chart page {page} has an empty caption.")
        if not (data_dir / image_path).exists():
            raise FileNotFoundError(f"Chart image not found: {data_dir / image_path}")
        captions.append(ChartCaption(page=page, image_path=image_path, caption=caption))
    return captions


def chart_point_id(caption: ChartCaption) -> str:
    key = f"omnibrain:chart:{caption.page}:{caption.image_path}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, key))


def chart_points(captions: list[ChartCaption], vectors: list[list[float]]) -> list[dict]:
    return [
        {
            "id": chart_point_id(caption),
            "vector": vector,
            "payload": {
                "kind": "chart",
                "page": caption.page,
                "image_path": caption.image_path,
                "caption": caption.caption,
            },
        }
        for caption, vector in zip(captions, vectors)
    ]


async def _upsert_all(store: QdrantStore, collection: str, points: list[dict]) -> None:
    for start in range(0, len(points), UPSERT_BATCH):
        await store.upsert(collection, points[start:start + UPSERT_BATCH])


async def ingest_docs(
    embedder: GeminiEmbedder,
    store: QdrantStore,
    settings,
    data_dir: Path,
    *,
    recreate: bool,
    dry_run: bool,
) -> int:
    source_dir = data_dir / "source"
    chunks = load_doc_chunks(source_dir)
    print(f"Documents: {len(chunks)} chunks from {source_dir}")
    if dry_run:
        return len(chunks)

    if recreate:
        await store.delete_collection(settings.docs_collection)
    await store.ensure_collection(settings.docs_collection, settings.embedding_dim)

    vectors = await embedder.embed_documents([chunk.text for chunk in chunks])
    points = doc_points(chunks, vectors)
    await _upsert_all(store, settings.docs_collection, points)
    print(f"Upserted {len(points)} document points into {settings.docs_collection}.")
    return len(points)


async def ingest_charts(
    embedder: GeminiEmbedder,
    store: QdrantStore,
    settings,
    data_dir: Path,
    *,
    recreate: bool,
    dry_run: bool,
) -> int:
    captions = load_captions(data_dir)
    print(f"Charts: {len(captions)} captions in {data_dir / 'charts'}")
    if dry_run:
        return len(captions)

    if recreate:
        await store.delete_collection(settings.charts_collection)
    await store.ensure_collection(settings.charts_collection, settings.embedding_dim)

    vectors = await embedder.embed_documents([caption.caption for caption in captions])
    points = chart_points(captions, vectors)
    await _upsert_all(store, settings.charts_collection, points)
    print(f"Upserted {len(points)} chart points into {settings.charts_collection}.")
    return len(points)


async def run(args: argparse.Namespace) -> None:
    settings = load_settings()
    data_dir = Path(args.data_dir).resolve() if args.data_dir else settings.data_dir
    selected = args.all or args.docs or args.charts
    do_docs = args.all or args.docs or not selected
    do_charts = args.all or args.charts or not selected

    embedder = GeminiEmbedder(
        api_key=settings.google_api_key,
        model=settings.embedding_model,
        dim=settings.embedding_dim,
        batch_size=settings.embedding_batch_size,
        cache_size=settings.embedding_cache_size,
        max_attempts=settings.upstream_max_attempts,
        backoff_max_seconds=settings.upstream_backoff_max_seconds,
    )
    store = QdrantStore(
        settings.qdrant_url,
        settings.qdrant_api_key,
        settings.qdrant_timeout_seconds,
    )
    try:
        if do_docs:
            await ingest_docs(
                embedder, store, settings, data_dir,
                recreate=args.recreate, dry_run=args.dry_run,
            )
        if do_charts:
            await ingest_charts(
                embedder, store, settings, data_dir,
                recreate=args.recreate, dry_run=args.dry_run,
            )
    finally:
        await store.aclose()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="Ingest documents and charts.")
    parser.add_argument("--docs", action="store_true", help="Ingest PDF chunks only.")
    parser.add_argument("--charts", action="store_true", help="Ingest chart captions only.")
    parser.add_argument(
        "--recreate",
        action="store_true",
        help="Delete the target collection before ingesting.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Count items without writing.")
    parser.add_argument("--data-dir", help="Override the backend data directory.")
    return parser.parse_args(argv)


if __name__ == "__main__":
    try:
        asyncio.run(run(parse_args()))
    except Exception as exc:  # noqa: BLE001 - operator-facing script
        print(f"Ingestion failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
