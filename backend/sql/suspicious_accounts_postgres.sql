-- Suspicious account detection (PostgreSQL)
-- Rule: account logs in from multiple server nodes, then creates high-value orders in a short window.

WITH login_events AS (
  SELECT
    o.user_id,
    l.server_node,
    l.created_at AS login_time
  FROM system_logs l
  JOIN orders o ON o.trace_id = l.trace_id
  WHERE l.api_path = '/login'
    AND l.status_code = 200
    AND l.created_at >= NOW() - INTERVAL '24 hours'
),
multi_node_login AS (
  SELECT
    user_id,
    MIN(login_time) AS first_login_time,
    MAX(login_time) AS last_login_time,
    COUNT(DISTINCT server_node) AS node_count
  FROM login_events
  GROUP BY user_id
  HAVING COUNT(DISTINCT server_node) >= 2
     AND MAX(login_time) - MIN(login_time) <= INTERVAL '30 minutes'
),
high_value_trade AS (
  SELECT
    user_id,
    SUM(amount) AS total_amount,
    COUNT(*) AS order_count,
    MIN(created_at) AS first_order_time,
    MAX(created_at) AS last_order_time
  FROM orders
  WHERE status IN ('paid', 'completed')
    AND created_at >= NOW() - INTERVAL '24 hours'
  GROUP BY user_id
  HAVING SUM(amount) >= 10000
     AND MAX(created_at) - MIN(created_at) <= INTERVAL '30 minutes'
)
SELECT
  u.id AS user_id,
  u.username,
  u.email,
  u.city,
  m.node_count,
  m.first_login_time,
  m.last_login_time,
  h.total_amount,
  h.order_count,
  h.first_order_time,
  h.last_order_time
FROM multi_node_login m
JOIN high_value_trade h ON h.user_id = m.user_id
JOIN users u ON u.id = m.user_id
ORDER BY h.total_amount DESC, m.node_count DESC;