from tests.support import (
    apply_plan_and_upload_after_preview,
    create_confirmed_plan,
    setup_confirmed_session,
)


def _prepare_export_ready(client, headers):
    ctx = setup_confirmed_session(client, headers)
    plan = create_confirmed_plan(client, headers, ctx)
    applied = apply_plan_and_upload_after_preview(client, headers, ctx, plan)
    preview_id = applied["preview"]["preview"]["preview_id"]
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/reviews",
        json={"plan_id": plan["plan_id"], "photo_histograms": {"p2": preview_id}},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    review = response.json()
    assert review["status"] == "pass"
    return ctx, plan, applied, preview_id, review


def _handoff_request(ctx, plan, preview_id, review, *, user_confirmed=True):
    return {
        "plan_id": plan["plan_id"],
        "review_id": review["review_id"],
        "exports": [
            {
                "photo_key": "p2",
                "exported_path": "E:/exports/group/p2.tif",
                "export_settings": {"format": "TIFF", "bit_depth": 16},
                "exported_at": "2026-12-18T10:20:00+00:00",
            }
        ],
        "photo_histograms": {"p2": preview_id},
        "plugin_version": "0.1.0",
        "user_confirmed": user_confirmed,
        "confirmed_by": "tester",
    }


def test_handoff_requires_explicit_user_confirmation(client, auth_headers):
    ctx, plan, applied, preview_id, review = _prepare_export_ready(client, auth_headers)
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/handoffs",
        json=_handoff_request(ctx, plan, preview_id, review, user_confirmed=False),
        headers=auth_headers,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"
    session = client.get(f"/v1/sessions/{ctx['session_id']}", headers=auth_headers).json()
    assert session["state"] == "review"


def test_handoff_manifest_contains_required_links(client, auth_headers, settings):
    ctx, plan, applied, preview_id, review = _prepare_export_ready(client, auth_headers)
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/handoffs",
        json=_handoff_request(ctx, plan, preview_id, review),
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    manifest = response.json()
    assert manifest["session_id"] == ctx["session_id"]
    assert manifest["plan_id"] == plan["plan_id"]
    assert manifest["review_id"] == review["review_id"]
    assert manifest["master_ref"] == {"master_id": ctx["master"]["master_id"], "revision": 1}
    assert manifest["target"]["target_id"] == ctx["master"]["target"]["target_id"]
    assert manifest["plugin_version"] == "0.1.0"
    assert manifest["service_version"] == "0.1.0"
    assert manifest["schema_version"] == "1.0"
    assert manifest["user_confirmed"] is True
    assert len(manifest["items"]) == 1
    item = manifest["items"][0]
    assert item["photo_ref"]["photo_key"] == "p2"
    assert item["export"]["exported_path"] == "E:/exports/group/p2.tif"
    assert item["after_histogram_preview_id"] == preview_id
    assert item["review_status"] == "pass"
    assert item["receipt_id"]
    assert item["final_develop"]["settings_fingerprint"] == applied["snapshot"]["settings_fingerprint"]

    manifest_path = settings.workspace_dir / "sessions" / ctx["session_id"] / "handoff" / manifest["handoff_id"] / "manifest.json"
    assert manifest_path.is_file()
    fetched = client.get(
        f"/v1/sessions/{ctx['session_id']}/handoffs/{manifest['handoff_id']}",
        headers=auth_headers,
    )
    assert fetched.status_code == 200
    assert fetched.json()["handoff_id"] == manifest["handoff_id"]
    session = client.get(f"/v1/sessions/{ctx['session_id']}", headers=auth_headers).json()
    assert session["state"] == "exported"
