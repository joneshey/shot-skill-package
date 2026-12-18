from .enums import SessionState
from .errors import InvalidStateError

_SESSION_TRANSITIONS: dict[SessionState, set[SessionState]] = {
    SessionState.DRAFT: {SessionState.SAMPLING},
    SessionState.SAMPLING: {SessionState.MASTER_CONFIRMED},
    SessionState.MASTER_CONFIRMED: {SessionState.BATCH_PLANNED},
    SessionState.BATCH_PLANNED: {SessionState.APPLYING},
    SessionState.APPLYING: {SessionState.REVIEW},
    SessionState.REVIEW: {SessionState.EXPORTED},
    SessionState.EXPORTED: set(),
}


def ensure_session_transition(current: SessionState, target: SessionState) -> None:
    if current == target:
        return
    if target not in _SESSION_TRANSITIONS.get(current, set()):
        raise InvalidStateError(f"invalid session transition: {current.value} -> {target.value}")
