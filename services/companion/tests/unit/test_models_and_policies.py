import json
from pathlib import Path

import pytest

from lr_style_companion.domain.enums import ActionSource, ErrorCode, ParameterClass
from lr_style_companion.domain.errors import DomainValidationError, ServiceError
from lr_style_companion.domain.models import (
    AdjustmentAction,
    AdjustmentPlan,
    ApplyReceipt,
    DevelopStateSnapshot,
    FieldRule,
    HandoffManifest,
    Histogram,
    ParameterPolicy,
    PhotoRef,
    PreviewRef,
    ProofingProposal,
    ProofingRoundRecord,
    ReviewReport,
    SessionRecord,
    StyleMasterRecord,
    StyleTarget,
)
from lr_style_companion.domain.policies import compute_settings_fingerprint, validate_actions, values_match

SCHEMA_DIR = Path(__file__).resolve().parents[4] / "shared" / "schemas" / "v1"


def test_settings_fingerprint_is_stable_for_key_order():
    assert compute_settings_fingerprint({"b": 2, "a": 1}) == compute_settings_fingerprint({"a": 1, "b": 2})
    assert compute_settings_fingerprint({"a": 1}) != compute_settings_fingerprint({"a": 2})


def test_style_target_requires_description_or_reference():
    with pytest.raises(ValueError):
        StyleTarget(target_id="t1", created_at="2026-12-18T00:00:00+00:00")
    target = StyleTarget(
        target_id="t1",
        created_at="2026-12-18T00:00:00+00:00",
        theme_description="warm portrait",
    )
    assert target.theme_description == "warm portrait"


def test_parameter_policy_rejects_duplicate_fields_and_bad_range():
    with pytest.raises(ValueError):
        ParameterPolicy(
            rules=[
                FieldRule(field="Exposure2012", classification=ParameterClass.ADAPTIVE, value_type="number"),
                FieldRule(field="Exposure2012", classification=ParameterClass.SHARED, value_type="number"),
            ]
        )
    with pytest.raises(ValueError):
        FieldRule(field="Contrast2012", classification=ParameterClass.SHARED, value_type="int", minimum=10, maximum=1)


def test_action_validation_checks_source_type_range_and_forbidden():
    policy = ParameterPolicy(
        rules=[
            FieldRule(field="Exposure2012", classification=ParameterClass.ADAPTIVE, value_type="number", minimum=-5, maximum=5),
            FieldRule(field="Contrast2012", classification=ParameterClass.SHARED, value_type="int", minimum=-100, maximum=100),
            FieldRule(field="MaskGroupBasedCorrections", classification=ParameterClass.FORBIDDEN, value_type="string"),
        ]
    )
    ok = [
        AdjustmentAction(field="Exposure2012", value=0.5, source=ActionSource.ADAPTIVE, reason="exposure"),
        AdjustmentAction(field="Contrast2012", value=10, source=ActionSource.SHARED, reason="look"),
    ]
    assert validate_actions(ok, policy, set()) == []

    bad = [
        AdjustmentAction(field="Exposure2012", value=9, source=ActionSource.SHARED, reason="bad"),
        AdjustmentAction(field="Contrast2012", value=10.5, source=ActionSource.SHARED, reason="bad type"),
        AdjustmentAction(field="MaskGroupBasedCorrections", value="{}", source=ActionSource.SHARED, reason="forbidden"),
    ]
    errors = validate_actions(bad, policy, set())
    assert any("cannot use shared source" in e for e in errors)
    assert any("must be an integer" in e for e in errors)
    assert any("above maximum" in e for e in errors)
    assert any("forbidden" in e for e in errors)


def test_values_match_handles_bool_and_numbers():
    assert values_match(1, 1.0)
    assert not values_match(True, 1)
    assert values_match(False, False)
    assert not values_match("1", 1)


def test_service_error_shape():
    error = DomainValidationError("bad input", {"errors": ["x"]})
    assert isinstance(error, ServiceError)
    assert error.code is ErrorCode.VALIDATION_FAILED
    assert error.to_dict() == {
        "error": {"code": "validation_failed", "message": "bad input", "details": {"errors": ["x"]}}
    }


def test_shared_schemas_match_models():
    expected = {
        "photo-ref": PhotoRef,
        "style-target": StyleTarget,
        "develop-state-snapshot": DevelopStateSnapshot,
        "parameter-policy": ParameterPolicy,
        "preview-ref": PreviewRef,
        "histogram": Histogram,
        "style-master-record": StyleMasterRecord,
        "adjustment-plan": AdjustmentPlan,
        "apply-receipt": ApplyReceipt,
        "review-report": ReviewReport,
        "handoff-manifest": HandoffManifest,
        "session-record": SessionRecord,
        "proofing-proposal": ProofingProposal,
        "proofing-round": ProofingRoundRecord,
    }
    for name, model in expected.items():
        path = SCHEMA_DIR / f"{name}.schema.json"
        assert path.is_file(), f"missing schema {path}"
        assert json.loads(path.read_text(encoding="utf-8")) == model.model_json_schema()
