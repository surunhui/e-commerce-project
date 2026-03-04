import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Ensure env is set before importing app module-level settings
os.environ["DATABASE_URL"] = "sqlite:///./test_eops.db"
os.environ["ALERT_ENABLED"] = "false"
os.environ["ALERT_CHECK_INTERVAL_SECONDS"] = "1"
os.environ["LOG_INGEST_FLUSH_INTERVAL_MS"] = "100"
os.environ["LOG_INGEST_BATCH_SIZE"] = "50"
os.environ["LOG_INGEST_WORKERS"] = "1"
os.environ["ADMIN_API_KEY"] = "eops-local-dev"
os.environ["ALLOWED_ORIGINS"] = "http://localhost:5173"

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session", autouse=True)
def cleanup_test_db():
    yield
    db_file = Path("test_eops.db")
    # Give background threads a short grace period to release file handles
    time.sleep(0.2)
    if db_file.exists():
        try:
            db_file.unlink()
        except OSError:
            pass
