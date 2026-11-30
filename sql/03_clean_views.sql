-- Cleaned layer: every KPI reads from these views, never from raw_* tables.
DROP VIEW IF EXISTS v_customers;
DROP VIEW IF EXISTS v_orders;
DROP VIEW IF EXISTS v_payments;
DROP VIEW IF EXISTS v_deliveries;

CREATE VIEW v_customers AS
SELECT c.customer_id, m.city, c.signup_date
FROM raw_customers c
JOIN city_map m ON m.raw_key = LOWER(TRIM(c.city));

-- One row per order. monthly_rent = SUM(qty * unit rent) over its items.
-- Subscription is live on [order_date, end_date).
CREATE VIEW v_orders AS
SELECT o.order_id, o.customer_id, c.city, o.order_date, o.tenure_months, o.status,
       date(o.order_date, '+' || o.tenure_months || ' months') AS end_date,
       (SELECT SUM(i.qty * i.monthly_rent) FROM raw_order_items i WHERE i.order_id = o.order_id) AS monthly_rent
FROM raw_orders o
JOIN v_customers c ON c.customer_id = o.customer_id;

CREATE VIEW v_payments AS
SELECT p.*
FROM raw_payments p
WHERE p.amount > 0
  AND p.order_id IN (SELECT order_id FROM raw_orders)
  AND NOT EXISTS (SELECT 1 FROM raw_payments q
                   WHERE q.order_id = p.order_id AND q.due_date = p.due_date AND q.payment_id < p.payment_id);

CREATE VIEW v_deliveries AS
SELECT d.delivery_id, d.order_id, o.city, d.promised_date,
       NULLIF(d.delivered_date, '') AS delivered_date,
       CASE WHEN NULLIF(d.delivered_date, '') IS NULL THEN NULL
            WHEN d.delivered_date <= d.promised_date THEN 1 ELSE 0 END AS on_time
FROM raw_deliveries d
JOIN v_orders o ON o.order_id = d.order_id
WHERE IFNULL(d.delivered_date, '') = '' OR d.delivered_date >= o.order_date;
