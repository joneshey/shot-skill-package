from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

from ..domain.enums import ErrorCode, SessionState
from ..domain.errors import InvalidStateError, NotFoundError, ServiceError
from ..domain.models import (
    AgentProposalDraft,
    AgentProviderInfo,
    ParameterPolicy,
    ProofingAgentRequest,
    ProofingProposal,
    ProofingProposalRequest,
    SessionRecord,
)
from ..domain.policies import validate_proofing_suggestions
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

    def propose(
        self, session_id: str, request: ProofingProposalRequest
    ) -> ProofingProposal:
        session = self.store.get_session(session_id)
        if session.state != SessionState.SAMPLING:
            raise InvalidStateError("session must be sampling before requesting proposals")
        photo = next(
            (item for item in session.photos if item.photo_key == request.photo_key),
            None,
        )
        if photo is None:
            raise NotFoundError(f"photo {request.photo_key} not found")
        develop = session.develop_states.get(request.photo_key)
        if develop is None:
            raise InvalidStateError(
                "develop state must be captured before requesting proposals"
            )
        target = self.store.load_target(session_id)
        if target is None:
            raise InvalidStateError("style target must be set before requesting proposals")
        policy = session.parameter_policy
        if policy is None:
            raise InvalidStateError(
                "parameter policy must be set before requesting proposals"
            )
        record = self.store.load_histogram(session_id, request.preview_id)
        preview = record.preview
        if (
            preview.photo_key != request.photo_key
            or preview.settings_fingerprint != develop.settings_fingerprint
        ):
            raise ServiceError(
                ErrorCode.PREVIEW_STALE,
                "preview does not match current develop state and photo",
            )

        agent_request = ProofingAgentRequest(
            session_id=session_id,
            target=target,
            photo_ref=photo,
            develop_state=develop,
            preview=preview,
            histogram=record.histogram,
            parameter_policy=policy,
        )
        try:
            raw_info = self.agent_provider.info()
            raw_draft = self.agent_provider.propose(agent_request)
        except Exception as exc:
            raise ServiceError(
                ErrorCode.AGENT_UNAVAILABLE, f"agent provider failed: {exc}"
            ) from exc
        try:
            info = (
                raw_info
                if isinstance(raw_info, AgentProviderInfo)
                else AgentProviderInfo.model_validate(raw_info)
            )
            draft = (
                raw_draft
                if isinstance(raw_draft, AgentProposalDraft)
                else AgentProposalDraft.model_validate(raw_draft)
            )
        except Exception as exc:
            raise ServiceError(
                ErrorCode.AGENT_INVALID_OUTPUT,
                "agent provider returned invalid output",
                {"errors": [str(exc)]},
            ) from exc

        errors = validate_proofing_suggestions(draft.suggestions, policy)
        if errors:
            raise ServiceError(
                ErrorCode.AGENT_INVALID_OUTPUT,
                "agent suggestions violate parameter policy",
                {"errors": errors},
            )

        proposal = ProofingProposal(
            proposal_id=uuid4().hex,
            session_id=session_id,
            photo_key=request.photo_key,
            target_id=target.target_id,
            base_settings_fingerprint=develop.settings_fingerprint,
            preview_id=request.preview_id,
            suggestions=[item.model_copy(deep=True) for item in draft.suggestions],
            summary=draft.summary,
            provider=info,
            created_at=self.clock(),
        )
        self.store.save_proposal(proposal)
        return proposal

    def get_proposal(self, session_id: str, proposal_id: str) -> ProofingProposal:
        return self.store.load_proposal(session_id, proposal_id)
