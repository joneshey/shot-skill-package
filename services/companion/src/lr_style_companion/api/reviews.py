from fastapi import APIRouter, Depends, Request

from ..domain.models import ReviewReport, ReviewRequest
from .deps import require_token

router = APIRouter(prefix="/v1/sessions", tags=["reviews"], dependencies=[Depends(require_token)])


@router.post("/{session_id}/reviews", response_model=ReviewReport, status_code=201)
def create_review(session_id: str, payload: ReviewRequest, request: Request) -> ReviewReport:
    return request.app.state.review_service.evaluate(session_id, payload)


@router.get("/{session_id}/reviews/{review_id}", response_model=ReviewReport)
def get_review(session_id: str, review_id: str, request: Request) -> ReviewReport:
    return request.app.state.store.load_review(session_id, review_id)
