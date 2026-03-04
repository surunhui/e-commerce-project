from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Numeric, Index
from sqlalchemy.orm import relationship
from datetime import datetime
from .database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), nullable=False)
    email = Column(String(128), unique=True, nullable=False, index=True)
    city = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    orders = relationship("Order", back_populates="user")


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        Index("idx_products_category", "category"),
    )

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(128), nullable=False)
    category = Column(String(64), nullable=False, index=True)
    price = Column(Numeric(10, 2), nullable=False)
    stock = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    orders = relationship("Order", back_populates="product")


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        Index("idx_orders_created_status", "created_at", "status"),
        Index("idx_orders_user_created", "user_id", "created_at"),
        Index("idx_orders_product_status", "product_id", "status"),
        Index("idx_orders_server_created", "server_node", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    quantity = Column(Integer, nullable=False)
    amount = Column(Numeric(10, 2), nullable=False)
    status = Column(String(32), nullable=False, index=True)
    pay_duration_ms = Column(Integer, nullable=False)
    trace_id = Column(String(64), nullable=False, unique=True, index=True)
    api_path = Column(String(64), nullable=False)
    server_node = Column(String(64), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    user = relationship("User", back_populates="orders")
    product = relationship("Product", back_populates="orders")


class SystemLog(Base):
    __tablename__ = "system_logs"
    __table_args__ = (
        Index("idx_logs_created_status", "created_at", "status_code"),
        Index("idx_logs_created_api_node", "created_at", "api_path", "server_node"),
        Index("idx_logs_trace_response", "trace_id", "response_time_ms"),
        Index("idx_logs_api_response", "api_path", "response_time_ms"),
    )

    id = Column(Integer, primary_key=True, index=True)
    api_path = Column(String(64), nullable=False, index=True)
    status_code = Column(Integer, nullable=False, index=True)
    response_time_ms = Column(Integer, nullable=False, index=True)
    server_node = Column(String(64), nullable=False, index=True)
    trace_id = Column(String(64), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)


class AlertEvent(Base):
    __tablename__ = "alert_events"
    __table_args__ = (
        Index("idx_alert_events_created_at", "created_at"),
        Index("idx_alert_events_alert_type_created", "alert_type", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    alert_type = Column(String(64), nullable=False, index=True)  # e.g. error_rate_500
    window_start = Column(DateTime, nullable=False)
    window_end = Column(DateTime, nullable=False)
    threshold_value = Column(Numeric(8, 2), nullable=False)
    observed_value = Column(Numeric(8, 2), nullable=False)
    total_requests = Column(Integer, nullable=False)
    error_requests = Column(Integer, nullable=False)
    sent = Column(Integer, nullable=False, default=0)  # 1 sent, 0 failed/skipped
    message = Column(String(512), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class LogIngestDLQ(Base):
    __tablename__ = "log_ingest_dlq"
    __table_args__ = (
        Index("idx_log_ingest_dlq_created_at", "created_at"),
        Index("idx_log_ingest_dlq_status", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    payload = Column(String(4000), nullable=False)
    reason = Column(String(512), nullable=False)
    attempts = Column(Integer, nullable=False, default=0)
    status = Column(String(32), nullable=False, default="failed")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class LogIngestQueue(Base):
    __tablename__ = "log_ingest_queue"
    __table_args__ = (
        Index("idx_log_ingest_queue_created_at", "created_at"),
        Index("idx_log_ingest_queue_status_created", "status", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    payload = Column(String(4000), nullable=False)
    status = Column(String(32), nullable=False, default="pending")  # pending/processing/done/failed
    attempts = Column(Integer, nullable=False, default=0)
    last_error = Column(String(512), nullable=False, default="")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
