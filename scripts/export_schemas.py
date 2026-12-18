import json
from pathlib import Path

from lr_style_companion.domain.models import (
    AdjustmentPlan,
    ApplyReceipt,
    DevelopStateSnapshot,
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

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "shared" / "schemas" / "v1"

MODELS = {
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


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, model in MODELS.items():
        path = OUT_DIR / f"{name}.schema.json"
        path.write_text(
            json.dumps(model.model_json_schema(), indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
