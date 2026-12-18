from enum import StrEnum


class ErrorCode(StrEnum):
    NO_SELECTION = "no_selection"
    PHOTO_UNRESOLVED = "photo_unresolved"
    PHOTO_OFFLINE = "photo_offline"
    CAPABILITY_MISSING = "capability_missing"
    WRITE_DENIED = "write_denied"
    APPLY_FAILED = "apply_failed"
    READBACK_MISMATCH = "readback_mismatch"
    PREVIEW_STALE = "preview_stale"
    SNAPSHOT_UNAVAILABLE = "snapshot_unavailable"
    SERVICE_UNAVAILABLE = "service_unavailable"
    EXPORT_FAILED = "export_failed"
    VALIDATION_FAILED = "validation_failed"
    NOT_FOUND = "not_found"
    INVALID_STATE = "invalid_state"
    AGENT_UNAVAILABLE = "agent_unavailable"
    AGENT_INVALID_OUTPUT = "agent_invalid_output"


class SessionState(StrEnum):
    DRAFT = "draft"
    SAMPLING = "sampling"
    MASTER_CONFIRMED = "master_confirmed"
    BATCH_PLANNED = "batch_planned"
    APPLYING = "applying"
    REVIEW = "review"
    EXPORTED = "exported"


class MasterStatus(StrEnum):
    DRAFT = "draft"
    CONFIRMED = "confirmed"
    SUPERSEDED = "superseded"


class PlanStatus(StrEnum):
    PROPOSED = "proposed"
    VALIDATED = "validated"
    CONFIRMED = "confirmed"
    APPLYING = "applying"
    APPLIED = "applied"
    PARTIAL_FAILED = "partial_failed"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class ActionSource(StrEnum):
    SHARED = "shared"
    ADAPTIVE = "adaptive"
    MANUAL = "manual"


class ReceiptStatus(StrEnum):
    PENDING = "pending"
    SNAPSHOT_SAVED = "snapshot_saved"
    APPLIED = "applied"
    VERIFIED = "verified"
    FAILED = "failed"
    SKIPPED = "skipped"
    RESTORED = "restored"


class ReviewStatus(StrEnum):
    PASS = "pass"
    NEEDS_REVIEW = "needs_review"
    FAIL = "fail"


class ParameterClass(StrEnum):
    SHARED = "shared"
    ADAPTIVE = "adaptive"
    FORBIDDEN = "forbidden"


class ProofingRoundKind(StrEnum):
    AGENT = "agent"
    MANUAL = "manual"
    RESTORE = "restore"
