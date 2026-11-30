-- Raw landing tables (loaded as-is from CSV) + reference data.
DROP TABLE IF EXISTS raw_customers;
DROP TABLE IF EXISTS raw_products;
DROP TABLE IF EXISTS raw_orders;
DROP TABLE IF EXISTS raw_order_items;
DROP TABLE IF EXISTS raw_payments;
DROP TABLE IF EXISTS raw_deliveries;
DROP TABLE IF EXISTS params;
DROP TABLE IF EXISTS city_map;

CREATE TABLE raw_customers   (customer_id INTEGER PRIMARY KEY, name TEXT, city TEXT, signup_date TEXT, email TEXT);
CREATE TABLE raw_products    (product_id INTEGER PRIMARY KEY, category TEXT, product_name TEXT, list_monthly_rent REAL);
CREATE TABLE raw_orders      (order_id INTEGER PRIMARY KEY, customer_id INTEGER, order_date TEXT, tenure_months INTEGER, status TEXT);
CREATE TABLE raw_order_items (item_id INTEGER PRIMARY KEY, order_id INTEGER, product_id INTEGER, qty INTEGER, monthly_rent REAL);
CREATE TABLE raw_payments    (payment_id INTEGER PRIMARY KEY, order_id INTEGER, due_date TEXT, paid_date TEXT, amount REAL, status TEXT);
CREATE TABLE raw_deliveries  (delivery_id INTEGER PRIMARY KEY, order_id INTEGER, promised_date TEXT, delivered_date TEXT);

CREATE INDEX ix_items_order    ON raw_order_items(order_id);
CREATE INDEX ix_payments_order ON raw_payments(order_id, due_date);
CREATE INDEX ix_deliv_order    ON raw_deliveries(order_id);

CREATE TABLE params (asof TEXT);   -- the "as of" date for every KPI; inserted by build_db.py

-- Canonical city names. Key = LOWER(TRIM(raw city)).
CREATE TABLE city_map (raw_key TEXT PRIMARY KEY, city TEXT);
INSERT INTO city_map VALUES
 ('bengaluru','Bengaluru'), ('bangalore','Bengaluru'),
 ('gurugram','Gurugram'),   ('gurgaon','Gurugram'),
 ('mumbai','Mumbai'), ('delhi','Delhi'), ('pune','Pune'), ('hyderabad','Hyderabad');
