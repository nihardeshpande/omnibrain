import pytest

import config


def test_missing_keys_raise_and_name_them(monkeypatch):
    for key in config.REQUIRED_KEYS:
        monkeypatch.delenv(key, raising=False)

    with pytest.raises(RuntimeError) as excinfo:
        config.load_settings()

    message = str(excinfo.value)
    for key in config.REQUIRED_KEYS:
        assert key in message


def test_defaults_applied(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "k")
    monkeypatch.setenv("QDRANT_URL", "https://x")
    monkeypatch.setenv("QDRANT_API_KEY", "k")
    monkeypatch.delenv("RATE_LIMIT_PER_MINUTE", raising=False)
    monkeypatch.delenv("QUESTION_MAX_LENGTH", raising=False)

    settings = config.load_settings()
    assert settings.rate_limit_per_minute == 10
    assert settings.question_max_length == 2000
    assert settings.request_timeout_seconds == 120


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "k")
    monkeypatch.setenv("QDRANT_URL", "https://x")
    monkeypatch.setenv("QDRANT_API_KEY", "k")
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "3")
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://a.com, https://b.com")

    settings = config.load_settings()
    assert settings.rate_limit_per_minute == 3
    assert settings.allowed_origins == ("https://a.com", "https://b.com")


def test_invalid_int_raises(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "k")
    monkeypatch.setenv("QDRANT_URL", "https://x")
    monkeypatch.setenv("QDRANT_API_KEY", "k")
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "not-a-number")

    with pytest.raises(RuntimeError):
        config.load_settings()
