-- PostgreSQL: orders data cleaning
-- Goal: build clean table with deduplication and null filtering

BEGIN;

DROP TABLE IF EXISTS orders_rejects;
CREATE TABLE orders_rejects AS
SELECT *
FROM orders
WHERE user_id IS NULL
   OR product_id IS NULL
   OR amount IS NULL
   OR status IS NULL
   OR created_at IS NULL
   OR status NOT IN ('pending', 'paid', 'completed', 'cancelled');

DROP TABLE IF EXISTS orders_clean;
CREATE TABLE orders_clean AS
WITH ranked AS (
  SELECT
    o.*,
    ROW_NUMBER() OVER (PARTITION BY o.trace_id ORDER BY o.created_at ASC, o.id ASC) AS rn
  FROM orders o
  WHERE o.user_id IS NOT NULL
    AND o.product_id IS NOT NULL
    AND o.amount IS NOT NULL
    AND o.status IS NOT NULL
    AND o.created_at IS NOT NULL
    AND o.status IN ('pending', 'paid', 'completed', 'cancelled')
)
SELECT
  id,
  user_id,
  product_id,
  quantity,
  amount,
  status,
  pay_duration_ms,
  trace_id,
  api_path,
  server_node,
  created_at
FROM ranked
WHERE rn = 1;

CREATE UNIQUE INDEX IF NOT EXISTS uq_orders_clean_trace_id ON orders_clean(trace_id);
CREATE INDEX IF NOT EXISTS idx_orders_clean_created_status ON orders_clean(created_at, status);
CREATE INDEX IF NOT EXISTS idx_orders_clean_user_created ON orders_clean(user_id, created_at);

COMMIT;

-- Validation
SELECT COUNT(*) AS raw_count FROM orders;
SELECT COUNT(*) AS rejects_count FROM orders_rejects;
SELECT COUNT(*) AS clean_count FROM orders_clean;