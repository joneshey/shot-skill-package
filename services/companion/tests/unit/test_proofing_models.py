from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from lr_style_companion.domain.enums import ProofingRoundKind
from lr_style_companion.domain.models import (
    ActionDiff,
    AgentProposalDraft,
    AgentProviderInfo,
    AgentSuggestion,
    DevelopStateSnapshot,
    ParameterPolicy,
    ProofingMasterConfirmRequest,
    ProofingProposal,
    ProofingProposalRequest,
    ProofingRoundRecord,
    ProofingRoundRequest,
    SessionRecord,
    SessionState,
    StyleTarget,
)
from tests.support import make_photo, make_snapshot, policy_payload

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)


def _snapshot(photo_key: str, exposure: float) -> DevelopStateSnapshot:
    return DevelopStateSnapshot.model_validate(
        make_snapshot(photo_key, {"Exposure2012": exposure})
    )


def test_agent_models_are_strict_and_reject_extra_fields() -> None:
    info = AgentProviderInfo(provider_id="rules", version="rules-v1")
    assert info.model is None

    suggestion = AgentSuggestion(
        field="Exposure2012", value=0.25, reason="protect highlights"
    )
    draft = AgentProposalDraft(summary="one change", suggestions=[suggestion])
    assert draft.suggestions[0].field == "Exposure2012"

    with pytest.raises(ValidationError):
        AgentProposalDraft.model_validate(
            {"summary": "x", "suggestions": [], "command": "rm -rf"}
        )
    with pytest.raises(ValidationError):
        AgentSuggestion(field="Exposure2012", value=0.25, reason="  ")


def test_proofing_proposal_serializes_without_agent_raw_payload() -> None:
    proposal = ProofingProposal(
        proposal_id=uuid4().hex,
        session_id=uuid4().hex,
        photo_key="p1",
        target_id=uuid4().hex,
        base_settings_fingerprint="a" * 64,
        preview_id=uuid4().hex,
        suggestions=[
            AgentSuggestion(field="Exposure2012", value=0.25, reason="highlight")
        ],
        summary="one change",
        provider=AgentProviderInfo(provider_id="rules", version="rules-v1"),
        created_at=NOW,
    )
    assert proposal.model_dump()["provider"]["provider_id"] == "rules"
    assert set(proposal.model_dump()) == {
        "proposal_id",
        "session_id",
        "photo_key",
        "target_id",
        "base_settings_fingerprint",
        "preview_id",
        "suggestions",
        "summary",
        "provider",
        "created_at",
    }


@pytest.mark.parametrize(
    "payload",
    [
        {"kind": "agent"},
        {"kind": "agent", "proposal_id": uuid4().hex, "restored_round_id": uuid4().hex},
        {"kind": "manual", "proposal_id": uuid4().hex},
        {"kind": "manual", "restored_round_id": uuid4().hex},
        {"kind": "restore"},
        {"kind": "restore", "proposal_id": uuid4().hex, "restored_round_id": uuid4().hex},
    ],
)
def test_round_request_enforces_reference_matrix(payload: dict) -> None:
    before = _snapshot("p1", 0.5)
    arguments = {
        "photo_key": "p1",
        "before_develop": before,
        "after_develop": _snapshot("p1", 0.25),
        "before_preview_id": uuid4().hex,
        "after_preview_id": uuid4().hex,
    }
    arguments.update(payload)
    with pytest.raises(ValidationError):
        ProofingRoundRequest(**arguments)


def test_round_request_accepts_valid_kinds_and_record_serializes() -> None:
    before = _snapshot("p1", 0.5)
    after = _snapshot("p1", 0.25)
    manual = ProofingRoundRequest(
        photo_key="p1",
        kind=ProofingRoundKind.MANUAL,
        before_develop=before,
        after_develop=after,
        before_preview_id=uuid4().hex,
        after_preview_id=uuid4().hex,
    )
    agent = ProofingRoundRequest(
        photo_key="p1",
        kind=ProofingRoundKind.AGENT,
        proposal_id=uuid4().hex,
        before_develop=before,
        after_develop=after,
        before_preview_id=uuid4().hex,
        after_preview_id=uuid4().hex,
    )
    assert manual.kind == ProofingRoundKind.MANUAL
    assert agent.proposal_id is not None

    record = ProofingRoundRecord(
        round_id=uuid4().hex,
        session_id=uuid4().hex,
        photo_key="p1",
        round_number=1,
        kind=ProofingRoundKind.AGENT,
        proposal_id=agent.proposal_id,
        before_develop=before,
        after_develop=after,
        before_preview_id=manual.before_preview_id,
        after_preview_id=manual.after_preview_id,
        suggested_actions=[
            AgentSuggestion(field="Exposure2012", value=0.25, reason="highlight")
        ],
        readback_diffs=[
            ActionDiff(
                field="Exposure2012",
                requested_value=0.25,
                readback_value=0.25,
                matched=True,
            )
        ],
        created_at=NOW,
    )
    assert record.round_number == 1
    assert record.readback_diffs[0].matched is True


def test_target_and_session_optional_fields_and_sha_pattern() -> None:
    target = StyleTarget(
        target_id=uuid4().hex,
        created_at=NOW,
        theme_description="natural portrait",
        reference_preview_path="references/abc.jpg",
    )
    assert target.reference_preview_path == "references/abc.jpg"
    with pytest.raises(ValidationError):
        StyleTarget(
            target_id=uuid4().hex,
            created_at=NOW,
            theme_description="x",
            reference_image_path=str(uuid4()),
            reference_image_sha256="ABC",
        )

    session = SessionRecord(
        session_id=uuid4().hex,
        name="m1",
        state=SessionState.DRAFT,
        created_at=NOW,
        updated_at=NOW,
        photos=[make_photo("p1", 0)],
    )
    assert session.parameter_policy is None
    with_policy = session.model_copy(
        update={"parameter_policy": ParameterPolicy.model_validate(policy_payload())}
    )
    assert len(with_policy.parameter_policy.rules) == 4

    confirm = ProofingMasterConfirmRequest(
        photo_key="p1", confirmed_by="tester", agent_info={"note": "ok"}
    )
    assert confirm.agent_info == {"note": "ok"}
