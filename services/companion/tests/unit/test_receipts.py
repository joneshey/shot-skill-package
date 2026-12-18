from tests.support import (
    create_confirmed_plan,
    receipt_payload,
    setup_confirmed_session,
)

REQUESTED = [
    {"field": "Exposure2012", "value": 0.5},
    {"field": "Contrast2012", "value": 12},
]


def test_verified_receipt_marks_plan_applied(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    plan = create_confirmed_plan(client, auth_headers, ctx)
    session_id = ctx["session_id"]
    response = client.post(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/receipts",
        json=receipt_payload("p2", REQUESTED, REQUESTED),
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    receipt = response.json()
    assert receipt["status"] == "verified"
    assert receipt["error_code"] is None
    assert len(receipt["diffs"]) == 2
    assert all(diff["matched"] for diff in receipt["diffs"])
    assert receipt["duration_ms"] == 1000
    assert receipt["photo_ref"]["photo_key"] == "p2"

    updated = client.get(f"/v1/sessions/{session_id}/plans/{plan['plan_id']}", headers=auth_headers).json()
    assert updated["status"] == "applied"
    session = client.get(f"/v1/sessions/{session_id}", headers=auth_headers).json()
    assert session["state"] == "applying"

    listed = client.get(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/receipts",
        headers=auth_headers,
    )
    assert listed.status_code == 200
    assert [item["receipt_id"] for item in listed.json()] == [receipt["receipt_id"]]


def test_readback_mismatch_is_failed_and_plan_partial_failed(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    plan = create_confirmed_plan(client, auth_headers, ctx)
    readback = [
        {"field": "Exposure2012", "value": 0.4},
        {"field": "Contrast2012", "value": 12},
    ]
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/plans/{plan['plan_id']}/receipts",
        json=receipt_payload("p2", REQUESTED, readback),
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    receipt = response.json()
    assert receipt["status"] == "failed"
    assert receipt["error_code"] == "readback_mismatch"
    assert receipt["diffs"][0]["matched"] is False
    assert receipt["diffs"][1]["matched"] is True
    plan_now = client.get(
        f"/v1/sessions/{ctx['session_id']}/plans/{plan['plan_id']}",
        headers=auth_headers,
    ).json()
    assert plan_now["status"] == "partial_failed"


def test_missing_restore_point_cannot_be_verified(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    plan = create_confirmed_plan(client, auth_headers, ctx)
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/plans/{plan['plan_id']}/receipts",
        json=receipt_payload("p2", REQUESTED, REQUESTED, restore_point=False),
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    receipt = response.json()
    assert receipt["status"] == "failed"
    assert receipt["error_code"] == "snapshot_unavailable"


def test_receipt_rejects_unconfirmed_plan(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    draft = client.post(
        f"/v1/sessions/{ctx['session_id']}/plans/validate",
        json={
            "master_id": ctx["master"]["master_id"],
            "master_revision": ctx["master"]["revision"],
            "excluded_fields": ["MaskGroupBasedCorrections"],
            "items": [
                {
                    "photo_key": "p2",
                    "baseline_fingerprint": ctx["others"]["p2"]["fingerprint"],
                    "actions": [
                        {"field": "Exposure2012", "value": 0.5, "source": "adaptive", "reason": "exposure"},
                        {"field": "Contrast2012", "value": 12, "source": "shared", "reason": "look"},
                    ],
                }
            ],
        },
        headers=auth_headers,
    )
    assert draft.status_code == 201
    plan = draft.json()
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/plans/{plan['plan_id']}/receipts",
        json=receipt_payload("p2", REQUESTED, REQUESTED),
        headers=auth_headers,
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_state"
