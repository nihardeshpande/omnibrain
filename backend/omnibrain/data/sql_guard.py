"""Read-only, SELECT-only SQL execution guards.

This mirrors the root-level ``sql_guard.py`` used by the legacy app so the
backend package can be deployed on its own. Phase 7 removes the legacy copy.
"""
import re
import sqlite3
import time
from pathlib import Path

FORBIDDEN_KEYWORDS = (
    "ATTACH",
    "DETACH",
    "PRAGMA",
    "DROP",
    "DELETE",
    "UPDATE",
    "INSERT",
    "ALTER",
    "CREATE",
    "REPLACE",
    "VACUUM",
    "REINDEX",
    "TRUNCATE",
)


class SQLRejectedError(Exception):
    """Raised when generated SQL is not a safe read-only SELECT."""


def validate_select_only(sql: str) -> str:
    """Return the cleaned query, or raise SQLRejectedError if unsafe."""
    cleaned = (sql or "").strip()
    while cleaned.endswith(";"):
        cleaned = cleaned[:-1].rstrip()
    if not cleaned:
        raise SQLRejectedError("Empty SQL query.")

    if ";" in cleaned:
        raise SQLRejectedError("Multiple SQL statements are not allowed.")

    upper = cleaned.upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        raise SQLRejectedError("Only SELECT queries are allowed.")

    for keyword in FORBIDDEN_KEYWORDS:
        if re.search(rf"\b{keyword}\b", upper):
            raise SQLRejectedError(f"Forbidden SQL keyword: {keyword}.")

    return cleaned


def connect_readonly(db_path: Path, timeout_ms: int = 5000) -> sqlite3.Connection:
    """Open ``db_path`` read-only with a per-query deadline."""
    resolved = Path(db_path).resolve()
    conn = sqlite3.connect(f"{resolved.as_uri()}?mode=ro", uri=True)
    conn.execute("PRAGMA query_only = ON")

    if timeout_ms and timeout_ms > 0:
        deadline = time.monotonic() + timeout_ms / 1000.0

        def _abort_when_expired() -> int:
            return 1 if time.monotonic() > deadline else 0

        conn.set_progress_handler(_abort_when_expired, 1000)

    return conn
