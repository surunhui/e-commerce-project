-- PostgreSQL: create indexes for large-volume analytics workload
-- Run during low traffic. For online build on hot systems, prefer CREATE INDEX CONCURRENTLY.

CREATE INDEX IF NOT EXISTS idx_orders_created_status ON orders (created_at, status);
CREATE INDEX IF NOT EXISTS idx_orders_user_created ON orders (user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_orders_product_status ON orders (product_id, status);
CREATE INDEX IF NOT EXISTS idx_orders_server_created ON orders (server_node, created_at);

CREATE INDEX IF NOT EXISTS idx_logs_created_status ON system_logs (created_at, status_code);
CREATE INDEX IF NOT EXISTS idx_logs_created_api_node ON system_logs (created_at, api_path, server_node);
CREATE INDEX IF NOT EXISTS idx_logs_trace_response ON system_logs (trace_id, response_time_ms);
CREATE INDEX IF NOT EXISTS idx_logs_api_response ON system_logs (api_path, response_time_ms);

CREATE INDEX IF NOT EXISTS idx_products_category ON products (category);