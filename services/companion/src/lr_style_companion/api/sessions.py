from fastapi import APIRouter, Depends, Request

from ..domain.errors import DomainValidationError
from ..domain.models import (
    AddPhotosRequest,
    CreateSessionRequest,
    DevelopStateSnapshot,
    SessionRecord,
    StyleMasterConfirmRequest,
    StyleMasterRecord,
    StyleTarget,
    StyleTargetInput,
)
from .deps import require_token

router = APIRouter(prefix="/v1/sessions", tags=["sessions"], dependencies=[Depends(require_token)])


@router.post("", response_model=SessionRecord, status_code=201)
def create_session(payload: CreateSessionRequest, request: Request) -> SessionRecord:
    return request.app.state.session_service.create_session(payload.name)


@router.get("/{session_id}", response_model=SessionRecord)
def get_session(session_id: str, request: Request) -> SessionRecord:
    return request.app.state.session_service.get_session(session_id)


@router.post("/{session_id}/photos", response_model=SessionRecord)
def add_photos(session_id: str, payload: AddPhotosRequest, request: Request) -> SessionRecord:
    return request.app.state.session_service.add_photos(session_id, payload.photos)


@router.post("/{session_id}/sampling", response_model=SessionRecord)
def start_sampling(session_id: str, request: Request) -> SessionRecord:
    return request.app.state.session_service.start_sampling(session_id)


@router.post("/{session_id}/target", response_model=StyleTarget, status_code=201)
def set_target(session_id: str, payload: StyleTargetInput, request: Request) -> StyleTarget:
    return request.app.state.session_service.set_target(session_id, payload)


@router.put("/{session_id}/photos/{photo_key}/develop-state", response_model=SessionRecord)
def update_develop_state(
    session_id: str,
    photo_key: str,
    payload: DevelopStateSnapshot,
    request: Request,
) -> SessionRecord:
    if payload.photo_key != photo_key:
        raise DomainValidationError("path photo_key must match snapshot.photo_key")
    return request.app.state.session_service.update_develop_state(session_id, payload)


@router.post("/{session_id}/masters/confirm", response_model=StyleMasterRecord, status_code=201)
def confirm_master(session_id: str, payload: StyleMasterConfirmRequest, request: Request) -> StyleMasterRecord:
    return request.app.state.master_service.confirm(session_id, payload)
