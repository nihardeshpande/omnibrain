"""CSV-backed, read-only stock price repository.

The CSV is loaded into an in-memory SQLite database once per process. Queries
are validated as single SELECT statements and bounded by a wall-clock deadline.
"""
from __future__ import annotations

import csv
import sqlite3
import threading
import time
from pathlib import Path

from omnibrain.data.sql_guard import SQLRejectedError, validate_select_only

REQUIRED_COLUMNS = ("date", "ticker", "close_price", "volume")

_ALLOWED_ACTIONS = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    sqlite3.SQLITE_RECURSIVE,
}


class StockDataUnavailable(Exception):
    """The stock CSV is missing or malformed."""


class StockRepository:
    """Load ``stock_prices.csv`` into memory and expose SELECT-only queries."""

    def __init__(self, csv_path: Path, timeout_ms: int = 5000) -> None:
        self._csv_path = Path(csv_path)
        self._timeout_ms = timeout_ms
        self._conn: sqlite3.Connection | None = None
        self._lock = threading.RLock()

    @property
    def csv_path(self) -> Path:
        return self._csv_path

    def _connect(self) -> sqlite3.Connection:
        if not self._csv_path.exists():
            raise StockDataUnavailable(f"Stock data file not found: {self._csv_path}")

        with self._csv_path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            fieldnames = reader.fieldnames or []
            missing = [column for column in REQUIRED_COLUMNS if column not in fieldnames]
            if missing:
                raise StockDataUnavailable(
                    "Stock data is missing columns: " + ", ".join(missing)
                )
            rows = [
                (
                    str(row["date"]),
                    str(row["ticker"]),
                    float(row["close_price"]),
                    int(row["volume"]),
                )
                for row in reader
            ]

        if not rows:
            raise StockDataUnavailable("Stock data file contains no rows.")

        conn = sqlite3.connect(":memory:", check_same_thread=False)
        conn.execute(
            "CREATE TABLE stock_prices ("
            "date TEXT, ticker TEXT, close_price REAL, volume INTEGER)"
        )
        conn.executemany(
            "INSERT INTO stock_prices (date, ticker, close_price, volume) "
            "VALUES (?, ?, ?, ?)",
            rows,
        )
        conn.commit()
        conn.execute("PRAGMA query_only = ON")
        conn.set_authorizer(self._authorizer)
        return conn

    @staticmethod
    def _authorizer(action: int, *args: object) -> int:
        return sqlite3.SQLITE_OK if action in _ALLOWED_ACTIONS else sqlite3.SQLITE_DENY

    def _ensure_loaded(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = self._connect()
        return self._conn

    def query(
        self,
        sql: str,
        timeout_ms: int | None = None,
    ) -> tuple[list[str], list[tuple[object, ...]]]:
        """Validate and execute a SELECT, returning (columns, rows)."""
        safe_sql = validate_select_only(sql)
        timeout = self._timeout_ms if timeout_ms is None else timeout_ms

        with self._lock:
            conn = self._ensure_loaded()
            deadline = time.monotonic() + timeout / 1000.0

            def _abort_when_expired() -> int:
                return 1 if time.monotonic() > deadline else 0

            conn.set_progress_handler(_abort_when_expired, 1000)
            try:
                cursor = conn.execute(safe_sql)
                rows = cursor.fetchall()
                columns = (
                    [description[0] for description in cursor.description]
                    if cursor.description
                    else []
                )
                return columns, list(rows)
            finally:
                conn.set_progress_handler(None, 1000)

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None


__all__ = ["StockDataUnavailable", "StockRepository", "SQLRejectedError"]
