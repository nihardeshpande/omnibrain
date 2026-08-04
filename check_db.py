import sqlite3

conn = sqlite3.connect("stock_data.db")
cursor = conn.cursor()

cursor.execute("SELECT date, close_price FROM stock_prices ORDER BY date DESC LIMIT 5")
rows = cursor.fetchall()

for row in rows:
    print(row)

conn.close()