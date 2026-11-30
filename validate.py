"""Independent check of the SQL KPIs.

Recomputes the headline KPIs in plain Python straight from the raw CSVs (no SQL, no views)
and compares them with what the SQL produced. Also runs reconciliation and sanity tests.
Exit code 1 if any test fails.
"""
import csv
import sqlite3
import sys
from collections import defaultdict
from datetime import date, timedelta

from config import ASOF, DATA, DB


def rows(name):
    with open(DATA / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def d(s):
    return date.fromisoformat(s) if s else None


def add_months(x, n):
    y, m = divmod(x.month - 1 + n, 12)
    return date(x.year + y, m + 1, x.day)


CANON = {"bengaluru": "Bengaluru", "bangalore": "Bengaluru", "gurugram": "Gurugram", "gurgaon": "Gurugram",
         "mumbai": "Mumbai", "delhi": "Delhi", "pune": "Pune", "hyderabad": "Hyderabad"}

customers = {int(r["customer_id"]): CANON[r["city"].strip().lower()] for r in rows("customers.csv")}
orders = {int(r["order_id"]): r for r in rows("orders.csv")}
rent = defaultdict(float)
for r in rows("order_items.csv"):
    rent[int(r["order_id"])] += int(r["qty"]) * float(r["monthly_rent"])
pay_raw = rows("payments.csv")
deliv_raw = rows("deliveries.csv")

# --- independent clean-up of payments
seen, pay = set(), []
for r in sorted(pay_raw, key=lambda r: int(r["payment_id"])):
    key = (r["order_id"], r["due_date"])
    if key in seen:
        continue  # duplicate (note: first occurrence wins, like lowest payment_id)
    seen.add(key)
    if float(r["amount"]) > 0 and int(r["order_id"]) in orders:
        pay.append(r)

con = sqlite3.connect(DB)
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


# 1. billed / collected per month
billed, coll = defaultdict(float), defaultdict(float)
for r in pay:
    m = r["due_date"][:7]
    billed[m] += float(r["amount"])
    if r["status"] == "paid":
        coll[m] += float(r["amount"])
sql = {m: (b, c) for m, b, c in con.execute("SELECT month, billed, collected FROM kpi_collections_monthly")}
check("billed & collected match for every month", all(
    abs(sql[m][0] - round(billed[m])) < 1 and abs(sql[m][1] - round(coll[m])) < 1 for m in billed) and set(sql) == set(billed),
    f"({len(sql)} months)")

# 2. active subscriptions + MRR at each month end, ended count
months = sorted(sql)
sub = {m: (a, e, mrr) for m, a, e, mrr in con.execute("SELECT month, active_end, ended, mrr FROM kpi_subscriptions_monthly")}
ok = True
for m in months:
    ms = date.fromisoformat(m + "-01")
    nxt = add_months(ms, 1)
    act = [o for o in orders.values() if o["status"] != "cancelled"
           and d(o["order_date"]) < nxt and add_months(d(o["order_date"]), int(o["tenure_months"])) >= nxt]
    ended = [o for o in orders.values() if o["status"] != "cancelled"
             and ms <= add_months(d(o["order_date"]), int(o["tenure_months"])) < nxt]
    mrr = sum(rent[int(o["order_id"])] for o in act)
    if (len(act), len(ended)) != sub[m][:2] or abs(mrr - sub[m][2]) > 1:
        ok = False
        print("   mismatch", m, (len(act), len(ended), mrr), sub[m])
check("active subscriptions, ended subscriptions and MRR match for every month", ok)

# 3. on-time delivery per city
by_city = defaultdict(lambda: [0, 0])
for r in deliv_raw:
    o = orders[int(r["order_id"])]
    if not r["delivered_date"] or d(r["delivered_date"]) < d(o["order_date"]):
        continue
    c = customers[int(o["customer_id"])]
    by_city[c][1] += 1
    by_city[c][0] += d(r["delivered_date"]) <= d(r["promised_date"])
sql_otd = {c: v for c, v in con.execute("SELECT city, on_time_delivery_rate FROM kpi_city")}
check("on-time delivery rate matches for every city",
      all(abs(sql_otd[c] - by_city[c][0] / by_city[c][1]) < 5e-5 for c in by_city))

# 4. reconciliation of rows
n_clean = con.execute("SELECT COUNT(*) FROM v_payments").fetchone()[0]
check("payments: SQL clean row count equals independent Python clean row count",
      n_clean == len(pay),
      f"(raw {len(pay_raw)}, clean {n_clean}, excluded {len(pay_raw) - n_clean})")
check("no customer lost by the city join", con.execute("SELECT COUNT(*) FROM v_customers").fetchone()[0] == len(customers))
check("no order lost by the city join", con.execute("SELECT COUNT(*) FROM v_orders").fetchone()[0] == len(orders))
check("billed in KPI = sum of clean payments",
      abs(con.execute("SELECT SUM(billed) FROM kpi_collections_monthly").fetchone()[0] - sum(float(r["amount"]) for r in pay)) < len(months))

# 5. internal consistency / sanity
a_end = [r[0] for r in con.execute("SELECT active_end FROM kpi_subscriptions_monthly ORDER BY month")]
a_start = [r[0] for r in con.execute("SELECT active_start FROM kpi_subscriptions_monthly ORDER BY month")]
check("active_end(month) = active_start(next month)", a_end[:-1] == a_start[1:])
cat_mrr = con.execute("SELECT SUM(mrr) FROM kpi_category_mrr").fetchone()[0]
last_mrr = con.execute("SELECT mrr FROM kpi_subscriptions_monthly ORDER BY month DESC LIMIT 1").fetchone()[0]
check("MRR by category sums to total MRR", abs(cat_mrr - last_mrr) < 1, f"({cat_mrr:,.0f} vs {last_mrr:,.0f})")
unpaid = sum(float(r["amount"]) for r in pay if r["status"] != "paid")
ageing = con.execute("SELECT SUM(outstanding) FROM kpi_ageing").fetchone()[0]
check("ageing buckets sum to total unpaid", abs(unpaid - ageing) < 5, f"({ageing:,.0f})")
check("all rates are within 0..1", all(
    0 <= v <= 1 for (v,) in con.execute(
        "SELECT collection_rate FROM kpi_collections_monthly UNION ALL SELECT churn_rate FROM kpi_subscriptions_monthly WHERE churn_rate IS NOT NULL "
        "UNION ALL SELECT on_time_rate FROM kpi_delivery_monthly")))
check("collected never exceeds billed", con.execute("SELECT COUNT(*) FROM kpi_collections_monthly WHERE collected > billed").fetchone()[0] == 0)
check("no payment due after the as-of date", con.execute("SELECT COUNT(*) FROM v_payments WHERE due_date > ?", (ASOF.isoformat(),)).fetchone()[0] == 0)

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
