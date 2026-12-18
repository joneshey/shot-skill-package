from collections.abc import Callable
from datetime import datetime, timezone

from ..domain.enums import SessionState
from ..domain.errors import InvalidStateError
from ..domain.models import ParameterPolicy, SessionRecord
from ..ports.agent import AgentProvider
from ..ports.repositories import SessionRepository
from .master import MasterService


class ProofingService:
    def __init__(
        self,
        store: SessionRepository,
        agent_provider: AgentProvider,
        master_service: MasterService,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.store = store
        self.agent_provider = agent_provider
        self.master_service = master_service
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def set_parameter_policy(
        self, session_id: str, policy: ParameterPolicy
    ) -> SessionRecord:
        session = self.store.get_session(session_id)
        if session.state not in (SessionState.DRAFT, SessionState.SAMPLING):
            raise InvalidStateError(
                "parameter policy can only be set before master confirmation"
            )
        if self.store.list_rounds(session_id):
            raise InvalidStateError("parameter policy is frozen after proofing starts")
        session.parameter_policy = policy
        session.updated_at = self.clock()
        self.store.save_session(session)
        return session
