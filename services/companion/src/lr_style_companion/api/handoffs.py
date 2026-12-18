from fastapi import APIRouter, Depends, Request

from ..domain.models import HandoffManifest, HandoffRequest
from .deps import require_token

router = APIRouter(prefix="/v1/sessions", tags=["handoffs"], dependencies=[Depends(require_token)])


@router.post("/{session_id}/handoffs", response_model=HandoffManifest, status_code=201)
def create_handoff(session_id: str, payload: HandoffRequest, request: Request) -> HandoffManifest:
    return request.app.state.handoff_service.build(session_id, payload)


@router.get("/{session_id}/handoffs/{handoff_id}", response_model=HandoffManifest)
def get_handoff(session_id: str, handoff_id: str, request: Request) -> HandoffManifest:
    return request.app.state.store.load_handoff(session_id, handoff_id)
