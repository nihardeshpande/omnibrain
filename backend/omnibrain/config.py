"""Central configuration with fail-fast validation (safety baseline, Phase 0/1).

Required provider secrets are validated at import/startup time so the service
cannot silently run half-configured. Tunable limits are read from the
environment with safe defaults.
"""
import os
from dataclasses import dataclass

REQUIRED_KEYS = ("GOOGLE_API_KEY", "QDRANT_URL", "QDRANT_API_KEY")


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer, got {raw!r}") from exc
    if value <= 0:
        raise RuntimeError(f"{name} must be positive, got {value}")
    return default


@dataclass(frozen=True)
class Settings:
    google_api_key: str
    qdrant_url: str
    qdrant_api_key: str
    rate_limit_per_minute: int = 10
    request_timeout_seconds: int = 120
    question_max_length: int = 2000
    sql_timeout_ms: int = 5000
    allowed_origins: tuple[str, ...] = ()

    @property
    def is_production(self) -> bool:
        return os.getenv("APP_ENV", "development").strip().lower() == "production"


def load_settings() -> Settings:
    """Return validated settings or raise a clear error naming missing keys."""
    missing = [key for key in REQUIRED_KEYS if not os.getenv(key)]
    if missing:
        raise RuntimeError(
            "Missing required environment variable(s): " + ", ".join(missing)
        )

    origins = tuple(
        origin.strip()
        for origin in os.getenv("ALLOWED_ORIGINS", "").split(",")
        if origin.strip()
    )

    return Settings(
        google_api_key=os.environ["GOOGLE_API_KEY"],
        qdrant_url=os.environ["QDRANT_URL"],
        qdrant_api_key=os.environ["QDRANT_API_KEY"],
        rate_limit_per_minute=_int_env("RATE_LIMIT_PER_MINUTE", 10),
        request_timeout_seconds=_int_env("REQUEST_TIMEOUT_SECONDS", 120),
        question_max_length=_int_env("QUESTION_MAX_LENGTH", 2000),
        sql_timeout_ms=_int_env("SQL_TIMEOUT_MS", 5000),
        allowed_origins=origins,
    )