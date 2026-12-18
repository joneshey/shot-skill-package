# M1 单张打样离线核心实现计划（Plan 3）

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不接入真实 Lightroom Classic 的前提下，补齐 M1 单张打样的 Companion 核心与假插件离线契约流程：目标输入/参考图派生预览、可替换的 AgentProvider 与规则回退、参数策略白名单校验、多轮打样记录/回退、基于证据链确认不可变 Style Master。

**Architecture:** 继续沿用 Plan 1 的分层结构：`api/` 只做 HTTP 适配；`application/` 负责状态机与用例编排；`domain/` 放 Pydantic 契约与纯函数规则；`ports/` 定义存储、图像和 Agent 接口；`adapters/` 提供文件系统、Pillow 和确定性规则实现。Agent 输出只作为“建议”进入 `ProofingProposal`，由服务端按 `ParameterPolicy` 二次校验；每轮打样由调用方提交修前/修后快照与预览，服务端校验指纹链并记录 readback diff；只有通过轮次链校验后，才调用现有 `MasterService.confirm` 生成不可变 Style Master。

**Tech Stack:** Python 3.11+、FastAPI、Pydantic v2、Pillow、NumPy、pytest、httpx、uv；沿用 `services/companion` 现依赖，不新增包。

**Spec:**
- `requirements.md`：FR-3 目标输入、FR-4 多轮打样、FR-5 基准包、AC-2 单张打样闭环（本计划只覆盖离线核心部分）。
- `docs/superpowers/specs/2026-12-18-lr-style-plugin-interface-design.md`：3.3 AgentProvider 边界、4.2 StyleTarget、4.6 AdjustmentPlan、6.1/6.3 打样与 Style Master 确认、10.1 离线可验证范围、10.2 M0b 门禁。
- `docs/superpowers/plans/2026-12-18-lr-style-companion-offline-core.md`：Plan 1 已实现的模型、存储、Master、Plan、Receipt、Review、Handoff 契约。
- `docs/superpowers/plans/2026-12-18-lr-plugin-bridge-and-m0b-probe.md`：Plan 2 插件壳、Lua Core 与 M0b 探针边界；本计划不修改其 Lua/SDK 行为。

---

## Global Constraints

- **只做离线核心，不做真机验收。** 本计划不编写/修改真实 LR 插件打样 UI，不调用真实 Lightroom SDK，不声称 M0b G1–G3 或 M1 真机闭环通过。真实插件单张打样流程与 M1 验收必须等 M0b G1–G3（含写探针恢复验证）真机通过后另行实施。
- **现有行为兼容。** Plan 1 的 `/masters/confirm` 及所有既有路由/测试保持可用；M1 流程使用新增的 `/proofing/masters/confirm`，不删除现有入口。
- **不改原图。** 参考图仅读取原始字节计算 SHA-256 并生成派生 JPEG 预览缓存，不把原始参考图复制进会话目录；不读写 LR Catalog，不复制原始照片文件。
- **仅 loopback + Bearer。** 新增路由继续挂在现有 `require_token` 依赖下；不新增未认证端点；token 只放 `Authorization`。
- **Agent 输出零信任。** 建议必须通过 Pydantic `ContractModel`（`extra="forbid"`）解析；字段必须存在于已保存 `ParameterPolicy`、不是 `forbidden`、类型/范围合法且不重复；Agent 不可用时人工打样仍可进行。
- **状态与证据链。** Target 和 ParameterPolicy 在首轮 proofing 之前设置，之后冻结；每轮必须改变 develop 状态；修前快照必须等于会话当前状态；修后预览指纹必须匹配修后快照；时间、ID 和 fingerprint 均由服务端/确定规则生成，不接受调用方伪造内部 ID/哈希字段以外的审计结论。
- **同步 I/O 放在同步路由中。** 继续使用 `def` 路由（FastAPI 线程池），不在 `async def` 中执行 Pillow/文件/Agent 调用；未来真实网络 AgentProvider 必须自行设置超时/取消边界。
- **Lua 插件不修改。** 本轮不改 `lightroom-plugin/` 的 Lua 代码；只在 Task 8 更新其 README 状态说明，明确尚未接入真实打样 UI。
- **TDD 与验证。** 每个 Task 先写失败测试并运行确认失败，再做最小实现，运行定向测试和必要回归后提交。测试命令默认在 `services/companion` 执行。
- **Schema 由脚本导出。** `shared/schemas/v1/*.schema.json` 必须由 `uv run python ../../scripts/export_schemas.py` 生成并随模型变更提交。
- **不写占位实现。** 不引入 `TODO`、`pass` 占位、伪随机输出或跳过校验来让测试通过。

---

## File Map

| 文件 | 任务 | 职责 |
|---|---|---|
| `services/companion/src/lr_style_companion/domain/enums.py` | T1 | 新增 `AGENT_UNAVAILABLE`、`AGENT_INVALID_OUTPUT` 错误码和 `ProofingRoundKind` |
| `services/companion/src/lr_style_companion/domain/models.py` | T1 | 新增 proofing 契约、参考图预览字段、会话参数策略、参考图 SHA 格式约束 |
| `scripts/export_schemas.py` | T1 | 导出 `proofing-proposal`、`proofing-round` schema |
| `shared/schemas/v1/*.schema.json` | T1 | 重新生成全部 json schema |
| `services/companion/tests/unit/test_models_and_policies.py` | T1 | 更新 schema parity 期望模型表 |
| `services/companion/tests/unit/test_proofing_models.py` | T1 | 新模型/序列化/互斥校验测试 |
| `services/companion/src/lr_style_companion/ports/images.py` | T2 | 参考图预处理端口 |
| `services/companion/src/lr_style_companion/adapters/imaging/reference.py` | T2 | Pillow 参考图校验与预览派生 |
| `services/companion/src/lr_style_companion/application/targets.py` | T2 | 目标输入服务：读取参考图、哈希、派生预览、保存 target |
| `services/companion/src/lr_style_companion/ports/repositories.py` | T2/T4 | 新增参考图预览、提案、轮次存储协议 |
| `services/companion/src/lr_style_companion/adapters/storage/filesystem.py` | T2/T4 | 参考图预览、提案、轮次的原子持久化与列表 |
| `services/companion/src/lr_style_companion/api/sessions.py` | T2 | target 路由改用 `TargetService` |
| `services/companion/src/lr_style_companion/application/sessions.py` | T2 | 移除旧 `set_target` 逻辑，保持会话服务单一职责 |
| `services/companion/src/lr_style_companion/ports/agent.py` | T3 | `AgentProvider` 协议 |
| `services/companion/src/lr_style_companion/adapters/agent/rules.py` | T3 | 确定性规则 AgentProvider |
| `services/companion/src/lr_style_companion/domain/policies.py` | T3 | 提议字段校验、readback diff 计算 |
| `services/companion/src/lr_style_companion/application/proofing.py` | T4–T7 | 参数策略、提案、轮次、恢复、Master 确认编排 |
| `services/companion/src/lr_style_companion/api/proofing.py` | T4–T7 | 参数策略/提案/轮次/Master 确认 API |
| `services/companion/src/lr_style_companion/app.py` | T2/T4/T5 | 装配新服务、注册路由、补齐错误码映射 |
| `services/companion/tests/unit/test_target_reference.py` | T2 | 参考图目标输入测试 |
| `services/companion/tests/unit/test_agent_provider.py` | T3 | 规则 provider 与策略校验测试 |
| `services/companion/tests/unit/test_proofing_policy_and_store.py` | T4 | 参数策略与持久化测试 |
| `services/companion/tests/unit/test_proofing_proposals.py` | T5 | 提案校验/不可用/stale 测试 |
| `services/companion/tests/unit/test_proofing_rounds.py` | T6 | 多轮记录/恢复/冻结测试 |
| `services/companion/tests/unit/test_proofing_master.py` | T7 | Master 证据链确认测试 |
| `services/companion/tests/contract/test_proofing_offline_flow.py` | T8 | 假插件端到端契约测试 |
| `services/companion/README.md` | T8 | 更新 M1 离线 API 与未验证边界 |
| `lightroom-plugin/README.md` | T8 | 说明 Companion M1 离线核心与插件待接入边界 |

---

## Task 1: Proofing 领域契约、错误码与 Schema

**Files:**
- Modify: `services/companion/src/lr_style_companion/domain/enums.py`
- Modify: `services/companion/src/lr_style_companion/domain/models.py`
- Modify: `scripts/export_schemas.py`
- Modify: `shared/schemas/v1/*.schema.json`（由导出脚本生成）
- Modify: `services/companion/tests/unit/test_models_and_policies.py`
- Test: `services/companion/tests/unit/test_proofing_models.py`

**Interfaces:**
- Produces: `ErrorCode.AGENT_UNAVAILABLE`, `ErrorCode.AGENT_INVALID_OUTPUT`, `ProofingRoundKind`, `AgentProviderInfo`, `AgentSuggestion`, `AgentProposalDraft`, `ProofingAgentRequest`, `ProofingProposalRequest`, `ProofingProposal`, `ProofingRoundRequest`, `ProofingRoundRecord`, `ProofingMasterConfirmRequest`.
- Modifies: `StyleTargetInput.reference_image_sha256` / `StyleTarget.reference_image_sha256` 为 64 位小写十六进制 pattern；`StyleTarget.reference_preview_path: str | None = None`；`SessionRecord.parameter_policy: ParameterPolicy | None = None`。

- [ ] **Step 1: 写失败测试**

创建 `services/companion/tests/unit/test_proofing_models.py`：

```python
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from lr_style_companion.domain.enums import ProofingRoundKind
from lr_style_companion.domain.models import (
    ActionDiff,
    AgentProposalDraft,
    AgentProviderInfo,
    AgentSuggestion,
    DevelopStateSnapshot,
    ParameterPolicy,
    ProofingMasterConfirmRequest,
    ProofingProposal,
    ProofingProposalRequest,
    ProofingRoundRecord,
    ProofingRoundRequest,
    SessionRecord,
    SessionState,
    StyleTarget,
)
from tests.support import make_photo, make_snapshot, policy_payload

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)


def _snapshot(photo_key: str, exposure: float) -> DevelopStateSnapshot:
    return DevelopStateSnapshot.model_validate(
        make_snapshot(photo_key, {"Exposure2012": exposure})
    )


def test_agent_models_are_strict_and_reject_extra_fields() -> None:
    info = AgentProviderInfo(provider_id="rules", version="rules-v1")
    assert info.model is None

    suggestion = AgentSuggestion(
        field="Exposure2012", value=0.25, reason="protect highlights"
    )
    draft = AgentProposalDraft(summary="one change", suggestions=[suggestion])
    assert draft.suggestions[0].field == "Exposure2012"

    with pytest.raises(ValidationError):
        AgentProposalDraft.model_validate(
            {"summary": "x", "suggestions": [], "command": "rm -rf"}
        )
    with pytest.raises(ValidationError):
        AgentSuggestion(field="Exposure2012", value=0.25, reason="  ")


def test_proofing_proposal_serializes_without_agent_raw_payload() -> None:
    proposal = ProofingProposal(
        proposal_id=uuid4().hex,
        session_id=uuid4().hex,
        photo_key="p1",
        target_id=uuid4().hex,
        base_settings_fingerprint="a" * 64,
        preview_id=uuid4().hex,
        suggestions=[
            AgentSuggestion(field="Exposure2012", value=0.25, reason="highlight")
        ],
        summary="one change",
        provider=AgentProviderInfo(provider_id="rules", version="rules-v1"),
        created_at=NOW,
    )
    assert proposal.model_dump()["provider"]["provider_id"] == "rules"
    assert set(proposal.model_dump()) == {
        "proposal_id",
        "session_id",
        "photo_key",
        "target_id",
        "base_settings_fingerprint",
        "preview_id",
        "suggestions",
        "summary",
        "provider",
        "created_at",
    }


@pytest.mark.parametrize(
    "payload",
    [
        {"kind": "agent"},
        {"kind": "agent", "proposal_id": uuid4().hex, "restored_round_id": uuid4().hex},
        {"kind": "manual", "proposal_id": uuid4().hex},
        {"kind": "manual", "restored_round_id": uuid4().hex},
        {"kind": "restore"},
        {"kind": "restore", "proposal_id": uuid4().hex, "restored_round_id": uuid4().hex},
    ],
)
def test_round_request_enforces_reference_matrix(payload: dict) -> None:
    before = _snapshot("p1", 0.5)
    arguments = {
        "photo_key": "p1",
        "before_develop": before,
        "after_develop": _snapshot("p1", 0.25),
        "before_preview_id": uuid4().hex,
        "after_preview_id": uuid4().hex,
    }
    arguments.update(payload)
    with pytest.raises(ValidationError):
        ProofingRoundRequest(**arguments)


def test_round_request_accepts_valid_kinds_and_record_serializes() -> None:
    before = _snapshot("p1", 0.5)
    after = _snapshot("p1", 0.25)
    manual = ProofingRoundRequest(
        photo_key="p1",
        kind=ProofingRoundKind.MANUAL,
        before_develop=before,
        after_develop=after,
        before_preview_id=uuid4().hex,
        after_preview_id=uuid4().hex,
    )
    agent = ProofingRoundRequest(
        photo_key="p1",
        kind=ProofingRoundKind.AGENT,
        proposal_id=uuid4().hex,
        before_develop=before,
        after_develop=after,
        before_preview_id=uuid4().hex,
        after_preview_id=uuid4().hex,
    )
    assert manual.kind == ProofingRoundKind.MANUAL
    assert agent.proposal_id is not None

    record = ProofingRoundRecord(
        round_id=uuid4().hex,
        session_id=uuid4().hex,
        photo_key="p1",
        round_number=1,
        kind=ProofingRoundKind.AGENT,
        proposal_id=agent.proposal_id,
        before_develop=before,
        after_develop=after,
        before_preview_id=manual.before_preview_id,
        after_preview_id=manual.after_preview_id,
        suggested_actions=[
            AgentSuggestion(field="Exposure2012", value=0.25, reason="highlight")
        ],
        readback_diffs=[
            ActionDiff(
                field="Exposure2012",
                requested_value=0.25,
                readback_value=0.25,
                matched=True,
            )
        ],
        created_at=NOW,
    )
    assert record.round_number == 1
    assert record.readback_diffs[0].matched is True


def test_target_and_session_optional_fields_and_sha_pattern() -> None:
    target = StyleTarget(
        target_id=uuid4().hex,
        created_at=NOW,
        theme_description="natural portrait",
        reference_preview_path="references/abc.jpg",
    )
    assert target.reference_preview_path == "references/abc.jpg"
    with pytest.raises(ValidationError):
        StyleTarget(
            target_id=uuid4().hex,
            created_at=NOW,
            theme_description="x",
            reference_image_path=str(uuid4()),
            reference_image_sha256="ABC",
        )

    session = SessionRecord(
        session_id=uuid4().hex,
        name="m1",
        state=SessionState.DRAFT,
        created_at=NOW,
        updated_at=NOW,
        photos=[make_photo("p1", 0)],
    )
    assert session.parameter_policy is None
    with_policy = session.model_copy(
        update={"parameter_policy": ParameterPolicy.model_validate(policy_payload())}
    )
    assert len(with_policy.parameter_policy.rules) == 4

    confirm = ProofingMasterConfirmRequest(
        photo_key="p1", confirmed_by="tester", agent_info={"note": "ok"}
    )
    assert confirm.agent_info == {"note": "ok"}
```

- [ ] **Step 2: 运行测试确认失败**

Run: `uv run pytest tests/unit/test_proofing_models.py -v`

Expected: FAIL during collection/import（`ProofingRoundKind`、`ProofingProposal` 等尚不存在）。

- [ ] **Step 3: 修改 enums**

在 `domain/enums.py` 的 `ErrorCode` 中增加：

```python
    AGENT_UNAVAILABLE = "agent_unavailable"
    AGENT_INVALID_OUTPUT = "agent_invalid_output"
```

在文件末尾增加：

```python
class ProofingRoundKind(StrEnum):
    AGENT = "agent"
    MANUAL = "manual"
    RESTORE = "restore"
```

- [ ] **Step 4: 修改 models**

在 `domain/models.py` 中更新导入，加入 `ProofingRoundKind`、`model_validator`（若尚未导入）、`Literal` 等现有依赖。将 `StyleTargetInput.reference_image_sha256` 和 `StyleTarget.reference_image_sha256` 的类型改为 `str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")`。在 `StyleTarget` 中 `reference_image_sha256` 后增加：

```python
    reference_preview_path: str | None = None
```

在 `SessionRecord` 中 `develop_states` 字段之前增加：

```python
    parameter_policy: ParameterPolicy | None = None
```

在 `ActionDiff` 定义之后、`ReceiptInput` 之前插入以下模型：

```python
class AgentProviderInfo(ContractModel):
    provider_id: str = Field(min_length=1, max_length=64)
    version: str = Field(min_length=1, max_length=64)
    model: str | None = Field(default=None, max_length=128)


class AgentSuggestion(ContractModel):
    field: str = Field(min_length=1, max_length=128)
    value: Any
    reason: str = Field(min_length=1, max_length=500)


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
```

> 注意：`ProofingRoundRecord` 中 `restore_point` 引用的 `RestorePoint` 需已在 `models.py` 中定义；若当前顺序在 `ActionDiff` 之后、`ReceiptInput` 之前尚未包含 `RestorePoint`，则把 `RestorePoint` 的定义提前到该插入块之前，或把上述模型块放到 `RestorePoint` 之后。保持模块可正常导入。

- [ ] **Step 5: 更新导出脚本与 parity 测试**

在 `scripts/export_schemas.py` 的导入中加入 `ProofingProposal`、`ProofingRoundRecord`，并在 `MODELS` 中加入：

```python
    "proofing-proposal": ProofingProposal,
    "proofing-round": ProofingRoundRecord,
```

在 `services/companion/tests/unit/test_models_and_policies.py` 的 `MODELS` 期望表中加入相同的两个模型，并导入它们。

- [ ] **Step 6: 导出 schema 并运行测试**

Run:

```bash
uv run python ../../scripts/export_schemas.py
uv run pytest tests/unit/test_proofing_models.py tests/unit/test_models_and_policies.py -v
```

Expected: 全部 PASS；`shared/schemas/v1/` 出现 `proofing-proposal.schema.json`、`proofing-round.schema.json`，更新后的 `style-target`/`session-record` 等 schema 与模型一致。

- [ ] **Step 7: 提交**

```bash
git add shared/schemas/v1 scripts/export_schemas.py services/companion/src/lr_style_companion/domain services/companion/tests/unit/test_models_and_policies.py services/companion/tests/unit/test_proofing_models.py
git commit -m "feat: add proofing domain contracts and schemas"
```

---

## Task 2: 目标输入与参考图派生预览

**Files:**
- Create: `services/companion/src/lr_style_companion/ports/images.py`
- Create: `services/companion/src/lr_style_companion/adapters/imaging/reference.py`
- Create: `services/companion/src/lr_style_companion/application/targets.py`
- Modify: `services/companion/src/lr_style_companion/ports/repositories.py`
- Modify: `services/companion/src/lr_style_companion/adapters/storage/filesystem.py`
- Modify: `services/companion/src/lr_style_companion/api/sessions.py`
- Modify: `services/companion/src/lr_style_companion/application/sessions.py`
- Modify: `services/companion/src/lr_style_companion/app.py`
- Test: `services/companion/tests/unit/test_target_reference.py`

**Interfaces:**
- Produces: `ReferenceImageProcessor.prepare(image_bytes) -> PreparedReferenceImage`；`TargetService.set_target(session_id, payload) -> StyleTarget`；`FilesystemSessionStore.save_reference_preview(session_id, target_id, image_bytes) -> str`。
- Consumes: Task 1 的 `StyleTarget.reference_preview_path` / `StyleTargetInput.reference_image_sha256`。

- [ ] **Step 1: 写失败测试**

创建 `services/companion/tests/unit/test_target_reference.py`：

```python
import hashlib
from pathlib import Path

from PIL import Image

from tests.support import make_photo


def _write_reference(path: Path, size: tuple[int, int] = (1600, 800)) -> str:
    Image.new("RGB", size, (120, 130, 140)).save(path, format="PNG")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _create_session(client, headers) -> str:
    response = client.post("/v1/sessions", json={"name": "target-test"}, headers=headers)
    assert response.status_code == 201
    session_id = response.json()["session_id"]
    response = client.post(
        f"/v1/sessions/{session_id}/photos",
        json={"photos": [make_photo("p1", 0)]},
        headers=headers,
    )
    assert response.status_code == 200
    return session_id


def test_target_reference_image_is_hashed_and_previewed(
    client, auth_headers, settings, tmp_path
) -> None:
    session_id = _create_session(client, auth_headers)
    reference = tmp_path / "reference.png"
    expected_sha = _write_reference(reference)

    response = client.post(
        f"/v1/sessions/{session_id}/target",
        json={
            "reference_image_path": str(reference),
            "constraints": ["natural skin"],
        },
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    target = response.json()
    assert target["reference_image_sha256"] == expected_sha
    assert target["reference_image_path"] == str(reference)
    assert target["reference_preview_path"] == f"references/{target['target_id']}.jpg"

    preview_path = (
        settings.workspace_dir / "sessions" / session_id / target["reference_preview_path"]
    )
    assert preview_path.is_file()
    with Image.open(preview_path) as image:
        assert image.format == "JPEG"
        assert max(image.size) <= 1024
        assert image.size == (1024, 512)


def test_target_reference_rejects_bad_inputs_without_creating_target(
    client, auth_headers, settings, tmp_path
) -> None:
    session_id = _create_session(client, auth_headers)
    session_dir = settings.workspace_dir / "sessions" / session_id

    def post_target(payload: dict):
        return client.post(
            f"/v1/sessions/{session_id}/target", json=payload, headers=auth_headers
        )

    missing = post_target({"reference_image_path": str(tmp_path / "missing.png")})
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "validation_failed"

    corrupt_path = tmp_path / "corrupt.jpg"
    corrupt_path.write_text("not an image", encoding="utf-8")
    corrupt = post_target({"reference_image_path": str(corrupt_path)})
    assert corrupt.status_code == 422
    assert corrupt.json()["error"]["code"] == "validation_failed"

    reference = tmp_path / "reference.png"
    expected_sha = _write_reference(reference)
    mismatch = post_target(
        {
            "reference_image_path": str(reference),
            "reference_image_sha256": "0" * 64,
        }
    )
    assert mismatch.status_code == 422
    assert "sha256" in mismatch.json()["error"]["message"].lower()

    sha_only = post_target({"reference_image_sha256": expected_sha})
    assert sha_only.status_code == 422

    empty = post_target({"reference_image_sha256": None, "constraints": []})
    assert empty.status_code == 422
    assert not (session_dir / "target.json").exists()
    assert not (session_dir / "references").exists()


def test_target_accepts_matching_sha_and_allows_sampling_state(
    client, auth_headers, tmp_path
) -> None:
    session_id = _create_session(client, auth_headers)
    assert client.post(
        f"/v1/sessions/{session_id}/sampling", headers=auth_headers
    ).status_code == 200

    reference = tmp_path / "ref.png"
    expected_sha = _write_reference(reference, (320, 240))
    response = client.post(
        f"/v1/sessions/{session_id}/target",
        json={
            "reference_image_path": str(reference),
            "reference_image_sha256": expected_sha,
            "theme_description": "muted portrait",
        },
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["reference_image_sha256"] == expected_sha
```

- [ ] **Step 2: 运行测试确认失败**

Run: `uv run pytest tests/unit/test_target_reference.py -v`

Expected: FAIL（`reference_preview_path` 尚不存在/接口仍只保存原始输入）。

- [ ] **Step 3: 创建参考图端口与适配器**

`ports/images.py`：

```python
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class PreparedReferenceImage:
    preview_bytes: bytes
    width: int
    height: int
    mime: str


class ReferenceImageProcessor(Protocol):
    def prepare(self, image_bytes: bytes) -> PreparedReferenceImage: ...
```

`adapters/imaging/reference.py`：

```python
import io

from PIL import Image, ImageOps, UnidentifiedImageError

from ...domain.errors import DomainValidationError
from ...ports.images import PreparedReferenceImage

_MAX_SIDE = 1024


class PillowReferenceImageProcessor:
    def prepare(self, image_bytes: bytes) -> PreparedReferenceImage:
        if not image_bytes:
            raise DomainValidationError("reference image is empty")
        try:
            with Image.open(io.BytesIO(image_bytes)) as source:
                image = ImageOps.exif_transpose(source)
                if image.mode in ("RGBA", "LA") or (
                    image.mode == "P" and "transparency" in image.info
                ):
                    rgba = image.convert("RGBA")
                    background = Image.new("RGB", rgba.size, (255, 255, 255))
                    background.paste(rgba, mask=rgba.getchannel("A"))
                    rgb = background
                else:
                    rgb = image.convert("RGB")
                rgb.thumbnail((_MAX_SIDE, _MAX_SIDE))
                width, height = rgb.size
                output = io.BytesIO()
                rgb.save(output, format="JPEG", quality=90)
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
            raise DomainValidationError("reference image is not a readable image") from exc
        return PreparedReferenceImage(
            preview_bytes=output.getvalue(),
            width=width,
            height=height,
            mime="image/jpeg",
        )
```

- [ ] **Step 4: 增加存储方法**

在 `ports/repositories.py` 的 `SessionRepository` 中加入：

```python
    def save_reference_preview(
        self, session_id: str, target_id: str, image_bytes: bytes
    ) -> str: ...
```

在 `adapters/storage/filesystem.py` 中加入：

```python
    def save_reference_preview(
        self, session_id: str, target_id: str, image_bytes: bytes
    ) -> str:
        _require_id(target_id, "target_id")
        directory = self._existing_session_dir(session_id)
        relative_path = f"references/{target_id}.jpg"
        self._write_bytes(directory / relative_path, image_bytes)
        return relative_path
```

- [ ] **Step 5: 实现 TargetService**

创建 `application/targets.py`：

```python
import hashlib
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from pydantic import ValidationError as PydanticValidationError

from ..domain.enums import SessionState
from ..domain.errors import DomainValidationError, InvalidStateError
from ..domain.models import StyleTarget, StyleTargetInput
from ..ports.images import ReferenceImageProcessor
from ..ports.repositories import SessionRepository

_MAX_REFERENCE_BYTES = 20 * 1024 * 1024


class TargetService:
    def __init__(
        self,
        store: SessionRepository,
        processor: ReferenceImageProcessor,
        clock: Callable[[], datetime] | None = None,
        max_reference_bytes: int = _MAX_REFERENCE_BYTES,
    ) -> None:
        self.store = store
        self.processor = processor
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.max_reference_bytes = max_reference_bytes

    def set_target(self, session_id: str, payload: StyleTargetInput) -> StyleTarget:
        session = self.store.get_session(session_id)
        if session.state not in (SessionState.DRAFT, SessionState.SAMPLING):
            raise InvalidStateError("style target can only be set before master confirmation")

        theme = (payload.theme_description or "").strip()
        if not theme and not payload.reference_image_path:
            raise DomainValidationError("theme_description or reference_image_path is required")

        now = self.clock()
        target_id = uuid4().hex
        reference_sha = payload.reference_image_sha256
        preview_path: str | None = None
        if payload.reference_image_path:
            path = Path(payload.reference_image_path)
            if not path.is_file():
                raise DomainValidationError("reference image path does not exist")
            if path.stat().st_size > self.max_reference_bytes:
                raise DomainValidationError("reference image exceeds 20 MiB limit")
            raw_bytes = path.read_bytes()
            actual_sha = hashlib.sha256(raw_bytes).hexdigest()
            if reference_sha is not None and reference_sha != actual_sha:
                raise DomainValidationError(
                    "reference_image_sha256 does not match reference image"
                )
            prepared = self.processor.prepare(raw_bytes)
            preview_path = self.store.save_reference_preview(
                session_id, target_id, prepared.preview_bytes
            )
            reference_sha = actual_sha
        elif reference_sha is not None:
            raise DomainValidationError(
                "reference_image_sha256 requires reference_image_path"
            )

        try:
            target = StyleTarget(
                target_id=target_id,
                created_at=now,
                theme_description=payload.theme_description,
                reference_image_path=payload.reference_image_path,
                reference_image_sha256=reference_sha,
                reference_preview_path=preview_path,
                constraints=list(payload.constraints),
                source=payload.source,
            )
        except PydanticValidationError as exc:
            raise DomainValidationError(str(exc)) from exc

        self.store.save_target(session_id, target)
        session.updated_at = now
        self.store.save_session(session)
        return target
```

- [ ] **Step 6: 接线并移除旧 set_target**

`api/sessions.py` 的 `POST /{session_id}/target` 改为：

```python
@router.post("/{session_id}/target", response_model=StyleTarget, status_code=201)
def set_target(
    session_id: str,
    payload: StyleTargetInput,
    request: Request,
) -> StyleTarget:
    return request.app.state.target_service.set_target(session_id, payload)
```

在 `application/sessions.py` 中删除 `set_target` 方法及不再使用的导入，保留会话创建/加照片/开始采样/develop-state 更新逻辑。

在 `app.py` 中增加：

```python
from .adapters.imaging.reference import PillowReferenceImageProcessor
from .application.targets import TargetService
```

并在创建 `session_service` 后：

```python
    app.state.target_service = TargetService(store, PillowReferenceImageProcessor())
```

- [ ] **Step 7: 运行定向与回归测试**

Run:

```bash
uv run pytest tests/unit/test_target_reference.py tests/unit/test_sessions_api.py -v
```

Expected: 全部 PASS（包括既有 target 用例与新增参考图用例）。

- [ ] **Step 8: 提交**

```bash
git add services/companion/src/lr_style_companion/ports/images.py services/companion/src/lr_style_companion/adapters/imaging/reference.py services/companion/src/lr_style_companion/application/targets.py services/companion/src/lr_style_companion/ports/repositories.py services/companion/src/lr_style_companion/adapters/storage/filesystem.py services/companion/src/lr_style_companion/api/sessions.py services/companion/src/lr_style_companion/application/sessions.py services/companion/src/lr_style_companion/app.py services/companion/tests/unit/test_target_reference.py
git commit -m "feat: add target reference image ingestion"
```

---

## Task 3: AgentProvider 接口、规则 Provider 与输出校验

**Files:**
- Create: `services/companion/src/lr_style_companion/ports/agent.py`
- Create: `services/companion/src/lr_style_companion/adapters/agent/__init__.py`
- Create: `services/companion/src/lr_style_companion/adapters/agent/rules.py`
- Modify: `services/companion/src/lr_style_companion/domain/policies.py`
- Test: `services/companion/tests/unit/test_agent_provider.py`

**Interfaces:**
- Produces: `AgentProvider.info() -> AgentProviderInfo`、`AgentProvider.propose(ProofingAgentRequest) -> AgentProposalDraft`；`RuleBasedAgentProvider`；`validate_proofing_suggestions(suggestions, policy) -> list[str]`；`readback_diffs(suggestions, after_fields) -> list[ActionDiff]`。
- Consumes: Task 1 的 proofing 模型和 `ParameterPolicy`。

- [ ] **Step 1: 写失败测试**

创建 `services/companion/tests/unit/test_agent_provider.py`：

```python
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
```

- [ ] **Step 2: 运行测试确认失败**

Run: `uv run pytest tests/unit/test_agent_provider.py -v`

Expected: FAIL（`ports.agent`、`adapters.agent.rules`、`validate_proofing_suggestions`、`readback_diffs` 不存在）。

- [ ] **Step 3: 定义 AgentProvider 协议**

`ports/agent.py`：

```python
from typing import Protocol

from ..domain.models import (
    AgentProposalDraft,
    AgentProviderInfo,
    ProofingAgentRequest,
)


class AgentProvider(Protocol):
    def info(self) -> AgentProviderInfo: ...

    def propose(self, request: ProofingAgentRequest) -> AgentProposalDraft: ...
```

创建 `adapters/agent/__init__.py`（空文件）。

- [ ] **Step 4: 实现确定性规则 Provider**

`adapters/agent/rules.py`：

```python
from ...domain.enums import ParameterClass
from ...domain.models import (
    AgentProposalDraft,
    AgentProviderInfo,
    AgentSuggestion,
    FieldRule,
    ProofingAgentRequest,
)
from ...domain.policies import value_errors, values_match

_HIGHLIGHT_TOKENS = ("高光", "highlight")
_SHADOW_TOKENS = ("暗部", "阴影", "shadow")
_MUTED_TOKENS = ("低饱和", "muted", "low saturation", "desaturate", "desaturated")


class RuleBasedAgentProvider:
    def info(self) -> AgentProviderInfo:
        return AgentProviderInfo(provider_id="rules", version="rules-v1")

    def propose(self, request: ProofingAgentRequest) -> AgentProposalDraft:
        suggestions: list[AgentSuggestion] = []
        fields = request.develop_state.normalized_fields
        pieces = [request.target.theme_description or "", *request.target.constraints]
        text = " ".join(pieces).lower()
        metrics = request.histogram.metrics

        exposure_rule = self._writable_rule(request, "Exposure2012")
        current_exposure = fields.get("Exposure2012")
        if (
            exposure_rule is not None
            and isinstance(current_exposure, (int, float))
            and not isinstance(current_exposure, bool)
        ):
            candidate: float | None = None
            reason = ""
            if metrics.highlight_clip_fraction >= 0.02 or any(
                token in text for token in _HIGHLIGHT_TOKENS
            ):
                candidate = round(float(current_exposure) - 0.25, 4)
                reason = "reduce exposure to protect highlights"
            elif metrics.shadow_clip_fraction >= 0.02 or any(
                token in text for token in _SHADOW_TOKENS
            ):
                candidate = round(float(current_exposure) + 0.25, 4)
                reason = "lift exposure to recover shadow detail"
            if (
                candidate is not None
                and not value_errors(exposure_rule, candidate)
                and not values_match(candidate, current_exposure)
            ):
                suggestions.append(
                    AgentSuggestion(
                        field="Exposure2012", value=candidate, reason=reason
                    )
                )

        saturation_rule = self._writable_rule(request, "Saturation")
        current_saturation = fields.get("Saturation")
        if (
            saturation_rule is not None
            and any(token in text for token in _MUTED_TOKENS)
            and isinstance(current_saturation, (int, float))
            and not isinstance(current_saturation, bool)
        ):
            lower = (
                saturation_rule.minimum
                if saturation_rule.minimum is not None
                else -100.0
            )
            candidate_saturation: float = max(lower, float(current_saturation) - 10.0)
            if saturation_rule.value_type == "int":
                candidate_saturation = int(round(candidate_saturation))
            if not value_errors(saturation_rule, candidate_saturation) and not values_match(
                candidate_saturation, current_saturation
            ):
                suggestions.append(
                    AgentSuggestion(
                        field="Saturation",
                        value=candidate_saturation,
                        reason="reduce saturation for the requested muted look",
                    )
                )

        if suggestions:
            summary = f"proposed {len(suggestions)} bounded field adjustment(s)"
        else:
            summary = "no deterministic rule matched; manual adjustment is allowed"
        return AgentProposalDraft(summary=summary, suggestions=suggestions)

    @staticmethod
    def _writable_rule(request: ProofingAgentRequest, field: str) -> FieldRule | None:
        rule = request.parameter_policy.rule_for(field)
        if rule is None or rule.classification == ParameterClass.FORBIDDEN:
            return None
        return rule
```

- [ ] **Step 5: 实现建议校验与 readback diff**

在 `domain/policies.py` 中导入 `ActionDiff`、`AgentSuggestion` 和 `ParameterClass`，然后追加：

```python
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
```

- [ ] **Step 6: 运行测试**

Run: `uv run pytest tests/unit/test_agent_provider.py tests/unit/test_models_and_policies.py -v`

Expected: 全部 PASS。

- [ ] **Step 7: 提交**

```bash
git add services/companion/src/lr_style_companion/ports/agent.py services/companion/src/lr_style_companion/adapters/agent services/companion/src/lr_style_companion/domain/policies.py services/companion/tests/unit/test_agent_provider.py
git commit -m "feat: add replaceable agent provider and rule fallback"
```

---

## Task 4: Proofing 存储与 Parameter Policy 接口

**Files:**
- Modify: `services/companion/src/lr_style_companion/ports/repositories.py`
- Modify: `services/companion/src/lr_style_companion/adapters/storage/filesystem.py`
- Create: `services/companion/src/lr_style_companion/application/proofing.py`
- Create: `services/companion/src/lr_style_companion/api/proofing.py`
- Modify: `services/companion/src/lr_style_companion/app.py`
- Test: `services/companion/tests/unit/test_proofing_policy_and_store.py`

**Interfaces:**
- Produces: `SessionRepository.save_proposal/load_proposal/save_round/load_round/list_rounds`；初始 `ProofingService(store, agent_provider, master_service, clock=None)`；`PUT /v1/sessions/{session_id}/parameter-policy`。
- Consumes: Task 1 的 `ProofingProposal`/`ProofingRoundRecord`、Task 3 的 `AgentProvider`。

- [ ] **Step 1: 写失败测试**

创建 `services/companion/tests/unit/test_proofing_policy_and_store.py`：

```python
from datetime import datetime, timezone

import pytest

from lr_style_companion.adapters.storage.filesystem import FilesystemSessionStore
from lr_style_companion.domain.enums import ProofingRoundKind
from lr_style_companion.domain.errors import InvalidStateError
from lr_style_companion.domain.models import (
    AgentProviderInfo,
    AgentSuggestion,
    DevelopStateSnapshot,
    ParameterPolicy,
    ProofingProposal,
    ProofingRoundRecord,
)
from tests.support import make_snapshot, policy_payload

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)


def _session_id(client, headers) -> str:
    response = client.post("/v1/sessions", json={"name": "policy"}, headers=headers)
    assert response.status_code == 201
    return response.json()["session_id"]


def test_parameter_policy_is_saved_persisted_and_can_be_replaced_before_rounds(
    client, auth_headers, settings
) -> None:
    session_id = _session_id(client, auth_headers)
    payload = policy_payload()
    response = client.put(
        f"/v1/sessions/{session_id}/parameter-policy",
        json=payload,
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    session = response.json()
    rules = {rule["field"]: rule for rule in session["parameter_policy"]["rules"]}
    assert rules["Exposure2012"]["classification"] == "adaptive"
    assert rules["Exposure2012"]["minimum"] == -5.0
    assert rules["MaskGroupBasedCorrections"]["classification"] == "forbidden"

    fetched = client.get(f"/v1/sessions/{session_id}", headers=auth_headers)
    fetched_rules = {
        rule["field"]: rule for rule in fetched.json()["parameter_policy"]["rules"]
    }
    assert set(fetched_rules) == {
        "Exposure2012",
        "Contrast2012",
        "Saturation",
        "MaskGroupBasedCorrections",
    }
    assert fetched_rules["Contrast2012"]["maximum"] == 100.0
    session_json = settings.workspace_dir / "sessions" / session_id / "session.json"
    assert "parameter_policy" in session_json.read_text(encoding="utf-8")

    replacement = policy_payload()
    replacement["rules"][0]["maximum"] = 4.0
    replaced = client.put(
        f"/v1/sessions/{session_id}/parameter-policy",
        json=replacement,
        headers=auth_headers,
    )
    assert replaced.status_code == 200
    assert replaced.json()["parameter_policy"]["rules"][0]["maximum"] == 4.0


def test_proposal_and_round_records_persist_load_filter_and_sort(
    client, auth_headers, settings
) -> None:
    session_id = _session_id(client, auth_headers)
    store = FilesystemSessionStore(settings.workspace_dir)
    before = DevelopStateSnapshot.model_validate(
        make_snapshot("p1", {"Exposure2012": 0.5})
    )
    after = DevelopStateSnapshot.model_validate(
        make_snapshot("p1", {"Exposure2012": 0.25})
    )
    proposal = ProofingProposal(
        proposal_id="a" * 32,
        session_id=session_id,
        photo_key="p1",
        target_id="b" * 32,
        base_settings_fingerprint=before.settings_fingerprint,
        preview_id="c" * 32,
        suggestions=[
            AgentSuggestion(field="Exposure2012", value=0.25, reason="highlight")
        ],
        summary="one change",
        provider=AgentProviderInfo(provider_id="rules", version="rules-v1"),
        created_at=NOW,
    )
    store.save_proposal(proposal)
    assert store.load_proposal(session_id, proposal.proposal_id) == proposal
    assert (
        settings.workspace_dir
        / "sessions"
        / session_id
        / "proposals"
        / f"{proposal.proposal_id}.json"
    ).is_file()

    def make_round(round_id: str, photo_key: str, number: int) -> ProofingRoundRecord:
        return ProofingRoundRecord(
            round_id=round_id,
            session_id=session_id,
            photo_key=photo_key,
            round_number=number,
            kind=ProofingRoundKind.MANUAL,
            before_develop=before,
            after_develop=after,
            before_preview_id="d" * 32,
            after_preview_id="e" * 32,
            suggested_actions=[],
            readback_diffs=[],
            created_at=NOW,
        )

    second = make_round("2" * 32, "p1", 2)
    first = make_round("1" * 32, "p1", 1)
    other = make_round("3" * 32, "p2", 1)
    store.save_round(second)
    store.save_round(first)
    store.save_round(other)

    assert [item.round_number for item in store.list_rounds(session_id, "p1")] == [1, 2]
    assert [item.photo_key for item in store.list_rounds(session_id)] == [
        "p1",
        "p2",
        "p1",
    ]
    assert store.load_round(session_id, first.round_id) == first
    assert (
        settings.workspace_dir
        / "sessions"
        / session_id
        / "proofing"
        / f"{first.round_id}.json"
    ).is_file()

    with pytest.raises(InvalidStateError):
        store.save_round(first)
    with pytest.raises(InvalidStateError):
        store.save_proposal(proposal)


def test_parameter_policy_endpoint_requires_auth_and_known_session(
    client, auth_headers
) -> None:
    session_id = _session_id(client, auth_headers)
    assert (
        client.put(
            f"/v1/sessions/{session_id}/parameter-policy",
            json=policy_payload(),
        ).status_code
        == 401
    )
    assert (
        client.put(
            f"/v1/sessions/{'f' * 32}/parameter-policy",
            json=policy_payload(),
            headers=auth_headers,
        ).status_code
        == 404
    )
```

- [ ] **Step 2: 运行测试确认失败**

Run: `uv run pytest tests/unit/test_proofing_policy_and_store.py -v`

Expected: FAIL（存储方法、路由和 `ProofingService` 尚不存在）。

- [ ] **Step 3: 扩展文件系统存储**

在 `ports/repositories.py` 增加导入 `ProofingProposal`、`ProofingRoundRecord`，并在 `SessionRepository` 末尾加入：

```python
    def save_proposal(self, proposal: ProofingProposal) -> None: ...
    def load_proposal(self, session_id: str, proposal_id: str) -> ProofingProposal: ...
    def save_round(self, round_record: ProofingRoundRecord) -> None: ...
    def load_round(self, session_id: str, round_id: str) -> ProofingRoundRecord: ...
    def list_rounds(
        self, session_id: str, photo_key: str | None = None
    ) -> list[ProofingRoundRecord]: ...
```

在 `adapters/storage/filesystem.py` 中导入相同模型，并追加：

```python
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
```

- [ ] **Step 4: 创建 ProofingService 初始实现**

`application/proofing.py`：

```python
from collections.abc import Callable
from datetime import datetime, timezone

from ..domain.enums import SessionState
from ..domain.errors import InvalidStateError
from ..domain.models import ParameterPolicy, SessionRecord
from ..ports.agent import AgentProvider
from ..ports.repositories import SessionRepository
from .master import MasterService


class ProofingService:
    def __init__(
        self,
        store: SessionRepository,
        agent_provider: AgentProvider,
        master_service: MasterService,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.store = store
        self.agent_provider = agent_provider
        self.master_service = master_service
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def set_parameter_policy(
        self, session_id: str, policy: ParameterPolicy
    ) -> SessionRecord:
        session = self.store.get_session(session_id)
        if session.state not in (SessionState.DRAFT, SessionState.SAMPLING):
            raise InvalidStateError(
                "parameter policy can only be set before master confirmation"
            )
        if self.store.list_rounds(session_id):
            raise InvalidStateError("parameter policy is frozen after proofing starts")
        session.parameter_policy = policy
        session.updated_at = self.clock()
        self.store.save_session(session)
        return session
```

- [ ] **Step 5: 创建 proofing 路由并注册**

`api/proofing.py`：

```python
from fastapi import APIRouter, Depends, Request

from ..domain.models import ParameterPolicy, SessionRecord
from .deps import require_token

router = APIRouter(
    prefix="/v1/sessions",
    tags=["proofing"],
    dependencies=[Depends(require_token)],
)


@router.put("/{session_id}/parameter-policy", response_model=SessionRecord)
def set_parameter_policy(
    session_id: str, payload: ParameterPolicy, request: Request
) -> SessionRecord:
    return request.app.state.proofing_service.set_parameter_policy(session_id, payload)
```

在 `app.py` 中导入：

```python
from .adapters.agent.rules import RuleBasedAgentProvider
from .application.proofing import ProofingService
from .api import proofing
```

装配：

```python
    app.state.proofing_service = ProofingService(
        store,
        RuleBasedAgentProvider(),
        app.state.master_service,
    )
```

并在其它路由注册处加入 `app.include_router(proofing.router)`。

- [ ] **Step 6: 运行测试**

Run: `uv run pytest tests/unit/test_proofing_policy_and_store.py -v`

Expected: 全部 PASS。

- [ ] **Step 7: 提交**

```bash
git add services/companion/src/lr_style_companion/ports/repositories.py services/companion/src/lr_style_companion/adapters/storage/filesystem.py services/companion/src/lr_style_companion/application/proofing.py services/companion/src/lr_style_companion/api/proofing.py services/companion/src/lr_style_companion/app.py services/companion/tests/unit/test_proofing_policy_and_store.py
git commit -m "feat: add proofing storage and field policy endpoint"
```

---

## Task 5: Proofing Proposal 服务与 API

**Files:**
- Modify: `services/companion/src/lr_style_companion/application/proofing.py`
- Modify: `services/companion/src/lr_style_companion/api/proofing.py`
- Modify: `services/companion/src/lr_style_companion/app.py`
- Test: `services/companion/tests/unit/test_proofing_proposals.py`

**Interfaces:**
- Produces: `ProofingService.propose(session_id, request) -> ProofingProposal`；`ProofingService.get_proposal(session_id, proposal_id)`；`POST /v1/sessions/{session_id}/proofing/proposals`；`GET /v1/sessions/{session_id}/proofing/proposals/{proposal_id}`。
- Consumes: Task 3 的 `AgentProvider`/`validate_proofing_suggestions`，Task 4 的存储方法和策略接口。

- [ ] **Step 1: 写失败测试**

创建 `services/companion/tests/unit/test_proofing_proposals.py`：

```python
from lr_style_companion.domain.models import AgentProviderInfo
from tests.support import make_photo, make_snapshot, policy_payload, upload_preview


def _prepare_ready_session(
    client, headers, *, constraints=None, with_policy: bool = True
) -> dict:
    response = client.post("/v1/sessions", json={"name": "proposal"}, headers=headers)
    assert response.status_code == 201
    session_id = response.json()["session_id"]
    assert (
        client.post(
            f"/v1/sessions/{session_id}/photos",
            json={"photos": [make_photo("p1", 0)]},
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        client.post(f"/v1/sessions/{session_id}/sampling", headers=headers).status_code
        == 200
    )
    target_response = client.post(
        f"/v1/sessions/{session_id}/target",
        json={
            "theme_description": "portrait",
            "constraints": constraints or ["protect highlights"],
        },
        headers=headers,
    )
    assert target_response.status_code == 201, target_response.text
    if with_policy:
        response = client.put(
            f"/v1/sessions/{session_id}/parameter-policy",
            json=policy_payload(),
            headers=headers,
        )
        assert response.status_code == 200, response.text
    snapshot = make_snapshot(
        "p1", {"Exposure2012": 0.5, "Contrast2012": 0, "Saturation": 0}
    )
    response = client.put(
        f"/v1/sessions/{session_id}/photos/p1/develop-state",
        json=snapshot,
        headers=headers,
    )
    assert response.status_code == 200, response.text
    preview = upload_preview(
        client, headers, session_id, "p1", snapshot["settings_fingerprint"], (210, 210, 210)
    )
    return {
        "session_id": session_id,
        "target": target_response.json(),
        "snapshot": snapshot,
        "preview_id": preview["preview"]["preview_id"],
    }


def _post_proposal(client, headers, session_id, preview_id):
    return client.post(
        f"/v1/sessions/{session_id}/proofing/proposals",
        json={"photo_key": "p1", "preview_id": preview_id},
        headers=headers,
    )


def test_proposal_uses_default_rule_provider_and_persists(
    client, auth_headers, settings
) -> None:
    ctx = _prepare_ready_session(client, auth_headers)
    response = _post_proposal(client, auth_headers, ctx["session_id"], ctx["preview_id"])
    assert response.status_code == 201, response.text
    proposal = response.json()
    assert proposal["photo_key"] == "p1"
    assert proposal["target_id"] == ctx["target"]["target_id"]
    assert proposal["preview_id"] == ctx["preview_id"]
    assert proposal["base_settings_fingerprint"] == ctx["snapshot"]["settings_fingerprint"]
    assert proposal["provider"]["provider_id"] == "rules"
    by_field = {item["field"]: item for item in proposal["suggestions"]}
    assert by_field["Exposure2012"]["value"] == 0.25
    assert by_field["Saturation"]["value"] == -10
    assert "command" not in proposal

    proposal_file = (
        settings.workspace_dir
        / "sessions"
        / ctx["session_id"]
        / "proposals"
        / f"{proposal['proposal_id']}.json"
    )
    assert proposal_file.is_file()
    fetched = client.get(
        f"/v1/sessions/{ctx['session_id']}/proofing/proposals/{proposal['proposal_id']}",
        headers=auth_headers,
    )
    assert fetched.status_code == 200
    assert fetched.json() == proposal


def test_proposal_rejects_stale_preview_and_missing_policy(
    client, auth_headers
) -> None:
    ctx = _prepare_ready_session(client, auth_headers)
    stale = upload_preview(
        client,
        auth_headers,
        ctx["session_id"],
        "p1",
        "f" * 64,
        (100, 100, 100),
    )
    stale_response = _post_proposal(
        client, auth_headers, ctx["session_id"], stale["preview"]["preview_id"]
    )
    assert stale_response.status_code == 409
    assert stale_response.json()["error"]["code"] == "preview_stale"

    no_policy = _prepare_ready_session(client, auth_headers, with_policy=False)
    response = _post_proposal(
        client, auth_headers, no_policy["session_id"], no_policy["preview_id"]
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_state"


def test_proposal_maps_provider_exception_to_service_unavailable(
    client, auth_headers
) -> None:
    class ExplodingProvider:
        def info(self) -> AgentProviderInfo:
            return AgentProviderInfo(provider_id="exploding", version="v1")

        def propose(self, request):
            raise RuntimeError("agent network unavailable")

    ctx = _prepare_ready_session(client, auth_headers)
    client.app.state.proofing_service.agent_provider = ExplodingProvider()
    response = _post_proposal(client, auth_headers, ctx["session_id"], ctx["preview_id"])
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "agent_unavailable"


def test_proposal_rejects_policy_violations_and_extra_provider_fields(
    client, auth_headers
) -> None:
    ctx = _prepare_ready_session(client, auth_headers)

    class ForbiddenFieldProvider:
        def info(self) -> AgentProviderInfo:
            return AgentProviderInfo(provider_id="bad", version="v1")

        def propose(self, request):
            return {
                "summary": "tries forbidden field",
                "suggestions": [
                    {
                        "field": "MaskGroupBasedCorrections",
                        "value": "x",
                        "reason": "bad",
                    }
                ],
            }

    client.app.state.proofing_service.agent_provider = ForbiddenFieldProvider()
    response = _post_proposal(client, auth_headers, ctx["session_id"], ctx["preview_id"])
    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "agent_invalid_output"
    assert any("forbidden" in item for item in body["details"]["errors"])

    class ExtraKeyProvider:
        def info(self) -> AgentProviderInfo:
            return AgentProviderInfo(provider_id="bad", version="v1")

        def propose(self, request):
            return {"summary": "x", "suggestions": [], "command": "shutdown"}

    client.app.state.proofing_service.agent_provider = ExtraKeyProvider()
    response = _post_proposal(client, auth_headers, ctx["session_id"], ctx["preview_id"])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "agent_invalid_output"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `uv run pytest tests/unit/test_proofing_proposals.py -v`

Expected: FAIL（proposal 路由/方法尚不存在）。

- [ ] **Step 3: 增加 propose/get_proposal**

在 `application/proofing.py` 补齐导入（`uuid4`、`ErrorCode`、`NotFoundError`、`ServiceError`、`AgentProposalDraft`、`AgentProviderInfo`、`ProofingAgentRequest`、`ProofingProposal`、`ProofingProposalRequest`、`validate_proofing_suggestions`）并追加方法：

```python
    def propose(
        self, session_id: str, request: ProofingProposalRequest
    ) -> ProofingProposal:
        session = self.store.get_session(session_id)
        if session.state != SessionState.SAMPLING:
            raise InvalidStateError("session must be sampling before requesting proposals")
        photo = next(
            (item for item in session.photos if item.photo_key == request.photo_key),
            None,
        )
        if photo is None:
            raise NotFoundError(f"photo {request.photo_key} not found")
        develop = session.develop_states.get(request.photo_key)
        if develop is None:
            raise InvalidStateError(
                "develop state must be captured before requesting proposals"
            )
        target = self.store.load_target(session_id)
        if target is None:
            raise InvalidStateError("style target must be set before requesting proposals")
        policy = session.parameter_policy
        if policy is None:
            raise InvalidStateError(
                "parameter policy must be set before requesting proposals"
            )
        record = self.store.load_histogram(session_id, request.preview_id)
        preview = record.preview
        if (
            preview.photo_key != request.photo_key
            or preview.settings_fingerprint != develop.settings_fingerprint
        ):
            raise ServiceError(
                ErrorCode.PREVIEW_STALE,
                "preview does not match current develop state and photo",
            )

        agent_request = ProofingAgentRequest(
            session_id=session_id,
            target=target,
            photo_ref=photo,
            develop_state=develop,
            preview=preview,
            histogram=record.histogram,
            parameter_policy=policy,
        )
        try:
            raw_info = self.agent_provider.info()
            raw_draft = self.agent_provider.propose(agent_request)
        except Exception as exc:
            raise ServiceError(
                ErrorCode.AGENT_UNAVAILABLE, f"agent provider failed: {exc}"
            ) from exc
        try:
            info = (
                raw_info
                if isinstance(raw_info, AgentProviderInfo)
                else AgentProviderInfo.model_validate(raw_info)
            )
            draft = (
                raw_draft
                if isinstance(raw_draft, AgentProposalDraft)
                else AgentProposalDraft.model_validate(raw_draft)
            )
        except Exception as exc:
            raise ServiceError(
                ErrorCode.AGENT_INVALID_OUTPUT,
                "agent provider returned invalid output",
                {"errors": [str(exc)]},
            ) from exc

        errors = validate_proofing_suggestions(draft.suggestions, policy)
        if errors:
            raise ServiceError(
                ErrorCode.AGENT_INVALID_OUTPUT,
                "agent suggestions violate parameter policy",
                {"errors": errors},
            )

        proposal = ProofingProposal(
            proposal_id=uuid4().hex,
            session_id=session_id,
            photo_key=request.photo_key,
            target_id=target.target_id,
            base_settings_fingerprint=develop.settings_fingerprint,
            preview_id=request.preview_id,
            suggestions=[item.model_copy(deep=True) for item in draft.suggestions],
            summary=draft.summary,
            provider=info,
            created_at=self.clock(),
        )
        self.store.save_proposal(proposal)
        return proposal

    def get_proposal(self, session_id: str, proposal_id: str) -> ProofingProposal:
        return self.store.load_proposal(session_id, proposal_id)
```

> `ProofingProposalRequest` 等模型来自 Task 1；`ParameterPolicy`/`SessionRecord` 来自 Task 4 初始导入。

- [ ] **Step 4: 增加路由与错误映射**

在 `api/proofing.py` 导入 `ProofingProposal`、`ProofingProposalRequest`，追加：

```python
@router.post(
    "/{session_id}/proofing/proposals",
    response_model=ProofingProposal,
    status_code=201,
)
def create_proposal(
    session_id: str, payload: ProofingProposalRequest, request: Request
) -> ProofingProposal:
    return request.app.state.proofing_service.propose(session_id, payload)


@router.get(
    "/{session_id}/proofing/proposals/{proposal_id}",
    response_model=ProofingProposal,
)
def get_proposal(
    session_id: str, proposal_id: str, request: Request
) -> ProofingProposal:
    return request.app.state.proofing_service.get_proposal(session_id, proposal_id)
```

在 `app.py` 的 `_ERROR_STATUS` 中增加：

```python
    ErrorCode.AGENT_UNAVAILABLE: 503,
    ErrorCode.AGENT_INVALID_OUTPUT: 422,
```

- [ ] **Step 5: 运行测试**

Run: `uv run pytest tests/unit/test_proofing_proposals.py tests/unit/test_proofing_policy_and_store.py -v`

Expected: 全部 PASS。

- [ ] **Step 6: 提交**

```bash
git add services/companion/src/lr_style_companion/application/proofing.py services/companion/src/lr_style_companion/api/proofing.py services/companion/src/lr_style_companion/app.py services/companion/tests/unit/test_proofing_proposals.py
git commit -m "feat: add proofing proposals with validated agent output"
```

---

## Task 6: 多轮记录、恢复与可审计 Readback

**Files:**
- Modify: `services/companion/src/lr_style_companion/application/proofing.py`
- Modify: `services/companion/src/lr_style_companion/api/proofing.py`
- Modify: `services/companion/src/lr_style_companion/application/targets.py`
- Test: `services/companion/tests/unit/test_proofing_rounds.py`

**Interfaces:**
- Produces: `ProofingService.record_round(session_id, request) -> ProofingRoundRecord`；`ProofingService.get_round`；`ProofingService.list_rounds`；`POST/GET /v1/sessions/{session_id}/proofing/rounds`；`GET .../rounds/{round_id}`。
- Consumes: Task 4 的存储、Task 5 的 proposal、Task 3 的 `readback_diffs`。

- [ ] **Step 1: 写失败测试**

创建 `services/companion/tests/unit/test_proofing_rounds.py`：

```python
from tests.support import make_photo, make_snapshot, policy_payload, upload_preview


def _prepare_initial(client, headers, *, constraints=None) -> dict:
    response = client.post("/v1/sessions", json={"name": "rounds"}, headers=headers)
    assert response.status_code == 201
    session_id = response.json()["session_id"]
    assert (
        client.post(
            f"/v1/sessions/{session_id}/photos",
            json={"photos": [make_photo("p1", 0)]},
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        client.post(f"/v1/sessions/{session_id}/sampling", headers=headers).status_code
        == 200
    )
    assert (
        client.post(
            f"/v1/sessions/{session_id}/target",
            json={"theme_description": "portrait", "constraints": constraints or ["protect highlights"]},
            headers=headers,
        ).status_code
        == 201
    )
    assert (
        client.put(
            f"/v1/sessions/{session_id}/parameter-policy",
            json=policy_payload(),
            headers=headers,
        ).status_code
        == 200
    )
    fields = {"Exposure2012": 0.5, "Contrast2012": 0, "Saturation": 0}
    snapshot = make_snapshot("p1", fields)
    assert (
        client.put(
            f"/v1/sessions/{session_id}/photos/p1/develop-state",
            json=snapshot,
            headers=headers,
        ).status_code
        == 200
    )
    preview = upload_preview(
        client, headers, session_id, "p1", snapshot["settings_fingerprint"], (210, 210, 210)
    )
    return {
        "session_id": session_id,
        "fields": fields,
        "snapshot": snapshot,
        "preview_id": preview["preview"]["preview_id"],
    }


def _change_state(
    client, headers, ctx: dict, fields: dict, color: tuple[int, int, int] = (190, 190, 190)
) -> dict:
    snapshot = make_snapshot("p1", fields)
    preview = upload_preview(
        client, headers, ctx["session_id"], "p1", snapshot["settings_fingerprint"], color
    )
    return {
        "fields": fields,
        "snapshot": snapshot,
        "preview_id": preview["preview"]["preview_id"],
    }


def _post_round(client, headers, session_id, payload):
    return client.post(
        f"/v1/sessions/{session_id}/proofing/rounds", json=payload, headers=headers
    )


def _manual_payload(ctx, before, after) -> dict:
    return {
        "photo_key": "p1",
        "kind": "manual",
        "before_develop": before["snapshot"],
        "after_develop": after["snapshot"],
        "before_preview_id": before["preview_id"],
        "after_preview_id": after["preview_id"],
    }


def test_agent_and_manual_rounds_update_chain_and_are_listed(
    client, auth_headers, settings
) -> None:
    ctx = _prepare_initial(client, auth_headers)
    before = {"snapshot": ctx["snapshot"], "preview_id": ctx["preview_id"]}
    proposal_response = client.post(
        f"/v1/sessions/{ctx['session_id']}/proofing/proposals",
        json={"photo_key": "p1", "preview_id": before["preview_id"]},
        headers=auth_headers,
    )
    assert proposal_response.status_code == 201, proposal_response.text
    proposal = proposal_response.json()
    after_fields = dict(ctx["fields"])
    for suggestion in proposal["suggestions"]:
        after_fields[suggestion["field"]] = suggestion["value"]
    after = _change_state(client, auth_headers, ctx, after_fields)

    payload = {
        "photo_key": "p1",
        "kind": "agent",
        "proposal_id": proposal["proposal_id"],
        "before_develop": before["snapshot"],
        "after_develop": after["snapshot"],
        "before_preview_id": before["preview_id"],
        "after_preview_id": after["preview_id"],
        "restore_point": {
            "kind": "lr_snapshot",
            "ref": "snap-1",
            "before_values": ctx["fields"],
        },
    }
    response = _post_round(client, auth_headers, ctx["session_id"], payload)
    assert response.status_code == 201, response.text
    first = response.json()
    assert first["round_number"] == 1
    assert first["kind"] == "agent"
    assert first["proposal_id"] == proposal["proposal_id"]
    assert len(first["suggested_actions"]) == len(proposal["suggestions"])
    assert all(item["matched"] is True for item in first["readback_diffs"])
    assert first["restore_point"]["ref"] == "snap-1"

    session = client.get(f"/v1/sessions/{ctx['session_id']}", headers=auth_headers).json()
    assert (
        session["develop_states"]["p1"]["settings_fingerprint"]
        == after["snapshot"]["settings_fingerprint"]
    )

    second_fields = dict(after_fields)
    second_fields["Contrast2012"] = 12
    second_after = _change_state(client, auth_headers, ctx, second_fields, (170, 170, 170))
    second_before = after
    manual = _post_round(
        client,
        auth_headers,
        ctx["session_id"],
        _manual_payload(ctx, second_before, second_after),
    )
    assert manual.status_code == 201, manual.text
    second = manual.json()
    assert second["round_number"] == 2
    assert second["kind"] == "manual"
    assert second["suggested_actions"] == []
    assert second["readback_diffs"] == []

    listed = client.get(
        f"/v1/sessions/{ctx['session_id']}/proofing/rounds?photo_key=p1",
        headers=auth_headers,
    )
    assert listed.status_code == 200
    assert [item["round_id"] for item in listed.json()] == [
        first["round_id"],
        second["round_id"],
    ]
    fetched = client.get(
        f"/v1/sessions/{ctx['session_id']}/proofing/rounds/{first['round_id']}",
        headers=auth_headers,
    )
    assert fetched.status_code == 200
    assert fetched.json() == first
    round_file = (
        settings.workspace_dir
        / "sessions"
        / ctx["session_id"]
        / "proofing"
        / f"{first['round_id']}.json"
    )
    assert round_file.is_file()


def test_round_rejects_unchanged_state_and_mismatched_before(
    client, auth_headers
) -> None:
    ctx = _prepare_initial(client, auth_headers)
    before = {"snapshot": ctx["snapshot"], "preview_id": ctx["preview_id"]}
    changed_fields = {"Exposure2012": 0.25, "Contrast2012": 0, "Saturation": 0}
    after = _change_state(client, auth_headers, ctx, changed_fields)

    unchanged = _post_round(
        client,
        auth_headers,
        ctx["session_id"],
        _manual_payload(ctx, before, before),
    )
    assert unchanged.status_code == 422
    assert unchanged.json()["error"]["code"] == "validation_failed"

    wrong_before = _post_round(
        client,
        auth_headers,
        ctx["session_id"],
        _manual_payload(ctx, after, before),
    )
    assert wrong_before.status_code == 409
    assert wrong_before.json()["error"]["code"] == "invalid_state"


def test_round_rejects_stale_after_preview_and_records_readback_mismatch(
    client, auth_headers
) -> None:
    ctx = _prepare_initial(client, auth_headers)
    before = {"snapshot": ctx["snapshot"], "preview_id": ctx["preview_id"]}
    proposal = client.post(
        f"/v1/sessions/{ctx['session_id']}/proofing/proposals",
        json={"photo_key": "p1", "preview_id": before["preview_id"]},
        headers=auth_headers,
    ).json()
    after_fields = {"Exposure2012": 0.1, "Contrast2012": 0, "Saturation": 0}
    after = _change_state(client, auth_headers, ctx, after_fields)
    payload = {
        "photo_key": "p1",
        "kind": "agent",
        "proposal_id": proposal["proposal_id"],
        "before_develop": before["snapshot"],
        "after_develop": after["snapshot"],
        "before_preview_id": before["preview_id"],
        "after_preview_id": before["preview_id"],
    }
    stale = _post_round(client, auth_headers, ctx["session_id"], payload)
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "preview_stale"

    payload["after_preview_id"] = after["preview_id"]
    mismatched = _post_round(client, auth_headers, ctx["session_id"], payload)
    assert mismatched.status_code == 201, mismatched.text
    diff = mismatched.json()["readback_diffs"][0]
    assert diff["field"] == "Exposure2012"
    assert diff["requested_value"] == 0.25
    assert diff["readback_value"] == 0.1
    assert diff["matched"] is False


def test_restore_round_requires_match_and_rounds_freeze_target_and_policy(
    client, auth_headers
) -> None:
    ctx = _prepare_initial(client, auth_headers)
    before = {"snapshot": ctx["snapshot"], "preview_id": ctx["preview_id"]}
    after = _change_state(
        client,
        auth_headers,
        ctx,
        {"Exposure2012": 0.25, "Contrast2012": 0, "Saturation": 0},
    )
    first = _post_round(
        client,
        auth_headers,
        ctx["session_id"],
        _manual_payload(ctx, before, after),
    ).json()

    wrong_target = _change_state(
        client,
        auth_headers,
        ctx,
        {"Exposure2012": 0.1, "Contrast2012": 0, "Saturation": 0},
        (150, 150, 150),
    )
    wrong_restore = _post_round(
        client,
        auth_headers,
        ctx["session_id"],
        {
            "photo_key": "p1",
            "kind": "restore",
            "restored_round_id": first["round_id"],
            "before_develop": after["snapshot"],
            "after_develop": wrong_target["snapshot"],
            "before_preview_id": after["preview_id"],
            "after_preview_id": wrong_target["preview_id"],
        },
    )
    assert wrong_restore.status_code == 422
    assert "restored round before_develop" in wrong_restore.json()["error"]["message"]

    restore = _post_round(
        client,
        auth_headers,
        ctx["session_id"],
        {
            "photo_key": "p1",
            "kind": "restore",
            "restored_round_id": first["round_id"],
            "before_develop": after["snapshot"],
            "after_develop": before["snapshot"],
            "before_preview_id": after["preview_id"],
            "after_preview_id": before["preview_id"],
        },
    )
    assert restore.status_code == 201, restore.text
    assert restore.json()["round_number"] == 2
    assert restore.json()["restored_round_id"] == first["round_id"]

    target_attempt = client.post(
        f"/v1/sessions/{ctx['session_id']}/target",
        json={"theme_description": "changed"},
        headers=auth_headers,
    )
    assert target_attempt.status_code == 409
    assert target_attempt.json()["error"]["code"] == "invalid_state"

    policy_attempt = client.put(
        f"/v1/sessions/{ctx['session_id']}/parameter-policy",
        json=policy_payload(),
        headers=auth_headers,
    )
    assert policy_attempt.status_code == 409
    assert policy_attempt.json()["error"]["code"] == "invalid_state"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `uv run pytest tests/unit/test_proofing_rounds.py -v`

Expected: FAIL（rounds 接口/服务尚不存在）。

- [ ] **Step 3: 实现 record_round 与查询**

在 `application/proofing.py` 补齐导入（`DomainValidationError`、`compute_settings_fingerprint`、`ProofingRoundKind`、`ProofingRoundRecord`、`ProofingRoundRequest`、`readback_diffs`）并追加：

```python
    def record_round(
        self, session_id: str, request: ProofingRoundRequest
    ) -> ProofingRoundRecord:
        session = self.store.get_session(session_id)
        if session.state != SessionState.SAMPLING:
            raise InvalidStateError("session must be sampling before recording rounds")
        if not any(photo.photo_key == request.photo_key for photo in session.photos):
            raise NotFoundError(f"photo {request.photo_key} not found")
        current = session.develop_states.get(request.photo_key)
        if current is None:
            raise InvalidStateError(
                "develop state must be captured before recording rounds"
            )
        if (
            request.before_develop.photo_key != request.photo_key
            or request.after_develop.photo_key != request.photo_key
        ):
            raise DomainValidationError(
                "round develop snapshots must belong to requested photo"
            )
        for label, snapshot in (
            ("before_develop", request.before_develop),
            ("after_develop", request.after_develop),
        ):
            if compute_settings_fingerprint(snapshot.normalized_fields) != snapshot.settings_fingerprint:
                raise DomainValidationError(
                    f"{label}.settings_fingerprint does not match normalized_fields"
                )
        if current.settings_fingerprint != request.before_develop.settings_fingerprint:
            raise InvalidStateError(
                "before_develop must match current session develop state"
            )
        if (
            request.after_develop.settings_fingerprint
            == request.before_develop.settings_fingerprint
        ):
            raise DomainValidationError("proofing round must change develop state")

        target = self.store.load_target(session_id)
        if target is None:
            raise InvalidStateError("style target must be set before recording rounds")
        if session.parameter_policy is None:
            raise InvalidStateError(
                "parameter policy must be set before recording rounds"
            )

        before_record = self.store.load_histogram(
            session_id, request.before_preview_id
        )
        after_record = self.store.load_histogram(session_id, request.after_preview_id)
        if (
            before_record.preview.photo_key != request.photo_key
            or before_record.preview.settings_fingerprint
            != request.before_develop.settings_fingerprint
        ):
            raise ServiceError(
                ErrorCode.PREVIEW_STALE,
                "before preview does not match before_develop",
            )
        if (
            after_record.preview.photo_key != request.photo_key
            or after_record.preview.settings_fingerprint
            != request.after_develop.settings_fingerprint
        ):
            raise ServiceError(
                ErrorCode.PREVIEW_STALE,
                "after preview does not match after_develop",
            )

        suggested_actions = []
        diffs = []
        if request.kind == ProofingRoundKind.AGENT:
            if request.proposal_id is None:
                raise DomainValidationError("agent round requires proposal_id")
            proposal = self.store.load_proposal(session_id, request.proposal_id)
            if proposal.photo_key != request.photo_key:
                raise DomainValidationError("proposal does not belong to photo")
            if proposal.target_id != target.target_id:
                raise InvalidStateError("proposal target does not match current target")
            if (
                proposal.base_settings_fingerprint
                != request.before_develop.settings_fingerprint
            ):
                raise InvalidStateError(
                    "proposal baseline does not match before_develop"
                )
            suggested_actions = list(proposal.suggestions)
            diffs = readback_diffs(
                suggested_actions, request.after_develop.normalized_fields
            )
        elif request.kind == ProofingRoundKind.RESTORE:
            if request.restored_round_id is None:
                raise DomainValidationError("restore round requires restored_round_id")
            restored = self.store.load_round(session_id, request.restored_round_id)
            if restored.photo_key != request.photo_key:
                raise DomainValidationError("restored round does not belong to photo")
            if (
                request.after_develop.settings_fingerprint
                != restored.before_develop.settings_fingerprint
            ):
                raise DomainValidationError(
                    "restore round after_develop must match restored round before_develop"
                )

        prior = self.store.list_rounds(session_id, request.photo_key)
        now = self.clock()
        record = ProofingRoundRecord(
            round_id=uuid4().hex,
            session_id=session_id,
            photo_key=request.photo_key,
            round_number=len(prior) + 1,
            kind=request.kind,
            proposal_id=request.proposal_id,
            restored_round_id=request.restored_round_id,
            before_develop=request.before_develop,
            after_develop=request.after_develop,
            before_preview_id=request.before_preview_id,
            after_preview_id=request.after_preview_id,
            suggested_actions=suggested_actions,
            readback_diffs=diffs,
            restore_point=request.restore_point,
            note=request.note,
            created_at=now,
        )
        self.store.save_round(record)
        session.develop_states[request.photo_key] = request.after_develop
        session.updated_at = now
        self.store.save_session(session)
        return record

    def get_round(self, session_id: str, round_id: str) -> ProofingRoundRecord:
        return self.store.load_round(session_id, round_id)

    def list_rounds(
        self, session_id: str, photo_key: str | None = None
    ) -> list[ProofingRoundRecord]:
        return self.store.list_rounds(session_id, photo_key)
```

- [ ] **Step 4: 冻结 Target 修改**

在 `application/targets.py` 的 `TargetService.set_target` 中、验证 payload 之前加入：

```python
        if self.store.list_rounds(session_id):
            raise InvalidStateError("style target is frozen after proofing rounds start")
```

- [ ] **Step 5: 增加 rounds 路由**

在 `api/proofing.py` 导入 `ProofingRoundRecord`、`ProofingRoundRequest`，追加：

```python
@router.post(
    "/{session_id}/proofing/rounds",
    response_model=ProofingRoundRecord,
    status_code=201,
)
def record_round(
    session_id: str, payload: ProofingRoundRequest, request: Request
) -> ProofingRoundRecord:
    return request.app.state.proofing_service.record_round(session_id, payload)


@router.get(
    "/{session_id}/proofing/rounds", response_model=list[ProofingRoundRecord]
)
def list_rounds(
    session_id: str, request: Request, photo_key: str | None = None
) -> list[ProofingRoundRecord]:
    return request.app.state.proofing_service.list_rounds(session_id, photo_key)


@router.get(
    "/{session_id}/proofing/rounds/{round_id}",
    response_model=ProofingRoundRecord,
)
def get_round(
    session_id: str, round_id: str, request: Request
) -> ProofingRoundRecord:
    return request.app.state.proofing_service.get_round(session_id, round_id)
```

- [ ] **Step 6: 运行测试**

Run: `uv run pytest tests/unit/test_proofing_rounds.py tests/unit/test_target_reference.py -v`

Expected: 全部 PASS。

- [ ] **Step 7: 提交**

```bash
git add services/companion/src/lr_style_companion/application/proofing.py services/companion/src/lr_style_companion/api/proofing.py services/companion/src/lr_style_companion/application/targets.py services/companion/tests/unit/test_proofing_rounds.py
git commit -m "feat: add multi-round proofing records and restore tracking"
```

---

## Task 7: 由 Proofing 证据链确认 Style Master

**Files:**
- Modify: `services/companion/src/lr_style_companion/application/proofing.py`
- Modify: `services/companion/src/lr_style_companion/api/proofing.py`
- Test: `services/companion/tests/unit/test_proofing_master.py`

**Interfaces:**
- Produces: `ProofingService.confirm_master(session_id, request) -> StyleMasterRecord`；`POST /v1/sessions/{session_id}/proofing/masters/confirm`。
- Consumes: Task 4 的 `MasterService` 依赖、Task 6 的轮次存储、Task 5 的 proposal provider 信息。

- [ ] **Step 1: 写失败测试**

创建 `services/companion/tests/unit/test_proofing_master.py`：

```python
from tests.support import make_photo, make_snapshot, policy_payload, upload_preview


def _prepare_initial(client, headers) -> dict:
    response = client.post("/v1/sessions", json={"name": "master"}, headers=headers)
    assert response.status_code == 201
    session_id = response.json()["session_id"]
    assert (
        client.post(
            f"/v1/sessions/{session_id}/photos",
            json={"photos": [make_photo("p1", 0)]},
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        client.post(f"/v1/sessions/{session_id}/sampling", headers=headers).status_code
        == 200
    )
    assert (
        client.post(
            f"/v1/sessions/{session_id}/target",
            json={
                "theme_description": "portrait",
                "constraints": ["protect highlights", "low saturation"],
            },
            headers=headers,
        ).status_code
        == 201
    )
    assert (
        client.put(
            f"/v1/sessions/{session_id}/parameter-policy",
            json=policy_payload(),
            headers=headers,
        ).status_code
        == 200
    )
    fields = {"Exposure2012": 0.5, "Contrast2012": 0, "Saturation": 0}
    snapshot = make_snapshot("p1", fields)
    assert (
        client.put(
            f"/v1/sessions/{session_id}/photos/p1/develop-state",
            json=snapshot,
            headers=headers,
        ).status_code
        == 200
    )
    preview = upload_preview(
        client, headers, session_id, "p1", snapshot["settings_fingerprint"], (210, 210, 210)
    )
    return {
        "session_id": session_id,
        "fields": fields,
        "before": {
            "snapshot": snapshot,
            "preview_id": preview["preview"]["preview_id"],
        },
    }


def _preview_state(
    client, headers, ctx: dict, fields: dict, color: tuple[int, int, int]
) -> dict:
    snapshot = make_snapshot("p1", fields)
    preview = upload_preview(
        client, headers, ctx["session_id"], "p1", snapshot["settings_fingerprint"], color
    )
    return {"snapshot": snapshot, "preview_id": preview["preview"]["preview_id"]}


def test_confirm_master_uses_evidence_chain_and_injects_proofing_audit(
    client, auth_headers, settings
) -> None:
    ctx = _prepare_initial(client, auth_headers)
    proposal = client.post(
        f"/v1/sessions/{ctx['session_id']}/proofing/proposals",
        json={"photo_key": "p1", "preview_id": ctx["before"]["preview_id"]},
        headers=auth_headers,
    ).json()
    agent_fields = dict(ctx["fields"])
    for suggestion in proposal["suggestions"]:
        agent_fields[suggestion["field"]] = suggestion["value"]
    agent_after = _preview_state(client, auth_headers, ctx, agent_fields, (190, 190, 190))
    first_response = client.post(
        f"/v1/sessions/{ctx['session_id']}/proofing/rounds",
        json={
            "photo_key": "p1",
            "kind": "agent",
            "proposal_id": proposal["proposal_id"],
            "before_develop": ctx["before"]["snapshot"],
            "after_develop": agent_after["snapshot"],
            "before_preview_id": ctx["before"]["preview_id"],
            "after_preview_id": agent_after["preview_id"],
            "restore_point": {
                "kind": "lr_snapshot",
                "ref": "snap-1",
                "before_values": ctx["fields"],
            },
        },
        headers=auth_headers,
    )
    assert first_response.status_code == 201, first_response.text
    first = first_response.json()
    assert all(item["matched"] for item in first["readback_diffs"])

    manual_fields = dict(agent_fields)
    manual_fields["Contrast2012"] = 12
    manual_after = _preview_state(client, auth_headers, ctx, manual_fields, (170, 170, 170))
    second_response = client.post(
        f"/v1/sessions/{ctx['session_id']}/proofing/rounds",
        json={
            "photo_key": "p1",
            "kind": "manual",
            "before_develop": agent_after["snapshot"],
            "after_develop": manual_after["snapshot"],
            "before_preview_id": agent_after["preview_id"],
            "after_preview_id": manual_after["preview_id"],
        },
        headers=auth_headers,
    )
    assert second_response.status_code == 201, second_response.text
    second = second_response.json()

    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/proofing/masters/confirm",
        json={
            "photo_key": "p1",
            "confirmed_by": "tester",
            "agent_info": {
                "user_note": "looks right",
                "proofing": {"round_ids": ["spoofed"]},
            },
        },
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    master = response.json()
    assert master["before_preview"]["preview_id"] == ctx["before"]["preview_id"]
    assert master["after_preview"]["preview_id"] == manual_after["preview_id"]
    assert (
        master["confirmed_develop"]["settings_fingerprint"]
        == manual_after["snapshot"]["settings_fingerprint"]
    )
    master_rules = {
        rule["field"]: rule for rule in master["parameter_policy"]["rules"]
    }
    assert set(master_rules) == {
        "Exposure2012",
        "Contrast2012",
        "Saturation",
        "MaskGroupBasedCorrections",
    }
    assert master_rules["Exposure2012"]["minimum"] == -5.0
    assert master_rules["MaskGroupBasedCorrections"]["classification"] == "forbidden"
    audit = master["agent_info"]["proofing"]
    assert master["agent_info"]["user_note"] == "looks right"
    assert audit["round_ids"] == [first["round_id"], second["round_id"]]
    assert audit["round_count"] == 2
    assert audit["proposal_ids"] == [proposal["proposal_id"]]
    assert audit["providers"][0]["provider_id"] == "rules"
    assert "spoofed" not in audit["round_ids"]

    session = client.get(f"/v1/sessions/{ctx['session_id']}", headers=auth_headers).json()
    assert session["state"] == "master_confirmed"
    assert session["current_master_ref"] == {
        "master_id": master["master_id"],
        "revision": 1,
    }
    master_file = (
        settings.workspace_dir
        / "sessions"
        / ctx["session_id"]
        / "master"
        / master["master_id"]
        / "1.json"
    )
    assert master_file.is_file()


def test_confirm_master_requires_at_least_one_round(client, auth_headers) -> None:
    ctx = _prepare_initial(client, auth_headers)
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/proofing/masters/confirm",
        json={"photo_key": "p1", "confirmed_by": "tester"},
        headers=auth_headers,
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_state"
    assert "proofing round" in response.json()["error"]["message"]


def test_confirm_master_rejects_current_state_drift_after_last_round(
    client, auth_headers
) -> None:
    ctx = _prepare_initial(client, auth_headers)
    after_fields = {"Exposure2012": 0.25, "Contrast2012": 0, "Saturation": 0}
    after = _preview_state(client, auth_headers, ctx, after_fields, (190, 190, 190))
    round_response = client.post(
        f"/v1/sessions/{ctx['session_id']}/proofing/rounds",
        json={
            "photo_key": "p1",
            "kind": "manual",
            "before_develop": ctx["before"]["snapshot"],
            "after_develop": after["snapshot"],
            "before_preview_id": ctx["before"]["preview_id"],
            "after_preview_id": after["preview_id"],
        },
        headers=auth_headers,
    )
    assert round_response.status_code == 201

    drifted = make_snapshot(
        "p1", {"Exposure2012": 0.1, "Contrast2012": 0, "Saturation": 0}
    )
    assert (
        client.put(
            f"/v1/sessions/{ctx['session_id']}/photos/p1/develop-state",
            json=drifted,
            headers=auth_headers,
        ).status_code
        == 200
    )
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/proofing/masters/confirm",
        json={"photo_key": "p1", "confirmed_by": "tester"},
        headers=auth_headers,
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_state"
    assert "latest proofing round" in response.json()["error"]["message"]
```

- [ ] **Step 2: 运行测试确认失败**

Run: `uv run pytest tests/unit/test_proofing_master.py -v`

Expected: FAIL（confirm_master 路由不存在）。

- [ ] **Step 3: 实现 confirm_master**

在 `application/proofing.py` 补齐导入（`Any`、`ProofingMasterConfirmRequest`、`StyleMasterConfirmRequest`、`StyleMasterRecord`）并追加：

```python
    def confirm_master(
        self, session_id: str, request: ProofingMasterConfirmRequest
    ) -> StyleMasterRecord:
        session = self.store.get_session(session_id)
        if session.state != SessionState.SAMPLING:
            raise InvalidStateError("session must be sampling before confirming master")
        if not any(photo.photo_key == request.photo_key for photo in session.photos):
            raise NotFoundError(f"photo {request.photo_key} not found")
        target = self.store.load_target(session_id)
        if target is None:
            raise InvalidStateError("style target must be set before confirming master")
        policy = session.parameter_policy
        if policy is None:
            raise InvalidStateError(
                "parameter policy must be set before confirming master"
            )
        develop = session.develop_states.get(request.photo_key)
        if develop is None:
            raise InvalidStateError(
                "develop state must be captured before confirming master"
            )
        rounds = self.store.list_rounds(session_id, request.photo_key)
        if not rounds:
            raise InvalidStateError(
                "at least one proofing round is required before confirming master"
            )
        for previous, current in zip(rounds, rounds[1:]):
            if (
                current.before_develop.settings_fingerprint
                != previous.after_develop.settings_fingerprint
            ):
                raise InvalidStateError(
                    "proofing rounds do not form a continuous chain"
                )
        latest = rounds[-1]
        if develop.settings_fingerprint != latest.after_develop.settings_fingerprint:
            raise InvalidStateError(
                "current develop state does not match latest proofing round"
            )

        proposal_ids: list[str] = []
        providers: list[dict[str, Any]] = []
        seen_providers: set[tuple[str, str, str | None]] = set()
        for item in rounds:
            if item.proposal_id is None or item.proposal_id in proposal_ids:
                continue
            proposal_ids.append(item.proposal_id)
            proposal = self.store.load_proposal(session_id, item.proposal_id)
            info = proposal.provider
            key = (info.provider_id, info.version, info.model)
            if key not in seen_providers:
                seen_providers.add(key)
                providers.append(info.model_dump())

        agent_info: dict[str, Any] = dict(request.agent_info)
        agent_info["proofing"] = {
            "round_ids": [item.round_id for item in rounds],
            "round_count": len(rounds),
            "proposal_ids": proposal_ids,
            "providers": providers,
        }
        first = rounds[0]
        master_request = StyleMasterConfirmRequest(
            photo_key=request.photo_key,
            before_preview_id=first.before_preview_id,
            after_preview_id=latest.after_preview_id,
            parameter_policy=policy,
            confirmed_by=request.confirmed_by,
            agent_info=agent_info,
            master_id=request.master_id,
        )
        return self.master_service.confirm(session_id, master_request)
```

- [ ] **Step 4: 增加路由**

在 `api/proofing.py` 导入 `ProofingMasterConfirmRequest`、`StyleMasterRecord`，追加：

```python
@router.post(
    "/{session_id}/proofing/masters/confirm",
    response_model=StyleMasterRecord,
    status_code=201,
)
def confirm_master(
    session_id: str, payload: ProofingMasterConfirmRequest, request: Request
) -> StyleMasterRecord:
    return request.app.state.proofing_service.confirm_master(session_id, payload)
```

- [ ] **Step 5: 运行测试**

Run: `uv run pytest tests/unit/test_proofing_master.py tests/unit/test_proofing_rounds.py -v`

Expected: 全部 PASS。

- [ ] **Step 6: 提交**

```bash
git add services/companion/src/lr_style_companion/application/proofing.py services/companion/src/lr_style_companion/api/proofing.py services/companion/tests/unit/test_proofing_master.py
git commit -m "feat: confirm style master from proofing rounds"
```

---

## Task 8: 假插件端到端契约、文档与全量验证

**Files:**
- Create: `services/companion/tests/contract/test_proofing_offline_flow.py`
- Modify: `services/companion/README.md`
- Modify: `lightroom-plugin/README.md`

**Interfaces:**
- Consumes: Task 1–7 全部 HTTP API 与持久化文件结构。
- 本测试使用 TestClient 模拟“假插件”（调用 Companion 的 HTTP 客户端 + 本地假 LR 状态机），**不启动真实 LR、不调用任何 LR SDK**。

- [ ] **Step 1: 编写端到端契约测试**

创建 `services/companion/tests/contract/test_proofing_offline_flow.py`：

```python
import hashlib

from PIL import Image

from tests.support import make_photo, make_snapshot, policy_payload, upload_preview


def _write_reference(path) -> str:
    Image.new("RGB", (2000, 1000), (120, 130, 140)).save(path, format="PNG")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_fake_plugin_single_photo_proofing_flow(
    client, auth_headers, settings, tmp_path
) -> None:
    # 1. 插件侧：创建会话、导入照片、进入 sampling、提交参考图目标
    session = client.post("/v1/sessions", json={"name": "m1-offline"}, headers=auth_headers)
    assert session.status_code == 201
    session_id = session.json()["session_id"]
    assert client.post(
        f"/v1/sessions/{session_id}/photos",
        json={"photos": [make_photo("p1", 0), make_photo("p2", 1)]},
        headers=auth_headers,
    ).status_code == 200
    assert client.post(
        f"/v1/sessions/{session_id}/sampling", headers=auth_headers
    ).status_code == 200

    reference = tmp_path / "reference.png"
    reference_sha = _write_reference(reference)
    target_response = client.post(
        f"/v1/sessions/{session_id}/target",
        json={
            "theme_description": "warm natural portrait",
            "reference_image_path": str(reference),
            "constraints": ["protect highlights", "low saturation"],
        },
        headers=auth_headers,
    )
    assert target_response.status_code == 201, target_response.text
    target = target_response.json()
    assert target["reference_image_sha256"] == reference_sha
    session_dir = settings.workspace_dir / "sessions" / session_id
    assert (session_dir / target["reference_preview_path"]).is_file()

    policy = policy_payload()
    policy_response = client.put(
        f"/v1/sessions/{session_id}/parameter-policy",
        json=policy,
        headers=auth_headers,
    )
    assert policy_response.status_code == 200, policy_response.text

    # 2. 假 LR 读取修前参数并上传修前预览
    before_fields = {"Exposure2012": 0.5, "Contrast2012": 0, "Saturation": 0}
    before_snapshot = make_snapshot("p1", before_fields)
    assert client.put(
        f"/v1/sessions/{session_id}/photos/p1/develop-state",
        json=before_snapshot,
        headers=auth_headers,
    ).status_code == 200
    before_preview = upload_preview(
        client,
        auth_headers,
        session_id,
        "p1",
        before_snapshot["settings_fingerprint"],
        (210, 210, 210),
    )
    before_preview_id = before_preview["preview"]["preview_id"]

    # 3. 请求 Agent 建议，服务端返回受策略限制的确定性建议
    proposal_response = client.post(
        f"/v1/sessions/{session_id}/proofing/proposals",
        json={"photo_key": "p1", "preview_id": before_preview_id},
        headers=auth_headers,
    )
    assert proposal_response.status_code == 201, proposal_response.text
    proposal = proposal_response.json()
    suggestions = {item["field"]: item["value"] for item in proposal["suggestions"]}
    assert suggestions == {"Exposure2012": 0.25, "Saturation": -10}

    # 4. 假插件“应用”建议：不碰 LR SDK，只更新本地字段并模拟 readback/预览
    after_fields = dict(before_fields)
    after_fields.update(suggestions)
    after_snapshot = make_snapshot("p1", after_fields)
    after_preview = upload_preview(
        client,
        auth_headers,
        session_id,
        "p1",
        after_snapshot["settings_fingerprint"],
        (190, 190, 190),
    )
    after_preview_id = after_preview["preview"]["preview_id"]

    round1_response = client.post(
        f"/v1/sessions/{session_id}/proofing/rounds",
        json={
            "photo_key": "p1",
            "kind": "agent",
            "proposal_id": proposal["proposal_id"],
            "before_develop": before_snapshot,
            "after_develop": after_snapshot,
            "before_preview_id": before_preview_id,
            "after_preview_id": after_preview_id,
            "restore_point": {
                "kind": "lr_snapshot",
                "ref": "snap-round-1",
                "before_values": before_fields,
            },
        },
        headers=auth_headers,
    )
    assert round1_response.status_code == 201, round1_response.text
    round1 = round1_response.json()
    assert all(item["matched"] is True for item in round1["readback_diffs"])

    # 5. 人工第二轮调整对比度
    manual_fields = dict(after_fields)
    manual_fields["Contrast2012"] = 12
    manual_snapshot = make_snapshot("p1", manual_fields)
    manual_preview = upload_preview(
        client,
        auth_headers,
        session_id,
        "p1",
        manual_snapshot["settings_fingerprint"],
        (170, 170, 170),
    )
    round2_response = client.post(
        f"/v1/sessions/{session_id}/proofing/rounds",
        json={
            "photo_key": "p1",
            "kind": "manual",
            "before_develop": after_snapshot,
            "after_develop": manual_snapshot,
            "before_preview_id": after_preview_id,
            "after_preview_id": manual_preview["preview"]["preview_id"],
        },
        headers=auth_headers,
    )
    assert round2_response.status_code == 201, round2_response.text
    round2 = round2_response.json()
    assert round2["round_number"] == 2

    # 6. 假插件模拟回退到第二轮之前，上传回退后的预览
    restore_preview = upload_preview(
        client,
        auth_headers,
        session_id,
        "p1",
        after_snapshot["settings_fingerprint"],
        (190, 190, 190),
    )
    round3_response = client.post(
        f"/v1/sessions/{session_id}/proofing/rounds",
        json={
            "photo_key": "p1",
            "kind": "restore",
            "restored_round_id": round2["round_id"],
            "before_develop": manual_snapshot,
            "after_develop": after_snapshot,
            "before_preview_id": manual_preview["preview"]["preview_id"],
            "after_preview_id": restore_preview["preview"]["preview_id"],
        },
        headers=auth_headers,
    )
    assert round3_response.status_code == 201, round3_response.text
    round3 = round3_response.json()
    assert round3["round_number"] == 3

    # 7. 人工确认 Style Master
    confirm = client.post(
        f"/v1/sessions/{session_id}/proofing/masters/confirm",
        json={
            "photo_key": "p1",
            "confirmed_by": "offline-tester",
            "agent_info": {"note": "offline fake plugin flow"},
        },
        headers=auth_headers,
    )
    assert confirm.status_code == 201, confirm.text
    master = confirm.json()
    assert master["before_preview"]["preview_id"] == before_preview_id
    assert master["after_preview"]["preview_id"] == restore_preview["preview"]["preview_id"]
    assert (
        master["confirmed_develop"]["settings_fingerprint"]
        == after_snapshot["settings_fingerprint"]
    )
    assert master["parameter_policy"]["rules"][0]["field"] == "Exposure2012"
    assert master["parameter_policy"]["rules"][0]["minimum"] == -5.0
    assert master["parameter_policy"]["rules"][3]["classification"] == "forbidden"
    audit = master["agent_info"]["proofing"]
    assert audit["round_ids"] == [
        round1["round_id"],
        round2["round_id"],
        round3["round_id"],
    ]
    assert audit["round_count"] == 3
    assert audit["proposal_ids"] == [proposal["proposal_id"]]
    assert audit["providers"][0]["provider_id"] == "rules"

    final_session = client.get(
        f"/v1/sessions/{session_id}", headers=auth_headers
    ).json()
    assert final_session["state"] == "master_confirmed"
    assert final_session["current_master_ref"]["master_id"] == master["master_id"]

    # 8. 离线产物可核对
    assert (session_dir / "proposals" / f"{proposal['proposal_id']}.json").is_file()
    for round_record in (round1, round2, round3):
        assert (
            session_dir / "proofing" / f"{round_record['round_id']}.json"
        ).is_file()
    assert (
        session_dir / "master" / master["master_id"] / "1.json"
    ).is_file()
    assert len(list((session_dir / "references").glob("*.jpg"))) == 1
    assert not any(
        path.suffix.lower() in {".cr3", ".cr2", ".arw", ".png"}
        for path in session_dir.rglob("*")
        if path.is_file()
    )
```

- [ ] **Step 2: 运行契约测试**

Run: `uv run pytest tests/contract/test_proofing_offline_flow.py -v`

Expected: PASS。若失败，按断言修复集成问题，不得降低或删除关键断言。

- [ ] **Step 3: 更新 Companion README**

修改 `services/companion/README.md`：

1. 标题改为 `# LR Style Companion（离线核心）`，导语补充“以及 M1 单张打样离线核心（目标参考图、Agent 提案、多轮打样/恢复、证据链 Style Master 确认）”。
2. 在 API 概览的 `POST /v1/sessions/{session_id}/masters/confirm` 后加入：

```markdown
- `PUT /v1/sessions/{session_id}/parameter-policy`
- `POST /v1/sessions/{session_id}/proofing/proposals`
- `GET /v1/sessions/{session_id}/proofing/proposals/{proposal_id}`
- `POST /v1/sessions/{session_id}/proofing/rounds`
- `GET /v1/sessions/{session_id}/proofing/rounds`（可选 `photo_key` 查询参数）
- `GET /v1/sessions/{session_id}/proofing/rounds/{round_id}`
- `POST /v1/sessions/{session_id}/proofing/masters/confirm`
```

3. 将“边界”最后一条替换为：

```markdown
- LR 插件壳、Lua Core 模块、LrBridge 隔离层与 M0b 探针已离线实现并通过假 LR 环境测试；Companion 已实现 M1 单张打样离线核心并通过假插件契约测试。真实 LR 插件打样流程、真实 SDK 适配、外部 AgentProvider、VLM 和 M0b/M1 真机验证尚未完成；M0b G1–G3 通过前不得声称 M1 真机闭环通过。
- 参考图输入只读取源文件计算 SHA-256 并生成派生 JPEG 预览缓存（`sessions/<session_id>/references/<target_id>.jpg`），不复制原始参考图或照片，不修改原图。
- `parameter_policy`、提案和轮次在首轮打样前/过程中受状态约束；确认 Style Master 需要连续轮次链和当前 develop 状态匹配。
```

- [ ] **Step 4: 更新插件 README 状态说明**

在 `lightroom-plugin/README.md` 顶部状态引用块后增加：

```markdown
> **Companion 侧 Plan 3 已提供 M1 单张打样离线 API（参考图目标、Agent 提案、多轮打样/回退与 Style Master 确认），但插件内的单张打样菜单/流程尚未接入；需等 M0b G1–G3 真机门禁通过后再实现真实 Lightroom 打样链路。**
```

- [ ] **Step 5: 全量验证并确认 Lua 未被修改**

Run:

```bash
uv run pytest -q
git diff --stat -- ../lightroom-plugin/LRStyleCompanion.lrplugin
```

Expected: 全部测试通过；第二条命令无输出（本计划不修改任何 Lua 插件文件）。

- [ ] **Step 6: 提交**

```bash
git add services/companion/tests/contract/test_proofing_offline_flow.py services/companion/README.md lightroom-plugin/README.md
git commit -m "feat: add offline M1 single-photo proofing flow and docs"
```

---

## 完成定义与 M0b 真机门禁

**本计划完成（离线）必须满足：**

- 全部 8 个 Task 的定向测试和全量 `uv run pytest -q` 通过；新增 schema 已由导出脚本生成。
- 参考图输入完成“读取原路径 → SHA-256 → 20 MiB/可读性校验 → 派生 JPEG 预览缓存 → target 保存”，且不复制原图/不改原图。
- AgentProvider 是可替换接口；默认规则 provider 输出仅包含策略允许字段；服务端对建议执行字段白名单、禁止字段、类型/范围、重复字段校验；provider 异常映射为 `agent_unavailable`，非法输出映射为 `agent_invalid_output`，且人工 `manual` 轮次不依赖 Agent。
- 多轮打样记录包含 `before_develop`/`after_develop`、前后预览、建议动作、readback diff、restore point；`agent`/`manual`/`restore` 三种轮次均校验基线、预览指纹和状态更新；首轮后冻结 target 与 parameter policy。
- 假插件端到端流程能完成参考图目标 → 提案 → 应用/readback → 人工调整 → 回退 → 确认 Style Master，并落盘可核对产物；Style Master 的 `before_preview` 来自首轮修前、`after_preview` 来自最新轮次修后，`agent_info.proofing` 记录轮次/proposal/provider 审计信息。
- 文档明确区分“Companion 离线核心已验证”与“真实 LR/M0b/M1 真机未验证”。

**明确未完成（不得在汇报中声称已通过）：**

- 真实 Lightroom Classic 中加载插件、选区/参数读取/写入/回读/快照恢复/预览提取的真实 SDK 适配与 M0b G1–G3 真机门禁。
- Lua 插件内单张打样菜单、调用 Companion proofing API、真实 LR 应用建议/快照/恢复并上传预览的 UI 流程；以及 M1 真机验收（AC-2）。
- 外部 LLM AgentProvider（本计划只定义接口和确定性规则实现）、VLM 复核、Plan 4 批量迁移、精修后偏离控制。

**真实 LR 接入前置门禁：**

1. 必须先完成 M0b G1–G3 真机验证并人工签核：G1 选区/PhotoRef 守卫、G2 参数读取/快照/白名单写入/回读/恢复、G3 预览提取尺寸/色彩空间/指纹一致性；写探针只在明确允许并且快照恢复验证通过后执行。
2. 修复真实 SDK 差异并更新 `Core/Bridge.lua` 的假 LR 回归测试后，才实现 Lua 单张打样菜单/流程：复用 Plan 2 的 `Core/Http.lua`/`Core/Bridge.lua` 边界，通过 Bearer token 调用本计划的 `/target`、`/parameter-policy`、`/proofing/proposals`、`/proofing/rounds`、`/proofing/masters/confirm`，并把真实 LR 读回的参数和预览上传到 Companion。
3. 真机 M1 验收前不要将 `verified`/`m0b_passed` 置为 `true`，也不要用离线测试结果替代真机签核。

---

## Self-Review

- **Spec 覆盖**：FR-3 目标输入（Task 1/2/8）、FR-4 多轮打样/回退与 Agent 受限输出（Task 3/5/6/7/8）、FR-5 基准包核心参数与策略（Task 1/4/7）、设计 3.3 AgentProvider 边界（Task 3/5）、6.3 Style Master 证据链（Task 7）、10.1 离线验证（全计划）、10.2 M0b 门禁（完成定义）。
- **类型一致性**：`ProofingProposalRequest`/`ProofingProposal`、`ProofingRoundRequest`/`ProofingRoundRecord` 字段名在服务、路由、测试中一致；`StyleMasterConfirmRequest` 复用 Plan 1 字段；`ProofingService` 构造依赖在 Task 4 已包含 `master_service`。
- **无占位**：所有 Task 给出失败测试、实现代码/改动、命令、预期结果和提交步骤；未写入 `TODO` 或跳过断言。
- **边界检查**：未修改 Lua 插件实现、未新增真实 SDK 调用、未把离线验证写成真机 M1 通过。

