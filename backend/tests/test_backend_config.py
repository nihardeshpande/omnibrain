import pytest

from omnibrain import config


def test_defaults_for_retrieval_settings(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "k")
    monkeypatch.setenv("QDRANT_URL", "https://x")
    monkeypatch.setenv("QDRANT_API_KEY", "k")
    for name in (
        "EMBEDDING_MODEL",
        "EMBEDDING_DIM",
        "EMBEDDING_BATCH_SIZE",
        "EMBEDDING_CACHE_SIZE",
        "QDRANT_DOCS_COLLECTION",
        "QDRANT_CHARTS_COLLECTION",
        "QDRANT_TIMEOUT_SECONDS",
        "UPSTREAM_MAX_ATTEMPTS",
        "UPSTREAM_BACKOFF_MAX_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)

    settings = config.load_settings()
    assert settings.embedding_model == "gemini-embedding-001"
    assert settings.embedding_dim == 768
    assert settings.embedding_batch_size == 32
    assert settings.embedding_cache_size == 256
    assert settings.docs_collection == "omnibrain_docs_v2"
    assert settings.charts_collection == "omnibrain_charts_v2"
    assert settings.qdrant_timeout_seconds == 10
    assert settings.upstream_max_attempts == 3


def test_retrieval_settings_from_env(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "k")
    monkeypatch.setenv("QDRANT_URL", "https://x")
    monkeypatch.setenv("QDRANT_API_KEY", "k")
    monkeypatch.setenv("EMBEDDING_DIM", "384")
    monkeypatch.setenv("QDRANT_DOCS_COLLECTION", "docs_test")
    monkeypatch.setenv("QDRANT_TIMEOUT_SECONDS", "4")

    settings = config.load_settings()
    assert settings.embedding_dim == 384
    assert settings.docs_collection == "docs_test"
    assert settings.qdrant_timeout_seconds == 4


def test_invalid_embedding_dim_rejected(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "k")
    monkeypatch.setenv("QDRANT_URL", "https://x")
    monkeypatch.setenv("QDRANT_API_KEY", "k")
    monkeypatch.setenv("EMBEDDING_DIM", "0")

    with pytest.raises(RuntimeError):
        config.load_settings()
