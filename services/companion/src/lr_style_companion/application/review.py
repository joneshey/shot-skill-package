from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

from ..domain.enums import ErrorCode, PlanStatus, ReceiptStatus, SessionState
from ..domain.errors import DomainValidationError, InvalidStateError, NotFoundError
from ..domain.models import (
    ActionDiff,
    AdjustmentPlan,
    ApplyReceipt,
    ReceiptInput,
)
from ..domain.policies import values_match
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
        if plan.status not in (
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
