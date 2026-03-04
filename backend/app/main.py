from datetime import datetime, timedelta
from io import BytesIO
import time
import os
import json
import threading
import uuid
import logging
import urllib.request
import urllib.error

from fastapi import FastAPI, Depends, Query, Header, HTTPException
from pydantic import BaseModel, Field
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlalchemy import case, func, and_, cast, Float
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from openpyxl import Workbook

from .database import Base, engine, get_db, SessionLocal
from .models import User, Product, Order, SystemLog, AlertEvent, LogIngestDLQ, LogIngestQueue
from .seed import seed_data


app = FastAPI(title="E-Ops Dashboard API", version="1.0.0")
logger = logging.getLogger("eops")

ALERT_ENABLED = os.getenv("ALERT_ENABLED", "true").lower() == "true"
ALERT_WEBHOOK_URL = os.getenv("ALERT_WEBHOOK_URL", "")
ALERT_THRESHOLD_500_RATE = float(os.getenv("ALERT_THRESHOLD_500_RATE", "5"))
ALERT_WINDOW_MINUTES = int(os.getenv("ALERT_WINDOW_MINUTES", "5"))
ALERT_CHECK_INTERVAL_SECONDS = int(os.getenv("ALERT_CHECK_INTERVAL_SECONDS", "60"))
ALERT_COOLDOWN_SECONDS = int(os.getenv("ALERT_COOLDOWN_SECONDS", "600"))
LOG_INGEST_QUEUE_MAXSIZE = int(os.getenv("LOG_INGEST_QUEUE_MAXSIZE", "50000"))
LOG_INGEST_BATCH_SIZE = int(os.getenv("LOG_INGEST_BATCH_SIZE", "500"))
LOG_INGEST_FLUSH_INTERVAL_MS = int(os.getenv("LOG_INGEST_FLUSH_INTERVAL_MS", "1000"))
LOG_INGEST_WORKERS = int(os.getenv("LOG_INGEST_WORKERS", "1"))
LOG_INGEST_RETRY_TIMES = int(os.getenv("LOG_INGEST_RETRY_TIMES", "3"))
LOG_INGEST_RETRY_BACKOFF_MS = int(os.getenv("LOG_INGEST_RETRY_BACKOFF_MS", "200"))
ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "eops-local-dev")

_alert_stop_event = threading.Event()
_alert_thread = None
_last_alert_at = None
_ingest_stop_event = threading.Event()
_ingest_workers = []
_ingest_dequeue_lock = threading.Lock()
_ingest_stats_lock = threading.Lock()
_ingest_stats = {
    "enqueued": 0,
    "rejected_queue_full": 0,
    "written": 0,
    "failed": 0,
    "retried": 0,
    "dlq": 0,
    "dlq_persist_errors": 0,
}

ALLOWED_ORIGINS_RAW = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
ALLOWED_ORIGINS = [x.strip() for x in ALLOWED_ORIGINS_RAW.split(",") if x.strip()]
ALLOW_CREDENTIALS = "*" not in ALLOWED_ORIGINS

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS if ALLOWED_ORIGINS else ["http://localhost:5173"],
    allow_credentials=ALLOW_CREDENTIALS,
    allow_methods=["*"],
    allow_headers=["*"],
)


class IngestLogItem(BaseModel):
    api_path: str = Field(min_length=1, max_length=64)
    status_code: int = Field(ge=100, le=599)
    response_time_ms: int = Field(ge=0, le=120000)
    server_node: str = Field(min_length=1, max_length=64)
    trace_id: str | None = Field(default=None, max_length=64)
    created_at: datetime | None = None


class IngestLogsRequest(BaseModel):
    logs: list[IngestLogItem] = Field(min_length=1, max_length=5000)


def require_admin_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")):
    if ADMIN_API_KEY and x_api_key != ADMIN_API_KEY:
        raise HTTPException(status_code=401, detail="Unauthorized")


@app.on_event("startup")
def on_startup():
    for _ in range(20):
        try:
            Base.metadata.create_all(bind=engine)
            db = SessionLocal()
            try:
                seed_data(db)
            finally:
                db.close()
            return
        except OperationalError:
            time.sleep(1)

    raise RuntimeError("Database is not ready after startup retries.")


def send_alert_webhook(payload: dict):
    if not ALERT_WEBHOOK_URL:
        return False, "ALERT_WEBHOOK_URL is not set; alert persisted only."
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        ALERT_WEBHOOK_URL,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            if 200 <= resp.status < 300:
                return True, "webhook delivered"
            return False, f"webhook status={resp.status}"
    except urllib.error.URLError as e:
        return False, f"webhook error: {e}"


def monitor_500_error_rate():
    global _last_alert_at
    while not _alert_stop_event.is_set():
        now = datetime.now()
        window_start = now - timedelta(minutes=ALERT_WINDOW_MINUTES)
        db = SessionLocal()
        try:
            total = db.query(func.count(SystemLog.id)).filter(SystemLog.created_at >= window_start).scalar() or 0
            err_500 = (
                db.query(func.count(SystemLog.id))
                .filter(and_(SystemLog.created_at >= window_start, SystemLog.status_code == 500))
                .scalar()
                or 0
            )
            rate = (err_500 / total * 100) if total else 0

            cooldown_hit = _last_alert_at and (now - _last_alert_at).total_seconds() < ALERT_COOLDOWN_SECONDS
            if total > 0 and rate > ALERT_THRESHOLD_500_RATE and not cooldown_hit:
                payload = {
                    "alert_type": "error_rate_500",
                    "level": "critical" if rate >= ALERT_THRESHOLD_500_RATE * 2 else "warning",
                    "window_start": window_start.isoformat(),
                    "window_end": now.isoformat(),
                    "threshold_pct": ALERT_THRESHOLD_500_RATE,
                    "observed_pct": round(rate, 2),
                    "error_500_count": int(err_500),
                    "total_requests": int(total),
                    "message": f"500 error rate {rate:.2f}% > {ALERT_THRESHOLD_500_RATE:.2f}% in last {ALERT_WINDOW_MINUTES} minutes",
                }
                sent, msg = send_alert_webhook(payload)
                db.add(
                    AlertEvent(
                        alert_type="error_rate_500",
                        window_start=window_start,
                        window_end=now,
                        threshold_value=ALERT_THRESHOLD_500_RATE,
                        observed_value=round(rate, 2),
                        total_requests=int(total),
                        error_requests=int(err_500),
                        sent=1 if sent else 0,
                        message=msg,
                    )
                )
                db.commit()
                _last_alert_at = now
        finally:
            db.close()

        _alert_stop_event.wait(ALERT_CHECK_INTERVAL_SECONDS)


@app.on_event("startup")
def start_alert_monitor():
    global _alert_thread
    if not ALERT_ENABLED:
        return
    if _alert_thread and _alert_thread.is_alive():
        return
    _alert_stop_event.clear()
    _alert_thread = threading.Thread(target=monitor_500_error_rate, daemon=True)
    _alert_thread.start()


@app.on_event("shutdown")
def stop_alert_monitor():
    _alert_stop_event.set()


def _add_ingest_stat(key: str, delta: int):
    with _ingest_stats_lock:
        _ingest_stats[key] = int(_ingest_stats.get(key, 0)) + delta


def _count_pending_queue_rows() -> int:
    db = SessionLocal()
    try:
        return int(db.query(func.count(LogIngestQueue.id)).filter(LogIngestQueue.status == "pending").scalar() or 0)
    finally:
        db.close()


def _persist_dlq(payloads: list[dict], reason: str, attempts: int):
    db = SessionLocal()
    try:
        rows = [
            LogIngestDLQ(
                payload=json.dumps(p, ensure_ascii=False, default=str)[:4000],
                reason=reason[:512],
                attempts=attempts,
                status="failed",
            )
            for p in payloads
        ]
        db.bulk_save_objects(rows)
        db.commit()
        _add_ingest_stat("dlq", len(rows))
        return True
    except Exception:
        db.rollback()
        _add_ingest_stat("dlq_persist_errors", len(payloads))
        logger.exception("Failed to persist log ingest DLQ payloads.")
        return False
    finally:
        db.close()


def _write_batch_to_db(payloads: list[dict]):
    db = SessionLocal()
    try:
        def normalize_created_at(v):
            if isinstance(v, datetime):
                return v
            if isinstance(v, str) and v:
                try:
                    return datetime.fromisoformat(v)
                except Exception:
                    return datetime.now()
            return datetime.now()

        rows = [
            SystemLog(
                api_path=p["api_path"],
                status_code=int(p["status_code"]),
                response_time_ms=int(p["response_time_ms"]),
                server_node=p["server_node"],
                trace_id=p.get("trace_id") or uuid.uuid4().hex,
                created_at=normalize_created_at(p.get("created_at")),
            )
            for p in payloads
        ]
        db.bulk_save_objects(rows)
        db.commit()
        _add_ingest_stat("written", len(rows))
        return True, ""
    except Exception as e:
        db.rollback()
        return False, str(e)
    finally:
        db.close()


def _flush_batch_with_retry(payloads: list[dict], attempts: int):
    last_err = ""
    for i in range(LOG_INGEST_RETRY_TIMES + 1):
        ok, err = _write_batch_to_db(payloads)
        if ok:
            if i > 0:
                _add_ingest_stat("retried", i)
            return
        last_err = err
        if i < LOG_INGEST_RETRY_TIMES:
            time.sleep((LOG_INGEST_RETRY_BACKOFF_MS / 1000.0) * (i + 1))
    _add_ingest_stat("failed", len(payloads))
    persisted = _persist_dlq(payloads, reason=f"batch_write_failed: {last_err}", attempts=attempts + LOG_INGEST_RETRY_TIMES + 1)
    if not persisted:
        logger.error("Failed to persist failed payloads into DLQ.")


def _claim_pending_batch():
    with _ingest_dequeue_lock:
        db = SessionLocal()
        try:
            rows = (
                db.query(LogIngestQueue)
                .filter(LogIngestQueue.status == "pending")
                .order_by(LogIngestQueue.id.asc())
                .limit(LOG_INGEST_BATCH_SIZE)
                .all()
            )
            if not rows:
                return []
            out = []
            for r in rows:
                r.status = "processing"
                r.attempts = int(r.attempts or 0) + 1
                out.append({"id": r.id, "attempts": r.attempts, "payload": r.payload})
            db.commit()
            return out
        finally:
            db.close()


def _ack_batch(ids: list[int]):
    if not ids:
        return
    db = SessionLocal()
    try:
        db.query(LogIngestQueue).filter(LogIngestQueue.id.in_(ids)).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def _requeue_or_dlq(claimed_rows: list[dict], error: str):
    if not claimed_rows:
        return
    db = SessionLocal()
    try:
        to_dlq = []
        to_pending_ids = []
        for row in claimed_rows:
            if int(row["attempts"]) >= (LOG_INGEST_RETRY_TIMES + 1):
                try:
                    to_dlq.append(json.loads(row["payload"]))
                except Exception:
                    to_dlq.append({"raw_payload": row["payload"]})
            else:
                to_pending_ids.append(int(row["id"]))

        if to_pending_ids:
            (
                db.query(LogIngestQueue)
                .filter(LogIngestQueue.id.in_(to_pending_ids))
                .update({"status": "pending", "last_error": error[:512]}, synchronize_session=False)
            )
            db.commit()

        dlq_ids = [int(r["id"]) for r in claimed_rows if int(r["attempts"]) >= (LOG_INGEST_RETRY_TIMES + 1)]
        if to_dlq:
            _add_ingest_stat("failed", len(to_dlq))
            _persist_dlq(to_dlq, reason=f"queue_processing_failed: {error}", attempts=LOG_INGEST_RETRY_TIMES + 1)
            db.query(LogIngestQueue).filter(LogIngestQueue.id.in_(dlq_ids)).delete(synchronize_session=False)
            db.commit()
    finally:
        db.close()


def _log_ingest_worker():
    flush_interval_s = LOG_INGEST_FLUSH_INTERVAL_MS / 1000.0
    while True:
        claimed = _claim_pending_batch()
        if not claimed:
            if _ingest_stop_event.is_set():
                if _count_pending_queue_rows() == 0:
                    break
            time.sleep(flush_interval_s)
            continue

        payloads = []
        valid_claimed = []
        for row in claimed:
            try:
                payloads.append(json.loads(row["payload"]))
                valid_claimed.append(row)
            except Exception:
                _requeue_or_dlq([row], "invalid_json_payload")

        if not payloads:
            continue

        ok, err = _write_batch_to_db(payloads)
        if ok:
            _ack_batch([int(x["id"]) for x in valid_claimed])
        else:
            _requeue_or_dlq(valid_claimed, err)


@app.on_event("startup")
def start_log_ingest_workers():
    if _ingest_workers:
        return
    _ingest_stop_event.clear()
    for _ in range(max(1, LOG_INGEST_WORKERS)):
        t = threading.Thread(target=_log_ingest_worker, daemon=True)
        t.start()
        _ingest_workers.append(t)


@app.on_event("shutdown")
def stop_log_ingest_workers():
    _ingest_stop_event.set()
    for t in _ingest_workers:
        t.join(timeout=5)
    _ingest_workers.clear()


@app.post("/api/logs/ingest")
def ingest_logs(payload: IngestLogsRequest, _: None = Depends(require_admin_key)):
    db = SessionLocal()
    accepted = 0
    rejected = 0
    try:
        current_pending = _count_pending_queue_rows()
        capacity_left = max(0, LOG_INGEST_QUEUE_MAXSIZE - current_pending)
        to_queue = payload.logs[:capacity_left]
        overflow = payload.logs[capacity_left:]

        rows = []
        for row in to_queue:
            item = {
                "api_path": row.api_path,
                "status_code": row.status_code,
                "response_time_ms": row.response_time_ms,
                "server_node": row.server_node,
                "trace_id": row.trace_id,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            rows.append(
                LogIngestQueue(
                    payload=json.dumps(item, ensure_ascii=False),
                    status="pending",
                    attempts=0,
                    last_error="",
                )
            )
        if rows:
            db.bulk_save_objects(rows)
            db.commit()
            accepted = len(rows)

        if overflow:
            rejected = len(overflow)
            overflow_payloads = [
                {
                    "api_path": row.api_path,
                    "status_code": row.status_code,
                    "response_time_ms": row.response_time_ms,
                    "server_node": row.server_node,
                    "trace_id": row.trace_id,
                    "created_at": row.created_at.isoformat() if row.created_at else None,
                }
                for row in overflow
            ]
            persisted = _persist_dlq(overflow_payloads, reason="queue_full", attempts=0)
            if not persisted:
                _add_ingest_stat("failed", len(overflow_payloads))

        if accepted:
            _add_ingest_stat("enqueued", accepted)
        if rejected:
            _add_ingest_stat("rejected_queue_full", rejected)
    finally:
        db.close()

    return {
        "accepted": accepted,
        "rejected": rejected,
        "queue_size": _count_pending_queue_rows(),
        "queue_maxsize": LOG_INGEST_QUEUE_MAXSIZE,
    }


@app.get("/api/logs/ingest/stats")
def ingest_stats(_: None = Depends(require_admin_key)):
    with _ingest_stats_lock:
        stats = dict(_ingest_stats)
    return {
        "queue_size": _count_pending_queue_rows(),
        "queue_maxsize": LOG_INGEST_QUEUE_MAXSIZE,
        "batch_size": LOG_INGEST_BATCH_SIZE,
        "flush_interval_ms": LOG_INGEST_FLUSH_INTERVAL_MS,
        "workers": LOG_INGEST_WORKERS,
        "retry_times": LOG_INGEST_RETRY_TIMES,
        "retry_backoff_ms": LOG_INGEST_RETRY_BACKOFF_MS,
        "stats": stats,
    }


@app.get("/api/logs/ingest/dlq")
def ingest_dlq(limit: int = Query(default=50, ge=1, le=500), _: None = Depends(require_admin_key), db: Session = Depends(get_db)):
    rows = db.query(LogIngestDLQ).order_by(LogIngestDLQ.created_at.desc()).limit(limit).all()
    return [
        {
            "id": r.id,
            "payload": r.payload,
            "reason": r.reason,
            "attempts": r.attempts,
            "status": r.status,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@app.get("/api/data-quality/orders-report")
def orders_data_quality_report(_: None = Depends(require_admin_key), db: Session = Depends(get_db)):
    missing_count = (
        db.query(func.count(Order.id))
        .filter(
            (Order.user_id.is_(None))
            | (Order.product_id.is_(None))
            | (Order.amount.is_(None))
            | (Order.status.is_(None))
            | (Order.created_at.is_(None))
        )
        .scalar()
        or 0
    )

    invalid_status_count = (
        db.query(func.count(Order.id))
        .filter(~Order.status.in_(["pending", "paid", "completed", "cancelled"]))
        .scalar()
        or 0
    )

    dup_subq = (
        db.query(Order.trace_id.label("trace_id"), func.count(Order.id).label("cnt"))
        .group_by(Order.trace_id)
        .having(func.count(Order.id) > 1)
        .subquery()
    )
    duplicate_trace_count = db.query(func.count()).select_from(dup_subq).scalar() or 0
    duplicate_total_rows = db.query(func.coalesce(func.sum(dup_subq.c.cnt), 0)).scalar() or 0
    duplicate_rows_to_remove = int(duplicate_total_rows) - int(duplicate_trace_count)

    return {
        "missing_critical_fields": int(missing_count),
        "invalid_status_rows": int(invalid_status_count),
        "duplicate_trace_groups": int(duplicate_trace_count),
        "duplicate_rows_to_remove": int(max(0, duplicate_rows_to_remove)),
    }


@app.get("/api/data-quality/orders-duplicates")
def orders_duplicate_samples(limit: int = Query(default=50, ge=1, le=200), _: None = Depends(require_admin_key), db: Session = Depends(get_db)):
    dup_traces = (
        db.query(Order.trace_id)
        .group_by(Order.trace_id)
        .having(func.count(Order.id) > 1)
        .limit(limit)
        .all()
    )
    trace_values = [x[0] for x in dup_traces]
    if not trace_values:
        return []

    rows = (
        db.query(Order)
        .filter(Order.trace_id.in_(trace_values))
        .order_by(Order.trace_id, Order.created_at.asc(), Order.id.asc())
        .all()
    )
    return [
        {
            "id": r.id,
            "trace_id": r.trace_id,
            "user_id": r.user_id,
            "product_id": r.product_id,
            "status": r.status,
            "amount": float(r.amount or 0),
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@app.get("/api/overview/health")
def overview_health(db: Session = Depends(get_db)):
    window_start = datetime.now() - timedelta(hours=1)
    total = db.query(func.count(SystemLog.id)).filter(SystemLog.created_at >= window_start).scalar() or 0
    err_500 = (
        db.query(func.count(SystemLog.id))
        .filter(and_(SystemLog.created_at >= window_start, SystemLog.status_code == 500))
        .scalar()
        or 0
    )
    rate = (err_500 / total * 100) if total else 0
    return {
        "window": "last_1h",
        "error_500_rate": round(rate, 2),
        "error_500_count": err_500,
        "total_requests": total,
    }


@app.get("/api/overview/slow-apis")
def overview_slow_apis(db: Session = Depends(get_db)):
    window_start = datetime.now() - timedelta(hours=24)
    rows = (
        db.query(
            SystemLog.api_path,
            func.avg(SystemLog.response_time_ms).label("avg_response"),
            func.max(SystemLog.response_time_ms).label("max_response"),
            func.count(SystemLog.id).label("request_count"),
        )
        .filter(SystemLog.created_at >= window_start)
        .group_by(SystemLog.api_path)
        .order_by(func.avg(SystemLog.response_time_ms).desc())
        .limit(5)
        .all()
    )
    return [
        {
            "api_path": r.api_path,
            "avg_response_ms": round(float(r.avg_response), 2),
            "max_response_ms": int(r.max_response),
            "request_count": int(r.request_count),
        }
        for r in rows
    ]


@app.get("/api/overview/trends/today")
def overview_today_trends(db: Session = Depends(get_db)):
    now = datetime.now()
    day_start = datetime(now.year, now.month, now.day)

    driver = engine.url.drivername
    if "sqlite" in driver:
        hour_expr = func.strftime("%H", Order.created_at)
    elif "mysql" in driver:
        hour_expr = func.date_format(Order.created_at, "%H")
    else:
        hour_expr = func.to_char(Order.created_at, "HH24")

    rows = (
        db.query(
            hour_expr.label("hour"),
            func.sum(case((Order.status.in_(["paid", "completed"]), Order.amount), else_=0)).label("gmv"),
            func.count(Order.id).label("orders"),
        )
        .filter(Order.created_at >= day_start)
        .group_by(hour_expr)
        .order_by(hour_expr)
        .all()
    )

    mapped = {int(r.hour): {"gmv": float(r.gmv or 0), "orders": int(r.orders or 0)} for r in rows}
    result = []
    for h in range(24):
        d = mapped.get(h, {"gmv": 0, "orders": 0})
        result.append({"hour": f"{h:02d}:00", "gmv": round(d["gmv"], 2), "orders": d["orders"]})
    return result


@app.get("/api/heatmap")
def server_heatmap(db: Session = Depends(get_db)):
    window_start = datetime.now() - timedelta(hours=1)
    rows = (
        db.query(
            SystemLog.server_node,
            func.count(SystemLog.id).label("requests"),
            func.avg(SystemLog.response_time_ms).label("avg_latency"),
            func.avg(cast(case((SystemLog.status_code >= 500, 1), else_=0), Float)).label("error_rate"),
        )
        .filter(SystemLog.created_at >= window_start)
        .group_by(SystemLog.server_node)
        .all()
    )

    max_req = max([int(r.requests) for r in rows], default=1)
    return [
        {
            "server_node": r.server_node,
            "request_count": int(r.requests),
            "avg_latency_ms": round(float(r.avg_latency or 0), 2),
            "error_rate": round(float((r.error_rate or 0) * 100), 2),
            "load_score": round(min(100, int(r.requests) / max_req * 100), 2),
        }
        for r in rows
    ]


@app.get("/api/sql-lab/latency-analysis")
def sql_lab_latency_analysis(db: Session = Depends(get_db)):
    rows = (
        db.query(
            User.id.label("user_id"),
            User.username,
            User.city,
            func.sum(Order.amount).label("total_amount"),
            func.max(SystemLog.response_time_ms).label("max_response_ms"),
            Order.server_node,
        )
        .join(Order, Order.user_id == User.id)
        .join(SystemLog, SystemLog.trace_id == Order.trace_id)
        .filter(SystemLog.response_time_ms > 1000)
        .group_by(User.id, User.username, User.city, Order.server_node)
        .order_by(func.sum(Order.amount).desc())
        .limit(5)
        .all()
    )

    return [
        {
            "user_id": int(r.user_id),
            "username": r.username,
            "city": r.city,
            "server_node": r.server_node,
            "total_amount": round(float(r.total_amount or 0), 2),
            "max_response_ms": int(r.max_response_ms or 0),
        }
        for r in rows
    ]


@app.get("/api/sql-lab/conversion-rate")
def sql_lab_conversion_rate(db: Session = Depends(get_db)):
    rows = (
        db.query(
            Product.category,
            func.count(Order.id).label("total_orders"),
            func.sum(case((Order.status == "completed", 1), else_=0)).label("completed_orders"),
        )
        .join(Order, Order.product_id == Product.id)
        .group_by(Product.category)
        .order_by(Product.category)
        .all()
    )

    result = []
    for r in rows:
        total = int(r.total_orders or 0)
        completed = int(r.completed_orders or 0)
        rate = (completed / total * 100) if total else 0
        result.append(
            {
                "category": r.category,
                "total_orders": total,
                "completed_orders": completed,
                "completion_rate": round(rate, 2),
            }
        )
    return result


@app.get("/api/sql-lab/anomaly-monitor")
def sql_lab_anomaly_monitor(db: Session = Depends(get_db)):
    now = datetime.now()
    curr_start = now - timedelta(hours=1)
    prev_start = now - timedelta(hours=2)

    curr_rows = (
        db.query(
            SystemLog.api_path,
            SystemLog.server_node,
            func.count(SystemLog.id).label("total"),
            func.sum(case((SystemLog.status_code >= 500, 1), else_=0)).label("errors"),
        )
        .filter(SystemLog.created_at >= curr_start)
        .group_by(SystemLog.api_path, SystemLog.server_node)
        .all()
    )
    prev_rows = (
        db.query(
            SystemLog.api_path,
            SystemLog.server_node,
            func.count(SystemLog.id).label("total"),
            func.sum(case((SystemLog.status_code >= 500, 1), else_=0)).label("errors"),
        )
        .filter(and_(SystemLog.created_at >= prev_start, SystemLog.created_at < curr_start))
        .group_by(SystemLog.api_path, SystemLog.server_node)
        .all()
    )

    prev_map = {(r.api_path, r.server_node): (int(r.errors or 0), int(r.total or 0)) for r in prev_rows}

    out = []
    for r in curr_rows:
        curr_total = int(r.total or 0)
        curr_errors = int(r.errors or 0)
        curr_rate = (curr_errors / curr_total) if curr_total else 0

        p_errors, p_total = prev_map.get((r.api_path, r.server_node), (0, 0))
        prev_rate = (p_errors / p_total) if p_total else 0

        if curr_rate >= 0.10 and curr_rate - prev_rate >= 0.20:
            out.append(
                {
                    "api_path": r.api_path,
                    "server_node": r.server_node,
                    "current_error_rate": round(curr_rate * 100, 2),
                    "previous_error_rate": round(prev_rate * 100, 2),
                    "increase_pp": round((curr_rate - prev_rate) * 100, 2),
                    "requests_last_hour": curr_total,
                }
            )

    out.sort(key=lambda x: x["increase_pp"], reverse=True)
    return out


@app.get("/api/sql-lab/suspicious-accounts")
def sql_lab_suspicious_accounts(
    lookback_hours: int = Query(default=24, ge=1, le=168),
    window_minutes: int = Query(default=30, ge=1, le=120),
    min_total_amount: float = Query(default=10000, ge=0),
    min_nodes: int = Query(default=2, ge=2, le=10),
    db: Session = Depends(get_db),
):
    now = datetime.now()
    start_time = now - timedelta(hours=lookback_hours)
    max_window = timedelta(minutes=window_minutes)

    login_rows = (
        db.query(
            Order.user_id.label("user_id"),
            func.min(SystemLog.created_at).label("first_login_time"),
            func.max(SystemLog.created_at).label("last_login_time"),
            func.count(func.distinct(SystemLog.server_node)).label("node_count"),
        )
        .join(SystemLog, SystemLog.trace_id == Order.trace_id)
        .filter(
            and_(
                SystemLog.api_path == "/login",
                SystemLog.status_code == 200,
                SystemLog.created_at >= start_time,
            )
        )
        .group_by(Order.user_id)
        .having(func.count(func.distinct(SystemLog.server_node)) >= min_nodes)
        .all()
    )

    login_map = {}
    for row in login_rows:
        first_login = row.first_login_time
        last_login = row.last_login_time
        if first_login and last_login and (last_login - first_login) <= max_window:
            login_map[int(row.user_id)] = {
                "first_login_time": first_login,
                "last_login_time": last_login,
                "node_count": int(row.node_count or 0),
            }

    if not login_map:
        return []

    trade_rows = (
        db.query(
            Order.user_id.label("user_id"),
            func.sum(Order.amount).label("total_amount"),
            func.count(Order.id).label("order_count"),
            func.min(Order.created_at).label("first_order_time"),
            func.max(Order.created_at).label("last_order_time"),
        )
        .filter(
            and_(
                Order.created_at >= start_time,
                Order.status.in_(["paid", "completed"]),
                Order.user_id.in_(list(login_map.keys())),
            )
        )
        .group_by(Order.user_id)
        .all()
    )

    users_map = {
        u.id: u
        for u in db.query(User).filter(User.id.in_(list(login_map.keys()))).all()
    }

    suspicious = []
    for row in trade_rows:
        first_order = row.first_order_time
        last_order = row.last_order_time
        total_amount = float(row.total_amount or 0)
        user_id = int(row.user_id)
        if (
            first_order
            and last_order
            and (last_order - first_order) <= max_window
            and total_amount >= float(min_total_amount)
            and user_id in login_map
        ):
            u = users_map.get(user_id)
            if not u:
                continue
            suspicious.append(
                {
                    "user_id": user_id,
                    "username": u.username,
                    "email": u.email,
                    "city": u.city,
                    "node_count": login_map[user_id]["node_count"],
                    "first_login_time": login_map[user_id]["first_login_time"].isoformat(),
                    "last_login_time": login_map[user_id]["last_login_time"].isoformat(),
                    "total_amount": round(total_amount, 2),
                    "order_count": int(row.order_count or 0),
                    "first_order_time": first_order.isoformat(),
                    "last_order_time": last_order.isoformat(),
                }
            )

    suspicious.sort(key=lambda x: (x["total_amount"], x["node_count"]), reverse=True)
    return suspicious[:100]


@app.get("/api/alerts/recent")
def get_recent_alerts(limit: int = Query(default=50, ge=1, le=200), _: None = Depends(require_admin_key), db: Session = Depends(get_db)):
    rows = db.query(AlertEvent).order_by(AlertEvent.created_at.desc()).limit(limit).all()
    return {
        "config": {
            "enabled": ALERT_ENABLED,
            "threshold_500_rate_pct": ALERT_THRESHOLD_500_RATE,
            "window_minutes": ALERT_WINDOW_MINUTES,
            "check_interval_seconds": ALERT_CHECK_INTERVAL_SECONDS,
            "cooldown_seconds": ALERT_COOLDOWN_SECONDS,
            "webhook_configured": bool(ALERT_WEBHOOK_URL),
        },
        "events": [
            {
                "id": r.id,
                "alert_type": r.alert_type,
                "window_start": r.window_start.isoformat(),
                "window_end": r.window_end.isoformat(),
                "threshold_value": float(r.threshold_value),
                "observed_value": float(r.observed_value),
                "total_requests": r.total_requests,
                "error_requests": r.error_requests,
                "sent": bool(r.sent),
                "message": r.message,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }


@app.get("/api/export/anomalies")
def export_anomalies(_: None = Depends(require_admin_key), db: Session = Depends(get_db)):
    anomalies = sql_lab_anomaly_monitor(db)

    wb = Workbook()
    ws = wb.active
    ws.title = "AnomalyLogs"
    ws.append(["api_path", "server_node", "current_error_rate", "previous_error_rate", "increase_pp", "requests_last_hour"])

    for row in anomalies:
        ws.append(
            [
                row["api_path"],
                row["server_node"],
                row["current_error_rate"],
                row["previous_error_rate"],
                row["increase_pp"],
                row["requests_last_hour"],
            ]
        )

    stream = BytesIO()
    wb.save(stream)
    stream.seek(0)

    filename = f"anomaly_logs_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    headers = {"Content-Disposition": f"attachment; filename={filename}"}
    return StreamingResponse(
        stream,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers,
    )


@app.get("/api/export/conversion-pivot-source")
def export_conversion_pivot_source(
    lookback_days: int = Query(default=30, ge=1, le=365),
    _: None = Depends(require_admin_key),
    db: Session = Depends(get_db),
):
    start_time = datetime.now() - timedelta(days=lookback_days)

    detail_rows = (
        db.query(
            Order.id.label("order_id"),
            User.city.label("region"),
            Product.category.label("category"),
            Order.status.label("order_status"),
            Order.amount.label("amount"),
            Order.quantity.label("quantity"),
            Order.created_at.label("created_at"),
        )
        .join(User, User.id == Order.user_id)
        .join(Product, Product.id == Order.product_id)
        .filter(Order.created_at >= start_time)
        .all()
    )

    summary_rows = (
        db.query(
            User.city.label("region"),
            Product.category.label("category"),
            func.count(Order.id).label("total_orders"),
            func.sum(case((Order.status == "completed", 1), else_=0)).label("completed_orders"),
            func.sum(case((Order.status == "completed", Order.amount), else_=0)).label("completed_amount"),
        )
        .join(User, User.id == Order.user_id)
        .join(Product, Product.id == Order.product_id)
        .filter(Order.created_at >= start_time)
        .group_by(User.city, Product.category)
        .order_by(User.city, Product.category)
        .all()
    )

    wb = Workbook()
    ws_raw = wb.active
    ws_raw.title = "RawData"
    ws_raw.append(
        [
            "order_id",
            "region",
            "category",
            "order_status",
            "is_completed",
            "amount",
            "quantity",
            "created_at",
        ]
    )
    for r in detail_rows:
        is_completed = 1 if r.order_status == "completed" else 0
        ws_raw.append(
            [
                int(r.order_id),
                r.region,
                r.category,
                r.order_status,
                is_completed,
                float(r.amount or 0),
                int(r.quantity or 0),
                r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else "",
            ]
        )

    ws_summary = wb.create_sheet("RegionCategorySummary")
    ws_summary.append(
        [
            "region",
            "category",
            "total_orders",
            "completed_orders",
            "conversion_rate_pct",
            "completed_amount",
        ]
    )
    for r in summary_rows:
        total_orders = int(r.total_orders or 0)
        completed_orders = int(r.completed_orders or 0)
        conversion_rate = (completed_orders / total_orders * 100) if total_orders else 0
        ws_summary.append(
            [
                r.region,
                r.category,
                total_orders,
                completed_orders,
                round(conversion_rate, 2),
                float(r.completed_amount or 0),
            ]
        )

    stream = BytesIO()
    wb.save(stream)
    stream.seek(0)

    filename = f"conversion_pivot_source_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    headers = {"Content-Disposition": f"attachment; filename={filename}"}
    return StreamingResponse(
        stream,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers,
    )


@app.get("/api/ping")
def ping():
    return {"ok": True}
