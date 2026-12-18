from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

from ..domain.enums import MasterStatus, SessionState
from ..domain.errors import DomainValidationError, InvalidStateError, NotFoundError
from ..domain.models import MasterRef, StyleMasterConfirmRequest, StyleMasterRecord
from ..domain.state_machines import ensure_session_transition
from ..ports.repositories import SessionRepository


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MasterService:
    def __init__(self, store: SessionRepository, clock: Callable[[], datetime] | None = None) -> None:
        self.store = store
        self.clock = clock or _utcnow

    def confirm(self, session_id: str, request: StyleMasterConfirmRequest) -> StyleMasterRecord:
        session = self.store.get_session(session_id)
        if session.state not in (SessionState.SAMPLING, SessionState.MASTER_CONFIRMED):
            raise InvalidStateError("master can only be confirmed during sampling")
        photo = next((p for p in session.photos if p.photo_key == request.photo_key), None)
        if photo is None:
            raise NotFoundError(f"photo {request.photo_key} not in session {session_id}")
        target = self.store.load_target(session_id)
        if target is None:
            raise InvalidStateError("style target must be set before confirming master")
        develop = session.develop_states.get(request.photo_key)
        if develop is None:
            raise InvalidStateError("develop state must be captured before confirming master")
        before = self.store.load_histogram(session_id, request.before_preview_id)
        after = self.store.load_histogram(session_id, request.after_preview_id)
        for label, record in (("before", before), ("after", after)):
            if record.preview.photo_key != request.photo_key:
                raise DomainValidationError(f"{label} preview does not belong to photo {request.photo_key}")
        if after.preview.settings_fingerprint != develop.settings_fingerprint:
            raise DomainValidationError("after preview settings_fingerprint must match confirmed develop state")

        master_id = request.master_id or uuid4().hex
        revision = 1 if request.master_id is None else self.store.next_master_revision(session_id, master_id)
        master = StyleMasterRecord(
            master_id=master_id,
            revision=revision,
            session_id=session_id,
            status=MasterStatus.CONFIRMED,
            photo_ref=photo,
            target=target,
            confirmed_develop=develop,
            before_preview=before.preview,
            after_preview=after.preview,
            before_histogram=before.histogram,
            after_histogram=after.histogram,
            parameter_policy=request.parameter_policy,
            agent_info=request.agent_info,
            confirmed_at=self.clock(),
            confirmed_by=request.confirmed_by,
        )
        self.store.save_master(master)
        ensure_session_transition(session.state, SessionState.MASTER_CONFIRMED)
        session.current_master_ref = MasterRef(master_id=master_id, revision=revision)
        session.state = SessionState.MASTER_CONFIRMED
        session.updated_at = master.confirmed_at
        self.store.save_session(session)
        return master
