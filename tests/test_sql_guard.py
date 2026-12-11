import hashlib
import sqlite3

import pytest

from sql_guard import (
    SQLRejectedError,
    connect_readonly,
    validate_select_only,
)


def test_accepts_plain_select():
    sql = "SELECT date, close_price FROM stock_prices"
    assert validate_select_only(sql) == sql


def test_accepts_trailing_semicolon():
    assert validate_select_only("SELECT 1;") == "SELECT 1"


def test_accepts_with_cte():
    sql = "WITH t AS (SELECT 1 AS x) SELECT x FROM t"
    assert validate_select_only(sql) == sql


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "   ",
        "DELETE FROM stock_prices",
        "DROP TABLE stock_prices",
        "UPDATE stock_prices SET close_price = 0",
        "INSERT INTO stock_prices VALUES ('2020-01-01','UAL',1,1)",
        "PRAGMA table_info(stock_prices)",
        "ATTACH DATABASE 'x.db' AS x",
        "SELECT 1; DROP TABLE stock_prices",
    ],
)
def test_rejects_unsafe_sql(sql):
    with pytest.raises(SQLRejectedError):
        validate_select_only(sql)


def test_forbidden_keyword_inside_select_rejected():
    with pytest.raises(SQLRejectedError):
        validate_select_only("SELECT * FROM stock_prices WHERE ticker = 'DROP'")


def _make_db(path):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE stock_prices (date TEXT, close_price REAL)")
    conn.execute("INSERT INTO stock_prices VALUES ('2020-01-01', 100.0)")
    conn.commit()
    conn.close()


def _sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def test_readonly_connection_blocks_writes(tmp_path):
    db = tmp_path / "stock.db"
    _make_db(db)

    conn = connect_readonly(db)
    try:
        assert conn.execute("PRAGMA query_only").fetchone()[0] == 1
        with pytest.raises(sqlite3.Error):
            conn.execute("INSERT INTO stock_prices VALUES ('2020-01-02', 1.0)")
    finally:
        conn.close()


def test_readonly_select_works_and_file_unchanged(tmp_path):
    db = tmp_path / "stock.db"
    _make_db(db)
    before = _sha(db)

    conn = connect_readonly(db)
    try:
        rows = conn.execute("SELECT close_price FROM stock_prices").fetchall()
    finally:
        conn.close()

    assert rows == [(100.0,)]
    assert _sha(db) == before


def test_readonly_times_out_long_query(tmp_path):
    db = tmp_path / "stock.db"
    _make_db(db)

    conn = connect_readonly(db, timeout_ms=50)
    try:
        with pytest.raises(sqlite3.Error):
            conn.execute(
                "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) "
                "SELECT count(*) FROM c"
            )
    finally:
        conn.close()
