-- Data-quality checks on the RAW tables. One row per check; results land in dq_results.
-- Every flagged row is either excluded or corrected in 03_clean_views.sql (see 'treatment').
DROP TABLE IF EXISTS dq_results;
CREATE TABLE dq_results (check_name TEXT, rule TEXT, rows_flagged INTEGER, rows_total INTEGER, treatment TEXT);

INSERT INTO dq_results
SELECT 'duplicate_payments',
       'Same order_id + due_date appears more than once',
       (SELECT COUNT(*) FROM raw_payments p
         WHERE EXISTS (SELECT 1 FROM raw_payments q
                        WHERE q.order_id = p.order_id AND q.due_date = p.due_date AND q.payment_id < p.payment_id)),
       (SELECT COUNT(*) FROM raw_payments),
       'Keep lowest payment_id, exclude the rest';

INSERT INTO dq_results
SELECT 'non_positive_amount', 'Payment amount <= 0 (likely sign error)',
       (SELECT COUNT(*) FROM raw_payments WHERE amount <= 0),
       (SELECT COUNT(*) FROM raw_payments),
       'Excluded from KPIs and listed for source-system review (not silently flipped)';

INSERT INTO dq_results
SELECT 'orphan_payments', 'Payment references an order_id that does not exist',
       (SELECT COUNT(*) FROM raw_payments WHERE order_id NOT IN (SELECT order_id FROM raw_orders)),
       (SELECT COUNT(*) FROM raw_payments),
       'Excluded from KPIs';

INSERT INTO dq_results
SELECT 'payment_amount_vs_order_rent',
       'Payment amount differs from the order monthly rent (items total), ignoring non-positive amounts',
       (SELECT COUNT(*) FROM raw_payments p
          JOIN (SELECT order_id, SUM(qty * monthly_rent) AS rent FROM raw_order_items GROUP BY order_id) o USING (order_id)
         WHERE p.amount > 0 AND ROUND(p.amount, 2) <> ROUND(o.rent, 2)),
       (SELECT COUNT(*) FROM raw_payments),
       'None needed if 0; investigate pricing/billing mismatch otherwise';

INSERT INTO dq_results
SELECT 'paid_status_consistency',
       'status = paid but paid_date empty, or status <> paid but paid_date present',
       (SELECT COUNT(*) FROM raw_payments
         WHERE (status = 'paid' AND IFNULL(paid_date, '') = '') OR (status <> 'paid' AND IFNULL(paid_date, '') <> '')),
       (SELECT COUNT(*) FROM raw_payments),
       'None needed if 0';

INSERT INTO dq_results
SELECT 'payments_on_cancelled_orders', 'Payment exists for a cancelled order',
       (SELECT COUNT(*) FROM raw_payments p JOIN raw_orders o USING (order_id) WHERE o.status = 'cancelled'),
       (SELECT COUNT(*) FROM raw_payments),
       'None needed if 0';

INSERT INTO dq_results
SELECT 'delivery_before_order', 'delivered_date earlier than order_date (date-entry error)',
       (SELECT COUNT(*) FROM raw_deliveries d JOIN raw_orders o USING (order_id)
         WHERE d.delivered_date <> '' AND d.delivered_date < o.order_date),
       (SELECT COUNT(*) FROM raw_deliveries),
       'Excluded from on-time delivery KPI';

INSERT INTO dq_results
SELECT 'city_name_variants', 'Customer city is not the canonical spelling (case, spaces, Bangalore/Gurgaon)',
       (SELECT COUNT(*) FROM raw_customers c JOIN city_map m ON m.raw_key = LOWER(TRIM(c.city)) WHERE c.city <> m.city),
       (SELECT COUNT(*) FROM raw_customers),
       'Standardised through city_map';

INSERT INTO dq_results
SELECT 'unmapped_city', 'Customer city has no entry in city_map',
       (SELECT COUNT(*) FROM raw_customers c WHERE LOWER(TRIM(c.city)) NOT IN (SELECT raw_key FROM city_map)),
       (SELECT COUNT(*) FROM raw_customers),
       'Would be dropped by the inner join, so must be 0';

INSERT INTO dq_results
SELECT 'orders_without_items', 'Order has no line items',
       (SELECT COUNT(*) FROM raw_orders WHERE order_id NOT IN (SELECT order_id FROM raw_order_items)),
       (SELECT COUNT(*) FROM raw_orders),
       'None needed if 0';
