import asyncio
import json

import httpx
import pytest

from omnibrain.retrieval.qdrant import (
    CollectionMissingError,
    QdrantError,
    QdrantStore,
)


def run(coro):
    return asyncio.run(coro)


def make_store(handler):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return QdrantStore("https://qdrant.example", "secret", client=client)


def test_ensure_collection_creates_when_missing():
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path))
        if request.method == "GET":
            return httpx.Response(404, json={"status": {"error": "not found"}})
        return httpx.Response(200, json={"result": True})

    store = make_store(handler)
    created = run(store.ensure_collection("docs", 768))

    assert created is True
    assert seen == [
        ("GET", "/collections/docs"),
        ("PUT", "/collections/docs"),
    ]


def test_ensure_collection_validates_vector_size():
    def handler(request):
        return httpx.Response(
            200,
            json={
                "result": {
                    "config": {"params": {"vectors": {"size": 384}}},
                }
            },
        )

    store = make_store(handler)
    with pytest.raises(QdrantError, match="vector size"):
        run(store.ensure_collection("docs", 768))


def test_search_parses_hits():
    def handler(request):
        assert request.url.path == "/collections/docs/points/search"
        body = json.loads(request.content)
        assert body["limit"] == 3
        return httpx.Response(
            200,
            json={
                "result": [
                    {"score": 0.9, "payload": {"text": "hello", "page": 2}},
                ]
            },
        )

    store = make_store(handler)
    hits = run(store.search("docs", [0.1, 0.2], top_k=3))
    assert hits[0]["payload"]["text"] == "hello"


def test_search_missing_collection_is_typed():
    def handler(request):
        return httpx.Response(404, json={"status": {"error": "not found"}})

    store = make_store(handler)
    with pytest.raises(CollectionMissingError):
        run(store.search("docs", [0.1], top_k=3))


def test_upsert_batches_by_caller_and_returns_count():
    calls = []

    def handler(request):
        calls.append(json.loads(request.content)["points"])
        return httpx.Response(200, json={"result": {"status": "completed"}})

    store = make_store(handler)
    points = [{"id": str(index), "vector": [0.1], "payload": {}} for index in range(3)]
    assert run(store.upsert("docs", points)) == 3
    assert len(calls[0]) == 3


def test_server_error_is_retried(monkeypatch):
    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr("omnibrain.retrieval.qdrant.asyncio.sleep", no_sleep)
    attempts = {"count": 0}

    def handler(request):
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(503, json={"status": {"error": "unavailable"}})
        return httpx.Response(200, json={"result": {"count": 4}})

    store = make_store(handler)
    assert run(store.count("docs")) == 4
    assert attempts["count"] == 2
