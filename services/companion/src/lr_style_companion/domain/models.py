from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .enums import (
    ActionSource,
    ErrorCode,
    MasterStatus,
    ParameterClass,
    PlanStatus,
    ProofingRoundKind,
    ReceiptStatus,
    ReviewStatus,
    SessionState,
)


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PhotoRef(ContractModel):
    photo_key: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    lr_uuid: str = Field(min_length=1)
    copy_name: str | None = None
    file_name: str = Field(min_length=1)
    capture_time: datetime | None = None
    group_order: int = Field(ge=0)
    original_path: str = Field(min_length=1)


class StyleTargetInput(ContractModel):
    theme_description: str | None = None
    reference_image_path: str | None = None
    reference_image_sha256: str | None = Field(
        default=None, pattern=r"^[a-f0-9]{64}$"
    )
    constraints: list[str] = Field(default_factory=list)
    source: Literal["user", "lr"] = "user"


class StyleTarget(ContractModel):
    target_id: str
    created_at: datetime
    theme_description: str | None = None
    reference_image_path: str | None = None
    reference_image_sha256: str | None = Field(
        default=None, pattern=r"^[a-f0-9]{64}$"
    )
    reference_preview_path: str | None = None
    constraints: list[str] = Field(default_factory=list)
    source: Literal["user", "lr"] = "user"

    @model_validator(mode="after")
    def require_direction(self) -> "StyleTarget":
        if not (self.theme_description and self.theme_description.strip()) and not self.reference_image_path:
            raise ValueError("theme_description or reference_image_path is required")
        return self


class DevelopStateSnapshot(ContractModel):
    photo_key: str
    lr_version: str = Field(min_length=1)
    captured_at: datetime
    raw_settings: dict[str, Any] = Field(default_factory=dict)
    normalized_fields: dict[str, Any] = Field(default_factory=dict)
    unknown_fields: list[str] = Field(default_factory=list)
    settings_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")


class FieldRule(ContractModel):
    field: str = Field(min_length=1)
    classification: ParameterClass
    value_type: Literal["number", "int", "bool", "string"]
    minimum: float | None = None
    maximum: float | None = None

    @model_validator(mode="after")
    def validate_range(self) -> "FieldRule":
        if self.minimum is not None or self.maximum is not None:
            if self.value_type not in ("number", "int"):
                raise ValueError("minimum/maximum are only valid for numeric fields")
            if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
                raise ValueError("minimum must be <= maximum")
        return self


class ParameterPolicy(ContractModel):
    rules: list[FieldRule]

    @model_validator(mode="after")
    def unique_fields(self) -> "ParameterPolicy":
        seen: set[str] = set()
        for rule in self.rules:
            if rule.field in seen:
                raise ValueError(f"duplicate field rule: {rule.field}")
            seen.add(rule.field)
        return self

    def rule_for(self, field: str) -> FieldRule | None:
        for rule in self.rules:
            if rule.field == field:
                return rule
        return None


class HistogramSpec(ContractModel):
    algorithm_version: str = "hist-v1"
    bins: int = Field(default=64, ge=8, le=256)
    value_range: tuple[int, int] = (0, 255)
    normalization: Literal["sum_to_one"] = "sum_to_one"


class PreviewRef(ContractModel):
    preview_id: str = Field(min_length=1)
    photo_key: str
    settings_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    mime: str
    byte_size: int = Field(gt=0)
    color_space: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    relative_path: str
    created_at: datetime


class HistogramMetrics(ContractModel):
    luma_mean: float
    luma_std: float
    highlight_clip_fraction: float = Field(ge=0, le=1)
    shadow_clip_fraction: float = Field(ge=0, le=1)


class Histogram(ContractModel):
    preview_id: str
    photo_key: str
    settings_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    spec: HistogramSpec
    channels: dict[str, list[float]]
    metrics: HistogramMetrics


class HistogramRecord(ContractModel):
    preview: PreviewRef
    histogram: Histogram


class MasterRef(ContractModel):
    master_id: str = Field(min_length=1)
    revision: int = Field(ge=1)


class StyleMasterRecord(ContractModel):
    master_id: str
    revision: int = Field(ge=1)
    session_id: str
    status: MasterStatus = MasterStatus.CONFIRMED
    photo_ref: PhotoRef
    target: StyleTarget
    confirmed_develop: DevelopStateSnapshot
    before_preview: PreviewRef
    after_preview: PreviewRef
    before_histogram: Histogram
    after_histogram: Histogram
    parameter_policy: ParameterPolicy
    agent_info: dict[str, Any] = Field(default_factory=dict)
    confirmed_at: datetime
    confirmed_by: str = Field(min_length=1)


class StyleMasterConfirmRequest(ContractModel):
    photo_key: str
    before_preview_id: str
    after_preview_id: str
    parameter_policy: ParameterPolicy
    confirmed_by: str = Field(min_length=1)
    agent_info: dict[str, Any] = Field(default_factory=dict)
    master_id: str | None = None


class AdjustmentAction(ContractModel):
    field: str = Field(min_length=1)
    value: Any
    source: ActionSource
    reason: str = Field(min_length=1)


class PlanItem(ContractModel):
    photo_ref: PhotoRef
    baseline_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    actions: list[AdjustmentAction]


class PlanItemInput(ContractModel):
    photo_key: str
    baseline_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    actions: list[AdjustmentAction]


class PlanDraft(ContractModel):
    master_id: str
    master_revision: int = Field(ge=1)
    items: list[PlanItemInput] = Field(min_length=1)
    excluded_fields: list[str] = Field(default_factory=list)


class PlanCancelRequest(ContractModel):
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class AdjustmentPlan(ContractModel):
    plan_id: str
    session_id: str
    master_ref: MasterRef
    status: PlanStatus = PlanStatus.VALIDATED
    items: list[PlanItem]
    excluded_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    generator_version: str = "manual-v1"
    created_at: datetime
    cancelled_at: datetime | None = None
    cancel_reason: str | None = Field(default=None, max_length=500)


class RestorePoint(ContractModel):
    kind: Literal["lr_snapshot", "parameter_snapshot"]
    ref: str = Field(min_length=1)
    before_values: dict[str, Any] = Field(default_factory=dict)


class RequestedAction(ContractModel):
    field: str = Field(min_length=1)
    value: Any


class ReadbackAction(ContractModel):
    field: str = Field(min_length=1)
    value: Any


class ActionDiff(ContractModel):
    field: str
    requested_value: Any
    readback_value: Any
    matched: bool


class AgentProviderInfo(ContractModel):
    provider_id: str = Field(min_length=1, max_length=64)
    version: str = Field(min_length=1, max_length=64)
    model: str | None = Field(default=None, max_length=128)


class AgentSuggestion(ContractModel):
    field: str = Field(min_length=1, max_length=128)
    value: Any
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def reason_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("reason must not be blank")
        return value.strip()


class AgentProposalDraft(ContractModel):
    summary: str = Field(min_length=1, max_length=1000)
    suggestions: list[AgentSuggestion] = Field(max_length=32)


class ProofingAgentRequest(ContractModel):
    session_id: str = Field(min_length=1, max_length=64)
    target: StyleTarget
    photo_ref: PhotoRef
    develop_state: DevelopStateSnapshot
    preview: PreviewRef
    histogram: Histogram
    parameter_policy: ParameterPolicy


class ProofingProposalRequest(ContractModel):
    photo_key: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    preview_id: str = Field(min_length=1, max_length=64)


class ProofingProposal(ContractModel):
    proposal_id: str = Field(min_length=1, max_length=64)
    session_id: str = Field(min_length=1, max_length=64)
    photo_key: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    target_id: str = Field(min_length=1, max_length=64)
    base_settings_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    preview_id: str = Field(min_length=1, max_length=64)
    suggestions: list[AgentSuggestion] = Field(max_length=32)
    summary: str = Field(min_length=1, max_length=1000)
    provider: AgentProviderInfo
    created_at: datetime


class ProofingRoundRequest(ContractModel):
    photo_key: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    kind: ProofingRoundKind
    proposal_id: str | None = Field(default=None, min_length=1, max_length=64)
    restored_round_id: str | None = Field(default=None, min_length=1, max_length=64)
    before_develop: DevelopStateSnapshot
    after_develop: DevelopStateSnapshot
    before_preview_id: str = Field(min_length=1, max_length=64)
    after_preview_id: str = Field(min_length=1, max_length=64)
    restore_point: RestorePoint | None = None
    note: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_references(self) -> "ProofingRoundRequest":
        if self.kind == ProofingRoundKind.AGENT:
            if self.proposal_id is None or self.restored_round_id is not None:
                raise ValueError(
                    "agent round requires proposal_id and forbids restored_round_id"
                )
        elif self.kind == ProofingRoundKind.MANUAL:
            if self.proposal_id is not None or self.restored_round_id is not None:
                raise ValueError(
                    "manual round forbids proposal_id and restored_round_id"
                )
        else:
            if self.restored_round_id is None or self.proposal_id is not None:
                raise ValueError(
                    "restore round requires restored_round_id and forbids proposal_id"
                )
        return self


class ProofingRoundRecord(ContractModel):
    round_id: str = Field(min_length=1, max_length=64)
    session_id: str = Field(min_length=1, max_length=64)
    photo_key: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    round_number: int = Field(ge=1)
    kind: ProofingRoundKind
    proposal_id: str | None = Field(default=None, min_length=1, max_length=64)
    restored_round_id: str | None = Field(default=None, min_length=1, max_length=64)
    before_develop: DevelopStateSnapshot
    after_develop: DevelopStateSnapshot
    before_preview_id: str = Field(min_length=1, max_length=64)
    after_preview_id: str = Field(min_length=1, max_length=64)
    suggested_actions: list[AgentSuggestion] = Field(max_length=32)
    readback_diffs: list[ActionDiff] = Field(max_length=32)
    restore_point: RestorePoint | None = None
    note: str | None = Field(default=None, max_length=1000)
    created_at: datetime


class ProofingMasterConfirmRequest(ContractModel):
    photo_key: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    confirmed_by: str = Field(min_length=1, max_length=128)
    agent_info: dict[str, Any] = Field(default_factory=dict)
    master_id: str | None = Field(default=None, min_length=1, max_length=64)


class ReceiptInput(ContractModel):
    photo_key: str
    restore_point: RestorePoint | None = None
    requested_actions: list[RequestedAction]
    readback_actions: list[ReadbackAction] = Field(default_factory=list)
    status: ReceiptStatus
    error_code: ErrorCode | None = None
    error_message: str | None = None
    adapter_path: str | None = None
    started_at: datetime
    finished_at: datetime


class ApplyReceipt(ContractModel):
    receipt_id: str
    session_id: str
    plan_id: str
    photo_ref: PhotoRef
    restore_point: RestorePoint | None = None
    requested_actions: list[RequestedAction]
    readback_actions: list[ReadbackAction]
    diffs: list[ActionDiff]
    status: ReceiptStatus
    error_code: ErrorCode | None = None
    error_message: str | None = None
    adapter_path: str | None = None
    started_at: datetime
    finished_at: datetime
    duration_ms: int = Field(ge=0)


class ReviewThresholds(ContractModel):
    luma_mean_delta: float = Field(default=25.0, gt=0)
    luma_std_delta: float = Field(default=20.0, gt=0)
    clip_fraction_delta: float = Field(default=0.08, gt=0)
    outlier_luma_mean_delta: float = Field(default=25.0, gt=0)


class ReviewIssue(ContractModel):
    code: str
    message: str
    photo_key: str | None = None
    field: str | None = None


class PhotoReviewResult(ContractModel):
    photo_key: str
    status: ReviewStatus
    issues: list[ReviewIssue] = Field(default_factory=list)


class ReviewRequest(ContractModel):
    plan_id: str
    photo_histograms: dict[str, str] = Field(default_factory=dict)
    thresholds: ReviewThresholds = Field(default_factory=ReviewThresholds)


class ReviewReport(ContractModel):
    review_id: str
    session_id: str
    plan_id: str
    status: ReviewStatus
    photo_results: list[PhotoReviewResult]
    thresholds: ReviewThresholds
    created_at: datetime


class ExportRecord(ContractModel):
    photo_key: str
    exported_path: str = Field(min_length=1)
    export_settings: dict[str, Any] = Field(default_factory=dict)
    exported_at: datetime


class HandoffRequest(ContractModel):
    plan_id: str
    review_id: str
    exports: list[ExportRecord] = Field(min_length=1)
    photo_histograms: dict[str, str] = Field(default_factory=dict)
    plugin_version: str = Field(min_length=1)
    user_confirmed: bool
    confirmed_by: str | None = None


class HandoffItem(ContractModel):
    export: ExportRecord
    photo_ref: PhotoRef
    final_develop: DevelopStateSnapshot | None = None
    after_histogram_preview_id: str
    review_status: ReviewStatus
    receipt_id: str | None = None


class HandoffManifest(ContractModel):
    handoff_id: str
    session_id: str
    plan_id: str
    review_id: str
    created_at: datetime
    target: StyleTarget
    master_ref: MasterRef
    plugin_version: str
    service_version: str
    schema_version: str
    user_confirmed: bool
    confirmed_by: str | None = None
    items: list[HandoffItem]


class SessionRecord(ContractModel):
    session_id: str
    name: str | None = None
    state: SessionState = SessionState.DRAFT
    created_at: datetime
    updated_at: datetime
    photos: list[PhotoRef] = Field(default_factory=list)
    parameter_policy: ParameterPolicy | None = None
    current_master_ref: MasterRef | None = None
    develop_states: dict[str, DevelopStateSnapshot] = Field(default_factory=dict)


class CreateSessionRequest(ContractModel):
    name: str | None = None


class AddPhotosRequest(ContractModel):
    photos: list[PhotoRef] = Field(min_length=1)
