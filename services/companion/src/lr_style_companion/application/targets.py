import hashlib
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from pydantic import ValidationError as PydanticValidationError

from ..domain.enums import SessionState
from ..domain.errors import DomainValidationError, InvalidStateError
from ..domain.models import StyleTarget, StyleTargetInput
from ..ports.images import ReferenceImageProcessor
from ..ports.repositories import SessionRepository

_MAX_REFERENCE_BYTES = 20 * 1024 * 1024


class TargetService:
    def __init__(
        self,
        store: SessionRepository,
        processor: ReferenceImageProcessor,
        clock: Callable[[], datetime] | None = None,
        max_reference_bytes: int = _MAX_REFERENCE_BYTES,
    ) -> None:
        self.store = store
        self.processor = processor
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.max_reference_bytes = max_reference_bytes

    def set_target(self, session_id: str, payload: StyleTargetInput) -> StyleTarget:
        session = self.store.get_session(session_id)
        if session.state not in (SessionState.DRAFT, SessionState.SAMPLING):
            raise InvalidStateError("style target can only be set before master confirmation")
        if self.store.list_rounds(session_id):
            raise InvalidStateError("style target is frozen after proofing rounds start")

        theme = (payload.theme_description or "").strip()
        if not theme and not payload.reference_image_path:
            raise DomainValidationError("theme_description or reference_image_path is required")

        now = self.clock()
        target_id = uuid4().hex
        reference_sha = payload.reference_image_sha256
        preview_path: str | None = None
        if payload.reference_image_path:
            path = Path(payload.reference_image_path)
            if not path.is_file():
                raise DomainValidationError("reference image path does not exist")
            if path.stat().st_size > self.max_reference_bytes:
                raise DomainValidationError("reference image exceeds 20 MiB limit")
            raw_bytes = path.read_bytes()
            actual_sha = hashlib.sha256(raw_bytes).hexdigest()
            if reference_sha is not None and reference_sha != actual_sha:
                raise DomainValidationError(
                    "reference_image_sha256 does not match reference image"
                )
            prepared = self.processor.prepare(raw_bytes)
            preview_path = self.store.save_reference_preview(
                session_id, target_id, prepared.preview_bytes
            )
            reference_sha = actual_sha
        elif reference_sha is not None:
            raise DomainValidationError(
                "reference_image_sha256 requires reference_image_path"
            )

        try:
            target = StyleTarget(
                target_id=target_id,
                created_at=now,
                theme_description=payload.theme_description,
                reference_image_path=payload.reference_image_path,
                reference_image_sha256=reference_sha,
                reference_preview_path=preview_path,
                constraints=list(payload.constraints),
                source=payload.source,
            )
        except PydanticValidationError as exc:
            raise DomainValidationError(str(exc)) from exc

        self.store.save_target(session_id, target)
        session.updated_at = now
        self.store.save_session(session)
        return target
