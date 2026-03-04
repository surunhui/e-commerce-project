ADMIN_HEADERS = {"X-API-Key": "eops-local-dev"}


def test_export_anomalies_excel(client):
    r = client.get("/api/export/anomalies", headers=ADMIN_HEADERS)
    assert r.status_code == 200
    assert "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" in r.headers.get("content-type", "")
    disp = r.headers.get("content-disposition", "")
    assert "attachment;" in disp
    assert ".xlsx" in disp
    assert len(r.content) > 100


def test_export_conversion_pivot_excel(client):
    r = client.get("/api/export/conversion-pivot-source?lookback_days=30", headers=ADMIN_HEADERS)
    assert r.status_code == 200
    assert "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" in r.headers.get("content-type", "")
    assert len(r.content) > 100
