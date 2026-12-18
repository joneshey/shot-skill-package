from tests.support import make_photo, make_snapshot, policy_payload, upload_preview


def _prepare_initial(client, headers, *, constraints=None) -> dict:
    response = client.post("/v1/sessions", json={"name": "rounds"}, headers=headers)
    assert response.status_code == 201
    session_id = response.json()["session_id"]
    assert (
        client.post(
            f"/v1/sessions/{session_id}/photos",
            json={"photos": [make_photo("p1", 0)]},
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        client.post(f"/v1/sessions/{session_id}/sampling", headers=headers).status_code
        == 200
    )
    assert (
        client.post(
            f"/v1/sessions/{session_id}/target",
            json={"theme_description": "portrait", "constraints": constraints or ["protect highlights"]},
            headers=headers,
        ).status_code
        == 201
    )
    assert (
        client.put(
            f"/v1/sessions/{session_id}/parameter-policy",
            json=policy_payload(),
            headers=headers,
        ).status_code
        == 200
    )
    fields = {"Exposure2012": 0.5, "Contrast2012": 0, "Saturation": 0}
    snapshot = make_snapshot("p1", fields)
    assert (
        client.put(
            f"/v1/sessions/{session_id}/photos/p1/develop-state",
            json=snapshot,
            headers=headers,
        ).status_code
        == 200
    )
    preview = upload_preview(
        client, headers, session_id, "p1", snapshot["settings_fingerprint"], (210, 210, 210)
    )
    return {
        "session_id": session_id,
        "fields": fields,
        "snapshot": snapshot,
        "preview_id": preview["preview"]["preview_id"],
    }


def _change_state(
    client, headers, ctx: dict, fields: dict, color: tuple[int, int, int] = (190, 190, 190)
) -> dict:
    snapshot = make_snapshot("p1", fields)
    preview = upload_preview(
        client, headers, ctx["session_id"], "p1", snapshot["settings_fingerprint"], color
    )
    return {
        "fields": fields,
        "snapshot": snapshot,
        "preview_id": preview["preview"]["preview_id"],
    }


def _post_round(client, headers, session_id, payload):
    return client.post(
        f"/v1/sessions/{session_id}/proofing/rounds", json=payload, headers=headers
    )


def _manual_payload(ctx, before, after) -> dict:
    return {
        "photo_key": "p1",
        "kind": "manual",
        "before_develop": before["snapshot"],
        "after_develop": after["snapshot"],
        "before_preview_id": before["preview_id"],
        "after_preview_id": after["preview_id"],
    }


def test_agent_and_manual_rounds_update_chain_and_are_listed(
    client, auth_headers, settings
) -> None:
    ctx = _prepare_initial(client, auth_headers)
    before = {"snapshot": ctx["snapshot"], "preview_id": ctx["preview_id"]}
    proposal_response = client.post(
        f"/v1/sessions/{ctx['session_id']}/proofing/proposals",
        json={"photo_key": "p1", "preview_id": before["preview_id"]},
        headers=auth_headers,
    )
    assert proposal_response.status_code == 201, proposal_response.text
    proposal = proposal_response.json()
    after_fields = dict(ctx["fields"])
    for suggestion in proposal["suggestions"]:
        after_fields[suggestion["field"]] = suggestion["value"]
    after = _change_state(client, auth_headers, ctx, after_fields)

    payload = {
        "photo_key": "p1",
        "kind": "agent",
        "proposal_id": proposal["proposal_id"],
        "before_develop": before["snapshot"],
        "after_develop": after["snapshot"],
        "before_preview_id": before["preview_id"],
        "after_preview_id": after["preview_id"],
        "restore_point": {
            "kind": "lr_snapshot",
            "ref": "snap-1",
            "before_values": ctx["fields"],
        },
    }
    response = _post_round(client, auth_headers, ctx["session_id"], payload)
    assert response.status_code == 201, response.text
    first = response.json()
    assert first["round_number"] == 1
    assert first["kind"] == "agent"
    assert first["proposal_id"] == proposal["proposal_id"]
    assert len(first["suggested_actions"]) == len(proposal["suggestions"])
    assert all(item["matched"] is True for item in first["readback_diffs"])
    assert first["restore_point"]["ref"] == "snap-1"

    session = client.get(f"/v1/sessions/{ctx['session_id']}", headers=auth_headers).json()
    assert (
        session["develop_states"]["p1"]["settings_fingerprint"]
        == after["snapshot"]["settings_fingerprint"]
    )

    second_fields = dict(after_fields)
    second_fields["Contrast2012"] = 12
    second_after = _change_state(client, auth_headers, ctx, second_fields, (170, 170, 170))
    second_before = after
    manual = _post_round(
        client,
        auth_headers,
        ctx["session_id"],
        _manual_payload(ctx, second_before, second_after),
    )
    assert manual.status_code == 201, manual.text
    second = manual.json()
    assert second["round_number"] == 2
    assert second["kind"] == "manual"
    assert second["suggested_actions"] == []
    assert second["readback_diffs"] == []

    listed = client.get(
        f"/v1/sessions/{ctx['session_id']}/proofing/rounds?photo_key=p1",
        headers=auth_headers,
    )
    assert listed.status_code == 200
    assert [item["round_id"] for item in listed.json()] == [
        first["round_id"],
        second["round_id"],
    ]
    fetched = client.get(
        f"/v1/sessions/{ctx['session_id']}/proofing/rounds/{first['round_id']}",
        headers=auth_headers,
    )
    assert fetched.status_code == 200
    assert fetched.json() == first
    round_file = (
        settings.workspace_dir
        / "sessions"
        / ctx["session_id"]
        / "proofing"
        / f"{first['round_id']}.json"
    )
    assert round_file.is_file()


def test_round_rejects_unchanged_state_and_mismatched_before(
    client, auth_headers
) -> None:
    ctx = _prepare_initial(client, auth_headers)
    before = {"snapshot": ctx["snapshot"], "preview_id": ctx["preview_id"]}
    changed_fields = {"Exposure2012": 0.25, "Contrast2012": 0, "Saturation": 0}
    after = _change_state(client, auth_headers, ctx, changed_fields)

    unchanged = _post_round(
        client,
        auth_headers,
        ctx["session_id"],
        _manual_payload(ctx, before, before),
    )
    assert unchanged.status_code == 422
    assert unchanged.json()["error"]["code"] == "validation_failed"

    wrong_before = _post_round(
        client,
        auth_headers,
        ctx["session_id"],
        _manual_payload(ctx, after, before),
    )
    assert wrong_before.status_code == 409
    assert wrong_before.json()["error"]["code"] == "invalid_state"


def test_round_rejects_stale_after_preview_and_records_readback_mismatch(
    client, auth_headers
) -> None:
    ctx = _prepare_initial(client, auth_headers)
    before = {"snapshot": ctx["snapshot"], "preview_id": ctx["preview_id"]}
    proposal = client.post(
        f"/v1/sessions/{ctx['session_id']}/proofing/proposals",
        json={"photo_key": "p1", "preview_id": before["preview_id"]},
        headers=auth_headers,
    ).json()
    after_fields = {"Exposure2012": 0.1, "Contrast2012": 0, "Saturation": 0}
    after = _change_state(client, auth_headers, ctx, after_fields)
    payload = {
        "photo_key": "p1",
        "kind": "agent",
        "proposal_id": proposal["proposal_id"],
        "before_develop": before["snapshot"],
        "after_develop": after["snapshot"],
        "before_preview_id": before["preview_id"],
        "after_preview_id": before["preview_id"],
    }
    stale = _post_round(client, auth_headers, ctx["session_id"], payload)
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "preview_stale"

    payload["after_preview_id"] = after["preview_id"]
    mismatched = _post_round(client, auth_headers, ctx["session_id"], payload)
    assert mismatched.status_code == 201, mismatched.text
    diff = mismatched.json()["readback_diffs"][0]
    assert diff["field"] == "Exposure2012"
    assert diff["requested_value"] == 0.25
    assert diff["readback_value"] == 0.1
    assert diff["matched"] is False


def test_restore_round_requires_match_and_rounds_freeze_target_and_policy(
    client, auth_headers
) -> None:
    ctx = _prepare_initial(client, auth_headers)
    before = {"snapshot": ctx["snapshot"], "preview_id": ctx["preview_id"]}
    after = _change_state(
        client,
        auth_headers,
        ctx,
        {"Exposure2012": 0.25, "Contrast2012": 0, "Saturation": 0},
    )
    first = _post_round(
        client,
        auth_headers,
        ctx["session_id"],
        _manual_payload(ctx, before, after),
    ).json()

    wrong_target = _change_state(
        client,
        auth_headers,
        ctx,
        {"Exposure2012": 0.1, "Contrast2012": 0, "Saturation": 0},
        (150, 150, 150),
    )
    wrong_restore = _post_round(
        client,
        auth_headers,
        ctx["session_id"],
        {
            "photo_key": "p1",
            "kind": "restore",
            "restored_round_id": first["round_id"],
            "before_develop": after["snapshot"],
            "after_develop": wrong_target["snapshot"],
            "before_preview_id": after["preview_id"],
            "after_preview_id": wrong_target["preview_id"],
        },
    )
    assert wrong_restore.status_code == 422
    assert "restored round before_develop" in wrong_restore.json()["error"]["message"]

    restore = _post_round(
        client,
        auth_headers,
        ctx["session_id"],
        {
            "photo_key": "p1",
            "kind": "restore",
            "restored_round_id": first["round_id"],
            "before_develop": after["snapshot"],
            "after_develop": before["snapshot"],
            "before_preview_id": after["preview_id"],
            "after_preview_id": before["preview_id"],
        },
    )
    assert restore.status_code == 201, restore.text
    assert restore.json()["round_number"] == 2
    assert restore.json()["restored_round_id"] == first["round_id"]

    target_attempt = client.post(
        f"/v1/sessions/{ctx['session_id']}/target",
        json={"theme_description": "changed"},
        headers=auth_headers,
    )
    assert target_attempt.status_code == 409
    assert target_attempt.json()["error"]["code"] == "invalid_state"

    policy_attempt = client.put(
        f"/v1/sessions/{ctx['session_id']}/parameter-policy",
        json=policy_payload(),
        headers=auth_headers,
    )
    assert policy_attempt.status_code == 409
    assert policy_attempt.json()["error"]["code"] == "invalid_state"
