"""Test configuration for the safety baseline.

Sets dummy required env vars *before* any project module is imported so
``main.py`` (which fail-fast validates config) can be imported in tests.
"""
import os

os.environ.setdefault("GOOGLE_API_KEY", "test-key")
os.environ.setdefault("QDRANT_URL", "https://example.invalid")
os.environ.setdefault("QDRANT_API_KEY", "test-key")
os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "10")
os.environ.setdefault("REQUEST_TIMEOUT_SECONDS", "120")
os.environ.setdefault("QUESTION_MAX_LENGTH", "2000")
