"""Load the CSVs into SQLite and run the SQL layers in order."""
import csv
import sqlite3

from config import ASOF, DATA, DB, OUT, SQL

TABLES = {
    "raw_customers": "customers.csv",
    "raw_products": "products.csv",
    "raw_orders": "orders.csv",
    "raw_order_items": "order_items.csv",
    "raw_payments": "payments.csv",
    "raw_deliveries": "deliveries.csv",
}

OUT.mkdir(exist_ok=True)
if DB.exists():
    DB.unlink()
con = sqlite3.connect(DB)
con.executescript((SQL / "01_schema.sql").read_text())
con.execute("INSERT INTO params VALUES (?)", (ASOF.isoformat(),))

for table, fname in TABLES.items():
    with open(DATA / fname, newline="", encoding="utf-8") as f:
        r = csv.reader(f)
        header = next(r)
        rows = [[v if v != "" else None for v in row] for row in r]
    con.executemany(f"INSERT INTO {table} ({','.join(header)}) VALUES ({','.join('?' * len(header))})", rows)
    print(f"loaded {table}: {len(rows):,}")

for script in ["02_data_quality.sql", "03_clean_views.sql", "04_kpis.sql"]:
    con.executescript((SQL / script).read_text())
    print("ran", script)
con.commit()

print("\nData-quality results")
for name, flagged, total, treat in con.execute("SELECT check_name, rows_flagged, rows_total, treatment FROM dq_results"):
    print(f"  {name:32s} {flagged:>5} / {total:<6}")
con.close()
