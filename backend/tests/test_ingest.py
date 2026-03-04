import time

ADMIN_HEADERS = {"X-API-Key": "eops-local-dev"}


def test_ingest_queue_pipeline(client):
    payload = {
        "logs": [
            {
                "api_path": "/pay",
                "status_code": 500,
                "response_time_ms": 1600,
                "server_node": "广州南机房",
                "trace_id": "regression-ingest-001",
            },
            {
                "api_path": "/login",
                "status_code": 200,
                "response_time_ms": 120,
                "server_node": "深圳机房",
                "trace_id": "regression-ingest-002",
            },
        ]
    }

    r_ingest = client.post("/api/logs/ingest", json=payload, headers=ADMIN_HEADERS)
    assert r_ingest.status_code == 200
    body = r_ingest.json()
    assert body["accepted"] >= 2

    # Wait for worker to flush queue
    deadline = time.time() + 5
    written = 0
    queue_size = 1
    while time.time() < deadline:
        r_stats = client.get("/api/logs/ingest/stats", headers=ADMIN_HEADERS)
        assert r_stats.status_code == 200
        stats = r_stats.json()
        written = int(stats["stats"]["written"])
        queue_size = int(stats["queue_size"])
        if written >= 2 and queue_size == 0:
            break
        time.sleep(0.2)

    assert written >= 2
    assert queue_size == 0
