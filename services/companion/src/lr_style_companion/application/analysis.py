import hashlib
import re
from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

from ..domain.errors import DomainValidationError, NotFoundError
from ..domain.models import HistogramRecord, PreviewRef
from ..ports.histogram import HistogramAnalyzer
from ..ports.repositories import SessionRepository


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PreviewService:
    def __init__(
        self,
        store: SessionRepository,
        analyzer: HistogramAnalyzer,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.store = store
        self.analyzer = analyzer
        self.clock = clock or _utcnow

    def analyze(self, session_id: str, photo_key: str, settings_fingerprint: str, image_bytes: bytes) -> HistogramRecord:
        session = self.store.get_session(session_id)
        if photo_key not in {photo.photo_key for photo in session.photos}:
            raise NotFoundError(f"photo {photo_key} not in session {session_id}")
        if not re.fullmatch(r"[a-f0-9]{64}", settings_fingerprint):
            raise DomainValidationError("settings_fingerprint must be 64 lowercase hex characters")
        if not image_bytes:
            raise DomainValidationError("preview file is empty")
        preview_id = uuid4().hex
        analyzed = self.analyzer.analyze(
            image_bytes,
            preview_id=preview_id,
            photo_key=photo_key,
            settings_fingerprint=settings_fingerprint,
        )
        preview = PreviewRef(
            preview_id=preview_id,
            photo_key=photo_key,
            settings_fingerprint=settings_fingerprint,
            width=analyzed.width,
            height=analyzed.height,
            mime=analyzed.mime,
            byte_size=len(image_bytes),
            color_space=analyzed.color_space,
            sha256=hashlib.sha256(image_bytes).hexdigest(),
            relative_path=f"previews/{photo_key}/{settings_fingerprint}/{preview_id}.jpg",
            created_at=self.clock(),
        )
        record = HistogramRecord(preview=preview, histogram=analyzed.histogram)
        self.store.save_histogram(session_id, record, image_bytes)
        return record
