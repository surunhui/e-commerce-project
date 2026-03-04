-- MySQL 8+: create indexes for large-volume analytics workload
-- Use ALGORITHM=INPLACE, LOCK=NONE where supported by engine/version.

CREATE INDEX idx_orders_created_status ON orders (created_at, status);
CREATE INDEX idx_orders_user_created ON orders (user_id, created_at);
CREATE INDEX idx_orders_product_status ON orders (product_id, status);
CREATE INDEX idx_orders_server_created ON orders (server_node, created_at);

CREATE INDEX idx_logs_created_status ON system_logs (created_at, status_code);
CREATE INDEX idx_logs_created_api_node ON system_logs (created_at, api_path, server_node);
CREATE INDEX idx_logs_trace_response ON system_logs (trace_id, response_time_ms);
CREATE INDEX idx_logs_api_response ON system_logs (api_path, response_time_ms);

CREATE INDEX idx_products_category ON products (category);