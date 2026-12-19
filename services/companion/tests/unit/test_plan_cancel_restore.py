from datetime import datetime, timedelta

from tests.support import (
    create_confirmed_plan,
    plan_draft,
    receipt_payload,
    setup_confirmed_session,
)

REQUESTED = [
    {"field": "Exposure2012", "value": 0.5},
    {"field": "Contrast2012", "value": 12},
]


def _restore_payload(photo_key, previous_receipt, *, restore_point=True):
    payload = receipt_payload(
        photo_key,
        REQUESTED,
        REQUESTED,
        status="restored",
        restore_point=restore_point,
    )
    started = datetime.fromisoformat(previous_receipt["finished_at"]) + timedelta(seconds=1)
    payload["started_at"] = started.isoformat()
    payload["finished_at"] = (started + timedelta(seconds=1)).isoformat()
    return payload


def _receipts(client, headers, session_id, plan_id):
    response = client.get(
        f"/v1/sessions/{session_id}/plans/{plan_id}/receipts",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return {item["photo_ref"]["photo_key"]: item for item in response.json()}


def test_cancel_confirmed_plan_marks_unapplied_items_skipped(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers, extra_photos=1)
    plan = create_confirmed_plan(client, auth_headers, ctx)
    session_id = ctx["session_id"]

    response = client.post(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/cancel",
        json={"reason": "  user stopped  "},
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    cancelled = response.json()
    assert cancelled["status"] == "cancelled"
    assert cancelled["cancel_reason"] == "user stopped"
    assert cancelled["cancelled_at"] is not None

    receipts = _receipts(client, auth_headers, session_id, plan["plan_id"])
    assert set(receipts) == {"p2", "p3"}
    for receipt in receipts.values():
        assert receipt["status"] == "skipped"
        assert receipt["restore_point"] is None
        assert receipt["error_message"] == "plan cancelled before applying: user stopped"
        assert [action["field"] for action in receipt["requested_actions"]] == [
            "Exposure2012",
            "Contrast2012",
        ]
        assert all(diff["matched"] is False for diff in receipt["diffs"])

    session = client.get(f"/v1/sessions/{session_id}", headers=auth_headers).json()
    assert session["state"] == "batch_planned"

    again = client.post(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/cancel",
        headers=auth_headers,
    )
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "invalid_state"

    applied_after_cancel = client.post(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/receipts",
        json=receipt_payload("p2", REQUESTED, REQUESTED),
        headers=auth_headers,
    )
    assert applied_after_cancel.status_code == 409
    assert applied_after_cancel.json()["error"]["code"] == "invalid_state"


def test_cancel_applying_plan_preserves_verified_receipt(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers, extra_photos=1)
    plan = create_confirmed_plan(client, auth_headers, ctx)
    session_id = ctx["session_id"]
    first = client.post(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/receipts",
        json=receipt_payload("p2", REQUESTED, REQUESTED),
        headers=auth_headers,
    )
    assert first.status_code == 201, first.text
    verified_receipt_id = first.json()["receipt_id"]

    response = client.post(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/cancel",
        json={"reason": "stop after first photo"},
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"

    receipts = _receipts(client, auth_headers, session_id, plan["plan_id"])
    assert receipts["p2"]["status"] == "verified"
    assert receipts["p2"]["receipt_id"] == verified_receipt_id
    assert receipts["p3"]["status"] == "skipped"
    session = client.get(f"/v1/sessions/{session_id}", headers=auth_headers).json()
    assert session["state"] == "applying"


def test_cancel_and_restore_require_prior_restore_point_and_keep_cancelled(
    client, auth_headers
):
    ctx = setup_confirmed_session(client, auth_headers, extra_photos=1)
    plan = create_confirmed_plan(client, auth_headers, ctx)
    session_id = ctx["session_id"]
    first = client.post(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/receipts",
        json=receipt_payload("p2", REQUESTED, REQUESTED),
        headers=auth_headers,
    )
    assert first.status_code == 201, first.text
    cancel = client.post(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/cancel",
        json={"reason": "user stopped"},
        headers=auth_headers,
    )
    assert cancel.status_code == 200, cancel.text

    restored = client.post(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/receipts",
        json=_restore_payload("p2", first.json()),
        headers=auth_headers,
    )
    assert restored.status_code == 201, restored.text
    assert restored.json()["status"] == "restored"
    assert restored.json()["restore_point"]["ref"] == "snap-p2"

    plan_now = client.get(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}",
        headers=auth_headers,
    ).json()
    assert plan_now["status"] == "cancelled"
    receipts = _receipts(client, auth_headers, session_id, plan["plan_id"])
    assert receipts["p2"]["status"] == "restored"
    assert receipts["p3"]["status"] == "skipped"

    missing_restore_point = _restore_payload(
        "p2", first.json(), restore_point=False
    )
    response = client.post(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/receipts",
        json=missing_restore_point,
        headers=auth_headers,
    )
    assert response.status_code == 422, response.text

    mismatched_ref = _restore_payload("p2", first.json())
    mismatched_ref["restore_point"]["ref"] = "snap-other"
    response = client.post(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/receipts",
        json=mismatched_ref,
        headers=auth_headers,
    )
    assert response.status_code == 422, response.text

    skipped_restore = client.post(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/receipts",
        json=_restore_payload("p3", first.json()),
        headers=auth_headers,
    )
    assert skipped_restore.status_code == 422, skipped_restore.text


def test_restore_after_applied_plan_marks_partial_failed(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    plan = create_confirmed_plan(client, auth_headers, ctx)
    session_id = ctx["session_id"]
    applied = client.post(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/receipts",
        json=receipt_payload("p2", REQUESTED, REQUESTED),
        headers=auth_headers,
    )
    assert applied.status_code == 201, applied.text

    restored = client.post(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/receipts",
        json=_restore_payload("p2", applied.json()),
        headers=auth_headers,
    )
    assert restored.status_code == 201, restored.text
    plan_now = client.get(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}",
        headers=auth_headers,
    ).json()
    assert plan_now["status"] == "partial_failed"


def test_cancel_rejects_validated_plan(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    draft = client.post(
        f"/v1/sessions/{ctx['session_id']}/plans/validate",
        json=plan_draft(ctx),
        headers=auth_headers,
    )
    assert draft.status_code == 201, draft.text
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/plans/{draft.json()['plan_id']}/cancel",
        headers=auth_headers,
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_state"
