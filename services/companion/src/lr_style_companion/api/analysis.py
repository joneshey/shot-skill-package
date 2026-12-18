from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

from ..domain.errors import DomainValidationError
from ..domain.models import HistogramRecord
from .deps import require_token

router = APIRouter(prefix="/v1/sessions", tags=["analysis"], dependencies=[Depends(require_token)])

_MAX_PREVIEW_BYTES = 20 * 1024 * 1024


@router.post("/{session_id}/previews", response_model=HistogramRecord, status_code=201)
def analyze_preview(
    session_id: str,
    request: Request,
    photo_key: str = Form(...),
    settings_fingerprint: str = Form(...),
    file: UploadFile = File(...),
) -> HistogramRecord:
    image_bytes = file.file.read(_MAX_PREVIEW_BYTES + 1)
    if len(image_bytes) > _MAX_PREVIEW_BYTES:
        raise DomainValidationError("preview file exceeds 20 MiB limit")
    return request.app.state.preview_service.analyze(session_id, photo_key, settings_fingerprint, image_bytes)


@router.get("/{session_id}/histograms/{preview_id}", response_model=HistogramRecord)
def get_histogram(session_id: str, preview_id: str, request: Request) -> HistogramRecord:
    return request.app.state.store.load_histogram(session_id, preview_id)
