from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

from pydantic import ValidationError as PydanticValidationError

from ..domain.enums import SessionState
from ..domain.errors import DomainValidationError, InvalidStateError, NotFoundError
from ..domain.models import (
    DevelopStateSnapshot,
    PhotoRef,
    SessionRecord,
    StyleTarget,
    StyleTargetInput,
)
from ..domain.policies import compute_settings_fingerprint
from ..domain.state_machines import ensure_session_transition
from ..ports.repositories import SessionRepository


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SessionService:
    def __init__(self, store: SessionRepository, clock: Callable[[], datetime] | None = None) -> None:
        self.store = store
        self.clock = clock or _utcnow

    def create_session(self, name: str | None = None) -> SessionRecord:
        now = self.clock()
        session = SessionRecord(
            session_id=uuid4().hex,
            name=name,
            state=SessionState.DRAFT,
            created_at=now,
            updated_at=now,
        )
        self.store.save_session(session)
        return session

    def get_session(self, session_id: str) -> SessionRecord:
        return self.store.get_session(session_id)

    def add_photos(self, session_id: str, photos: list[PhotoRef]) -> SessionRecord:
        session = self.store.get_session(session_id)
        if session.state not in (SessionState.DRAFT, SessionState.SAMPLING):
            raise InvalidStateError("photos can only be added before master confirmation")
        seen_keys = {p.photo_key for p in session.photos}
        seen_orders = {p.group_order for p in session.photos}
        for photo in photos:
            if photo.photo_key in seen_keys:
                raise DomainValidationError(f"duplicate photo_key: {photo.photo_key}")
            if photo.group_order in seen_orders:
                raise DomainValidationError(f"duplicate group_order: {photo.group_order}")
            seen_keys.add(photo.photo_key)
            seen_orders.add(photo.group_order)
        session.photos.extend(photos)
        session.updated_at = self.clock()
        self.store.save_session(session)
        return session

    def start_sampling(self, session_id: str) -> SessionRecord:
        session = self.store.get_session(session_id)
        ensure_session_transition(session.state, SessionState.SAMPLING)
        if session.state != SessionState.SAMPLING:
            session.state = SessionState.SAMPLING
            session.updated_at = self.clock()
            self.store.save_session(session)
        return session

    def set_target(self, session_id: str, payload: StyleTargetInput) -> StyleTarget:
        session = self.store.get_session(session_id)
        if session.state not in (SessionState.DRAFT, SessionState.SAMPLING):
            raise InvalidStateError("style target can only be set before master confirmation")
        now = self.clock()
        try:
            target = StyleTarget(
                target_id=uuid4().hex,
                created_at=now,
                theme_description=payload.theme_description,
                reference_image_path=payload.reference_image_path,
                reference_image_sha256=payload.reference_image_sha256,
                constraints=payload.constraints,
                source=payload.source,
            )
        except PydanticValidationError as exc:
            raise DomainValidationError(str(exc)) from exc
        self.store.save_target(session_id, target)
        session.updated_at = now
        self.store.save_session(session)
        return target

    def update_develop_state(self, session_id: str, snapshot: DevelopStateSnapshot) -> SessionRecord:
        session = self.store.get_session(session_id)
        if snapshot.photo_key not in {p.photo_key for p in session.photos}:
            raise NotFoundError(f"photo {snapshot.photo_key} not in session {session_id}")
        expected = compute_settings_fingerprint(snapshot.normalized_fields)
        if expected != snapshot.settings_fingerprint:
            raise DomainValidationError("settings_fingerprint does not match normalized_fields")
        session.develop_states[snapshot.photo_key] = snapshot
        session.updated_at = self.clock()
        self.store.save_session(session)
        return session
