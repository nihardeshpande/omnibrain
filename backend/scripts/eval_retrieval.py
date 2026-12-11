#!/usr/bin/env python
"""Check retrieval quality against a small golden query set.

Requires live Gemini + Qdrant credentials and a populated docs collection.
Exits non-zero if fewer than 4 of 5 queries return an expected page in the
top-k results.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(REPO_ROOT / ".env")

from omnibrain.config import load_settings  # noqa: E402
from omnibrain.llm.embeddings import GeminiEmbedder  # noqa: E402
from omnibrain.retrieval.qdrant import QdrantStore  # noqa: E402

GOLDEN = (
    ("What did United Airlines request from the SEC?", {1}),
    ("What is the SEC file number for United Continental Holdings?", {1}),
    ("When was the order granting confidential treatment issued?", {1}),
    ("Which exhibits are covered through October 25, 2022?", {2, 3, 4, 5}),
    ("What form types appear in the confidential treatment exhibit table?", {2, 3, 4, 5}),
)


async def evaluate(top_k: int) -> int:
    settings = load_settings()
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
    passed = 0
    try:
        for query, expected in GOLDEN:
            vector = await embedder.embed_query(query)
            hits = await store.search(settings.docs_collection, vector, top_k=top_k)
            pages = [hit.get("payload", {}).get("page") for hit in hits]
            ok = any(page in expected for page in pages)
            passed += int(ok)
            print(f"[{'PASS' if ok else 'FAIL'}] {query}")
            print(f"       top pages: {pages} (expected one of {sorted(expected)})")
    finally:
        await store.aclose()

    total = len(GOLDEN)
    print(f"\n{passed}/{total} queries passed (need >= 4).")
    return 0 if passed >= 4 else 1


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--top-k", type=int, default=3)
    return parser.parse_args(argv)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(evaluate(parse_args().top_k)))
