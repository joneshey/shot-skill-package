from tests.support import (
    apply_plan_and_upload_after_preview,
    create_confirmed_plan,
    make_snapshot,
    receipt_payload,
    setup_confirmed_session,
    upload_preview,
)

REQUESTED = [
    {"field": "Exposure2012", "value": 0.5},
    {"field": "Contrast2012", "value": 12},
]


def _review(client, headers, ctx, plan, photo_histograms, thresholds=None):
    body = {"plan_id": plan["plan_id"], "photo_histograms": photo_histograms}
    if thresholds is not None:
        body["thresholds"] = thresholds
    return client.post(
        f"/v1/sessions/{ctx['session_id']}/reviews",
        json=body,
        headers=headers,
    )


def test_review_passes_when_receipts_and_histogram_match_master(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    plan = create_confirmed_plan(client, auth_headers, ctx)
    applied = apply_plan_and_upload_after_preview(client, auth_headers, ctx, plan)
    preview_id = applied["preview"]["preview"]["preview_id"]
    response = _review(client, auth_headers, ctx, plan, {"p2": preview_id})
    assert response.status_code == 201, response.text
    report = response.json()
    assert report["status"] == "pass"
    assert report["photo_results"] == [{"photo_key": "p2", "status": "pass", "issues": []}]
    session = client.get(f"/v1/sessions/{ctx['session_id']}", headers=auth_headers).json()
    assert session["state"] == "review"


def test_review_flags_histogram_difference(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    plan = create_confirmed_plan(client, auth_headers, ctx)
    applied = apply_plan_and_upload_after_preview(client, auth_headers, ctx, plan, color=(30, 30, 30))
    preview_id = applied["preview"]["preview"]["preview_id"]
    response = _review(client, auth_headers, ctx, plan, {"p2": preview_id})
    assert response.status_code == 201, response.text
    report = response.json()
    assert report["status"] == "needs_review"
    result = report["photo_results"][0]
    assert result["status"] == "needs_review"
    codes = {issue["code"] for issue in result["issues"]}
    assert "histogram_luma_mean" in codes


def test_review_flags_missing_histogram_and_failed_receipt(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    plan = create_confirmed_plan(client, auth_headers, ctx)
    applied = apply_plan_and_upload_after_preview(client, auth_headers, ctx, plan)
    response = _review(client, auth_headers, ctx, plan, {})
    assert response.status_code == 201, response.text
    report = response.json()
    assert report["status"] == "needs_review"
    assert {issue["code"] for issue in report["photo_results"][0]["issues"]} == {"histogram_missing"}

    ctx2 = setup_confirmed_session(client, auth_headers)
    plan2 = create_confirmed_plan(client, auth_headers, ctx2)
    failed = receipt_payload("p2", REQUESTED, REQUESTED, status="failed", error_code="apply_failed")
    response = client.post(
        f"/v1/sessions/{ctx2['session_id']}/plans/{plan2['plan_id']}/receipts",
        json=failed,
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    response = _review(client, auth_headers, ctx2, plan2, {"p2": ctx2["others"]["p2"]["preview_id"]})
    assert response.status_code == 201, response.text
    report = response.json()
    assert report["status"] == "fail"
    codes = {issue["code"] for issue in report["photo_results"][0]["issues"]}
    assert "receipt_not_verified" in codes


def test_review_flags_group_outlier(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers, extra_photos=1)
    plan = create_confirmed_plan(client, auth_headers, ctx)
    preview_ids = {}
    for key, color in (("p2", (180, 180, 180)), ("p3", (30, 30, 30))):
        response = client.post(
            f"/v1/sessions/{ctx['session_id']}/plans/{plan['plan_id']}/receipts",
            json=receipt_payload(key, REQUESTED, REQUESTED),
            headers=auth_headers,
        )
        assert response.status_code == 201, response.text
        snapshot = make_snapshot(key, {"Exposure2012": 0.5, "Contrast2012": 12})
        response = client.put(
            f"/v1/sessions/{ctx['session_id']}/photos/{key}/develop-state",
            json=snapshot,
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        preview = upload_preview(client, auth_headers, ctx["session_id"], key, snapshot["settings_fingerprint"], color)
        preview_ids[key] = preview["preview"]["preview_id"]
    response = _review(client, auth_headers, ctx, plan, preview_ids)
    assert response.status_code == 201, response.text
    report = response.json()
    results = {result["photo_key"]: result for result in report["photo_results"]}
    assert results["p2"]["status"] == "pass"
    p3_codes = {issue["code"] for issue in results["p3"]["issues"]}
    assert "histogram_outlier" in p3_codes
    assert "histogram_luma_mean" in p3_codes
