from fastapi import APIRouter, Depends, Request

from ..domain.models import (
    ParameterPolicy,
    ProofingMasterConfirmRequest,
    ProofingProposal,
    ProofingProposalRequest,
    ProofingRoundRecord,
    ProofingRoundRequest,
    SessionRecord,
    StyleMasterRecord,
)
from .deps import require_token

router = APIRouter(
    prefix="/v1/sessions",
    tags=["proofing"],
    dependencies=[Depends(require_token)],
)


@router.put("/{session_id}/parameter-policy", response_model=SessionRecord)
def set_parameter_policy(
    session_id: str, payload: ParameterPolicy, request: Request
) -> SessionRecord:
    return request.app.state.proofing_service.set_parameter_policy(session_id, payload)


@router.post(
    "/{session_id}/proofing/proposals",
    response_model=ProofingProposal,
    status_code=201,
)
def create_proposal(
    session_id: str, payload: ProofingProposalRequest, request: Request
) -> ProofingProposal:
    return request.app.state.proofing_service.propose(session_id, payload)


@router.get(
    "/{session_id}/proofing/proposals/{proposal_id}",
    response_model=ProofingProposal,
)
def get_proposal(
    session_id: str, proposal_id: str, request: Request
) -> ProofingProposal:
    return request.app.state.proofing_service.get_proposal(session_id, proposal_id)


@router.post(
    "/{session_id}/proofing/rounds",
    response_model=ProofingRoundRecord,
    status_code=201,
)
def record_round(
    session_id: str, payload: ProofingRoundRequest, request: Request
) -> ProofingRoundRecord:
    return request.app.state.proofing_service.record_round(session_id, payload)


@router.get(
    "/{session_id}/proofing/rounds", response_model=list[ProofingRoundRecord]
)
def list_rounds(
    session_id: str, request: Request, photo_key: str | None = None
) -> list[ProofingRoundRecord]:
    return request.app.state.proofing_service.list_rounds(session_id, photo_key)


@router.get(
    "/{session_id}/proofing/rounds/{round_id}",
    response_model=ProofingRoundRecord,
)
def get_round(
    session_id: str, round_id: str, request: Request
) -> ProofingRoundRecord:
    return request.app.state.proofing_service.get_round(session_id, round_id)


@router.post(
    "/{session_id}/proofing/masters/confirm",
    response_model=StyleMasterRecord,
    status_code=201,
)
def confirm_master(
    session_id: str, payload: ProofingMasterConfirmRequest, request: Request
) -> StyleMasterRecord:
    return request.app.state.proofing_service.confirm_master(session_id, payload)
