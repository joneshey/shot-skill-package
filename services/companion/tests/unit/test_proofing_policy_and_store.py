from datetime import datetime, timezone

import pytest

from lr_style_companion.adapters.storage.filesystem import FilesystemSessionStore
from lr_style_companion.domain.enums import ProofingRoundKind
from lr_style_companion.domain.errors import InvalidStateError
from lr_style_companion.domain.models import (
    AgentProviderInfo,
    AgentSuggestion,
    DevelopStateSnapshot,
    ParameterPolicy,
    ProofingProposal,
    ProofingRoundRecord,
)
from tests.support import make_snapshot, policy_payload

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)


def _session_id(client, headers) -> str:
    response = client.post("/v1/sessions", json={"name": "policy"}, headers=headers)
    assert response.status_code == 201
    return response.json()["session_id"]


def test_parameter_policy_is_saved_persisted_and_can_be_replaced_before_rounds(
    client, auth_headers, settings
) -> None:
    session_id = _session_id(client, auth_headers)
    payload = policy_payload()
    response = client.put(
        f"/v1/sessions/{session_id}/parameter-policy",
        json=payload,
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    session = response.json()
    rules = {rule["field"]: rule for rule in session["parameter_policy"]["rules"]}
    assert rules["Exposure2012"]["classification"] == "adaptive"
    assert rules["Exposure2012"]["minimum"] == -5.0
    assert rules["MaskGroupBasedCorrections"]["classification"] == "forbidden"

    fetched = client.get(f"/v1/sessions/{session_id}", headers=auth_headers)
    fetched_rules = {
        rule["field"]: rule for rule in fetched.json()["parameter_policy"]["rules"]
    }
    assert set(fetched_rules) == {
        "Exposure2012",
        "Contrast2012",
        "Saturation",
        "MaskGroupBasedCorrections",
    }
    assert fetched_rules["Contrast2012"]["maximum"] == 100.0
    session_json = settings.workspace_dir / "sessions" / session_id / "session.json"
    assert "parameter_policy" in session_json.read_text(encoding="utf-8")

    replacement = policy_payload()
    replacement["rules"][0]["maximum"] = 4.0
    replaced = client.put(
        f"/v1/sessions/{session_id}/parameter-policy",
        json=replacement,
        headers=auth_headers,
    )
    assert replaced.status_code == 200
    assert replaced.json()["parameter_policy"]["rules"][0]["maximum"] == 4.0


def test_proposal_and_round_records_persist_load_filter_and_sort(
    client, auth_headers, settings
) -> None:
    session_id = _session_id(client, auth_headers)
    store = FilesystemSessionStore(settings.workspace_dir)
    before = DevelopStateSnapshot.model_validate(
        make_snapshot("p1", {"Exposure2012": 0.5})
    )
    after = DevelopStateSnapshot.model_validate(
        make_snapshot("p1", {"Exposure2012": 0.25})
    )
    proposal = ProofingProposal(
        proposal_id="a" * 32,
        session_id=session_id,
        photo_key="p1",
        target_id="b" * 32,
        base_settings_fingerprint=before.settings_fingerprint,
        preview_id="c" * 32,
        suggestions=[
            AgentSuggestion(field="Exposure2012", value=0.25, reason="highlight")
        ],
        summary="one change",
        provider=AgentProviderInfo(provider_id="rules", version="rules-v1"),
        created_at=NOW,
    )
    store.save_proposal(proposal)
    assert store.load_proposal(session_id, proposal.proposal_id) == proposal
    assert (
        settings.workspace_dir
        / "sessions"
        / session_id
        / "proposals"
        / f"{proposal.proposal_id}.json"
    ).is_file()

    def make_round(round_id: str, photo_key: str, number: int) -> ProofingRoundRecord:
        return ProofingRoundRecord(
            round_id=round_id,
            session_id=session_id,
            photo_key=photo_key,
            round_number=number,
            kind=ProofingRoundKind.MANUAL,
            before_develop=before,
            after_develop=after,
            before_preview_id="d" * 32,
            after_preview_id="e" * 32,
            suggested_actions=[],
            readback_diffs=[],
            created_at=NOW,
        )

    second = make_round("2" * 32, "p1", 2)
    first = make_round("1" * 32, "p1", 1)
    other = make_round("3" * 32, "p2", 1)
    store.save_round(second)
    store.save_round(first)
    store.save_round(other)

    assert [item.round_number for item in store.list_rounds(session_id, "p1")] == [1, 2]
    assert [item.photo_key for item in store.list_rounds(session_id)] == [
        "p1",
        "p2",
        "p1",
    ]
    assert store.load_round(session_id, first.round_id) == first
    assert (
        settings.workspace_dir
        / "sessions"
        / session_id
        / "proofing"
        / f"{first.round_id}.json"
    ).is_file()

    with pytest.raises(InvalidStateError):
        store.save_round(first)
    with pytest.raises(InvalidStateError):
        store.save_proposal(proposal)


def test_parameter_policy_endpoint_requires_auth_and_known_session(
    client, auth_headers
) -> None:
    session_id = _session_id(client, auth_headers)
    assert (
        client.put(
            f"/v1/sessions/{session_id}/parameter-policy",
            json=policy_payload(),
        ).status_code
        == 401
    )
    assert (
        client.put(
            f"/v1/sessions/{'f' * 32}/parameter-policy",
            json=policy_payload(),
            headers=auth_headers,
        ).status_code
        == 404
    )
