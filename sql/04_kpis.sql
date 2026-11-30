-- Business KPIs. All numbers are as of params.asof.
DROP VIEW IF EXISTS v_months;
DROP VIEW IF EXISTS kpi_collections_monthly;
DROP VIEW IF EXISTS kpi_subscriptions_monthly;
DROP VIEW IF EXISTS kpi_city;
DROP VIEW IF EXISTS kpi_category_mrr;
DROP VIEW IF EXISTS kpi_delivery_monthly;
DROP VIEW IF EXISTS kpi_ageing;
DROP VIEW IF EXISTS kpi_customers;

-- Calendar spine: one row per month from Jan-2025 to the as-of month.
CREATE VIEW v_months AS
WITH RECURSIVE m(ms) AS (
  SELECT '2025-01-01'
  UNION ALL
  SELECT date(ms, '+1 month') FROM m WHERE ms < (SELECT date(asof, 'start of month') FROM params)
)
SELECT ms AS month_start, date(ms, '+1 month') AS next_start, substr(ms, 1, 7) AS month FROM m;

-- 1. Billed vs collected, by due month.
--    collection_rate = collected / billed. `mature` = at least 30 days have passed since month end,
--    so the rate is not distorted by invoices that simply have not had time to be paid yet.
CREATE VIEW kpi_collections_monthly AS
SELECT substr(p.due_date, 1, 7) AS month,
       ROUND(SUM(p.amount), 0) AS billed,
       ROUND(SUM(CASE WHEN p.status = 'paid' THEN p.amount ELSE 0 END), 0) AS collected,
       ROUND(1.0 * SUM(CASE WHEN p.status = 'paid' THEN p.amount ELSE 0 END) / SUM(p.amount), 4) AS collection_rate,
       CASE WHEN date(m.next_start, '+30 days') <= (SELECT asof FROM params) THEN 1 ELSE 0 END AS mature
FROM v_payments p
JOIN v_months m ON m.month = substr(p.due_date, 1, 7)
GROUP BY 1;

-- 2. Subscriptions: new, active, ended (non-renewal) and MRR (monthly rent of active orders at month end).
--    churn_rate = subscriptions that reached end_date in the month / subscriptions active at month start.
CREATE VIEW kpi_subscriptions_monthly AS
SELECT m.month,
  (SELECT COUNT(*) FROM v_orders o WHERE o.status <> 'cancelled' AND substr(o.order_date, 1, 7) = m.month) AS new_orders,
  (SELECT COUNT(*) FROM v_orders o WHERE o.status = 'cancelled' AND substr(o.order_date, 1, 7) = m.month) AS cancelled_orders,
  (SELECT COUNT(*) FROM v_orders o WHERE o.status <> 'cancelled' AND o.order_date < m.month_start AND o.end_date >= m.month_start) AS active_start,
  (SELECT COUNT(*) FROM v_orders o WHERE o.status <> 'cancelled' AND o.end_date >= m.month_start AND o.end_date < m.next_start) AS ended,
  (SELECT COUNT(*) FROM v_orders o WHERE o.status <> 'cancelled' AND o.order_date < m.next_start AND o.end_date >= m.next_start) AS active_end,
  (SELECT ROUND(IFNULL(SUM(o.monthly_rent), 0), 0) FROM v_orders o WHERE o.status <> 'cancelled' AND o.order_date < m.next_start AND o.end_date >= m.next_start) AS mrr,
  ROUND(1.0 * (SELECT COUNT(*) FROM v_orders o WHERE o.status <> 'cancelled' AND o.end_date >= m.month_start AND o.end_date < m.next_start)
        / NULLIF((SELECT COUNT(*) FROM v_orders o WHERE o.status <> 'cancelled' AND o.order_date < m.month_start AND o.end_date >= m.month_start), 0), 4) AS churn_rate
FROM v_months m;

-- 3. City scorecard.
CREATE VIEW kpi_city AS
SELECT c.city,
  (SELECT COUNT(*) FROM v_orders o WHERE o.city = c.city AND o.status <> 'cancelled') AS orders,
  (SELECT ROUND(AVG(o.monthly_rent), 0) FROM v_orders o WHERE o.city = c.city AND o.status <> 'cancelled') AS avg_monthly_order_value,
  (SELECT ROUND(1.0 * SUM(o.status = 'cancelled') / COUNT(*), 4) FROM v_orders o WHERE o.city = c.city) AS cancellation_rate,
  (SELECT ROUND(1.0 * SUM(CASE WHEN p.status = 'paid' THEN p.amount ELSE 0 END) / SUM(p.amount), 4)
     FROM v_payments p JOIN v_orders o ON o.order_id = p.order_id WHERE o.city = c.city) AS collection_rate,
  (SELECT ROUND(SUM(CASE WHEN p.status <> 'paid' THEN p.amount ELSE 0 END), 0)
     FROM v_payments p JOIN v_orders o ON o.order_id = p.order_id WHERE o.city = c.city) AS outstanding,
  (SELECT ROUND(1.0 * SUM(d.on_time) / COUNT(*), 4) FROM v_deliveries d WHERE d.city = c.city AND d.delivered_date IS NOT NULL) AS on_time_delivery_rate
FROM (SELECT DISTINCT city FROM city_map) c;

-- 4. MRR by product category (active subscriptions at as-of date).
CREATE VIEW kpi_category_mrr AS
SELECT pr.category,
       SUM(i.qty * i.monthly_rent) AS mrr,
       COUNT(DISTINCT o.order_id) AS active_orders
FROM v_orders o
JOIN raw_order_items i ON i.order_id = o.order_id
JOIN raw_products pr ON pr.product_id = i.product_id
WHERE o.status <> 'cancelled' AND o.order_date <= (SELECT asof FROM params) AND o.end_date > (SELECT asof FROM params)
GROUP BY pr.category;

-- 5. On-time delivery by promised month.
CREATE VIEW kpi_delivery_monthly AS
SELECT substr(promised_date, 1, 7) AS month,
       COUNT(*) AS delivered,
       ROUND(1.0 * SUM(on_time) / COUNT(*), 4) AS on_time_rate
FROM v_deliveries
WHERE delivered_date IS NOT NULL
GROUP BY 1;

-- 6. Receivables ageing: unpaid (pending/failed) payments by days past due at the as-of date.
CREATE VIEW kpi_ageing AS
SELECT CASE WHEN days <= 30 THEN '0-30' WHEN days <= 60 THEN '31-60' WHEN days <= 90 THEN '61-90' ELSE '90+' END AS bucket,
       COUNT(*) AS payments,
       ROUND(SUM(amount), 0) AS outstanding
FROM (SELECT p.amount, CAST(julianday(a.asof) - julianday(p.due_date) AS INTEGER) AS days
        FROM v_payments p, params a WHERE p.status <> 'paid')
GROUP BY 1;

-- 7. Repeat-customer rate: share of customers with a non-cancelled order who have 2 or more.
CREATE VIEW kpi_customers AS
SELECT COUNT(*) AS customers_with_orders,
       SUM(n >= 2) AS repeat_customers,
       ROUND(1.0 * SUM(n >= 2) / COUNT(*), 4) AS repeat_rate
FROM (SELECT customer_id, COUNT(*) AS n FROM v_orders WHERE status <> 'cancelled' GROUP BY customer_id);
