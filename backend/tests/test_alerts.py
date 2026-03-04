ADMIN_HEADERS = {"X-API-Key": "eops-local-dev"}


def test_alerts_recent_shape(client):
    r = client.get("/api/alerts/recent?limit=20", headers=ADMIN_HEADERS)
    assert r.status_code == 200
    body = r.json()

    assert "config" in body
    assert "events" in body
    assert isinstance(body["events"], list)

    config = body["config"]
    for key in [
        "enabled",
        "threshold_500_rate_pct",
        "window_minutes",
        "check_interval_seconds",
        "cooldown_seconds",
        "webhook_configured",
    ]:
        assert key in config
