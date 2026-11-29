PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS dim_customer (
    customer_key INTEGER PRIMARY KEY,
    customer_id TEXT NOT NULL UNIQUE,
    customer_name TEXT NOT NULL,
    country TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dim_product (
    product_key INTEGER PRIMARY KEY,
    product_id TEXT NOT NULL UNIQUE,
    product_name TEXT NOT NULL,
    category TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dim_date (
    date_key INTEGER PRIMARY KEY,
    full_date TEXT NOT NULL UNIQUE,
    year INTEGER NOT NULL,
    month INTEGER NOT NULL,
    day INTEGER NOT NULL
);
-- Grain: one order containing exactly one product (a deliberate demo constraint).
CREATE TABLE IF NOT EXISTS fact_sales (
    order_id TEXT PRIMARY KEY,
    customer_key INTEGER NOT NULL REFERENCES dim_customer(customer_key),
    product_key INTEGER NOT NULL REFERENCES dim_product(product_key),
    date_key INTEGER NOT NULL REFERENCES dim_date(date_key),
    quantity INTEGER NOT NULL CHECK(quantity > 0),
    unit_price_cents INTEGER NOT NULL CHECK(unit_price_cents > 0),
    revenue_cents INTEGER NOT NULL CHECK(revenue_cents = quantity * unit_price_cents),
    currency TEXT NOT NULL CHECK(currency = 'PLN'),
    source_updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    input_rows INTEGER NOT NULL,
    rejected_rows INTEGER NOT NULL,
    duplicate_rows INTEGER NOT NULL,
    accepted_orders INTEGER NOT NULL,
    inserted_orders INTEGER NOT NULL,
    updated_orders INTEGER NOT NULL,
    skipped_orders INTEGER NOT NULL,
    total_orders INTEGER NOT NULL
);

CREATE VIEW IF NOT EXISTS monthly_sales AS
SELECT printf('%04d-%02d', d.year, d.month) AS month,
       COUNT(*) AS orders,
       SUM(f.quantity) AS units,
       SUM(f.revenue_cents) AS revenue_cents,
       ROUND(SUM(f.revenue_cents) / 100.0, 2) AS revenue_pln,
       ROUND(SUM(f.revenue_cents) / 100.0 / COUNT(*), 2) AS average_order_pln
FROM fact_sales f JOIN dim_date d USING(date_key)
GROUP BY d.year, d.month;

CREATE VIEW IF NOT EXISTS category_sales AS
SELECT p.category, COUNT(*) AS orders, SUM(f.revenue_cents) AS revenue_cents,
       ROUND(SUM(f.revenue_cents) / 100.0, 2) AS revenue_pln,
       ROUND(100.0 * SUM(f.revenue_cents) /
             SUM(SUM(f.revenue_cents)) OVER (), 2) AS revenue_share_pct,
       DENSE_RANK() OVER (ORDER BY SUM(f.revenue_cents) DESC) AS revenue_rank
FROM fact_sales f JOIN dim_product p USING(product_key)
GROUP BY p.category;

CREATE VIEW IF NOT EXISTS customer_sales AS
SELECT c.customer_id, c.customer_name, c.country,
       COUNT(*) AS orders, SUM(f.revenue_cents) AS revenue_cents,
       ROUND(SUM(f.revenue_cents) / 100.0, 2) AS revenue_pln,
       CASE WHEN COUNT(*) >= 30 THEN 'Frequent' ELSE 'Occasional' END AS segment
FROM fact_sales f JOIN dim_customer c USING(customer_key)
GROUP BY c.customer_key;
