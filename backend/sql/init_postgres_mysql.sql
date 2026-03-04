-- E-Ops Dashboard schema (PostgreSQL / MySQL compatible style)

CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  username VARCHAR(64) NOT NULL,
  email VARCHAR(128) NOT NULL UNIQUE,
  city VARCHAR(64) NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS products (
  id INTEGER PRIMARY KEY,
  name VARCHAR(128) NOT NULL,
  category VARCHAR(64) NOT NULL,
  price DECIMAL(10,2) NOT NULL,
  stock INTEGER NOT NULL DEFAULT 0,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS orders (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL,
  product_id INTEGER NOT NULL,
  quantity INTEGER NOT NULL,
  amount DECIMAL(10,2) NOT NULL,
  status VARCHAR(32) NOT NULL,
  pay_duration_ms INTEGER NOT NULL,
  trace_id VARCHAR(64) NOT NULL UNIQUE,
  api_path VARCHAR(64) NOT NULL,
  server_node VARCHAR(64) NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (user_id) REFERENCES users(id),
  FOREIGN KEY (product_id) REFERENCES products(id)
);

CREATE TABLE IF NOT EXISTS system_logs (
  id INTEGER PRIMARY KEY,
  api_path VARCHAR(64) NOT NULL,
  status_code INTEGER NOT NULL,
  response_time_ms INTEGER NOT NULL,
  server_node VARCHAR(64) NOT NULL,
  trace_id VARCHAR(64) NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS alert_events (
  id INTEGER PRIMARY KEY,
  alert_type VARCHAR(64) NOT NULL,
  window_start TIMESTAMP NOT NULL,
  window_end TIMESTAMP NOT NULL,
  threshold_value DECIMAL(8,2) NOT NULL,
  observed_value DECIMAL(8,2) NOT NULL,
  total_requests INTEGER NOT NULL,
  error_requests INTEGER NOT NULL,
  sent INTEGER NOT NULL DEFAULT 0,
  message VARCHAR(512) NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS log_ingest_dlq (
  id INTEGER PRIMARY KEY,
  payload VARCHAR(4000) NOT NULL,
  reason VARCHAR(512) NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  status VARCHAR(32) NOT NULL DEFAULT 'failed',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS log_ingest_queue (
  id INTEGER PRIMARY KEY,
  payload VARCHAR(4000) NOT NULL,
  status VARCHAR(32) NOT NULL DEFAULT 'pending',
  attempts INTEGER NOT NULL DEFAULT 0,
  last_error VARCHAR(512) NOT NULL DEFAULT '',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_created_at ON orders(created_at);
CREATE INDEX IF NOT EXISTS idx_orders_created_status ON orders(created_at, status);
CREATE INDEX IF NOT EXISTS idx_orders_user_created ON orders(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_orders_product_status ON orders(product_id, status);
CREATE INDEX IF NOT EXISTS idx_orders_server_created ON orders(server_node, created_at);

CREATE INDEX IF NOT EXISTS idx_products_category ON products(category);

CREATE INDEX IF NOT EXISTS idx_system_logs_api_path ON system_logs(api_path);
CREATE INDEX IF NOT EXISTS idx_system_logs_status_code ON system_logs(status_code);
CREATE INDEX IF NOT EXISTS idx_system_logs_created_at ON system_logs(created_at);
CREATE INDEX IF NOT EXISTS idx_logs_created_status ON system_logs(created_at, status_code);
CREATE INDEX IF NOT EXISTS idx_logs_created_api_node ON system_logs(created_at, api_path, server_node);
CREATE INDEX IF NOT EXISTS idx_logs_trace_response ON system_logs(trace_id, response_time_ms);
CREATE INDEX IF NOT EXISTS idx_logs_api_response ON system_logs(api_path, response_time_ms);
CREATE INDEX IF NOT EXISTS idx_alert_events_created_at ON alert_events(created_at);
CREATE INDEX IF NOT EXISTS idx_alert_events_alert_type_created ON alert_events(alert_type, created_at);
CREATE INDEX IF NOT EXISTS idx_log_ingest_dlq_created_at ON log_ingest_dlq(created_at);
CREATE INDEX IF NOT EXISTS idx_log_ingest_dlq_status ON log_ingest_dlq(status);
CREATE INDEX IF NOT EXISTS idx_log_ingest_queue_created_at ON log_ingest_queue(created_at);
CREATE INDEX IF NOT EXISTS idx_log_ingest_queue_status_created ON log_ingest_queue(status, created_at);
