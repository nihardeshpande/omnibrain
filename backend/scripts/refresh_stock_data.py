#!/usr/bin/env python
"""Refresh ``backend/data/stock_prices.csv`` from Yahoo Finance.

Offline/dev-only: the runtime never calls this and never fetches stock data.
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = BACKEND_DIR / "data" / "stock_prices.csv"


def refresh(ticker: str, period: str, output: Path) -> int:
    import yfinance as yf

    data = yf.download(ticker, period=period, auto_adjust=False, progress=False)
    if data is None or data.empty:
        raise RuntimeError(f"No price data returned for {ticker}.")

    data = data.reset_index()
    data.columns = [
        column[0] if isinstance(column, tuple) else column for column in data.columns
    ]

    required = {"Date", "Close", "Volume"}
    missing = required.difference(data.columns)
    if missing:
        raise RuntimeError("Price data is missing columns: " + ", ".join(sorted(missing)))

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".csv.tmp")
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date", "ticker", "close_price", "volume"])
        for row in data.itertuples(index=False):
            writer.writerow(
                [
                    str(row.Date)[:10],
                    ticker,
                    round(float(row.Close), 4),
                    int(row.Volume),
                ]
            )
    os.replace(temporary, output)
    return len(data)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ticker", default="UAL")
    parser.add_argument("--period", default="6mo")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    return parser.parse_args(argv)


if __name__ == "__main__":
    try:
        args = parse_args()
        rows = refresh(args.ticker, args.period, Path(args.output))
        print(f"Wrote {rows} rows to {args.output}.")
    except Exception as exc:  # noqa: BLE001 - operator-facing script
        print(f"Stock refresh failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
