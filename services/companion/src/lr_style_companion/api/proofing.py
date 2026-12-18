from fastapi import APIRouter, Depends, Request

from ..domain.models import ParameterPolicy, SessionRecord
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
