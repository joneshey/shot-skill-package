from datetime import datetime, timezone

from lr_style_companion.adapters.agent.rules import RuleBasedAgentProvider
from lr_style_companion.domain.models import (
    AgentSuggestion,
    DevelopStateSnapshot,
    FieldRule,
    Histogram,
    HistogramMetrics,
    HistogramSpec,
    ParameterPolicy,
    PhotoRef,
    PreviewRef,
    ProofingAgentRequest,
    StyleTarget,
)
from lr_style_companion.domain.policies import (
    compute_settings_fingerprint,
    readback_diffs,
    validate_proofing_suggestions,
)
from tests.support import make_photo, make_snapshot, policy_payload

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)


def _request(
    fields: dict | None = None,
    constraints: list[str] | None = None,
    theme: str | None = "natural portrait",
    highlight: float = 0.0,
    shadow: float = 0.0,
    policy: dict | None = None,
) -> ProofingAgentRequest:
    values = fields or {"Exposure2012": 0.5, "Contrast2012": 0, "Saturation": 0}
    snapshot = DevelopStateSnapshot.model_validate(make_snapshot("p1", values))
    fingerprint = snapshot.settings_fingerprint
    preview = PreviewRef(
        preview_id="prev1",
        photo_key="p1",
        settings_fingerprint=fingerprint,
        width=16,
        height=16,
        mime="image/jpeg",
        byte_size=100,
        color_space="srgb_assumed",
        sha256="a" * 64,
        relative_path="previews/p1/prev1.jpg",
        created_at=NOW,
    )
    histogram = Histogram(
        preview_id="prev1",
        photo_key="p1",
        settings_fingerprint=fingerprint,
        spec=HistogramSpec(),
        channels={"r": [0.0], "g": [0.0], "b": [0.0], "luma": [1.0]},
        metrics=HistogramMetrics(
            luma_mean=0.5,
            luma_std=0.2,
            highlight_clip_fraction=highlight,
            shadow_clip_fraction=shadow,
        ),
    )
    target = StyleTarget(
        target_id="target1",
        created_at=NOW,
        theme_description=theme,
        constraints=constraints or [],
    )
    return ProofingAgentRequest(
        session_id="sess1",
        target=target,
        photo_ref=PhotoRef.model_validate(make_photo("p1", 0)),
        develop_state=snapshot,
        preview=preview,
        histogram=histogram,
        parameter_policy=ParameterPolicy.model_validate(policy or policy_payload()),
    )


def test_rule_provider_reports_info_and_protects_highlights() -> None:
    provider = RuleBasedAgentProvider()
    info = provider.info()
    assert info.provider_id == "rules"
    assert info.version == "rules-v1"
    assert info.model is None

    draft = provider.propose(_request(highlight=0.05))
    by_field = {item.field: item for item in draft.suggestions}
    assert by_field["Exposure2012"].value == 0.25
    assert "highlight" in by_field["Exposure2012"].reason


def test_rule_provider_lifts_shadows_and_skips_unwritable_or_boundary_fields() -> None:
    provider = RuleBasedAgentProvider()
    lifted = provider.propose(_request(shadow=0.05))
    assert lifted.suggestions[0].field == "Exposure2012"
    assert lifted.suggestions[0].value == 0.75

    forbidding_policy = policy_payload()
    forbidding_policy["rules"][0]["classification"] = "forbidden"
    skipped = provider.propose(_request(highlight=0.05, policy=forbidding_policy))
    assert all(item.field != "Exposure2012" for item in skipped.suggestions)
    assert "manual" in skipped.summary.lower()

    boundary_policy = policy_payload()
    boundary_policy["rules"][0]["minimum"] = 0.5
    boundary = provider.propose(
        _request(
            fields={"Exposure2012": 0.5, "Contrast2012": 0, "Saturation": 0},
            highlight=0.05,
            policy=boundary_policy,
        )
    )
    assert all(item.field != "Exposure2012" for item in boundary.suggestions)


def test_rule_provider_turns_muted_intent_into_bounded_saturation() -> None:
    provider = RuleBasedAgentProvider()
    draft = provider.propose(
        _request(
            fields={"Exposure2012": 0.5, "Contrast2012": 0, "Saturation": 5},
            constraints=["low saturation"],
            highlight=0.0,
        )
    )
    by_field = {item.field: item for item in draft.suggestions}
    assert by_field["Saturation"].value == -5
    assert isinstance(by_field["Saturation"].value, int)
    assert "saturation" in by_field["Saturation"].reason.lower()

    at_minimum = provider.propose(
        _request(
            fields={"Exposure2012": 0.5, "Contrast2012": 0, "Saturation": -100},
            constraints=["muted"],
        )
    )
    assert all(item.field != "Saturation" for item in at_minimum.suggestions)


def test_validate_proofing_suggestions_enforces_policy() -> None:
    policy = ParameterPolicy.model_validate(policy_payload())
    valid = [
        AgentSuggestion(field="Exposure2012", value=0.25, reason="ok"),
        AgentSuggestion(field="Contrast2012", value=12, reason="ok"),
    ]
    assert validate_proofing_suggestions(valid, policy) == []

    invalid = [
        AgentSuggestion(field="MaskGroupBasedCorrections", value="x", reason="bad"),
        AgentSuggestion(field="UnknownField", value=1, reason="bad"),
        AgentSuggestion(field="Exposure2012", value=9.0, reason="bad"),
        AgentSuggestion(field="Exposure2012", value=0.25, reason="dup"),
        AgentSuggestion(field="Contrast2012", value=1.5, reason="wrong type"),
    ]
    errors = validate_proofing_suggestions(invalid, policy)
    joined = "\n".join(errors)
    assert "forbidden" in joined
    assert "not declared" in joined
    assert "duplicate" in joined
    assert any("maximum" in item or "range" in item for item in errors)
    assert any("integer" in item for item in errors)


def test_readback_diffs_marks_missing_and_mismatched_fields() -> None:
    suggestions = [
        AgentSuggestion(field="Exposure2012", value=0.25, reason="ok"),
        AgentSuggestion(field="Contrast2012", value=12, reason="ok"),
        AgentSuggestion(field="Saturation", value=-10, reason="ok"),
    ]
    diffs = readback_diffs(
        suggestions,
        {"Exposure2012": 0.2500001, "Contrast2012": 11},
    )
    assert [item.field for item in diffs] == [
        "Exposure2012",
        "Contrast2012",
        "Saturation",
    ]
    assert diffs[0].matched is True
    assert diffs[1].matched is False
    assert diffs[1].readback_value == 11
    assert diffs[2].matched is False
    assert diffs[2].readback_value is None
