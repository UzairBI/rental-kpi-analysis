"""Read the KPI views and write a self-contained dashboard (output/dashboard.html).
The 'Findings' text is generated from the numbers, so it cannot drift from the data."""
import json
import sqlite3

from config import ASOF, DB, OUT

con = sqlite3.connect(DB)
con.row_factory = sqlite3.Row


def q(sql):
    return [dict(r) for r in con.execute(sql)]


coll = q("SELECT * FROM kpi_collections_monthly ORDER BY month")
subs = q("SELECT * FROM kpi_subscriptions_monthly ORDER BY month")
city = q("SELECT * FROM kpi_city ORDER BY orders DESC")
cat = q("SELECT * FROM kpi_category_mrr ORDER BY mrr DESC")
deliv = q("SELECT * FROM kpi_delivery_monthly ORDER BY month")
order = {"0-30": 0, "31-60": 1, "61-90": 2, "90+": 3}
ageing = sorted(q("SELECT * FROM kpi_ageing"), key=lambda r: order[r["bucket"]])
dq = q("SELECT * FROM dq_results")
cust = q("SELECT * FROM kpi_customers")[0]

last, prev12 = subs[-1], subs[-13]
mature = [r for r in coll if r["mature"]]
tot_out = sum(a["outstanding"] for a in ageing)
old_out = sum(a["outstanding"] for a in ageing if a["bucket"] in ("61-90", "90+"))
best_c = max(city, key=lambda r: r["collection_rate"])
worst_c = min(city, key=lambda r: r["collection_rate"])
slow_c = min(city, key=lambda r: r["on_time_delivery_rate"])
fast_c = max(city, key=lambda r: r["on_time_delivery_rate"])
high_cancel = max(city, key=lambda r: r["cancellation_rate"])
churn6 = [r["churn_rate"] for r in subs[-6:] if r["churn_rate"] is not None]
churn_avg = sum(churn6) / len(churn6)
top_cat = cat[0]
cat_share = top_cat["mrr"] / sum(c["mrr"] for c in cat)
otd_overall = sum(r["on_time_rate"] * r["delivered"] for r in deliv) / sum(r["delivered"] for r in deliv)
excluded = {r["check_name"]: r["rows_flagged"] for r in dq}

pct = lambda x: f"{x * 100:.1f}%"
inr = lambda x: f"Rs {x:,.0f}"

findings = [
    f"MRR is {inr(last['mrr'])} across {last['active_end']:,} active subscriptions, "
    f"{(last['mrr'] / prev12['mrr'] - 1) * 100:+.0f}% vs the same month a year earlier ({inr(prev12['mrr'])}).",
    f"Collection rate on matured invoices averages {pct(sum(r['collected'] for r in mature) / sum(r['billed'] for r in mature))}. "
    f"{worst_c['city']} is weakest at {pct(worst_c['collection_rate'])} versus {best_c['city']} at {pct(best_c['collection_rate'])}.",
    f"{inr(tot_out)} is unpaid; {pct(old_out / tot_out)} of it is more than 60 days past due.",
    f"{slow_c['city']} has the lowest on-time delivery ({pct(slow_c['on_time_delivery_rate'])}) vs {fast_c['city']} "
    f"({pct(fast_c['on_time_delivery_rate'])}). Company-wide: {pct(otd_overall)}.",
    f"{high_cancel['city']} has the highest order-cancellation rate ({pct(high_cancel['cancellation_rate'])}).",
    f"Average monthly non-renewal (churn) over the last 6 months is {pct(churn_avg)} of active subscriptions. "
    f"{pct(cust['repeat_rate'])} of customers have 2+ orders.",
    f"{top_cat['category']} is the largest category at {pct(cat_share)} of MRR.",
]
actions = [
    f"Collections: run dunning (reminder + retry) on the 31-60 day bucket first, before it rolls into 61+; start in {worst_c['city']}.",
    f"Delivery: review hub capacity and slot promises in {slow_c['city']}, where lateness is worst.",
    f"Cancellations: sample cancelled {high_cancel['city']} orders and find the top reason (pricing, stock, delivery wait).",
    "Renewals: contact subscriptions 30 days before end_date; non-renewal is the main churn lever.",
    f"Data quality: fix at source, because {excluded['duplicate_payments']} duplicate and {excluded['non_positive_amount']} "
    f"negative-amount payment rows were excluded from KPIs.",
]

data = dict(asof=ASOF.isoformat(), coll=coll, subs=subs, city=city, cat=cat, deliv=deliv, ageing=ageing, dq=dq,
            findings=findings, actions=actions,
            tiles=[("MRR", inr(last["mrr"])), ("Active subscriptions", f"{last['active_end']:,}"),
                   ("Collection rate (matured)", pct(sum(r['collected'] for r in mature) / sum(r['billed'] for r in mature))),
                   ("On-time delivery", pct(otd_overall)), ("Unpaid receivables", inr(tot_out)),
                   ("Avg monthly churn (6m)", pct(churn_avg))])

html = open(OUT.parent / "dashboard_template.html", encoding="utf-8").read().replace("__DATA__", json.dumps(data))
(OUT / "dashboard.html").write_text(html, encoding="utf-8")
print("wrote", OUT / "dashboard.html")
for f in findings:
    print(" -", f)
