from tests.support import make_jpeg, make_photo, make_snapshot, setup_confirmed_session


def _create_preview_session(client, headers):
    session = client.post("/v1/sessions", json={"name": "preview"}, headers=headers).json()
    session_id = session["session_id"]
    response = client.post(
        f"/v1/sessions/{session_id}/photos",
        json={"photos": [make_photo("p1", 0)]},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    snapshot = make_snapshot("p1", {"Exposure2012": 0.0})
    response = client.put(
        f"/v1/sessions/{session_id}/photos/p1/develop-state",
        json=snapshot,
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return session_id, snapshot


def test_preview_analysis_is_deterministic_and_persisted(client, auth_headers, settings):
    session_id, snapshot = _create_preview_session(client, auth_headers)
    fingerprint = snapshot["settings_fingerprint"]
    image_bytes = make_jpeg((128, 128, 128))
    responses = []
    for _ in range(2):
        response = client.post(
            f"/v1/sessions/{session_id}/previews",
            headers=auth_headers,
            data={"photo_key": "p1", "settings_fingerprint": fingerprint},
            files={"file": ("preview.jpg", image_bytes, "image/jpeg")},
        )
        assert response.status_code == 201, response.text
        responses.append(response.json())
    first, second = responses
    assert first["histogram"]["channels"] == second["histogram"]["channels"]
    assert first["histogram"]["metrics"] == second["histogram"]["metrics"]
    for values in first["histogram"]["channels"].values():
        assert len(values) == 64
        assert abs(sum(values) - 1.0) < 0.01
    preview_path = settings.workspace_dir / "sessions" / session_id / first["preview"]["relative_path"]
    assert preview_path.read_bytes() == image_bytes
    histogram_file = settings.workspace_dir / "sessions" / session_id / "histograms" / f"{first['preview']['preview_id']}.json"
    assert histogram_file.is_file()
    fetched = client.get(
        f"/v1/sessions/{session_id}/histograms/{first['preview']['preview_id']}",
        headers=auth_headers,
    )
    assert fetched.status_code == 200
    assert fetched.json()["preview"]["preview_id"] == first["preview"]["preview_id"]


def test_preview_rejects_non_image_and_unknown_photo(client, auth_headers):
    session_id, snapshot = _create_preview_session(client, auth_headers)
    response = client.post(
        f"/v1/sessions/{session_id}/previews",
        headers=auth_headers,
        data={"photo_key": "p1", "settings_fingerprint": snapshot["settings_fingerprint"]},
        files={"file": ("bad.jpg", b"not an image", "image/jpeg")},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"

    response = client.post(
        f"/v1/sessions/{session_id}/previews",
        headers=auth_headers,
        data={"photo_key": "p9", "settings_fingerprint": snapshot["settings_fingerprint"]},
        files={"file": ("preview.jpg", make_jpeg((10, 10, 10)), "image/jpeg")},
    )
    assert response.status_code == 404


def test_confirm_master_creates_immutable_revisions(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    master = ctx["master"]
    assert master["status"] == "confirmed"
    assert master["revision"] == 1
    assert master["after_histogram"]["preview_id"] == ctx["after_preview_id"]
    session = client.get(f"/v1/sessions/{ctx['session_id']}", headers=auth_headers).json()
    assert session["state"] == "master_confirmed"
    assert session["current_master_ref"] == {"master_id": master["master_id"], "revision": 1}

    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/masters/confirm",
        headers=auth_headers,
        json={
            "photo_key": "p1",
            "before_preview_id": ctx["before_preview_id"],
            "after_preview_id": ctx["after_preview_id"],
            "parameter_policy": master["parameter_policy"],
            "confirmed_by": "tester",
            "agent_info": {"provider": "manual", "version": "test"},
            "master_id": master["master_id"],
        },
    )
    assert response.status_code == 201, response.text
    second = response.json()
    assert second["revision"] == 2
    assert second["master_id"] == master["master_id"]
    assert second["confirmed_at"] is not None
    assert client.get(f"/v1/sessions/{ctx['session_id']}", headers=auth_headers).json()["current_master_ref"]["revision"] == 2
