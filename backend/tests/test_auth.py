ADMIN_HEADERS = {"X-API-Key": "eops-local-dev"}


def test_protected_endpoint_requires_api_key(client):
    r_no_key = client.get("/api/alerts/recent")
    assert r_no_key.status_code == 401

    r_with_key = client.get("/api/alerts/recent", headers=ADMIN_HEADERS)
    assert r_with_key.status_code == 200
