from fastapi import APIRouter, Depends, Request

from ..domain.models import AdjustmentPlan, PlanDraft
from .deps import require_token

router = APIRouter(prefix="/v1/sessions", tags=["plans"], dependencies=[Depends(require_token)])


@router.post("/{session_id}/plans/validate", response_model=AdjustmentPlan, status_code=201)
def validate_plan(session_id: str, draft: PlanDraft, request: Request) -> AdjustmentPlan:
    return request.app.state.plan_service.validate_and_create(session_id, draft)


@router.post("/{session_id}/plans/{plan_id}/confirm", response_model=AdjustmentPlan)
def confirm_plan(session_id: str, plan_id: str, request: Request) -> AdjustmentPlan:
    return request.app.state.plan_service.confirm(session_id, plan_id)


@router.get("/{session_id}/plans/{plan_id}", response_model=AdjustmentPlan)
def get_plan(session_id: str, plan_id: str, request: Request) -> AdjustmentPlan:
    return request.app.state.store.load_plan(session_id, plan_id)
