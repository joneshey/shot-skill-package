from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

from ..domain.enums import PlanStatus, ReceiptStatus, SessionState
from ..domain.errors import DomainValidationError, InvalidStateError
from ..domain.models import (
    ActionDiff,
    AdjustmentPlan,
    ApplyReceipt,
    PlanCancelRequest,
    PlanDraft,
    PlanItem,
    RequestedAction,
)
from ..domain.policies import validate_actions
from ..domain.state_machines import ensure_session_transition
from ..ports.repositories import SessionRepository


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PlanService:
    def __init__(self, store: SessionRepository, clock: Callable[[], datetime] | None = None) -> None:
        self.store = store
        self.clock = clock or _utcnow

    def validate_and_create(self, session_id: str, draft: PlanDraft) -> AdjustmentPlan:
        session = self.store.get_session(session_id)
        if session.state != SessionState.MASTER_CONFIRMED:
            raise InvalidStateError("session must be master_confirmed before creating a plan")
        current = session.current_master_ref
        if current is None or current.master_id != draft.master_id or current.revision != draft.master_revision:
            raise InvalidStateError("draft must reference the current confirmed master")
        master = self.store.load_master(session_id, draft.master_id, draft.master_revision)
        photos = {photo.photo_key: photo for photo in session.photos}
        excluded = set(draft.excluded_fields)
        seen_keys: set[str] = set()
        errors: list[str] = []
        items: list[PlanItem] = []
        for item in draft.items:
            prefix = f"item '{item.photo_key}'"
            if item.photo_key in seen_keys:
                errors.append(f"{prefix}: duplicate photo_key in plan")
                continue
            seen_keys.add(item.photo_key)
            photo = photos.get(item.photo_key)
            if photo is None:
                errors.append(f"{prefix}: photo is not part of session")
                continue
            snapshot = session.develop_states.get(item.photo_key)
            if snapshot is None:
                errors.append(f"{prefix}: missing develop state snapshot")
            elif snapshot.settings_fingerprint != item.baseline_fingerprint:
                errors.append(f"{prefix}: baseline fingerprint does not match current develop state")
            for message in validate_actions(item.actions, master.parameter_policy, excluded):
                errors.append(f"{prefix}: {message}")
            items.append(
                PlanItem(
                    photo_ref=photo,
                    baseline_fingerprint=item.baseline_fingerprint,
                    actions=item.actions,
                )
            )
        if errors:
            raise DomainValidationError("plan validation failed", {"errors": errors})
        now = self.clock()
        plan = AdjustmentPlan(
            plan_id=uuid4().hex,
            session_id=session_id,
            master_ref=current,
            status=PlanStatus.VALIDATED,
            items=items,
            excluded_fields=sorted(excluded),
            created_at=now,
        )
        ensure_session_transition(session.state, SessionState.BATCH_PLANNED)
        session.state = SessionState.BATCH_PLANNED
        session.updated_at = now
        self.store.save_plan(plan)
        self.store.save_session(session)
        return plan

    def confirm(self, session_id: str, plan_id: str) -> AdjustmentPlan:
        plan = self.store.load_plan(session_id, plan_id)
        if plan.status != PlanStatus.VALIDATED:
            raise InvalidStateError("only validated plans can be confirmed")
        plan.status = PlanStatus.CONFIRMED
        self.store.save_plan(plan)
        return plan

    def cancel(
        self,
        session_id: str,
        plan_id: str,
        payload: PlanCancelRequest | None = None,
    ) -> AdjustmentPlan:
        session = self.store.get_session(session_id)
        plan = self.store.load_plan(session_id, plan_id)
        if plan.status not in (PlanStatus.CONFIRMED, PlanStatus.APPLYING):
            raise InvalidStateError("only confirmed or applying plans can be cancelled")
        if session.state not in (SessionState.BATCH_PLANNED, SessionState.APPLYING):
            raise InvalidStateError("plan cancellation requires batch_planned or applying session")
        now = self.clock()
        reason = payload.reason if payload is not None else None
        message = "plan cancelled before applying"
        if reason:
            message = f"{message}: {reason}"
        recorded = {
            receipt.photo_ref.photo_key
            for receipt in self.store.list_receipts(session_id, plan_id)
            if receipt.plan_id == plan_id
        }
        for item in plan.items:
            if item.photo_ref.photo_key in recorded:
                continue
            receipt = ApplyReceipt(
                receipt_id=uuid4().hex,
                session_id=session_id,
                plan_id=plan_id,
                photo_ref=item.photo_ref,
                restore_point=None,
                requested_actions=[
                    RequestedAction(field=action.field, value=action.value)
                    for action in item.actions
                ],
                readback_actions=[],
                diffs=[
                    ActionDiff(
                        field=action.field,
                        requested_value=action.value,
                        readback_value=None,
                        matched=False,
                    )
                    for action in item.actions
                ],
                status=ReceiptStatus.SKIPPED,
                error_message=message,
                started_at=now,
                finished_at=now,
                duration_ms=0,
            )
            self.store.save_receipt(receipt)
        plan.status = PlanStatus.CANCELLED
        plan.cancelled_at = now
        plan.cancel_reason = reason
        self.store.save_plan(plan)
        session.updated_at = now
        self.store.save_session(session)
        return plan
