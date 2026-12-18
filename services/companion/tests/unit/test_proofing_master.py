from tests.support import make_photo, make_snapshot, policy_payload, upload_preview


def _prepare_initial(client, headers) -> dict:
    response = client.post("/v1/sessions", json={"name": "master"}, headers=headers)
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
            json={
                "theme_description": "portrait",
                "constraints": ["protect highlights", "low saturation"],
            },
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
        "before": {
            "snapshot": snapshot,
            "preview_id": preview["preview"]["preview_id"],
        },
    }


def _preview_state(
    client, headers, ctx: dict, fields: dict, color: tuple[int, int, int]
) -> dict:
    snapshot = make_snapshot("p1", fields)
    preview = upload_preview(
        client, headers, ctx["session_id"], "p1", snapshot["settings_fingerprint"], color
    )
    return {"snapshot": snapshot, "preview_id": preview["preview"]["preview_id"]}


def test_confirm_master_uses_evidence_chain_and_injects_proofing_audit(
    client, auth_headers, settings
) -> None:
    ctx = _prepare_initial(client, auth_headers)
    proposal = client.post(
        f"/v1/sessions/{ctx['session_id']}/proofing/proposals",
        json={"photo_key": "p1", "preview_id": ctx["before"]["preview_id"]},
        headers=auth_headers,
    ).json()
    agent_fields = dict(ctx["fields"])
    for suggestion in proposal["suggestions"]:
        agent_fields[suggestion["field"]] = suggestion["value"]
    agent_after = _preview_state(client, auth_headers, ctx, agent_fields, (190, 190, 190))
    first_response = client.post(
        f"/v1/sessions/{ctx['session_id']}/proofing/rounds",
        json={
            "photo_key": "p1",
            "kind": "agent",
            "proposal_id": proposal["proposal_id"],
            "before_develop": ctx["before"]["snapshot"],
            "after_develop": agent_after["snapshot"],
            "before_preview_id": ctx["before"]["preview_id"],
            "after_preview_id": agent_after["preview_id"],
            "restore_point": {
                "kind": "lr_snapshot",
                "ref": "snap-1",
                "before_values": ctx["fields"],
            },
        },
        headers=auth_headers,
    )
    assert first_response.status_code == 201, first_response.text
    first = first_response.json()
    assert all(item["matched"] for item in first["readback_diffs"])

    manual_fields = dict(agent_fields)
    manual_fields["Contrast2012"] = 12
    manual_after = _preview_state(client, auth_headers, ctx, manual_fields, (170, 170, 170))
    second_response = client.post(
        f"/v1/sessions/{ctx['session_id']}/proofing/rounds",
        json={
            "photo_key": "p1",
            "kind": "manual",
            "before_develop": agent_after["snapshot"],
            "after_develop": manual_after["snapshot"],
            "before_preview_id": agent_after["preview_id"],
            "after_preview_id": manual_after["preview_id"],
        },
        headers=auth_headers,
    )
    assert second_response.status_code == 201, second_response.text
    second = second_response.json()

    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/proofing/masters/confirm",
        json={
            "photo_key": "p1",
            "confirmed_by": "tester",
            "agent_info": {
                "user_note": "looks right",
                "proofing": {"round_ids": ["spoofed"]},
            },
        },
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    master = response.json()
    assert master["before_preview"]["preview_id"] == ctx["before"]["preview_id"]
    assert master["after_preview"]["preview_id"] == manual_after["preview_id"]
    assert (
        master["confirmed_develop"]["settings_fingerprint"]
        == manual_after["snapshot"]["settings_fingerprint"]
    )
    master_rules = {
        rule["field"]: rule for rule in master["parameter_policy"]["rules"]
    }
    assert set(master_rules) == {
        "Exposure2012",
        "Contrast2012",
        "Saturation",
        "MaskGroupBasedCorrections",
    }
    assert master_rules["Exposure2012"]["minimum"] == -5.0
    assert master_rules["MaskGroupBasedCorrections"]["classification"] == "forbidden"
    audit = master["agent_info"]["proofing"]
    assert master["agent_info"]["user_note"] == "looks right"
    assert audit["round_ids"] == [first["round_id"], second["round_id"]]
    assert audit["round_count"] == 2
    assert audit["proposal_ids"] == [proposal["proposal_id"]]
    assert audit["providers"][0]["provider_id"] == "rules"
    assert "spoofed" not in audit["round_ids"]

    session = client.get(f"/v1/sessions/{ctx['session_id']}", headers=auth_headers).json()
    assert session["state"] == "master_confirmed"
    assert session["current_master_ref"] == {
        "master_id": master["master_id"],
        "revision": 1,
    }
    master_file = (
        settings.workspace_dir
        / "sessions"
        / ctx["session_id"]
        / "master"
        / master["master_id"]
        / "1.json"
    )
    assert master_file.is_file()


def test_confirm_master_requires_at_least_one_round(client, auth_headers) -> None:
    ctx = _prepare_initial(client, auth_headers)
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/proofing/masters/confirm",
        json={"photo_key": "p1", "confirmed_by": "tester"},
        headers=auth_headers,
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_state"
    assert "proofing round" in response.json()["error"]["message"]


def test_confirm_master_rejects_current_state_drift_after_last_round(
    client, auth_headers
) -> None:
    ctx = _prepare_initial(client, auth_headers)
    after_fields = {"Exposure2012": 0.25, "Contrast2012": 0, "Saturation": 0}
    after = _preview_state(client, auth_headers, ctx, after_fields, (190, 190, 190))
    round_response = client.post(
        f"/v1/sessions/{ctx['session_id']}/proofing/rounds",
        json={
            "photo_key": "p1",
            "kind": "manual",
            "before_develop": ctx["before"]["snapshot"],
            "after_develop": after["snapshot"],
            "before_preview_id": ctx["before"]["preview_id"],
            "after_preview_id": after["preview_id"],
        },
        headers=auth_headers,
    )
    assert round_response.status_code == 201

    drifted = make_snapshot(
        "p1", {"Exposure2012": 0.1, "Contrast2012": 0, "Saturation": 0}
    )
    assert (
        client.put(
            f"/v1/sessions/{ctx['session_id']}/photos/p1/develop-state",
            json=drifted,
            headers=auth_headers,
        ).status_code
        == 200
    )
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/proofing/masters/confirm",
        json={"photo_key": "p1", "confirmed_by": "tester"},
        headers=auth_headers,
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_state"
    assert "latest proofing round" in response.json()["error"]["message"]
