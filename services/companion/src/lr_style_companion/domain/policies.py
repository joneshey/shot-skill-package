import hashlib
import json
from typing import Any

from .enums import ActionSource, ParameterClass
from .models import ActionDiff, AdjustmentAction, AgentSuggestion, FieldRule, ParameterPolicy


def compute_settings_fingerprint(fields: dict[str, Any]) -> str:
    canonical = json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def values_match(requested: Any, actual: Any) -> bool:
    if isinstance(requested, bool) or isinstance(actual, bool):
        return type(requested) is type(actual) and requested == actual
    if isinstance(requested, (int, float)) and isinstance(actual, (int, float)):
        return abs(float(requested) - float(actual)) <= 1e-6
    return type(requested) is type(actual) and requested == actual


def value_errors(rule: FieldRule, value: Any) -> list[str]:
    if rule.value_type == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return [f"field '{rule.field}' must be a number"]
        numeric = float(value)
    elif rule.value_type == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            return [f"field '{rule.field}' must be an integer"]
        numeric = float(value)
    elif rule.value_type == "bool":
        if not isinstance(value, bool):
            return [f"field '{rule.field}' must be a boolean"]
        return []
    else:
        if not isinstance(value, str):
            return [f"field '{rule.field}' must be a string"]
        return []

    errors: list[str] = []
    if rule.minimum is not None and numeric < rule.minimum:
        errors.append(f"field '{rule.field}' value {value} is below minimum {rule.minimum}")
    if rule.maximum is not None and numeric > rule.maximum:
        errors.append(f"field '{rule.field}' value {value} is above maximum {rule.maximum}")
    return errors


def validate_actions(
    actions: list[AdjustmentAction],
    policy: ParameterPolicy,
    excluded_fields: set[str],
) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    for action in actions:
        if action.field in seen:
            errors.append(f"duplicate action for field '{action.field}'")
            continue
        seen.add(action.field)
        if action.field in excluded_fields:
            errors.append(f"field '{action.field}' is excluded from this plan")
        rule = policy.rule_for(action.field)
        if rule is None:
            errors.append(f"field '{action.field}' is not allowed by parameter policy")
            continue
        if rule.classification == ParameterClass.FORBIDDEN:
            errors.append(f"field '{action.field}' is forbidden by parameter policy")
            continue
        if rule.classification == ParameterClass.SHARED and action.source == ActionSource.ADAPTIVE:
            errors.append(f"shared field '{action.field}' cannot use adaptive source")
        if rule.classification == ParameterClass.ADAPTIVE and action.source == ActionSource.SHARED:
            errors.append(f"adaptive field '{action.field}' cannot use shared source")
        errors.extend(value_errors(rule, action.value))
    return errors


def validate_proofing_suggestions(
    suggestions: list[AgentSuggestion], policy: ParameterPolicy
) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    for suggestion in suggestions:
        field = suggestion.field
        if field in seen:
            errors.append(f"duplicate suggestion for field {field}")
            continue
        seen.add(field)
        rule = policy.rule_for(field)
        if rule is None:
            errors.append(f"field {field} is not declared in parameter policy")
            continue
        if rule.classification == ParameterClass.FORBIDDEN:
            errors.append(f"field {field} is forbidden by parameter policy")
            continue
        errors.extend(value_errors(rule, suggestion.value))
    return errors


def readback_diffs(
    suggestions: list[AgentSuggestion], after_fields: dict[str, Any]
) -> list[ActionDiff]:
    diffs: list[ActionDiff] = []
    for suggestion in suggestions:
        present = suggestion.field in after_fields
        actual = after_fields.get(suggestion.field)
        matched = present and values_match(suggestion.value, actual)
        diffs.append(
            ActionDiff(
                field=suggestion.field,
                requested_value=suggestion.value,
                readback_value=actual,
                matched=matched,
            )
        )
    return diffs
