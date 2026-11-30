"""Generate a SYNTHETIC furniture-rental dataset (customers, orders, items, payments, deliveries).

The data is random (seeded, so reproducible) and deliberately contains realistic defects
(duplicate payments, sign errors, orphan rows, messy city names, impossible dates)
so the SQL data-quality layer has something real to catch.
"""
import csv
import random
from datetime import date, timedelta

from config import ASOF, DATA, SEED, START

random.seed(SEED)
DATA.mkdir(exist_ok=True)

# city: (share of customers, P(pay within 5 days), mean extra delivery delay in days)
CITIES = {
    "Bengaluru": (0.30, 0.93, -1.1),
    "Gurugram": (0.20, 0.90, -0.9),
    "Mumbai": (0.18, 0.91, -0.8),
    "Delhi": (0.15, 0.84, -0.4),
    "Pune": (0.10, 0.94, -1.2),
    "Hyderabad": (0.07, 0.92, -0.9),
}
CATEGORIES = {  # category: (rent low, rent high, products)
    "Beds": (800, 1800, ["Queen Bed", "King Bed", "Single Bed", "Bunk Bed", "Storage Bed"]),
    "Sofas": (900, 2200, ["3-Seater Sofa", "L-Shape Sofa", "2-Seater Sofa", "Recliner", "Sofa Cum Bed"]),
    "Wardrobes": (700, 1500, ["2-Door Wardrobe", "3-Door Wardrobe", "Sliding Wardrobe", "Open Wardrobe"]),
    "Dining": (1000, 2500, ["4-Seater Dining Set", "6-Seater Dining Set", "Bar Table", "Dining Bench"]),
    "Appliances": (600, 1400, ["Fridge 190L", "Fridge 260L", "Washing Machine", "Microwave", "AC 1.5T"]),
    "Study": (300, 800, ["Study Table", "Office Chair", "Bookshelf", "Gaming Chair"]),
}
TENURES = [3, 6, 12]
TENURE_DISCOUNT = {3: 1.00, 6: 0.92, 12: 0.85}


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, d.day)  # day <= 28 by construction, no overflow


def rand_date(a, b):
    return a + timedelta(days=random.randint(0, (b - a).days))


def write(name, header, rows):
    with open(DATA / name, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(f"  {name}: {len(rows):,} rows")


# ---- products
products = []
pid = 0
for cat, (lo, hi, names) in CATEGORIES.items():
    for n in names:
        pid += 1
        products.append((pid, cat, n, round(random.uniform(lo, hi) / 10) * 10))

# ---- customers (city names clean here; messiness injected on write)
city_names = list(CITIES)
city_w = [CITIES[c][0] for c in city_names]
customers = []
for cid in range(1, 3001):
    city = random.choices(city_names, city_w)[0]
    signup = rand_date(START, ASOF - timedelta(days=10))
    customers.append([cid, f"Customer {cid}", city, signup, f"user{cid}@example.com"])
cust_city = {c[0]: c[2] for c in customers}

# ---- orders, items, payments, deliveries
orders, items, payments, deliveries = [], [], [], []
oid = iid = payid = delid = 0

for cid, _, city, signup, _ in customers:
    n_orders = random.choices([1, 2, 3], [0.60, 0.28, 0.12])[0]
    first_order = None
    for k in range(n_orders):
        oid += 1
        if k == 0:  # first order shortly after signup, repeat orders any time later
            d = min(signup + timedelta(days=random.randint(0, 30)), ASOF)
            first_order = d
        else:
            d = rand_date(first_order, ASOF)
        d = d.replace(day=min(d.day, 28))
        tenure = random.choices(TENURES, [0.25, 0.35, 0.40])[0]
        end = add_months(d, tenure)
        cancelled = random.random() < (0.07 if city == "Delhi" else 0.04)
        status = "cancelled" if cancelled else ("closed" if end <= ASOF else "active")
        orders.append((oid, cid, d, tenure, status))

        rent_total = 0
        for _ in range(random.choices([1, 2, 3, 4], [0.45, 0.30, 0.17, 0.08])[0]):
            iid += 1
            prod = random.choice(products)
            qty = random.choices([1, 2], [0.9, 0.1])[0]
            rent = round(prod[3] * TENURE_DISCOUNT[tenure])
            items.append((iid, oid, prod[0], qty, rent))
            rent_total += qty * rent
        if cancelled:
            continue

        # monthly payments, only those already due
        p_on_time = CITIES[city][1]
        for m in range(tenure):
            due = add_months(d, m)
            if due > ASOF:
                break
            payid += 1
            r = random.random()
            if r < p_on_time:
                paid = due + timedelta(days=random.randint(0, 5))
            elif r < p_on_time + (1 - p_on_time) * 0.6:
                paid = due + timedelta(days=random.randint(6, 40))
            else:
                paid = None
            if paid is not None and paid > ASOF:
                paid = None
            if paid is not None:
                status_p = "paid"
            else:
                status_p = "failed" if random.random() < 0.15 else "pending"
            payments.append([payid, oid, due, paid or "", rent_total, status_p])

        # delivery
        promised = d + timedelta(days=random.randint(2, 5))
        delay = max(0, round(random.gauss(CITIES[city][2], 1.2)))
        delivered = promised + timedelta(days=delay)
        deliveries.append([delid := delid + 1, oid, promised, delivered if delivered <= ASOF else ""])

# ---- inject defects -----------------------------------------------------------
# 1) duplicate payment rows (same order_id + due_date, new payment_id)
for row in random.sample(payments, int(len(payments) * 0.01)):
    payid += 1
    payments.append([payid] + row[1:])
# 2) sign errors: negative amounts
for row in random.sample(payments, int(len(payments) * 0.004)):
    row[4] = -row[4]
# 3) orphan payments pointing at non-existent orders
for _ in range(8):
    payid += 1
    payments.append([payid, 900000 + payid, ASOF - timedelta(days=random.randint(5, 200)), "", 1200, "pending"])
# 4) deliveries recorded before the order existed (date-entry errors)
order_date = {o[0]: o[2] for o in orders}
for row in random.sample(deliveries, 6):
    row[3] = order_date[row[1]] - timedelta(days=random.randint(1, 30))
# 5) messy city names
variants = {"Bengaluru": ["Bangalore", "bengaluru ", "BANGALORE"], "Gurugram": ["Gurgaon", "gurugram", " Gurugram"],
            "Mumbai": ["mumbai", "MUMBAI "], "Delhi": ["delhi", "Delhi "], "Pune": ["pune "], "Hyderabad": ["hyderabad"]}
for c in random.sample(customers, int(len(customers) * 0.08)):
    c[2] = random.choice(variants[c[2]])

random.shuffle(payments)
payments.sort(key=lambda r: r[0])

print("Writing CSVs to", DATA)
write("customers.csv", ["customer_id", "name", "city", "signup_date", "email"], customers)
write("products.csv", ["product_id", "category", "product_name", "list_monthly_rent"], products)
write("orders.csv", ["order_id", "customer_id", "order_date", "tenure_months", "status"], orders)
write("order_items.csv", ["item_id", "order_id", "product_id", "qty", "monthly_rent"], items)
write("payments.csv", ["payment_id", "order_id", "due_date", "paid_date", "amount", "status"], payments)
write("deliveries.csv", ["delivery_id", "order_id", "promised_date", "delivered_date"], deliveries)
