from ...domain.enums import ParameterClass
from ...domain.models import (
    AgentProposalDraft,
    AgentProviderInfo,
    AgentSuggestion,
    FieldRule,
    ProofingAgentRequest,
)
from ...domain.policies import value_errors, values_match

_HIGHLIGHT_TOKENS = ("高光", "highlight")
_SHADOW_TOKENS = ("暗部", "阴影", "shadow")
_MUTED_TOKENS = ("低饱和", "muted", "low saturation", "desaturate", "desaturated")


class RuleBasedAgentProvider:
    def info(self) -> AgentProviderInfo:
        return AgentProviderInfo(provider_id="rules", version="rules-v1")

    def propose(self, request: ProofingAgentRequest) -> AgentProposalDraft:
        suggestions: list[AgentSuggestion] = []
        fields = request.develop_state.normalized_fields
        pieces = [request.target.theme_description or "", *request.target.constraints]
        text = " ".join(pieces).lower()
        metrics = request.histogram.metrics

        exposure_rule = self._writable_rule(request, "Exposure2012")
        current_exposure = fields.get("Exposure2012")
        if (
            exposure_rule is not None
            and isinstance(current_exposure, (int, float))
            and not isinstance(current_exposure, bool)
        ):
            candidate: float | None = None
            reason = ""
            if metrics.highlight_clip_fraction >= 0.02 or any(
                token in text for token in _HIGHLIGHT_TOKENS
            ):
                candidate = round(float(current_exposure) - 0.25, 4)
                reason = "reduce exposure to protect highlights"
            elif metrics.shadow_clip_fraction >= 0.02 or any(
                token in text for token in _SHADOW_TOKENS
            ):
                candidate = round(float(current_exposure) + 0.25, 4)
                reason = "lift exposure to recover shadow detail"
            if (
                candidate is not None
                and not value_errors(exposure_rule, candidate)
                and not values_match(candidate, current_exposure)
            ):
                suggestions.append(
                    AgentSuggestion(
                        field="Exposure2012", value=candidate, reason=reason
                    )
                )

        saturation_rule = self._writable_rule(request, "Saturation")
        current_saturation = fields.get("Saturation")
        if (
            saturation_rule is not None
            and any(token in text for token in _MUTED_TOKENS)
            and isinstance(current_saturation, (int, float))
            and not isinstance(current_saturation, bool)
        ):
            lower = (
                saturation_rule.minimum
                if saturation_rule.minimum is not None
                else -100.0
            )
            candidate_saturation: float = max(lower, float(current_saturation) - 10.0)
            if saturation_rule.value_type == "int":
                candidate_saturation = int(round(candidate_saturation))
            if not value_errors(saturation_rule, candidate_saturation) and not values_match(
                candidate_saturation, current_saturation
            ):
                suggestions.append(
                    AgentSuggestion(
                        field="Saturation",
                        value=candidate_saturation,
                        reason="reduce saturation for the requested muted look",
                    )
                )

        if suggestions:
            summary = f"proposed {len(suggestions)} bounded field adjustment(s)"
        else:
            summary = "no deterministic rule matched; manual adjustment is allowed"
        return AgentProposalDraft(summary=summary, suggestions=suggestions)

    @staticmethod
    def _writable_rule(request: ProofingAgentRequest, field: str) -> FieldRule | None:
        rule = request.parameter_policy.rule_for(field)
        if rule is None or rule.classification == ParameterClass.FORBIDDEN:
            return None
        return rule
