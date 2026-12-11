import asyncio
from types import SimpleNamespace

import pytest

from omnibrain.llm.embeddings import GeminiEmbedder
from omnibrain.llm.retry import UpstreamError, UpstreamQuotaError


class FakeQuotaError(Exception):
    code = 429


class FakeModels:
    def __init__(self, dim=4, failures=0):
        self.dim = dim
        self.failures = failures
        self.calls = []

    async def embed_content(self, *, model, contents, config):
        self.calls.append(
            {
                "model": model,
                "contents": list(contents),
                "task_type": config.task_type,
                "dim": config.output_dimensionality,
            }
        )
        if self.failures:
            self.failures -= 1
            raise FakeQuotaError("RESOURCE_EXHAUSTED")
        return SimpleNamespace(
            embeddings=[
                SimpleNamespace(values=[0.1] * config.output_dimensionality)
                for _ in contents
            ]
        )


def make_embedder(models, batch_size=32, cache_size=8):
    client = SimpleNamespace(aio=SimpleNamespace(models=models))
    return GeminiEmbedder(
        api_key="test",
        model="fake-model",
        dim=models.dim,
        batch_size=batch_size,
        cache_size=cache_size,
        max_attempts=2,
        backoff_max_seconds=1,
        client=client,
    )


def test_documents_are_batched():
    models = FakeModels()
    embedder = make_embedder(models, batch_size=32)

    vectors = asyncio.run(embedder.embed_documents(["x"] * 70))

    assert len(vectors) == 70
    assert [len(call["contents"]) for call in models.calls] == [32, 32, 6]
    assert all(call["task_type"] == "RETRIEVAL_DOCUMENT" for call in models.calls)


def test_empty_documents_make_no_call():
    models = FakeModels()
    assert asyncio.run(make_embedder(models).embed_documents([])) == []
    assert models.calls == []


def test_query_is_cached_and_uses_query_task():
    models = FakeModels()
    embedder = make_embedder(models)

    first = asyncio.run(embedder.embed_query("What did United request?"))
    second = asyncio.run(embedder.embed_query("What did United request?"))

    assert first == second
    assert len(models.calls) == 1
    assert models.calls[0]["task_type"] == "RETRIEVAL_QUERY"


def test_query_cache_is_bounded():
    models = FakeModels()
    embedder = make_embedder(models, cache_size=1)

    asyncio.run(embedder.embed_query("first"))
    asyncio.run(embedder.embed_query("second"))
    asyncio.run(embedder.embed_query("first"))

    assert len(models.calls) == 3


def test_dimension_mismatch_is_upstream_error():
    class WrongDimModels(FakeModels):
        async def embed_content(self, *, model, contents, config):
            return SimpleNamespace(
                embeddings=[SimpleNamespace(values=[0.0, 0.0]) for _ in contents]
            )

    embedder = make_embedder(WrongDimModels())
    with pytest.raises(UpstreamError):
        asyncio.run(embedder.embed_documents(["hello"]))


def test_quota_error_retries_then_succeeds(monkeypatch):
    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr("omnibrain.llm.retry.asyncio.sleep", no_sleep)

    models = FakeModels(failures=1)
    embedder = make_embedder(models)
    vectors = asyncio.run(embedder.embed_documents(["hello"]))

    assert len(vectors) == 1
    assert len(models.calls) == 2


def test_quota_error_is_typed_after_exhausting_attempts(monkeypatch):
    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr("omnibrain.llm.retry.asyncio.sleep", no_sleep)

    models = FakeModels(failures=5)
    embedder = make_embedder(models)

    with pytest.raises(UpstreamQuotaError):
        asyncio.run(embedder.embed_documents(["hello"]))
