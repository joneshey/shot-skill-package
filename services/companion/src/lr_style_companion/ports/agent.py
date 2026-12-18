from typing import Protocol

from ..domain.models import (
    AgentProposalDraft,
    AgentProviderInfo,
    ProofingAgentRequest,
)


class AgentProvider(Protocol):
    def info(self) -> AgentProviderInfo: ...

    def propose(self, request: ProofingAgentRequest) -> AgentProposalDraft: ...
