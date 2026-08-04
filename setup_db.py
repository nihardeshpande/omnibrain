import sqlite3
import yfinance as yf

# Pull real historical UAL stock data from Yahoo Finance
ticker = yf.Ticker("UAL")
history = ticker.history(period="6mo")
history = history.dropna(subset=["Close"])

print(f"pulled {len(history)} rows of historical data for UAL stock.")
print(history.head())

#storing in SQLite
conn = sqlite3.connect("stock_data.db")
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS stock_prices (
    date TEXT,
    ticker TEXT,
    close_price REAL,
    volume INTEGER
)
""")

cursor.execute("DELETE FROM stock_prices")  #clean slate each run

for date, row in history.iterrows():
    cursor.execute("""
    INSERT INTO stock_prices (date, ticker, close_price, volume)
    VALUES (?, ?, ?, ?)
    """, (date.strftime("%Y-%m-%d"), "UAL", row['Close'], row['Volume']))

conn.commit()
conn.close()
print("Historical stock data for UAL has been stored in stock_data.db.")