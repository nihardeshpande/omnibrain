import hashlib
import sqlite3

import pytest

from omnibrain.data.sql_guard import SQLRejectedError
from omnibrain.data.stock_repository import StockDataUnavailable, StockRepository


@pytest.fixture()
def csv_path(tmp_path):
    path = tmp_path / "stock_prices.csv"
    path.write_text(
        "date,ticker,close_price,volume\n"
        "2026-01-02,UAL,100.5,1000\n"
        "2026-01-03,UAL,101.5,2000\n",
        encoding="utf-8",
    )
    return path


def test_select_returns_columns_and_rows(csv_path):
    repo = StockRepository(csv_path)
    columns, rows = repo.query("SELECT date, close_price FROM stock_prices ORDER BY date")
    assert columns == ["date", "close_price"]
    assert rows == [("2026-01-02", 100.5), ("2026-01-03", 101.5)]
    repo.close()


def test_write_statements_are_rejected(csv_path):
    repo = StockRepository(csv_path)
    with pytest.raises(SQLRejectedError):
        repo.query("DELETE FROM stock_prices")
    repo.close()


def test_csv_is_not_modified(csv_path):
    before = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    repo = StockRepository(csv_path)
    repo.query("SELECT count(*) FROM stock_prices")
    repo.close()
    assert hashlib.sha256(csv_path.read_bytes()).hexdigest() == before


def test_long_query_times_out(csv_path):
    repo = StockRepository(csv_path)
    with pytest.raises(sqlite3.Error):
        repo.query(
            "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) "
            "SELECT count(*) FROM c",
            timeout_ms=25,
        )
    repo.close()


def test_missing_csv_is_typed(tmp_path):
    repo = StockRepository(tmp_path / "missing.csv")
    with pytest.raises(StockDataUnavailable):
        repo.query("SELECT 1")


def test_malformed_csv_is_typed(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("date,ticker\n2026-01-02,UAL\n", encoding="utf-8")
    repo = StockRepository(path)
    with pytest.raises(StockDataUnavailable):
        repo.query("SELECT 1")
