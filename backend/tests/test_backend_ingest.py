import asyncio
import json
from pathlib import Path

import pytest

from omnibrain.retrieval.chunking import chunk_pages
from scripts import ingest


def test_doc_points_are_deterministic_and_carry_payload():
    chunks = chunk_pages("sec-filing", [(1, "hello")])

    first = ingest.doc_points(chunks, [[0.1, 0.2]])
    second = ingest.doc_points(
        chunk_pages("sec-filing", [(1, "hello")]), [[0.1, 0.2]]
    )

    assert first[0]["id"] == second[0]["id"]
    assert first[0]["payload"] == {
        "kind": "doc",
        "document": "sec-filing",
        "page": 1,
        "chunk_index": 0,
        "text": "hello",
    }


def test_chart_points_are_deterministic(tmp_path):
    captions = ingest.load_captions(_data_dir_with_caption(tmp_path))
    points = ingest.chart_points(captions, [[0.3]])
    assert points[0]["payload"]["image_path"] == "charts/page-1.png"
    assert points[0]["id"] == ingest.chart_point_id(captions[0])


def test_missing_chart_image_fails(tmp_path):
    (tmp_path / "charts").mkdir()
    (tmp_path / "charts" / "captions.json").write_text(
        json.dumps([{"page": 1, "image_path": "charts/missing.png", "caption": "x"}]),
        encoding="utf-8",
    )
    with pytest.raises(FileNotFoundError):
        ingest.load_captions(tmp_path)


def test_upsert_all_batches_points():
    class FakeStore:
        def __init__(self):
            self.batches = []

        async def upsert(self, name, points):
            self.batches.append(len(points))

    store = FakeStore()
    points = [{"id": str(index)} for index in range(70)]
    asyncio.run(ingest._upsert_all(store, "docs", points))
    assert store.batches == [64, 6]


DATA_DIR = Path(__file__).resolve().parents[1] / "data"


class FakeEmbedder:
    async def embed_documents(self, texts):
        return [[0.1, 0.2, 0.3, 0.4] for _ in texts]


class FakeStore:
    def __init__(self):
        self.ensured = []
        self.points = []

    async def ensure_collection(self, name, size):
        self.ensured.append((name, size))

    async def delete_collection(self, name):
        return None

    async def upsert(self, name, points):
        self.points.extend(points)


def _settings():
    from types import SimpleNamespace

    return SimpleNamespace(
        docs_collection="docs_v2",
        charts_collection="charts_v2",
        embedding_dim=4,
    )


@pytest.mark.skipif(not (DATA_DIR / "source").exists(), reason="assets not built")
def test_ingestion_is_idempotent_with_fakes():
    first = FakeStore()
    assert asyncio.run(
        ingest.ingest_docs(FakeEmbedder(), first, _settings(), DATA_DIR,
                           recreate=False, dry_run=False)
    ) > 0
    assert asyncio.run(
        ingest.ingest_charts(FakeEmbedder(), first, _settings(), DATA_DIR,
                             recreate=False, dry_run=False)
    ) == 10
    assert first.ensured == [("docs_v2", 4), ("charts_v2", 4)]

    second = FakeStore()
    asyncio.run(
        ingest.ingest_docs(FakeEmbedder(), second, _settings(), DATA_DIR,
                           recreate=False, dry_run=False)
    )
    asyncio.run(
        ingest.ingest_charts(FakeEmbedder(), second, _settings(), DATA_DIR,
                             recreate=False, dry_run=False)
    )
    assert [point["id"] for point in first.points] == [
        point["id"] for point in second.points
    ]


def _data_dir_with_caption(root):
    charts = root / "charts"
    charts.mkdir(parents=True, exist_ok=True)
    (charts / "page-1.png").write_bytes(b"png")
    (charts / "captions.json").write_text(
        json.dumps([{"page": 1, "image_path": "charts/page-1.png", "caption": "chart"}]),
        encoding="utf-8",
    )
    return root
