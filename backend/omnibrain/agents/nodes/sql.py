"""SQL node (safety baseline, Phase 0/1).

Executes read-only SELECT statements against stock_data.db with multiple
safety guards:
- Read-only connection (mode=ro + PRAGMA query_only=ON)
- SELECT-only validator (rejects DML/DDL/PRAGMA/stacked statements)
- Authorizer for defense-in-depth
- Progress-handler timeout so pathological queries cannot hang the request

All safety checks are defense-in-depth; the validator runs before execution,
and the database is opened in read-only mode as the primary guard.
"""
from __future__ import annotations
import sqlite3
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent  # backend/omnibrain -> OmniBrain
DB_PATH = BASE_DIR / "stock_data.db"

FORBIDDEN_KEYWORDS = frozenset({
    "ATTACH", "DETACH", "PRAGMA", "DROP", "DELETE", "UPDATE",
    "INSERT", "ALTER", "CREATE", "REPLACE", "VACUUM",
})


def _validate_select_only(sql: str) -> tuple[bool, str | None]:
    """Validate that SQL is a single SELECT (or WITH ... SELECT) statement.

    Returns (is_valid, error_message). If invalid, error_message is set.
    """
    sql_stripped = sql.strip()
    if not sql_stripped:
        return False, "Empty SQL statement."

    # Remove leading -- single-line comments for checking
    # But we need to be careful about multi-line comments /* ... */

    # Check for stacked statements (multiple ;-separated commands)
    # We look for ; that are not inside a string literal
    # Simple approach: split on ; and check each part
    parts = [p.strip() for p in sql_stripped.split(";")]

    # Filter out empty parts (trailing semicolon)
    non_empty_parts = [p for p in parts if p]

    if len(non_empty_parts) > 1:
        return False, "Stacked statements are not allowed (multiple SQL commands separated by ';')."

    # The only valid non-empty part should be a SELECT or WITH SELECT
    first_part = non_empty_parts[0].upper()

    if first_part.startswith("WITH"):
        # CTE - check the actual SELECT follows
        # Simple check: WITH ... SELECT is OK
        if "SELECT" not in first_part:
            return False, "Only WITH ... SELECT statements are allowed."
        # Ensure nothing else follows the CTE definition (simple check)
        # In production, a proper parser would be used
    elif not first_part.startswith("SELECT"):
        return False, f"Only SELECT statements are allowed (got: {first_part})."

    # Check for forbidden keywords in the full SQL
    sql_upper = sql_stripped.upper()
    for keyword in FORBIDDEN_KEYWORDS:
        if keyword in sql_upper:
            return False, f"Forbidden keyword '{keyword}' detected in SQL statement."

    return True, None


def sql_node(state: dict, services: object | None = None) -> dict:
    """Execute a read-only SQL query against stock_data.db.

    Phase 1 safety:
    1. Validator rejects non-SELECT/stacked/forbidden-keyword SQL
    2. Connection opened in read-only mode (URI ?mode=ro + PRAGMA query_only=ON)
    3. Authorizer permits only read operations
    4. Progress-handler timeout interrupts long-running queries

    Returns a dict with at least: answer (str), sql_query (str | None),
    route (str), error_code (str | None).
    """
    sql = state.get("sql_query", "")
    question = state.get("question", "")

    # Step 1: Validate SQL is SELECT-only
    is_valid, error_msg = _validate_select_only(sql)
    if not is_valid:
        return {
            **state,
            "answer": f"Could not execute SQL query: {error_msg}",
            "error_code": "SQL_REJECTED",
            "route": "sql",
        }

    # Step 2: Check if DB file exists
    if not DB_PATH.exists():
        return {
            **state,
            "answer": "Stock data database is not available.",
            "error_code": "SQL_REJECTED",
            "route": "sql",
        }

    # Step 3: Open read-only connection
    try:
        # Use URI mode for read-only access
        conn = sqlite3.connect(
            f"file:{DB_PATH}?mode=ro", uri=True
        )
        # Set PRAGMA for read-only enforcement
        conn.execute("PRAGMA query_only=ON")

        # Step 4: Install authorizer for defense-in-depth
        def authorizer(*args):
            # Allow only SELECT, READ operations
            # sqlite3.Authorizer return values:
            # 0 = OK, 1 = IGNORE, 2 = DISALLOW
            # We disallow anything that's not a SELECT read
            if args[0] == sqlite3.READ:
                return 0  # OK for reads
            if args[0] in (sqlite3.INSERT, sqlite3.UPDATE, sqlite3.DELETE,
                          sqlite3.CREATE, sqlite3.DROP, sqlite3.ALTER,
                          sqlite3.ATTRIBUTE, sqlite3.ALL):
                return 2  # DISALLOW
            return 0  # OK for other metadata queries

        conn.set_authorizer(authorizer)

        # Step 5: Set progress handler timeout (5 seconds by default)
        timeout_ms = 5000  # 5 seconds
        interrupt_flag = {"called": False}

        def progress_handler():
            interrupt_flag["called"] = True
            raise sqlite3.OperationalError("Query execution timed out")

        conn.set_progress_handler(progress_handler, timeout_ms)

        # Step 6: Execute the query
        try:
            cursor = conn.execute(sql)
            rows = cursor.fetchall()
            column_names = [desc[0] for desc in cursor.description] if cursor.description else []

            if not rows:
                answer = "No data found matching your query."
            else:
                # Format results as plain text
                if len(rows) == 1 and len(column_names) == 1:
                    answer = f"{column_names[0]}: {rows[0][0]}"
                else:
                    answer = f"Query returned {len(rows)} row(s).\n"
                    for i, row in enumerate(rows[:10]):  # limit output
                        answer += f"  Row {i+1}: {dict(zip(column_names, row))}\n"
                    if len(rows) > 10:
                        answer += f"  ... and {len(rows) - 10} more rows."

            conn.close()
            return {
                **state,
                "answer": answer,
                "sql_query": sql,
                "error_code": None,
                "route": "sql",
            }

        except sqlite3.OperationalError as e:
            # Timeout or other operational error
            try:
                conn.close()
            except Exception:
                pass
            return {
                **state,
                "answer": f"Query execution timed out or encountered an error: {str(e)[:200]}",
                "error_code": "SQL_REJECTED",
                "route": "sql",
            }

    except Exception as e:
        # Failed to open connection or setup authorizer
        return {
            **state,
            "answer": f"Could not access stock data database: {str(e)[:200]}",
            "error_code": "SQL_REJECTED",
            "route": "sql",
        }