from tests.support import (
    apply_plan_and_upload_after_preview,
    create_confirmed_plan,
    setup_confirmed_session,
)


def test_complete_offline_contract_flow(client, auth_headers, settings):
    ctx = setup_confirmed_session(client, auth_headers)
    session_id = ctx["session_id"]
    plan = create_confirmed_plan(client, auth_headers, ctx)
    applied = apply_plan_and_upload_after_preview(client, auth_headers, ctx, plan)
    preview_id = applied["preview"]["preview"]["preview_id"]

    response = client.post(
        f"/v1/sessions/{session_id}/reviews",
        json={"plan_id": plan["plan_id"], "photo_histograms": {"p2": preview_id}},
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    review = response.json()
    assert review["status"] == "pass"

    response = client.post(
        f"/v1/sessions/{session_id}/handoffs",
        json={
            "plan_id": plan["plan_id"],
            "review_id": review["review_id"],
            "exports": [
                {
                    "photo_key": "p2",
                    "exported_path": "/exports/p2.tif",
                    "export_settings": {"format": "TIFF"},
                    "exported_at": "2026-12-18T10:30:00+00:00",
                }
            ],
            "photo_histograms": {"p2": preview_id},
            "plugin_version": "0.1.0",
            "user_confirmed": True,
            "confirmed_by": "tester",
        },
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    manifest = response.json()
    assert manifest["items"][0]["review_status"] == "pass"
    assert manifest["items"][0]["receipt_id"] == applied["receipt"]["receipt_id"]

    session = client.get(f"/v1/sessions/{session_id}", headers=auth_headers).json()
    assert session["state"] == "exported"

    session_dir = settings.workspace_dir / "sessions" / session_id
    assert (session_dir / "session.json").is_file()
    assert (session_dir / "target.json").is_file()
    assert (session_dir / "master" / ctx["master"]["master_id"] / "1.json").is_file()
    assert (session_dir / "plans" / f"{plan['plan_id']}.json").is_file()
    assert (session_dir / "reviews" / f"{review['review_id']}.json").is_file()
    assert (session_dir / "handoff" / manifest["handoff_id"] / "manifest.json").is_file()
    assert not any(path.suffix.lower() == ".cr3" for path in session_dir.rglob("*"))
