import statistics
from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

from ..domain.enums import ErrorCode, ParameterClass, PlanStatus, ReceiptStatus, ReviewStatus, SessionState
from ..domain.errors import DomainValidationError, InvalidStateError, NotFoundError
from ..domain.models import (
    ActionDiff,
    AdjustmentPlan,
    ApplyReceipt,
    PhotoReviewResult,
    ReceiptInput,
    ReviewIssue,
    ReviewReport,
    ReviewRequest,
)
from ..domain.policies import value_errors, values_match
from ..domain.state_machines import ensure_session_transition
from ..ports.repositories import SessionRepository


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def latest_receipts(plan: AdjustmentPlan, receipts: list[ApplyReceipt]) -> dict[str, ApplyReceipt]:
    latest: dict[str, ApplyReceipt] = {}
    relevant = [receipt for receipt in receipts if receipt.plan_id == plan.plan_id]
    for receipt in sorted(relevant, key=lambda item: (item.finished_at, item.receipt_id)):
        latest[receipt.photo_ref.photo_key] = receipt
    return latest


class ReceiptService:
    def __init__(self, store: SessionRepository, clock: Callable[[], datetime] | None = None) -> None:
        self.store = store
        self.clock = clock or _utcnow

    def record(self, session_id: str, plan_id: str, data: ReceiptInput) -> ApplyReceipt:
        session = self.store.get_session(session_id)
        plan = self.store.load_plan(session_id, plan_id)
        if session.state not in (SessionState.BATCH_PLANNED, SessionState.APPLYING):
            raise InvalidStateError("receipts require batch_planned or applying session")
        if plan.status == PlanStatus.CANCELLED:
            if data.status != ReceiptStatus.RESTORED:
                raise InvalidStateError("cancelled plan accepts only restore receipts")
        elif plan.status not in (
            PlanStatus.CONFIRMED,
            PlanStatus.APPLYING,
            PlanStatus.APPLIED,
            PlanStatus.PARTIAL_FAILED,
        ):
            raise InvalidStateError("plan must be confirmed before recording receipts")
        if data.status not in (
            ReceiptStatus.APPLIED,
            ReceiptStatus.FAILED,
            ReceiptStatus.SKIPPED,
            ReceiptStatus.RESTORED,
        ):
            raise DomainValidationError("receipt input status must be applied, failed, skipped or restored")
        if data.finished_at < data.started_at:
            raise DomainValidationError("finished_at must not be earlier than started_at")
        item = next((item for item in plan.items if item.photo_ref.photo_key == data.photo_key), None)
        if item is None:
            raise NotFoundError(f"photo {data.photo_key} is not part of plan {plan_id}")
        if data.status == ReceiptStatus.RESTORED:
            if data.restore_point is None:
                raise DomainValidationError("restore receipt requires restore_point")
            prior_restore = next(
                (
                    receipt
                    for receipt in self.store.list_receipts(session_id, plan_id)
                    if receipt.photo_ref.photo_key == data.photo_key
                    and receipt.status in (ReceiptStatus.APPLIED, ReceiptStatus.VERIFIED, ReceiptStatus.FAILED)
                    and receipt.restore_point is not None
                    and receipt.restore_point.kind == data.restore_point.kind
                    and receipt.restore_point.ref == data.restore_point.ref
                ),
                None,
            )
            if prior_restore is None:
                raise DomainValidationError(
                    "restore receipt must reference a prior receipt restore point for this photo"
                )

        planned_by_field = {action.field: action for action in item.actions}
        requested_fields = {action.field for action in data.requested_actions}
        if len(data.requested_actions) != len(planned_by_field) or requested_fields != set(planned_by_field):
            raise DomainValidationError("receipt requested_actions must contain exactly the planned fields")
        for action in data.requested_actions:
            if not values_match(action.value, planned_by_field[action.field].value):
                raise DomainValidationError(f"receipt value for field '{action.field}' does not match the plan")

        readback_by_field = {}
        for readback in data.readback_actions:
            if readback.field in readback_by_field:
                raise DomainValidationError(f"duplicate readback field: {readback.field}")
            readback_by_field[readback.field] = readback

        diffs = []
        for action in data.requested_actions:
            readback = readback_by_field.get(action.field)
            diffs.append(
                ActionDiff(
                    field=action.field,
                    requested_value=action.value,
                    readback_value=readback.value if readback is not None else None,
                    matched=readback is not None and values_match(action.value, readback.value),
                )
            )

        status = data.status
        error_code = data.error_code
        error_message = data.error_message
        if status == ReceiptStatus.APPLIED:
            if data.restore_point is None:
                status = ReceiptStatus.FAILED
                error_code = ErrorCode.SNAPSHOT_UNAVAILABLE
                error_message = "restore point is required before applying settings"
            elif not all(diff.matched for diff in diffs):
                mismatched = [diff.field for diff in diffs if not diff.matched]
                status = ReceiptStatus.FAILED
                error_code = ErrorCode.READBACK_MISMATCH
                error_message = f"readback mismatch for fields: {', '.join(mismatched)}"
            else:
                status = ReceiptStatus.VERIFIED
        elif status == ReceiptStatus.FAILED and error_code is None:
            error_code = ErrorCode.APPLY_FAILED

        duration_ms = int((data.finished_at - data.started_at).total_seconds() * 1000)
        receipt = ApplyReceipt(
            receipt_id=uuid4().hex,
            session_id=session_id,
            plan_id=plan_id,
            photo_ref=item.photo_ref,
            restore_point=data.restore_point,
            requested_actions=data.requested_actions,
            readback_actions=data.readback_actions,
            diffs=diffs,
            status=status,
            error_code=error_code,
            error_message=error_message,
            adapter_path=data.adapter_path,
            started_at=data.started_at,
            finished_at=data.finished_at,
            duration_ms=duration_ms,
        )
        self.store.save_receipt(receipt)

        receipts = latest_receipts(plan, self.store.list_receipts(session_id, plan_id))
        if plan.status != PlanStatus.CANCELLED:
            final_statuses = {
                ReceiptStatus.VERIFIED,
                ReceiptStatus.FAILED,
                ReceiptStatus.SKIPPED,
                ReceiptStatus.RESTORED,
            }
            if all(
                item.photo_ref.photo_key in receipts and receipts[item.photo_ref.photo_key].status in final_statuses
                for item in plan.items
            ):
                if all(receipts[item.photo_ref.photo_key].status == ReceiptStatus.VERIFIED for item in plan.items):
                    plan.status = PlanStatus.APPLIED
                else:
                    plan.status = PlanStatus.PARTIAL_FAILED
            else:
                plan.status = PlanStatus.APPLYING
            self.store.save_plan(plan)

        ensure_session_transition(session.state, SessionState.APPLYING)
        session.state = SessionState.APPLYING
        session.updated_at = self.clock()
        self.store.save_session(session)
        return receipt


class ReviewService:
    _HARD_CODES = {
        "receipt_missing",
        "receipt_not_verified",
        "parameter_not_allowed",
        "parameter_out_of_range",
    }

    def __init__(self, store: SessionRepository, clock: Callable[[], datetime] | None = None) -> None:
        self.store = store
        self.clock = clock or _utcnow

    def evaluate(self, session_id: str, request: ReviewRequest) -> ReviewReport:
        session = self.store.get_session(session_id)
        if session.state != SessionState.APPLYING:
            raise InvalidStateError("review requires session in applying state")
        plan = self.store.load_plan(session_id, request.plan_id)
        if plan.status not in (PlanStatus.APPLIED, PlanStatus.PARTIAL_FAILED):
            raise InvalidStateError("plan must have terminal receipts for all items before review")
        master = self.store.load_master(
            session_id,
            plan.master_ref.master_id,
            plan.master_ref.revision,
        )
        receipts = latest_receipts(plan, self.store.list_receipts(session_id, plan.plan_id))

        histograms = {}
        for item in plan.items:
            photo_key = item.photo_ref.photo_key
            preview_id = request.photo_histograms.get(photo_key)
            if preview_id is None:
                histograms[photo_key] = None
                continue
            record = self.store.load_histogram(session_id, preview_id)
            if record.histogram.photo_key != photo_key:
                raise DomainValidationError(f"histogram {preview_id} does not belong to photo {photo_key}")
            histograms[photo_key] = record.histogram

        group_means = [master.after_histogram.metrics.luma_mean] + [
            hist.metrics.luma_mean for hist in histograms.values() if hist is not None
        ]
        median_mean = statistics.median(group_means) if len(group_means) >= 3 else None
        target_metrics = master.after_histogram.metrics
        thresholds = request.thresholds
        results = []
        for item in plan.items:
            photo_key = item.photo_ref.photo_key
            issues: list[ReviewIssue] = []
            receipt = receipts.get(photo_key)
            if receipt is None:
                issues.append(ReviewIssue(code="receipt_missing", message="no apply receipt for photo", photo_key=photo_key))
            elif receipt.status != ReceiptStatus.VERIFIED:
                issues.append(
                    ReviewIssue(
                        code="receipt_not_verified",
                        message=f"apply receipt status is {receipt.status.value}",
                        photo_key=photo_key,
                    )
                )
            if receipt is not None:
                for readback in receipt.readback_actions:
                    rule = master.parameter_policy.rule_for(readback.field)
                    if rule is None or rule.classification == ParameterClass.FORBIDDEN:
                        issues.append(
                            ReviewIssue(
                                code="parameter_not_allowed",
                                message=f"readback field '{readback.field}' is not allowed",
                                photo_key=photo_key,
                                field=readback.field,
                            )
                        )
                    else:
                        for message in value_errors(rule, readback.value):
                            issues.append(
                                ReviewIssue(
                                    code="parameter_out_of_range",
                                    message=message,
                                    photo_key=photo_key,
                                    field=readback.field,
                                )
                            )
            histogram = histograms[photo_key]
            if histogram is None:
                if photo_key not in request.photo_histograms:
                    issues.append(
                        ReviewIssue(code="histogram_missing", message="no histogram supplied for photo", photo_key=photo_key)
                    )
            else:
                snapshot = session.develop_states.get(photo_key)
                if snapshot is not None and histogram.settings_fingerprint != snapshot.settings_fingerprint:
                    issues.append(
                        ReviewIssue(
                            code="preview_stale",
                            message="histogram settings_fingerprint does not match latest develop state",
                            photo_key=photo_key,
                        )
                    )
                metrics = histogram.metrics
                if abs(metrics.luma_mean - target_metrics.luma_mean) > thresholds.luma_mean_delta:
                    issues.append(
                        ReviewIssue(
                            code="histogram_luma_mean",
                            message="luma mean differs from style master beyond threshold",
                            photo_key=photo_key,
                        )
                    )
                if abs(metrics.luma_std - target_metrics.luma_std) > thresholds.luma_std_delta:
                    issues.append(
                        ReviewIssue(
                            code="histogram_contrast",
                            message="luma contrast differs from style master beyond threshold",
                            photo_key=photo_key,
                        )
                    )
                if (
                    abs(metrics.highlight_clip_fraction - target_metrics.highlight_clip_fraction)
                    > thresholds.clip_fraction_delta
                    or abs(metrics.shadow_clip_fraction - target_metrics.shadow_clip_fraction)
                    > thresholds.clip_fraction_delta
                ):
                    issues.append(
                        ReviewIssue(
                            code="histogram_clipping",
                            message="highlight/shadow clipping differs from style master beyond threshold",
                            photo_key=photo_key,
                        )
                    )
                if (
                    median_mean is not None
                    and abs(metrics.luma_mean - median_mean) > thresholds.outlier_luma_mean_delta
                ):
                    issues.append(
                        ReviewIssue(
                            code="histogram_outlier",
                            message="luma mean is an outlier within the photo group",
                            photo_key=photo_key,
                        )
                    )
            if any(issue.code in self._HARD_CODES for issue in issues):
                status = ReviewStatus.FAIL
            elif issues:
                status = ReviewStatus.NEEDS_REVIEW
            else:
                status = ReviewStatus.PASS
            results.append(PhotoReviewResult(photo_key=photo_key, status=status, issues=issues))

        if any(result.status == ReviewStatus.FAIL for result in results):
            overall = ReviewStatus.FAIL
        elif any(result.status == ReviewStatus.NEEDS_REVIEW for result in results):
            overall = ReviewStatus.NEEDS_REVIEW
        else:
            overall = ReviewStatus.PASS
        now = self.clock()
        report = ReviewReport(
            review_id=uuid4().hex,
            session_id=session_id,
            plan_id=plan.plan_id,
            status=overall,
            photo_results=results,
            thresholds=thresholds,
            created_at=now,
        )
        self.store.save_review(report)
        ensure_session_transition(session.state, SessionState.REVIEW)
        session.state = SessionState.REVIEW
        session.updated_at = now
        self.store.save_session(session)
        return report
