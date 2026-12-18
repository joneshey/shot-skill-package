from lr_style_companion.domain.models import AgentProviderInfo
from tests.support import make_photo, make_snapshot, policy_payload, upload_preview


def _prepare_ready_session(
    client, headers, *, constraints=None, with_policy: bool = True
) -> dict:
    response = client.post("/v1/sessions", json={"name": "proposal"}, headers=headers)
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
    target_response = client.post(
        f"/v1/sessions/{session_id}/target",
        json={
            "theme_description": "portrait",
            "constraints": constraints or ["protect highlights", "muted"],
        },
        headers=headers,
    )
    assert target_response.status_code == 201, target_response.text
    if with_policy:
        response = client.put(
            f"/v1/sessions/{session_id}/parameter-policy",
            json=policy_payload(),
            headers=headers,
        )
        assert response.status_code == 200, response.text
    snapshot = make_snapshot(
        "p1", {"Exposure2012": 0.5, "Contrast2012": 0, "Saturation": 0}
    )
    response = client.put(
        f"/v1/sessions/{session_id}/photos/p1/develop-state",
        json=snapshot,
        headers=headers,
    )
    assert response.status_code == 200, response.text
    preview = upload_preview(
        client, headers, session_id, "p1", snapshot["settings_fingerprint"], (210, 210, 210)
    )
    return {
        "session_id": session_id,
        "target": target_response.json(),
        "snapshot": snapshot,
        "preview_id": preview["preview"]["preview_id"],
    }


def _post_proposal(client, headers, session_id, preview_id):
    return client.post(
        f"/v1/sessions/{session_id}/proofing/proposals",
        json={"photo_key": "p1", "preview_id": preview_id},
        headers=headers,
    )


def test_proposal_uses_default_rule_provider_and_persists(
    client, auth_headers, settings
) -> None:
    ctx = _prepare_ready_session(client, auth_headers)
    response = _post_proposal(client, auth_headers, ctx["session_id"], ctx["preview_id"])
    assert response.status_code == 201, response.text
    proposal = response.json()
    assert proposal["photo_key"] == "p1"
    assert proposal["target_id"] == ctx["target"]["target_id"]
    assert proposal["preview_id"] == ctx["preview_id"]
    assert proposal["base_settings_fingerprint"] == ctx["snapshot"]["settings_fingerprint"]
    assert proposal["provider"]["provider_id"] == "rules"
    by_field = {item["field"]: item for item in proposal["suggestions"]}
    assert by_field["Exposure2012"]["value"] == 0.25
    assert by_field["Saturation"]["value"] == -10
    assert "command" not in proposal

    proposal_file = (
        settings.workspace_dir
        / "sessions"
        / ctx["session_id"]
        / "proposals"
        / f"{proposal['proposal_id']}.json"
    )
    assert proposal_file.is_file()
    fetched = client.get(
        f"/v1/sessions/{ctx['session_id']}/proofing/proposals/{proposal['proposal_id']}",
        headers=auth_headers,
    )
    assert fetched.status_code == 200
    assert fetched.json() == proposal


def test_proposal_rejects_stale_preview_and_missing_policy(
    client, auth_headers
) -> None:
    ctx = _prepare_ready_session(client, auth_headers)
    stale = upload_preview(
        client,
        auth_headers,
        ctx["session_id"],
        "p1",
        "f" * 64,
        (100, 100, 100),
    )
    stale_response = _post_proposal(
        client, auth_headers, ctx["session_id"], stale["preview"]["preview_id"]
    )
    assert stale_response.status_code == 409
    assert stale_response.json()["error"]["code"] == "preview_stale"

    no_policy = _prepare_ready_session(client, auth_headers, with_policy=False)
    response = _post_proposal(
        client, auth_headers, no_policy["session_id"], no_policy["preview_id"]
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_state"


def test_proposal_maps_provider_exception_to_service_unavailable(
    client, auth_headers
) -> None:
    class ExplodingProvider:
        def info(self) -> AgentProviderInfo:
            return AgentProviderInfo(provider_id="exploding", version="v1")

        def propose(self, request):
            raise RuntimeError("agent network unavailable")

    ctx = _prepare_ready_session(client, auth_headers)
    client.app.state.proofing_service.agent_provider = ExplodingProvider()
    response = _post_proposal(client, auth_headers, ctx["session_id"], ctx["preview_id"])
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "agent_unavailable"


def test_proposal_rejects_policy_violations_and_extra_provider_fields(
    client, auth_headers
) -> None:
    ctx = _prepare_ready_session(client, auth_headers)

    class ForbiddenFieldProvider:
        def info(self) -> AgentProviderInfo:
            return AgentProviderInfo(provider_id="bad", version="v1")

        def propose(self, request):
            return {
                "summary": "tries forbidden field",
                "suggestions": [
                    {
                        "field": "MaskGroupBasedCorrections",
                        "value": "x",
                        "reason": "bad",
                    }
                ],
            }

    client.app.state.proofing_service.agent_provider = ForbiddenFieldProvider()
    response = _post_proposal(client, auth_headers, ctx["session_id"], ctx["preview_id"])
    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "agent_invalid_output"
    assert any("forbidden" in item for item in body["details"]["errors"])

    class ExtraKeyProvider:
        def info(self) -> AgentProviderInfo:
            return AgentProviderInfo(provider_id="bad", version="v1")

        def propose(self, request):
            return {"summary": "x", "suggestions": [], "command": "shutdown"}

    client.app.state.proofing_service.agent_provider = ExtraKeyProvider()
    response = _post_proposal(client, auth_headers, ctx["session_id"], ctx["preview_id"])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "agent_invalid_output"
