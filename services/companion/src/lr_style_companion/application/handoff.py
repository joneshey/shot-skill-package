from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

from ..config import Settings
from ..domain.enums import SessionState
from ..domain.errors import DomainValidationError, InvalidStateError, NotFoundError
from ..domain.models import HandoffItem, HandoffManifest, HandoffRequest, MasterRef
from ..domain.state_machines import ensure_session_transition
from ..ports.repositories import SessionRepository
from .review import latest_receipts


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class HandoffService:
    def __init__(
        self,
        store: SessionRepository,
        settings: Settings,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.store = store
        self.settings = settings
        self.clock = clock or _utcnow

    def build(self, session_id: str, request: HandoffRequest) -> HandoffManifest:
        session = self.store.get_session(session_id)
        if session.state != SessionState.REVIEW:
            raise InvalidStateError("handoff requires session in review state")
        if not request.user_confirmed:
            raise DomainValidationError("user_confirmed must be true")
        plan = self.store.load_plan(session_id, request.plan_id)
        review = self.store.load_review(session_id, request.review_id)
        if review.plan_id != plan.plan_id:
            raise DomainValidationError("review does not belong to plan")
        if session.current_master_ref is None:
            raise InvalidStateError("session has no confirmed master")
        master = self.store.load_master(
            session_id,
            session.current_master_ref.master_id,
            session.current_master_ref.revision,
        )
        target = self.store.load_target(session_id)
        if target is None:
            raise InvalidStateError("session has no style target")
        photos = {photo.photo_key: photo for photo in session.photos}
        review_by_photo = {result.photo_key: result.status for result in review.photo_results}
        receipts = latest_receipts(plan, self.store.list_receipts(session_id, plan.plan_id))
        seen_exports: set[str] = set()
        items: list[HandoffItem] = []
        for export in request.exports:
            photo_key = export.photo_key
            if photo_key in seen_exports:
                raise DomainValidationError(f"duplicate export for photo '{photo_key}'")
            seen_exports.add(photo_key)
            photo = photos.get(photo_key)
            if photo is None:
                raise NotFoundError(f"photo {photo_key} not in session {session_id}")
            if photo_key not in review_by_photo:
                raise DomainValidationError(f"photo '{photo_key}' has no review result")
            preview_id = request.photo_histograms.get(photo_key)
            if preview_id is None:
                raise DomainValidationError(f"photo '{photo_key}' requires an after histogram")
            histogram_record = self.store.load_histogram(session_id, preview_id)
            if histogram_record.histogram.photo_key != photo_key:
                raise DomainValidationError(f"histogram {preview_id} does not belong to photo {photo_key}")
            receipt = receipts.get(photo_key)
            items.append(
                HandoffItem(
                    export=export,
                    photo_ref=photo,
                    final_develop=session.develop_states.get(photo_key),
                    after_histogram_preview_id=preview_id,
                    review_status=review_by_photo[photo_key],
                    receipt_id=receipt.receipt_id if receipt is not None else None,
                )
            )
        now = self.clock()
        manifest = HandoffManifest(
            handoff_id=uuid4().hex,
            session_id=session_id,
            plan_id=plan.plan_id,
            review_id=review.review_id,
            created_at=now,
            target=target,
            master_ref=MasterRef(master_id=master.master_id, revision=master.revision),
            plugin_version=request.plugin_version,
            service_version=self.settings.service_version,
            schema_version=self.settings.schema_version,
            user_confirmed=request.user_confirmed,
            confirmed_by=request.confirmed_by,
            items=items,
        )
        ensure_session_transition(session.state, SessionState.EXPORTED)
        session.state = SessionState.EXPORTED
        session.updated_at = now
        self.store.save_handoff(manifest)
        self.store.save_session(session)
        return manifest
