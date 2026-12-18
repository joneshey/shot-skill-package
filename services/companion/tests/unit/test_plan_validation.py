import copy

from tests.support import create_confirmed_plan, plan_draft, setup_confirmed_session


def _validate(client, headers, ctx, draft):
    return client.post(
        f"/v1/sessions/{ctx['session_id']}/plans/validate",
        json=draft,
        headers=headers,
    )


def test_validate_and_confirm_plan(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    draft = plan_draft(ctx)
    response = _validate(client, auth_headers, ctx, draft)
    assert response.status_code == 201, response.text
    plan = response.json()
    assert plan["status"] == "validated"
    assert plan["master_ref"] == {"master_id": ctx["master"]["master_id"], "revision": 1}
    assert len(plan["items"]) == 1
    item = plan["items"][0]
    assert item["photo_ref"]["photo_key"] == "p2"
    assert item["baseline_fingerprint"] == ctx["others"]["p2"]["fingerprint"]
    assert [action["field"] for action in item["actions"]] == ["Exposure2012", "Contrast2012"]

    session = client.get(f"/v1/sessions/{ctx['session_id']}", headers=auth_headers).json()
    assert session["state"] == "batch_planned"

    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/plans/{plan['plan_id']}/confirm",
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "confirmed"

    fetched = client.get(
        f"/v1/sessions/{ctx['session_id']}/plans/{plan['plan_id']}",
        headers=auth_headers,
    )
    assert fetched.status_code == 200
    assert fetched.json()["status"] == "confirmed"


def test_plan_rejects_wrong_source_range_and_baseline(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)

    wrong_source = copy.deepcopy(plan_draft(ctx))
    wrong_source["items"][0]["actions"][0]["source"] = "shared"
    response = _validate(client, auth_headers, ctx, wrong_source)
    assert response.status_code == 422
    errors = response.json()["error"]["details"]["errors"]
    assert any("cannot use shared source" in message for message in errors)

    out_of_range = copy.deepcopy(plan_draft(ctx))
    out_of_range["items"][0]["actions"][0]["value"] = 9.0
    response = _validate(client, auth_headers, ctx, out_of_range)
    assert response.status_code == 422
    errors = response.json()["error"]["details"]["errors"]
    assert any("above maximum" in message for message in errors)

    wrong_baseline = copy.deepcopy(plan_draft(ctx))
    wrong_baseline["items"][0]["baseline_fingerprint"] = "0" * 64
    response = _validate(client, auth_headers, ctx, wrong_baseline)
    assert response.status_code == 422
    errors = response.json()["error"]["details"]["errors"]
    assert any("baseline fingerprint" in message for message in errors)


def test_plan_rejects_duplicate_photo_and_second_plan_after_batch_planned(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    duplicate_items = plan_draft(ctx)["items"] * 2
    draft = plan_draft(ctx, duplicate_items)
    response = _validate(client, auth_headers, ctx, draft)
    assert response.status_code == 422
    assert any("duplicate photo_key" in message for message in response.json()["error"]["details"]["errors"])

    create_confirmed_plan(client, auth_headers, ctx)
    response = _validate(client, auth_headers, ctx, plan_draft(ctx))
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_state"
