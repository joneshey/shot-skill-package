import os
import re
import tempfile
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from ...domain.errors import DomainValidationError, InvalidStateError, NotFoundError
from ...domain.models import (
    AdjustmentPlan,
    ApplyReceipt,
    HandoffManifest,
    HistogramRecord,
    ProofingProposal,
    ProofingRoundRecord,
    ReviewReport,
    SessionRecord,
    StyleMasterRecord,
    StyleTarget,
)

_T = TypeVar("_T", bound=BaseModel)
_ID_RE = re.compile(r"^[a-f0-9]{32}$")


def _require_id(value: str, label: str) -> None:
    if not _ID_RE.fullmatch(value):
        raise DomainValidationError(f"invalid {label}")


class FilesystemSessionStore:
    def __init__(self, workspace_dir: Path) -> None:
        self.sessions_dir = Path(workspace_dir) / "sessions"
        self.sessions_dir.mkdir(parents=True, exist_ok=True)

    def _existing_session_dir(self, session_id: str) -> Path:
        _require_id(session_id, "session_id")
        directory = self.sessions_dir / session_id
        if not (directory / "session.json").is_file():
            raise NotFoundError(f"session {session_id} not found")
        return directory

    @staticmethod
    def _write_bytes(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, path)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)

    @classmethod
    def _write_model(cls, path: Path, model: BaseModel) -> None:
        cls._write_bytes(path, model.model_dump_json(indent=2).encode("utf-8"))

    @staticmethod
    def _read_model(path: Path, model: type[_T]) -> _T:
        if not path.is_file():
            raise NotFoundError(f"artifact not found: {path.name}")
        return model.model_validate_json(path.read_text(encoding="utf-8"))

    def save_session(self, session: SessionRecord) -> None:
        _require_id(session.session_id, "session_id")
        directory = self.sessions_dir / session.session_id
        self._write_model(directory / "session.json", session)

    def get_session(self, session_id: str) -> SessionRecord:
        directory = self._existing_session_dir(session_id)
        return self._read_model(directory / "session.json", SessionRecord)

    def save_target(self, session_id: str, target: StyleTarget) -> None:
        directory = self._existing_session_dir(session_id)
        self._write_model(directory / "target.json", target)

    def load_target(self, session_id: str) -> StyleTarget | None:
        directory = self._existing_session_dir(session_id)
        path = directory / "target.json"
        if not path.is_file():
            return None
        return self._read_model(path, StyleTarget)

    def save_reference_preview(
        self, session_id: str, target_id: str, image_bytes: bytes
    ) -> str:
        _require_id(target_id, "target_id")
        directory = self._existing_session_dir(session_id)
        relative_path = f"references/{target_id}.jpg"
        self._write_bytes(directory / relative_path, image_bytes)
        return relative_path

    def save_proposal(self, proposal: ProofingProposal) -> None:
        _require_id(proposal.proposal_id, "proposal_id")
        directory = self._existing_session_dir(proposal.session_id)
        path = directory / "proposals" / f"{proposal.proposal_id}.json"
        if path.exists():
            raise InvalidStateError(
                f"proposal {proposal.proposal_id} already exists and is immutable"
            )
        self._write_model(path, proposal)

    def load_proposal(self, session_id: str, proposal_id: str) -> ProofingProposal:
        _require_id(proposal_id, "proposal_id")
        directory = self._existing_session_dir(session_id)
        path = directory / "proposals" / f"{proposal_id}.json"
        if not path.is_file():
            raise NotFoundError(f"proposal {proposal_id} not found")
        return ProofingProposal.model_validate_json(path.read_text(encoding="utf-8"))

    def save_round(self, round_record: ProofingRoundRecord) -> None:
        _require_id(round_record.round_id, "round_id")
        directory = self._existing_session_dir(round_record.session_id)
        path = directory / "proofing" / f"{round_record.round_id}.json"
        if path.exists():
            raise InvalidStateError(
                f"proofing round {round_record.round_id} already exists and is immutable"
            )
        self._write_model(path, round_record)

    def load_round(self, session_id: str, round_id: str) -> ProofingRoundRecord:
        _require_id(round_id, "round_id")
        directory = self._existing_session_dir(session_id)
        path = directory / "proofing" / f"{round_id}.json"
        if not path.is_file():
            raise NotFoundError(f"proofing round {round_id} not found")
        return ProofingRoundRecord.model_validate_json(
            path.read_text(encoding="utf-8")
        )

    def list_rounds(
        self, session_id: str, photo_key: str | None = None
    ) -> list[ProofingRoundRecord]:
        directory = self._existing_session_dir(session_id)
        rounds_dir = directory / "proofing"
        if not rounds_dir.is_dir():
            return []
        rounds: list[ProofingRoundRecord] = []
        for path in rounds_dir.glob("*.json"):
            record = ProofingRoundRecord.model_validate_json(
                path.read_text(encoding="utf-8")
            )
            if photo_key is None or record.photo_key == photo_key:
                rounds.append(record)
        return sorted(rounds, key=lambda item: (item.round_number, item.round_id))

    def save_master(self, master: StyleMasterRecord) -> None:
        _require_id(master.master_id, "master_id")
        directory = self._existing_session_dir(master.session_id)
        path = directory / "master" / master.master_id / f"{master.revision}.json"
        if path.exists():
            raise InvalidStateError(f"master revision {master.revision} already exists and is immutable")
        self._write_model(path, master)

    def load_master(self, session_id: str, master_id: str, revision: int) -> StyleMasterRecord:
        _require_id(master_id, "master_id")
        directory = self._existing_session_dir(session_id)
        return self._read_model(directory / "master" / master_id / f"{revision}.json", StyleMasterRecord)

    def next_master_revision(self, session_id: str, master_id: str) -> int:
        _require_id(master_id, "master_id")
        directory = self._existing_session_dir(session_id)
        master_dir = directory / "master" / master_id
        if not master_dir.is_dir():
            return 1
        revisions = [int(path.stem) for path in master_dir.glob("*.json") if path.stem.isdigit()]
        return max(revisions, default=0) + 1

    def save_histogram(self, session_id: str, record: HistogramRecord, image_bytes: bytes) -> None:
        directory = self._existing_session_dir(session_id)
        base = directory.resolve()
        preview_path = (directory / record.preview.relative_path).resolve()
        if base not in preview_path.parents:
            raise DomainValidationError("preview path escapes the session directory")
        self._write_bytes(preview_path, image_bytes)
        self._write_model(directory / "histograms" / f"{record.preview.preview_id}.json", record)

    def load_histogram(self, session_id: str, preview_id: str) -> HistogramRecord:
        _require_id(preview_id, "preview_id")
        directory = self._existing_session_dir(session_id)
        return self._read_model(directory / "histograms" / f"{preview_id}.json", HistogramRecord)

    def save_plan(self, plan: AdjustmentPlan) -> None:
        _require_id(plan.plan_id, "plan_id")
        directory = self._existing_session_dir(plan.session_id)
        self._write_model(directory / "plans" / f"{plan.plan_id}.json", plan)

    def load_plan(self, session_id: str, plan_id: str) -> AdjustmentPlan:
        _require_id(plan_id, "plan_id")
        directory = self._existing_session_dir(session_id)
        return self._read_model(directory / "plans" / f"{plan_id}.json", AdjustmentPlan)

    def list_plans(self, session_id: str) -> list[AdjustmentPlan]:
        directory = self._existing_session_dir(session_id)
        plans_dir = directory / "plans"
        if not plans_dir.is_dir():
            return []
        plans = [AdjustmentPlan.model_validate_json(p.read_text(encoding="utf-8")) for p in plans_dir.glob("*.json")]
        return sorted(plans, key=lambda p: p.created_at)

    def save_receipt(self, receipt: ApplyReceipt) -> None:
        _require_id(receipt.receipt_id, "receipt_id")
        directory = self._existing_session_dir(receipt.session_id)
        self._write_model(directory / "receipts" / f"{receipt.receipt_id}.json", receipt)

    def list_receipts(self, session_id: str, plan_id: str | None = None) -> list[ApplyReceipt]:
        directory = self._existing_session_dir(session_id)
        receipts_dir = directory / "receipts"
        if not receipts_dir.is_dir():
            return []
        receipts: list[ApplyReceipt] = []
        for path in receipts_dir.glob("*.json"):
            receipt = ApplyReceipt.model_validate_json(path.read_text(encoding="utf-8"))
            if plan_id is not None and receipt.plan_id != plan_id:
                continue
            receipts.append(receipt)
        return sorted(receipts, key=lambda r: (r.finished_at, r.receipt_id))

    def save_review(self, report: ReviewReport) -> None:
        _require_id(report.review_id, "review_id")
        directory = self._existing_session_dir(report.session_id)
        self._write_model(directory / "reviews" / f"{report.review_id}.json", report)

    def load_review(self, session_id: str, review_id: str) -> ReviewReport:
        _require_id(review_id, "review_id")
        directory = self._existing_session_dir(session_id)
        return self._read_model(directory / "reviews" / f"{review_id}.json", ReviewReport)

    def save_handoff(self, manifest: HandoffManifest) -> None:
        _require_id(manifest.handoff_id, "handoff_id")
        directory = self._existing_session_dir(manifest.session_id)
        self._write_model(directory / "handoff" / manifest.handoff_id / "manifest.json", manifest)

    def load_handoff(self, session_id: str, handoff_id: str) -> HandoffManifest:
        _require_id(handoff_id, "handoff_id")
        directory = self._existing_session_dir(session_id)
        return self._read_model(directory / "handoff" / handoff_id / "manifest.json", HandoffManifest)
