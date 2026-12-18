def test_health_reports_versions_without_token(client):
    response = client.get("/v1/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service_version": "0.1.0",
        "api_version": "v1",
        "schema_version": "1.0",
    }
