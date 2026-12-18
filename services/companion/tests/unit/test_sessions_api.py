from tests.support import make_photo, make_snapshot


def test_endpoints_require_bearer_token(client):
    assert client.post("/v1/sessions", json={}).status_code == 401
    wrong = client.post("/v1/sessions", json={}, headers={"Authorization": "Bearer wrong-token"})
    assert wrong.status_code == 401


def test_session_lifecycle_persists_session_and_target(client, auth_headers, settings):
    response = client.post("/v1/sessions", json={"name": "shoot"}, headers=auth_headers)
    assert response.status_code == 201, response.text
    session = response.json()
    session_id = session["session_id"]
    assert session["state"] == "draft"
    session_file = settings.workspace_dir / "sessions" / session_id / "session.json"
    assert session_file.is_file()

    response = client.post(
        f"/v1/sessions/{session_id}/photos",
        json={"photos": [make_photo("p1", 0), make_photo("p2", 1)]},
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    assert [p["photo_key"] for p in response.json()["photos"]] == ["p1", "p2"]

    duplicate = client.post(
        f"/v1/sessions/{session_id}/photos",
        json={"photos": [make_photo("p1", 2)]},
        headers=auth_headers,
    )
    assert duplicate.status_code == 422
    assert duplicate.json()["error"]["code"] == "validation_failed"

    response = client.post(f"/v1/sessions/{session_id}/sampling", headers=auth_headers)
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "sampling"

    empty_target = client.post(
        f"/v1/sessions/{session_id}/target",
        json={"constraints": []},
        headers=auth_headers,
    )
    assert empty_target.status_code == 422

    response = client.post(
        f"/v1/sessions/{session_id}/target",
        json={"theme_description": "warm natural portrait", "constraints": ["natural skin"]},
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    target = response.json()
    assert target["target_id"]
    assert target["theme_description"] == "warm natural portrait"
    assert (settings.workspace_dir / "sessions" / session_id / "target.json").is_file()

    snapshot = make_snapshot("p1", {"Exposure2012": 0.3, "Contrast2012": 5})
    response = client.put(
        f"/v1/sessions/{session_id}/photos/p1/develop-state",
        json=snapshot,
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["develop_states"]["p1"]["settings_fingerprint"] == snapshot["settings_fingerprint"]

    bad_snapshot = dict(snapshot, settings_fingerprint="0" * 64)
    response = client.put(
        f"/v1/sessions/{session_id}/photos/p1/develop-state",
        json=bad_snapshot,
        headers=auth_headers,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"
