from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from ..domain.enums import ErrorCode, ProofingRoundKind, SessionState
from ..domain.errors import (
    DomainValidationError,
    InvalidStateError,
    NotFoundError,
    ServiceError,
)
from ..domain.models import (
    AgentProposalDraft,
    AgentProviderInfo,
    ParameterPolicy,
    ProofingAgentRequest,
    ProofingMasterConfirmRequest,
    ProofingProposal,
    ProofingProposalRequest,
    ProofingRoundRecord,
    ProofingRoundRequest,
    SessionRecord,
    StyleMasterConfirmRequest,
    StyleMasterRecord,
)
from ..domain.policies import (
    compute_settings_fingerprint,
    readback_diffs,
    validate_proofing_suggestions,
)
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

    def record_round(
        self, session_id: str, request: ProofingRoundRequest
    ) -> ProofingRoundRecord:
        session = self.store.get_session(session_id)
        if session.state != SessionState.SAMPLING:
            raise InvalidStateError("session must be sampling before recording rounds")
        if not any(photo.photo_key == request.photo_key for photo in session.photos):
            raise NotFoundError(f"photo {request.photo_key} not found")
        current = session.develop_states.get(request.photo_key)
        if current is None:
            raise InvalidStateError(
                "develop state must be captured before recording rounds"
            )
        if (
            request.before_develop.photo_key != request.photo_key
            or request.after_develop.photo_key != request.photo_key
        ):
            raise DomainValidationError(
                "round develop snapshots must belong to requested photo"
            )
        for label, snapshot in (
            ("before_develop", request.before_develop),
            ("after_develop", request.after_develop),
        ):
            if compute_settings_fingerprint(snapshot.normalized_fields) != snapshot.settings_fingerprint:
                raise DomainValidationError(
                    f"{label}.settings_fingerprint does not match normalized_fields"
                )
        if current.settings_fingerprint != request.before_develop.settings_fingerprint:
            raise InvalidStateError(
                "before_develop must match current session develop state"
            )
        if (
            request.after_develop.settings_fingerprint
            == request.before_develop.settings_fingerprint
        ):
            raise DomainValidationError("proofing round must change develop state")

        target = self.store.load_target(session_id)
        if target is None:
            raise InvalidStateError("style target must be set before recording rounds")
        if session.parameter_policy is None:
            raise InvalidStateError(
                "parameter policy must be set before recording rounds"
            )

        before_record = self.store.load_histogram(
            session_id, request.before_preview_id
        )
        after_record = self.store.load_histogram(session_id, request.after_preview_id)
        if (
            before_record.preview.photo_key != request.photo_key
            or before_record.preview.settings_fingerprint
            != request.before_develop.settings_fingerprint
        ):
            raise ServiceError(
                ErrorCode.PREVIEW_STALE,
                "before preview does not match before_develop",
            )
        if (
            after_record.preview.photo_key != request.photo_key
            or after_record.preview.settings_fingerprint
            != request.after_develop.settings_fingerprint
        ):
            raise ServiceError(
                ErrorCode.PREVIEW_STALE,
                "after preview does not match after_develop",
            )

        suggested_actions = []
        diffs = []
        if request.kind == ProofingRoundKind.AGENT:
            if request.proposal_id is None:
                raise DomainValidationError("agent round requires proposal_id")
            proposal = self.store.load_proposal(session_id, request.proposal_id)
            if proposal.photo_key != request.photo_key:
                raise DomainValidationError("proposal does not belong to photo")
            if proposal.target_id != target.target_id:
                raise InvalidStateError("proposal target does not match current target")
            if (
                proposal.base_settings_fingerprint
                != request.before_develop.settings_fingerprint
            ):
                raise InvalidStateError(
                    "proposal baseline does not match before_develop"
                )
            suggested_actions = list(proposal.suggestions)
            diffs = readback_diffs(
                suggested_actions, request.after_develop.normalized_fields
            )
        elif request.kind == ProofingRoundKind.RESTORE:
            if request.restored_round_id is None:
                raise DomainValidationError("restore round requires restored_round_id")
            restored = self.store.load_round(session_id, request.restored_round_id)
            if restored.photo_key != request.photo_key:
                raise DomainValidationError("restored round does not belong to photo")
            if (
                request.after_develop.settings_fingerprint
                != restored.before_develop.settings_fingerprint
            ):
                raise DomainValidationError(
                    "restore round after_develop must match restored round before_develop"
                )

        prior = self.store.list_rounds(session_id, request.photo_key)
        now = self.clock()
        record = ProofingRoundRecord(
            round_id=uuid4().hex,
            session_id=session_id,
            photo_key=request.photo_key,
            round_number=len(prior) + 1,
            kind=request.kind,
            proposal_id=request.proposal_id,
            restored_round_id=request.restored_round_id,
            before_develop=request.before_develop,
            after_develop=request.after_develop,
            before_preview_id=request.before_preview_id,
            after_preview_id=request.after_preview_id,
            suggested_actions=suggested_actions,
            readback_diffs=diffs,
            restore_point=request.restore_point,
            note=request.note,
            created_at=now,
        )
        self.store.save_round(record)
        session.develop_states[request.photo_key] = request.after_develop
        session.updated_at = now
        self.store.save_session(session)
        return record

    def get_round(self, session_id: str, round_id: str) -> ProofingRoundRecord:
        return self.store.load_round(session_id, round_id)

    def list_rounds(
        self, session_id: str, photo_key: str | None = None
    ) -> list[ProofingRoundRecord]:
        return self.store.list_rounds(session_id, photo_key)

    def confirm_master(
        self, session_id: str, request: ProofingMasterConfirmRequest
    ) -> StyleMasterRecord:
        session = self.store.get_session(session_id)
        if session.state != SessionState.SAMPLING:
            raise InvalidStateError("session must be sampling before confirming master")
        if not any(photo.photo_key == request.photo_key for photo in session.photos):
            raise NotFoundError(f"photo {request.photo_key} not found")
        target = self.store.load_target(session_id)
        if target is None:
            raise InvalidStateError("style target must be set before confirming master")
        policy = session.parameter_policy
        if policy is None:
            raise InvalidStateError(
                "parameter policy must be set before confirming master"
            )
        develop = session.develop_states.get(request.photo_key)
        if develop is None:
            raise InvalidStateError(
                "develop state must be captured before confirming master"
            )
        rounds = self.store.list_rounds(session_id, request.photo_key)
        if not rounds:
            raise InvalidStateError(
                "at least one proofing round is required before confirming master"
            )
        for previous, current in zip(rounds, rounds[1:]):
            if (
                current.before_develop.settings_fingerprint
                != previous.after_develop.settings_fingerprint
            ):
                raise InvalidStateError(
                    "proofing rounds do not form a continuous chain"
                )
        latest = rounds[-1]
        if develop.settings_fingerprint != latest.after_develop.settings_fingerprint:
            raise InvalidStateError(
                "current develop state does not match latest proofing round"
            )

        proposal_ids: list[str] = []
        providers: list[dict[str, Any]] = []
        seen_providers: set[tuple[str, str, str | None]] = set()
        for item in rounds:
            if item.proposal_id is None or item.proposal_id in proposal_ids:
                continue
            proposal_ids.append(item.proposal_id)
            proposal = self.store.load_proposal(session_id, item.proposal_id)
            info = proposal.provider
            key = (info.provider_id, info.version, info.model)
            if key not in seen_providers:
                seen_providers.add(key)
                providers.append(info.model_dump())

        agent_info: dict[str, Any] = dict(request.agent_info)
        agent_info["proofing"] = {
            "round_ids": [item.round_id for item in rounds],
            "round_count": len(rounds),
            "proposal_ids": proposal_ids,
            "providers": providers,
        }
        first = rounds[0]
        master_request = StyleMasterConfirmRequest(
            photo_key=request.photo_key,
            before_preview_id=first.before_preview_id,
            after_preview_id=latest.after_preview_id,
            parameter_policy=policy,
            confirmed_by=request.confirmed_by,
            agent_info=agent_info,
            master_id=request.master_id,
        )
        return self.master_service.confirm(session_id, master_request)
