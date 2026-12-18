# LR Style Companion 离线核心实现计划（Plan 1）

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 交付一个不依赖 Lightroom 可运行、可测试的 Python Companion Service 离线核心，覆盖会话与不可变 Style Master、预览色阶分析、调整计划校验、执行回执、参数/色阶复核和 HandoffManifest 生成。

**Architecture:** FastAPI 工厂创建本地服务；Pydantic v2 定义全部交换契约；`api → application → domain` 分层，`adapters` 实现文件存储与 Pillow/NumPy 色阶分析。所有数据写入用户可写的 `sessions/<session_id>/` 目录，采用临时文件 + `os.replace` 原子写；不接触 LR SDK、LR Catalog 或原始照片。长耗时图像处理放在同步路由（FastAPI 线程池）中，不阻塞事件循环。

**Tech Stack:** Python 3.11+（本机 3.13.2）、uv、FastAPI、Pydantic v2、Pillow、NumPy、pytest、httpx TestClient。

**Spec:**
- `requirements.md`（v0.2）
- `docs/superpowers/specs/2026-12-18-lr-style-plugin-interface-design.md`
- `docs/superpowers/specs/2026-12-18-lr-sdk-capabilities-and-tech-framework.md`

## Global Constraints

- 本计划只实现不依赖 LR 的离线核心；不写 Lua 插件、不调用任何 Lightroom SDK、不声称 M0b 已通过。
- 所有 `/v1/*` 接口除 `GET /v1/health` 外均要求 `Authorization: Bearer <token>`，比较用 `secrets.compare_digest`。
- 服务只绑定 `127.0.0.1` 使用；不暴露公网。
- 运行数据只写入 `workspace_dir/sessions/<session_id>/`；不复制原图；开发目录 `var/` 加入 `.gitignore`。
- 时间使用带时区的 UTC；ID 使用 `uuid.uuid4().hex`；JSON 文件写入必须原子替换。
- `shared/schemas/v1/*.schema.json` 是版本化契约，必须由脚本从 Pydantic 模型生成并提交；破坏性变更新增版本目录，不原地改 `v1`。
- 阻塞式 Pillow/NumPy 工作只在同步 `def` 路由或普通函数中执行，不放入 `async def` 路由的事件循环。
- 每个任务先写失败测试，再写最小实现，测试通过后提交；若 git 未配置身份，仅设置仓库级 `user.name`/`user.email`。
- 文件路径、包名、命令均为 ASCII；注释与文档使用中文或简洁英文均可，不复制 SDK 文档/示例。

## 后续计划拆分（本文件不展开）

| 计划 | 范围 | 前置条件 |
|---|---|---|
| Plan 1（本文件） | Companion Service 离线核心 + 共享契约 + 离线端到端流程测试 | 无，纯本地可验证 |
| Plan 2 | LR Lua 插件壳、`LrBridge` 适配层、M0b 真机探针与能力探测 | 有目标 LR Classic 环境（Windows 优先） |
| Plan 3 | M1 单张打样：AgentProvider、目标输入、多轮调整与 Style Master 确认 | M0b G1–G3 通过 |
| Plan 4 | M2 批量迁移：共享+逐张补偿生成、逐张写入、取消与恢复 | M0b G2–G5 通过；Plan 1 完成 |
| Plan 5 | M3 复核交互、异常回写、LR 导出与 Handoff 真机链路 | M0b G5–G6 通过 |
| Plan 6 | M4 可选 VLM、历史 Style Master 复用、更多字段支持 | MVP 之后独立评估 |

## 文件地图（Plan 1）

| 路径 | 职责 |
|---|---|
| `services/companion/pyproject.toml` | 项目依赖、pytest 配置 |
| `services/companion/src/lr_style_companion/config.py` | `Settings`、环境变量读取 |
| `services/companion/src/lr_style_companion/app.py` | FastAPI 工厂、服务装配、错误映射 |
| `services/companion/src/lr_style_companion/__main__.py` | `python -m lr_style_companion` 启动入口 |
| `services/companion/src/lr_style_companion/api/health.py` | 健康与版本握手 |
| `services/companion/src/lr_style_companion/api/deps.py` | Bearer token 校验 |
| `services/companion/src/lr_style_companion/api/sessions.py` | 会话、目标、Develop 快照、Master 确认路由 |
| `services/companion/src/lr_style_companion/api/analysis.py` | JPEG 预览上传与色阶分析路由 |
| `services/companion/src/lr_style_companion/api/plans.py` | 计划校验/确认/查询、回执记录/查询路由 |
| `services/companion/src/lr_style_companion/api/reviews.py` | 复核路由 |
| `services/companion/src/lr_style_companion/api/handoffs.py` | 交接清单路由 |
| `services/companion/src/lr_style_companion/domain/enums.py` | 状态、来源、错误码枚举 |
| `services/companion/src/lr_style_companion/domain/errors.py` | 领域异常与 HTTP 映射载荷 |
| `services/companion/src/lr_style_companion/domain/models.py` | 全部 Pydantic v2 契约模型 |
| `services/companion/src/lr_style_companion/domain/policies.py` | 设置指纹、值比较、白名单/范围校验 |
| `services/companion/src/lr_style_companion/domain/state_machines.py` | Session 状态迁移约束 |
| `services/companion/src/lr_style_companion/ports/repositories.py` | `SessionRepository` Protocol |
| `services/companion/src/lr_style_companion/ports/histogram.py` | `HistogramAnalyzer` Protocol 与结果类型 |
| `services/companion/src/lr_style_companion/adapters/storage/filesystem.py` | Session 目录原子存储 |
| `services/companion/src/lr_style_companion/adapters/imaging/histogram.py` | Pillow + NumPy 预览校验与色阶计算 |
| `services/companion/src/lr_style_companion/application/sessions.py` | 会话、目标、Develop 快照用例 |
| `services/companion/src/lr_style_companion/application/master.py` | Style Master 不可变修订用例 |
| `services/companion/src/lr_style_companion/application/analysis.py` | 预览分析并落盘用例 |
| `services/companion/src/lr_style_companion/application/planning.py` | 计划校验、确认与状态迁移 |
| `services/companion/src/lr_style_companion/application/review.py` | 回执派生、复核评估用例 |
| `services/companion/src/lr_style_companion/application/handoff.py` | HandoffManifest 构建用例 |
| `shared/schemas/v1/*.schema.json` | 由脚本导出的 v1 JSON Schema |
| `scripts/export_schemas.py` | 从模型导出共享 schema |
| `services/companion/tests/` | 单元测试、契约测试、测试辅助工厂 |
| `services/companion/README.md` | 离线服务启动与 API 用法 |

---

### Task 1: 仓库引导、服务骨架与健康接口

**Files:**
- Create: `.gitignore`
- Create: `services/companion/pyproject.toml`
- Create: `services/companion/src/lr_style_companion/__init__.py`
- Create: `services/companion/src/lr_style_companion/config.py`
- Create: `services/companion/src/lr_style_companion/__main__.py`
- Create: `services/companion/src/lr_style_companion/api/__init__.py`
- Create: `services/companion/src/lr_style_companion/api/health.py`
- Create: `services/companion/src/lr_style_companion/app.py`
- Create: `services/companion/tests/__init__.py`
- Create: `services/companion/tests/conftest.py`
- Create: `services/companion/tests/unit/__init__.py`
- Test: `services/companion/tests/unit/test_health.py`

**Interfaces:**
- Produces: `Settings(workspace_dir, token, service_version="0.1.0", api_version="v1", schema_version="1.0")`；`create_app(settings: Settings) -> FastAPI`；`GET /v1/health` 返回版本字典。

- [ ] **Step 1: 初始化仓库并提交现有基线文档**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package"
git init
git add AGENTS.md demand.md requirements.md m0a-lr-sdk-capability.md docs
git commit -m "docs: baseline LR style plugin requirements and design"
```

Expected: 生成 `.git`，基线文档提交成功；若 git 身份未配置，先只在本仓库设置 `git config user.name` 和 `git config user.email`。

- [ ] **Step 2: 搭建最小项目配置与测试夹具，写失败测试**

Create `services/companion/pyproject.toml`:
```toml
[project]
name = "lr-style-companion"
version = "0.1.0"
description = "Local offline companion service for the LR Style Assistant plugin"
requires-python = ">=3.11"
dependencies = [
    "fastapi>=0.115",
    "pydantic>=2.9",
    "pillow>=10.4",
    "numpy>=2.0",
    "python-multipart>=0.0.9",
    "uvicorn>=0.30",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "httpx>=0.27",
]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/lr_style_companion"]

[tool.pytest.ini_options]
pythonpath = ["src"]
testpaths = ["tests"]
```

Create `services/companion/src/lr_style_companion/__init__.py`:
```python
__version__ = "0.1.0"
```

Create `services/companion/tests/__init__.py` and `services/companion/tests/unit/__init__.py` (both empty).

Create `services/companion/tests/conftest.py`:
```python
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lr_style_companion.app import create_app
from lr_style_companion.config import Settings

TEST_TOKEN = "test-token-1234"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(workspace_dir=tmp_path / "workspace", token=TEST_TOKEN)


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings))


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TEST_TOKEN}"}
```

Create `services/companion/tests/unit/test_health.py`:
```python
def test_health_reports_versions_without_token(client):
    response = client.get("/v1/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service_version": "0.1.0",
        "api_version": "v1",
        "schema_version": "1.0",
    }
```

- [ ] **Step 3: 运行测试确认失败**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv sync
uv run pytest tests/unit/test_health.py -v
```
Expected: FAIL（`conftest.py` 导入 `lr_style_companion.app` 时报告 `ModuleNotFoundError`）。

- [ ] **Step 4: 编写项目骨架与健康接口**

Create `.gitignore`:
```gitignore
__pycache__/
*.py[cod]
.venv/
.pytest_cache/
.ruff_cache/
var/
dist/
build/
*.egg-info/
.env
```

Create `services/companion/src/lr_style_companion/config.py`:
```python
import os
from pathlib import Path

from pydantic import BaseModel, Field


class Settings(BaseModel):
    workspace_dir: Path
    token: str = Field(min_length=8)
    service_version: str = "0.1.0"
    api_version: str = "v1"
    schema_version: str = "1.0"

    @classmethod
    def from_env(cls) -> "Settings":
        workspace = os.environ.get("LR_STYLE_WORKSPACE")
        token = os.environ.get("LR_STYLE_TOKEN")
        if not workspace or not token:
            raise RuntimeError("LR_STYLE_WORKSPACE and LR_STYLE_TOKEN are required")
        return cls(workspace_dir=Path(workspace), token=token)
```

Create `services/companion/src/lr_style_companion/api/__init__.py`:
```python
```

Create `services/companion/src/lr_style_companion/api/health.py`:
```python
from fastapi import APIRouter, Request

router = APIRouter(tags=["health"])


@router.get("/v1/health")
def health(request: Request) -> dict[str, str]:
    settings = request.app.state.settings
    return {
        "status": "ok",
        "service_version": settings.service_version,
        "api_version": settings.api_version,
        "schema_version": settings.schema_version,
    }
```

Create `services/companion/src/lr_style_companion/app.py`:
```python
from fastapi import FastAPI

from .api import health
from .config import Settings


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="LR Style Companion", version=settings.service_version)
    app.state.settings = settings
    app.include_router(health.router)
    return app
```

Create `services/companion/src/lr_style_companion/__main__.py`:
```python
import argparse

import uvicorn

from .app import create_app
from .config import Settings


def main() -> None:
    parser = argparse.ArgumentParser(description="LR Style Companion service")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    settings = Settings.from_env()
    uvicorn.run(create_app(settings), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
```

- [ ] **Step 5: 运行健康测试并确认通过**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run pytest tests/unit/test_health.py -v
```
Expected: `1 passed`。

- [ ] **Step 6: 提交**

```bash
git add .gitignore services/companion
git commit -m "chore: bootstrap companion service and health endpoint"
```

---

### Task 2: 领域契约、错误模型、设置指纹与共享 Schema

**Files:**
- Create: `services/companion/src/lr_style_companion/domain/__init__.py`
- Create: `services/companion/src/lr_style_companion/domain/enums.py`
- Create: `services/companion/src/lr_style_companion/domain/errors.py`
- Create: `services/companion/src/lr_style_companion/domain/models.py`
- Create: `services/companion/src/lr_style_companion/domain/policies.py`
- Create: `scripts/export_schemas.py`
- Create: `shared/schemas/v1/*.schema.json`（由脚本生成）
- Test: `services/companion/tests/unit/test_models_and_policies.py`

**Interfaces:**
- Consumes: 无。
- Produces: 所有后续任务使用的枚举、异常、Pydantic 模型、`compute_settings_fingerprint(fields: dict) -> str`、`values_match(requested, actual) -> bool`、`value_errors(rule, value) -> list[str]`、`validate_actions(actions, policy, excluded_fields) -> list[str]`；`scripts/export_schemas.py` 写出 `shared/schemas/v1/<name>.schema.json`。

- [ ] **Step 1: 写失败测试**

Create `services/companion/tests/unit/test_models_and_policies.py`:
```python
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
    }
    for name, model in expected.items():
        path = SCHEMA_DIR / f"{name}.schema.json"
        assert path.is_file(), f"missing schema {path}"
        assert json.loads(path.read_text(encoding="utf-8")) == model.model_json_schema()
```

- [ ] **Step 2: 运行测试确认失败**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run pytest tests/unit/test_models_and_policies.py -v
```
Expected: FAIL（`lr_style_companion.domain` 不存在）。

- [ ] **Step 3: 实现枚举、错误、模型与规则**

Create `services/companion/src/lr_style_companion/domain/__init__.py` (empty).

Create `services/companion/src/lr_style_companion/domain/enums.py`:
```python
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
```

Create `services/companion/src/lr_style_companion/domain/errors.py`:
```python
from typing import Any

from .enums import ErrorCode


class ServiceError(Exception):
    def __init__(self, code: ErrorCode, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code.value,
                "message": self.message,
                "details": self.details,
            }
        }


class DomainValidationError(ServiceError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(ErrorCode.VALIDATION_FAILED, message, details)


class NotFoundError(ServiceError):
    def __init__(self, message: str) -> None:
        super().__init__(ErrorCode.NOT_FOUND, message)


class InvalidStateError(ServiceError):
    def __init__(self, message: str) -> None:
        super().__init__(ErrorCode.INVALID_STATE, message)
```

Create `services/companion/src/lr_style_companion/domain/models.py`:
```python
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .enums import (
    ActionSource,
    ErrorCode,
    MasterStatus,
    ParameterClass,
    PlanStatus,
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
    reference_image_sha256: str | None = None
    constraints: list[str] = Field(default_factory=list)
    source: Literal["user", "lr"] = "user"


class StyleTarget(ContractModel):
    target_id: str
    created_at: datetime
    theme_description: str | None = None
    reference_image_path: str | None = None
    reference_image_sha256: str | None = None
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
    current_master_ref: MasterRef | None = None
    develop_states: dict[str, DevelopStateSnapshot] = Field(default_factory=dict)


class CreateSessionRequest(ContractModel):
    name: str | None = None


class AddPhotosRequest(ContractModel):
    photos: list[PhotoRef] = Field(min_length=1)
```

Create `services/companion/src/lr_style_companion/domain/policies.py`:
```python
import hashlib
import json
from typing import Any

from .enums import ActionSource, ParameterClass
from .models import AdjustmentAction, FieldRule, ParameterPolicy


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
```

- [ ] **Step 4: 编写共享 Schema 导出脚本并生成文件**

Create `scripts/export_schemas.py`:
```python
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
```

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run python ../../scripts/export_schemas.py
```

- [ ] **Step 5: 运行测试确认通过**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run pytest tests/unit/test_models_and_policies.py -v
```
Expected: 全部 passed；`shared/schemas/v1/` 下出现 12 个 `.schema.json` 文件。

- [ ] **Step 6: 提交**

```bash
git add services/companion/src/lr_style_companion/domain services/companion/tests/unit/test_models_and_policies.py shared/schemas scripts/export_schemas.py
git commit -m "feat: define versioned domain contracts and rule policies"
```

---

### Task 3: 文件存储、会话生命周期与基础 API

**Files:**
- Create: `services/companion/src/lr_style_companion/domain/state_machines.py`
- Create: `services/companion/src/lr_style_companion/ports/__init__.py`
- Create: `services/companion/src/lr_style_companion/ports/repositories.py`
- Create: `services/companion/src/lr_style_companion/adapters/__init__.py`
- Create: `services/companion/src/lr_style_companion/adapters/storage/__init__.py`
- Create: `services/companion/src/lr_style_companion/adapters/storage/filesystem.py`
- Create: `services/companion/src/lr_style_companion/application/__init__.py`
- Create: `services/companion/src/lr_style_companion/application/sessions.py`
- Create: `services/companion/src/lr_style_companion/api/deps.py`
- Create: `services/companion/src/lr_style_companion/api/sessions.py`
- Create: `services/companion/tests/support.py`
- Modify: `services/companion/src/lr_style_companion/app.py`
- Test: `services/companion/tests/unit/test_sessions_api.py`

**Interfaces:**
- Consumes: Task 2 的模型、枚举、错误、`compute_settings_fingerprint`。
- Produces: `FilesystemSessionStore` 实现 `SessionRepository` 全部方法；`SessionService.create_session(name) / get_session(id) / add_photos(id, photos) / start_sampling(id) / set_target(id, payload) / update_develop_state(id, snapshot)`；`ensure_session_transition(current, target)`；`GET /v1/sessions/{id}`、`POST /v1/sessions`、`POST /v1/sessions/{id}/photos`、`POST /v1/sessions/{id}/sampling`、`POST /v1/sessions/{id}/target`、`PUT /v1/sessions/{id}/photos/{photo_key}/develop-state`。

- [ ] **Step 1: 写失败测试与测试辅助**

Create `services/companion/tests/support.py`:
```python
from typing import Any

from lr_style_companion.domain.policies import compute_settings_fingerprint


def make_photo(photo_key: str, group_order: int) -> dict[str, Any]:
    return {
        "photo_key": photo_key,
        "lr_uuid": f"uuid-{photo_key}",
        "copy_name": None,
        "file_name": f"{photo_key}.CR3",
        "capture_time": "2026-12-18T10:00:00+00:00",
        "group_order": group_order,
        "original_path": f"/photos/{photo_key}.CR3",
    }


def make_snapshot(photo_key: str, fields: dict[str, Any]) -> dict[str, Any]:
    return {
        "photo_key": photo_key,
        "lr_version": "14.3",
        "captured_at": "2026-12-18T10:05:00+00:00",
        "raw_settings": fields,
        "normalized_fields": fields,
        "unknown_fields": [],
        "settings_fingerprint": compute_settings_fingerprint(fields),
    }
```

Create `services/companion/tests/unit/test_sessions_api.py`:
```python
from tests.support import make_photo, make_snapshot


def test_endpoints_require_bearer_token(client):
    assert client.post("/v1/sessions", json={}).status_code == 401
    wrong = client.post("/v1/sessions", json={}, headers={"Authorization": "Bearer wrong-token"})
    assert wrong.status_code == 401


def test_session_lifecycle_persists_session_and_target(client, auth_headers, settings):
    response = client.post("/v1/sessions", json={"name": "shoot"}, headers=auth_headers)
    assert response.status_code == 201, response.text
    session = response.json()
    session_id = session["session_id"]
    assert session["state"] == "draft"
    session_file = settings.workspace_dir / "sessions" / session_id / "session.json"
    assert session_file.is_file()

    response = client.post(
        f"/v1/sessions/{session_id}/photos",
        json={"photos": [make_photo("p1", 0), make_photo("p2", 1)]},
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    assert [p["photo_key"] for p in response.json()["photos"]] == ["p1", "p2"]

    duplicate = client.post(
        f"/v1/sessions/{session_id}/photos",
        json={"photos": [make_photo("p1", 2)]},
        headers=auth_headers,
    )
    assert duplicate.status_code == 422
    assert duplicate.json()["error"]["code"] == "validation_failed"

    response = client.post(f"/v1/sessions/{session_id}/sampling", headers=auth_headers)
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "sampling"

    empty_target = client.post(
        f"/v1/sessions/{session_id}/target",
        json={"constraints": []},
        headers=auth_headers,
    )
    assert empty_target.status_code == 422

    response = client.post(
        f"/v1/sessions/{session_id}/target",
        json={"theme_description": "warm natural portrait", "constraints": ["natural skin"]},
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    target = response.json()
    assert target["target_id"]
    assert target["theme_description"] == "warm natural portrait"
    assert (settings.workspace_dir / "sessions" / session_id / "target.json").is_file()

    snapshot = make_snapshot("p1", {"Exposure2012": 0.3, "Contrast2012": 5})
    response = client.put(
        f"/v1/sessions/{session_id}/photos/p1/develop-state",
        json=snapshot,
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["develop_states"]["p1"]["settings_fingerprint"] == snapshot["settings_fingerprint"]

    bad_snapshot = dict(snapshot, settings_fingerprint="0" * 64)
    response = client.put(
        f"/v1/sessions/{session_id}/photos/p1/develop-state",
        json=bad_snapshot,
        headers=auth_headers,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"
```

- [ ] **Step 2: 运行测试确认失败**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run pytest tests/unit/test_sessions_api.py -v
```
Expected: FAIL（路由与依赖尚不存在）。

- [ ] **Step 3: 实现存储、会话用例与 API**

Create `services/companion/src/lr_style_companion/domain/state_machines.py`:
```python
from .enums import SessionState
from .errors import InvalidStateError

_SESSION_TRANSITIONS: dict[SessionState, set[SessionState]] = {
    SessionState.DRAFT: {SessionState.SAMPLING},
    SessionState.SAMPLING: {SessionState.MASTER_CONFIRMED},
    SessionState.MASTER_CONFIRMED: {SessionState.BATCH_PLANNED},
    SessionState.BATCH_PLANNED: {SessionState.APPLYING},
    SessionState.APPLYING: {SessionState.REVIEW},
    SessionState.REVIEW: {SessionState.EXPORTED},
    SessionState.EXPORTED: set(),
}


def ensure_session_transition(current: SessionState, target: SessionState) -> None:
    if current == target:
        return
    if target not in _SESSION_TRANSITIONS.get(current, set()):
        raise InvalidStateError(f"invalid session transition: {current.value} -> {target.value}")
```

Create `services/companion/src/lr_style_companion/ports/__init__.py` (empty).

Create `services/companion/src/lr_style_companion/ports/repositories.py`:
```python
from typing import Protocol

from ..domain.models import (
    AdjustmentPlan,
    ApplyReceipt,
    HandoffManifest,
    HistogramRecord,
    ReviewReport,
    SessionRecord,
    StyleMasterRecord,
    StyleTarget,
)


class SessionRepository(Protocol):
    def save_session(self, session: SessionRecord) -> None: ...

    def get_session(self, session_id: str) -> SessionRecord: ...

    def save_target(self, session_id: str, target: StyleTarget) -> None: ...

    def load_target(self, session_id: str) -> StyleTarget | None: ...

    def save_master(self, master: StyleMasterRecord) -> None: ...

    def load_master(self, session_id: str, master_id: str, revision: int) -> StyleMasterRecord: ...

    def next_master_revision(self, session_id: str, master_id: str) -> int: ...

    def save_histogram(self, session_id: str, record: HistogramRecord, image_bytes: bytes) -> None: ...

    def load_histogram(self, session_id: str, preview_id: str) -> HistogramRecord: ...

    def save_plan(self, plan: AdjustmentPlan) -> None: ...

    def load_plan(self, session_id: str, plan_id: str) -> AdjustmentPlan: ...

    def list_plans(self, session_id: str) -> list[AdjustmentPlan]: ...

    def save_receipt(self, receipt: ApplyReceipt) -> None: ...

    def list_receipts(self, session_id: str, plan_id: str | None = None) -> list[ApplyReceipt]: ...

    def save_review(self, report: ReviewReport) -> None: ...

    def load_review(self, session_id: str, review_id: str) -> ReviewReport: ...

    def save_handoff(self, manifest: HandoffManifest) -> None: ...

    def load_handoff(self, session_id: str, handoff_id: str) -> HandoffManifest: ...
```

Create `services/companion/src/lr_style_companion/adapters/__init__.py` and `services/companion/src/lr_style_companion/adapters/storage/__init__.py` (both empty).

Create `services/companion/src/lr_style_companion/adapters/storage/filesystem.py`:
```python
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
```

Create `services/companion/src/lr_style_companion/application/__init__.py` (empty).

Create `services/companion/src/lr_style_companion/application/sessions.py`:
```python
from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

from pydantic import ValidationError as PydanticValidationError

from ..domain.enums import SessionState
from ..domain.errors import DomainValidationError, InvalidStateError, NotFoundError
from ..domain.models import (
    DevelopStateSnapshot,
    PhotoRef,
    SessionRecord,
    StyleTarget,
    StyleTargetInput,
)
from ..domain.policies import compute_settings_fingerprint
from ..domain.state_machines import ensure_session_transition
from ..ports.repositories import SessionRepository


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SessionService:
    def __init__(self, store: SessionRepository, clock: Callable[[], datetime] | None = None) -> None:
        self.store = store
        self.clock = clock or _utcnow

    def create_session(self, name: str | None = None) -> SessionRecord:
        now = self.clock()
        session = SessionRecord(
            session_id=uuid4().hex,
            name=name,
            state=SessionState.DRAFT,
            created_at=now,
            updated_at=now,
        )
        self.store.save_session(session)
        return session

    def get_session(self, session_id: str) -> SessionRecord:
        return self.store.get_session(session_id)

    def add_photos(self, session_id: str, photos: list[PhotoRef]) -> SessionRecord:
        session = self.store.get_session(session_id)
        if session.state not in (SessionState.DRAFT, SessionState.SAMPLING):
            raise InvalidStateError("photos can only be added before master confirmation")
        seen_keys = {p.photo_key for p in session.photos}
        seen_orders = {p.group_order for p in session.photos}
        for photo in photos:
            if photo.photo_key in seen_keys:
                raise DomainValidationError(f"duplicate photo_key: {photo.photo_key}")
            if photo.group_order in seen_orders:
                raise DomainValidationError(f"duplicate group_order: {photo.group_order}")
            seen_keys.add(photo.photo_key)
            seen_orders.add(photo.group_order)
        session.photos.extend(photos)
        session.updated_at = self.clock()
        self.store.save_session(session)
        return session

    def start_sampling(self, session_id: str) -> SessionRecord:
        session = self.store.get_session(session_id)
        ensure_session_transition(session.state, SessionState.SAMPLING)
        if session.state != SessionState.SAMPLING:
            session.state = SessionState.SAMPLING
            session.updated_at = self.clock()
            self.store.save_session(session)
        return session

    def set_target(self, session_id: str, payload: StyleTargetInput) -> StyleTarget:
        session = self.store.get_session(session_id)
        if session.state not in (SessionState.DRAFT, SessionState.SAMPLING):
            raise InvalidStateError("style target can only be set before master confirmation")
        now = self.clock()
        try:
            target = StyleTarget(
                target_id=uuid4().hex,
                created_at=now,
                theme_description=payload.theme_description,
                reference_image_path=payload.reference_image_path,
                reference_image_sha256=payload.reference_image_sha256,
                constraints=payload.constraints,
                source=payload.source,
            )
        except PydanticValidationError as exc:
            raise DomainValidationError(str(exc)) from exc
        self.store.save_target(session_id, target)
        session.updated_at = now
        self.store.save_session(session)
        return target

    def update_develop_state(self, session_id: str, snapshot: DevelopStateSnapshot) -> SessionRecord:
        session = self.store.get_session(session_id)
        if snapshot.photo_key not in {p.photo_key for p in session.photos}:
            raise NotFoundError(f"photo {snapshot.photo_key} not in session {session_id}")
        expected = compute_settings_fingerprint(snapshot.normalized_fields)
        if expected != snapshot.settings_fingerprint:
            raise DomainValidationError("settings_fingerprint does not match normalized_fields")
        session.develop_states[snapshot.photo_key] = snapshot
        session.updated_at = self.clock()
        self.store.save_session(session)
        return session
```

Create `services/companion/src/lr_style_companion/api/deps.py`:
```python
import secrets

from fastapi import Header, HTTPException, Request, status


def require_token(request: Request, authorization: str | None = Header(default=None)) -> None:
    settings = request.app.state.settings
    expected = f"Bearer {settings.token}"
    if authorization is None or not secrets.compare_digest(authorization, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "unauthorized", "message": "missing or invalid bearer token"},
        )
```

Create `services/companion/src/lr_style_companion/api/sessions.py`:
```python
from fastapi import APIRouter, Depends, Request

from ..domain.errors import DomainValidationError
from ..domain.models import (
    AddPhotosRequest,
    CreateSessionRequest,
    DevelopStateSnapshot,
    SessionRecord,
    StyleTarget,
    StyleTargetInput,
)
from .deps import require_token

router = APIRouter(prefix="/v1/sessions", tags=["sessions"], dependencies=[Depends(require_token)])


@router.post("", response_model=SessionRecord, status_code=201)
def create_session(payload: CreateSessionRequest, request: Request) -> SessionRecord:
    return request.app.state.session_service.create_session(payload.name)


@router.get("/{session_id}", response_model=SessionRecord)
def get_session(session_id: str, request: Request) -> SessionRecord:
    return request.app.state.session_service.get_session(session_id)


@router.post("/{session_id}/photos", response_model=SessionRecord)
def add_photos(session_id: str, payload: AddPhotosRequest, request: Request) -> SessionRecord:
    return request.app.state.session_service.add_photos(session_id, payload.photos)


@router.post("/{session_id}/sampling", response_model=SessionRecord)
def start_sampling(session_id: str, request: Request) -> SessionRecord:
    return request.app.state.session_service.start_sampling(session_id)


@router.post("/{session_id}/target", response_model=StyleTarget, status_code=201)
def set_target(session_id: str, payload: StyleTargetInput, request: Request) -> StyleTarget:
    return request.app.state.session_service.set_target(session_id, payload)


@router.put("/{session_id}/photos/{photo_key}/develop-state", response_model=SessionRecord)
def update_develop_state(
    session_id: str,
    photo_key: str,
    payload: DevelopStateSnapshot,
    request: Request,
) -> SessionRecord:
    if payload.photo_key != photo_key:
        raise DomainValidationError("path photo_key must match snapshot.photo_key")
    return request.app.state.session_service.update_develop_state(session_id, payload)
```

Modify `services/companion/src/lr_style_companion/app.py` to:
```python
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .adapters.storage.filesystem import FilesystemSessionStore
from .api import health, sessions
from .application.sessions import SessionService
from .config import Settings
from .domain.enums import ErrorCode
from .domain.errors import ServiceError

_ERROR_STATUS: dict[ErrorCode, int] = {
    ErrorCode.VALIDATION_FAILED: 422,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.INVALID_STATE: 409,
    ErrorCode.PREVIEW_STALE: 409,
    ErrorCode.PHOTO_UNRESOLVED: 404,
    ErrorCode.PHOTO_OFFLINE: 409,
}


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="LR Style Companion", version=settings.service_version)
    app.state.settings = settings
    store = FilesystemSessionStore(settings.workspace_dir)
    app.state.store = store
    app.state.session_service = SessionService(store)

    @app.exception_handler(ServiceError)
    async def handle_service_error(request: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(status_code=_ERROR_STATUS.get(exc.code, 400), content=exc.to_dict())

    app.include_router(health.router)
    app.include_router(sessions.router)
    return app
```

- [ ] **Step 4: 运行测试确认通过**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run pytest tests/unit/test_sessions_api.py tests/unit/test_health.py -v
```
Expected: 全部 passed。

- [ ] **Step 5: 提交**

```bash
git add services/companion/src services/companion/tests
git commit -m "feat: add filesystem session store and session lifecycle API"
```

---

### Task 4: 预览色阶分析与 Style Master 确认

**Files:**
- Create: `services/companion/src/lr_style_companion/ports/histogram.py`
- Create: `services/companion/src/lr_style_companion/adapters/imaging/__init__.py`
- Create: `services/companion/src/lr_style_companion/adapters/imaging/histogram.py`
- Create: `services/companion/src/lr_style_companion/application/analysis.py`
- Create: `services/companion/src/lr_style_companion/application/master.py`
- Create: `services/companion/src/lr_style_companion/api/analysis.py`
- Modify: `services/companion/src/lr_style_companion/api/sessions.py`
- Modify: `services/companion/src/lr_style_companion/app.py`
- Modify: `services/companion/tests/support.py`
- Test: `services/companion/tests/unit/test_analysis_and_master.py`

**Interfaces:**
- Consumes: `SessionRepository`、`SessionService`、模型 `HistogramRecord`、`HistogramSpec`。
- Produces: `HistogramAnalyzer.analyze(image_bytes, *, preview_id, photo_key, settings_fingerprint, spec=None) -> AnalyzedImage`；`PreviewService.analyze(session_id, photo_key, settings_fingerprint, image_bytes) -> HistogramRecord`；`MasterService.confirm(session_id, request) -> StyleMasterRecord`；`POST /v1/sessions/{id}/previews`（multipart 字段 `photo_key`、`settings_fingerprint`、`file`）；`GET /v1/sessions/{id}/histograms/{preview_id}`；`POST /v1/sessions/{id}/masters/confirm`。

- [ ] **Step 1: 写失败测试并扩展测试辅助**

Append to `services/companion/tests/support.py`:
```python
import io
from PIL import Image


def make_jpeg(color: tuple[int, int, int], size: tuple[int, int] = (16, 16)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="JPEG", quality=95)
    return buffer.getvalue()


def policy_payload() -> dict[str, Any]:
    return {
        "rules": [
            {"field": "Exposure2012", "classification": "adaptive", "value_type": "number", "minimum": -5.0, "maximum": 5.0},
            {"field": "Contrast2012", "classification": "shared", "value_type": "int", "minimum": -100, "maximum": 100},
            {"field": "Saturation", "classification": "shared", "value_type": "int", "minimum": -100, "maximum": 100},
            {"field": "MaskGroupBasedCorrections", "classification": "forbidden", "value_type": "string"},
        ]
    }


def upload_preview(client, headers, session_id, photo_key, fingerprint, color) -> dict[str, Any]:
    response = client.post(
        f"/v1/sessions/{session_id}/previews",
        headers=headers,
        data={"photo_key": photo_key, "settings_fingerprint": fingerprint},
        files={"file": ("preview.jpg", make_jpeg(color), "image/jpeg")},
    )
    assert response.status_code == 201, response.text
    return response.json()


def setup_confirmed_session(client, headers, *, extra_photos: int = 0) -> dict[str, Any]:
    response = client.post("/v1/sessions", json={"name": "test"}, headers=headers)
    assert response.status_code == 201, response.text
    session_id = response.json()["session_id"]
    photos = [make_photo("p1", 0), make_photo("p2", 1)]
    photos.extend(make_photo(f"p{i}", i) for i in range(3, 3 + extra_photos))
    response = client.post(f"/v1/sessions/{session_id}/photos", json={"photos": photos}, headers=headers)
    assert response.status_code == 200, response.text
    assert client.post(f"/v1/sessions/{session_id}/sampling", headers=headers).status_code == 200
    response = client.post(
        f"/v1/sessions/{session_id}/target",
        json={"theme_description": "warm natural portrait", "constraints": ["natural skin"]},
        headers=headers,
    )
    assert response.status_code == 201, response.text

    before_fields = {"Exposure2012": 0.2, "Contrast2012": 0}
    after_fields = {"Exposure2012": 0.6, "Contrast2012": 12}
    before_snapshot = make_snapshot("p1", before_fields)
    after_snapshot = make_snapshot("p1", after_fields)
    response = client.put(f"/v1/sessions/{session_id}/photos/p1/develop-state", json=before_snapshot, headers=headers)
    assert response.status_code == 200, response.text
    before = upload_preview(client, headers, session_id, "p1", before_snapshot["settings_fingerprint"], (40, 40, 40))
    response = client.put(f"/v1/sessions/{session_id}/photos/p1/develop-state", json=after_snapshot, headers=headers)
    assert response.status_code == 200, response.text
    after = upload_preview(client, headers, session_id, "p1", after_snapshot["settings_fingerprint"], (180, 180, 180))

    others: dict[str, dict[str, str]] = {}
    for index, key in enumerate(["p2"] + [f"p{i}" for i in range(3, 3 + extra_photos)]):
        fields = {"Exposure2012": 0.2 + 0.1 * index, "Contrast2012": 0}
        snapshot = make_snapshot(key, fields)
        response = client.put(f"/v1/sessions/{session_id}/photos/{key}/develop-state", json=snapshot, headers=headers)
        assert response.status_code == 200, response.text
        preview = upload_preview(client, headers, session_id, key, snapshot["settings_fingerprint"], (160, 160, 160))
        others[key] = {"fingerprint": snapshot["settings_fingerprint"], "preview_id": preview["preview"]["preview_id"]}

    response = client.post(
        f"/v1/sessions/{session_id}/masters/confirm",
        headers=headers,
        json={
            "photo_key": "p1",
            "before_preview_id": before["preview"]["preview_id"],
            "after_preview_id": after["preview"]["preview_id"],
            "parameter_policy": policy_payload(),
            "confirmed_by": "tester",
            "agent_info": {"provider": "manual", "version": "test"},
        },
    )
    assert response.status_code == 201, response.text
    return {
        "session_id": session_id,
        "master": response.json(),
        "before_preview_id": before["preview"]["preview_id"],
        "after_preview_id": after["preview"]["preview_id"],
        "before_fingerprint": before_snapshot["settings_fingerprint"],
        "after_fingerprint": after_snapshot["settings_fingerprint"],
        "after_histogram": after["histogram"],
        "others": others,
    }
```

Create `services/companion/tests/unit/test_analysis_and_master.py`:
```python
from tests.support import make_jpeg, make_photo, make_snapshot, setup_confirmed_session


def _create_preview_session(client, headers):
    session = client.post("/v1/sessions", json={"name": "preview"}, headers=headers).json()
    session_id = session["session_id"]
    response = client.post(
        f"/v1/sessions/{session_id}/photos",
        json={"photos": [make_photo("p1", 0)]},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    snapshot = make_snapshot("p1", {"Exposure2012": 0.0})
    response = client.put(
        f"/v1/sessions/{session_id}/photos/p1/develop-state",
        json=snapshot,
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return session_id, snapshot


def test_preview_analysis_is_deterministic_and_persisted(client, auth_headers, settings):
    session_id, snapshot = _create_preview_session(client, auth_headers)
    fingerprint = snapshot["settings_fingerprint"]
    image_bytes = make_jpeg((128, 128, 128))
    responses = []
    for _ in range(2):
        response = client.post(
            f"/v1/sessions/{session_id}/previews",
            headers=auth_headers,
            data={"photo_key": "p1", "settings_fingerprint": fingerprint},
            files={"file": ("preview.jpg", image_bytes, "image/jpeg")},
        )
        assert response.status_code == 201, response.text
        responses.append(response.json())
    first, second = responses
    assert first["histogram"]["channels"] == second["histogram"]["channels"]
    assert first["histogram"]["metrics"] == second["histogram"]["metrics"]
    for values in first["histogram"]["channels"].values():
        assert len(values) == 64
        assert abs(sum(values) - 1.0) < 0.01
    preview_path = settings.workspace_dir / "sessions" / session_id / first["preview"]["relative_path"]
    assert preview_path.read_bytes() == image_bytes
    histogram_file = settings.workspace_dir / "sessions" / session_id / "histograms" / f"{first['preview']['preview_id']}.json"
    assert histogram_file.is_file()
    fetched = client.get(
        f"/v1/sessions/{session_id}/histograms/{first['preview']['preview_id']}",
        headers=auth_headers,
    )
    assert fetched.status_code == 200
    assert fetched.json()["preview"]["preview_id"] == first["preview"]["preview_id"]


def test_preview_rejects_non_image_and_unknown_photo(client, auth_headers):
    session_id, snapshot = _create_preview_session(client, auth_headers)
    response = client.post(
        f"/v1/sessions/{session_id}/previews",
        headers=auth_headers,
        data={"photo_key": "p1", "settings_fingerprint": snapshot["settings_fingerprint"]},
        files={"file": ("bad.jpg", b"not an image", "image/jpeg")},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"

    response = client.post(
        f"/v1/sessions/{session_id}/previews",
        headers=auth_headers,
        data={"photo_key": "p9", "settings_fingerprint": snapshot["settings_fingerprint"]},
        files={"file": ("preview.jpg", make_jpeg((10, 10, 10)), "image/jpeg")},
    )
    assert response.status_code == 404


def test_confirm_master_creates_immutable_revisions(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    master = ctx["master"]
    assert master["status"] == "confirmed"
    assert master["revision"] == 1
    assert master["after_histogram"]["preview_id"] == ctx["after_preview_id"]
    session = client.get(f"/v1/sessions/{ctx['session_id']}", headers=auth_headers).json()
    assert session["state"] == "master_confirmed"
    assert session["current_master_ref"] == {"master_id": master["master_id"], "revision": 1}

    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/masters/confirm",
        headers=auth_headers,
        json={
            "photo_key": "p1",
            "before_preview_id": ctx["before_preview_id"],
            "after_preview_id": ctx["after_preview_id"],
            "parameter_policy": master["parameter_policy"],
            "confirmed_by": "tester",
            "agent_info": {"provider": "manual", "version": "test"},
            "master_id": master["master_id"],
        },
    )
    assert response.status_code == 201, response.text
    second = response.json()
    assert second["revision"] == 2
    assert second["master_id"] == master["master_id"]
    assert second["confirmed_at"] is not None
    assert client.get(f"/v1/sessions/{ctx['session_id']}", headers=auth_headers).json()["current_master_ref"]["revision"] == 2
```

- [ ] **Step 2: 运行测试确认失败**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run pytest tests/unit/test_analysis_and_master.py -v
```
Expected: FAIL（preview/master 路由不存在）。

- [ ] **Step 3: 实现色阶适配器、预览服务与 Master 服务**

Create `services/companion/src/lr_style_companion/ports/histogram.py`:
```python
from dataclasses import dataclass
from typing import Protocol

from ..domain.models import Histogram, HistogramSpec


@dataclass(frozen=True)
class AnalyzedImage:
    histogram: Histogram
    width: int
    height: int
    mime: str
    color_space: str


class HistogramAnalyzer(Protocol):
    def analyze(
        self,
        image_bytes: bytes,
        *,
        preview_id: str,
        photo_key: str,
        settings_fingerprint: str,
        spec: HistogramSpec | None = None,
    ) -> AnalyzedImage: ...
```

Create `services/companion/src/lr_style_companion/adapters/imaging/__init__.py` (empty).

Create `services/companion/src/lr_style_companion/adapters/imaging/histogram.py`:
```python
import io

import numpy as np
from PIL import Image, UnidentifiedImageError

from ...domain.errors import DomainValidationError
from ...domain.models import Histogram, HistogramMetrics, HistogramSpec
from ...ports.histogram import AnalyzedImage

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float64)


def _normalized_histogram(values: np.ndarray, spec: HistogramSpec) -> list[float]:
    low, high = spec.value_range
    counts, _ = np.histogram(values, bins=spec.bins, range=(low, high))
    total = int(counts.sum())
    if total == 0:
        return [0.0] * spec.bins
    return [round(float(count) / total, 6) for count in counts]


class PillowHistogramAnalyzer:
    color_space = "srgb_assumed"

    def analyze(
        self,
        image_bytes: bytes,
        *,
        preview_id: str,
        photo_key: str,
        settings_fingerprint: str,
        spec: HistogramSpec | None = None,
    ) -> AnalyzedImage:
        histogram_spec = spec or HistogramSpec()
        try:
            with Image.open(io.BytesIO(image_bytes)) as image:
                if image.format not in ("JPEG", "MPO"):
                    raise DomainValidationError("preview must be a JPEG image")
                rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
        except UnidentifiedImageError as exc:
            raise DomainValidationError("preview is not a readable image") from exc

        height, width = rgb.shape[:2]
        red = rgb[:, :, 0].astype(np.float64)
        green = rgb[:, :, 1].astype(np.float64)
        blue = rgb[:, :, 2].astype(np.float64)
        luma = red * float(_LUMA_WEIGHTS[0]) + green * float(_LUMA_WEIGHTS[1]) + blue * float(_LUMA_WEIGHTS[2])
        channels = {
            "r": _normalized_histogram(red, histogram_spec),
            "g": _normalized_histogram(green, histogram_spec),
            "b": _normalized_histogram(blue, histogram_spec),
            "luma": _normalized_histogram(luma, histogram_spec),
        }
        metrics = HistogramMetrics(
            luma_mean=round(float(luma.mean()), 4),
            luma_std=round(float(luma.std()), 4),
            highlight_clip_fraction=round(float(np.mean(luma >= 250.0)), 6),
            shadow_clip_fraction=round(float(np.mean(luma <= 5.0)), 6),
        )
        histogram = Histogram(
            preview_id=preview_id,
            photo_key=photo_key,
            settings_fingerprint=settings_fingerprint,
            spec=histogram_spec,
            channels=channels,
            metrics=metrics,
        )
        return AnalyzedImage(
            histogram=histogram,
            width=width,
            height=height,
            mime="image/jpeg",
            color_space=self.color_space,
        )
```

Create `services/companion/src/lr_style_companion/application/analysis.py`:
```python
import hashlib
import re
from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

from ..domain.errors import DomainValidationError, NotFoundError
from ..domain.models import HistogramRecord, PreviewRef
from ..ports.histogram import HistogramAnalyzer
from ..ports.repositories import SessionRepository


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PreviewService:
    def __init__(
        self,
        store: SessionRepository,
        analyzer: HistogramAnalyzer,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.store = store
        self.analyzer = analyzer
        self.clock = clock or _utcnow

    def analyze(self, session_id: str, photo_key: str, settings_fingerprint: str, image_bytes: bytes) -> HistogramRecord:
        session = self.store.get_session(session_id)
        if photo_key not in {photo.photo_key for photo in session.photos}:
            raise NotFoundError(f"photo {photo_key} not in session {session_id}")
        if not re.fullmatch(r"[a-f0-9]{64}", settings_fingerprint):
            raise DomainValidationError("settings_fingerprint must be 64 lowercase hex characters")
        if not image_bytes:
            raise DomainValidationError("preview file is empty")
        preview_id = uuid4().hex
        analyzed = self.analyzer.analyze(
            image_bytes,
            preview_id=preview_id,
            photo_key=photo_key,
            settings_fingerprint=settings_fingerprint,
        )
        preview = PreviewRef(
            preview_id=preview_id,
            photo_key=photo_key,
            settings_fingerprint=settings_fingerprint,
            width=analyzed.width,
            height=analyzed.height,
            mime=analyzed.mime,
            byte_size=len(image_bytes),
            color_space=analyzed.color_space,
            sha256=hashlib.sha256(image_bytes).hexdigest(),
            relative_path=f"previews/{photo_key}/{settings_fingerprint}/{preview_id}.jpg",
            created_at=self.clock(),
        )
        record = HistogramRecord(preview=preview, histogram=analyzed.histogram)
        self.store.save_histogram(session_id, record, image_bytes)
        return record
```

Create `services/companion/src/lr_style_companion/application/master.py`:
```python
from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

from ..domain.enums import MasterStatus, SessionState
from ..domain.errors import DomainValidationError, InvalidStateError, NotFoundError
from ..domain.models import MasterRef, StyleMasterConfirmRequest, StyleMasterRecord
from ..domain.state_machines import ensure_session_transition
from ..ports.repositories import SessionRepository


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MasterService:
    def __init__(self, store: SessionRepository, clock: Callable[[], datetime] | None = None) -> None:
        self.store = store
        self.clock = clock or _utcnow

    def confirm(self, session_id: str, request: StyleMasterConfirmRequest) -> StyleMasterRecord:
        session = self.store.get_session(session_id)
        if session.state not in (SessionState.SAMPLING, SessionState.MASTER_CONFIRMED):
            raise InvalidStateError("master can only be confirmed during sampling")
        photo = next((p for p in session.photos if p.photo_key == request.photo_key), None)
        if photo is None:
            raise NotFoundError(f"photo {request.photo_key} not in session {session_id}")
        target = self.store.load_target(session_id)
        if target is None:
            raise InvalidStateError("style target must be set before confirming master")
        develop = session.develop_states.get(request.photo_key)
        if develop is None:
            raise InvalidStateError("develop state must be captured before confirming master")
        before = self.store.load_histogram(session_id, request.before_preview_id)
        after = self.store.load_histogram(session_id, request.after_preview_id)
        for label, record in (("before", before), ("after", after)):
            if record.preview.photo_key != request.photo_key:
                raise DomainValidationError(f"{label} preview does not belong to photo {request.photo_key}")
        if after.preview.settings_fingerprint != develop.settings_fingerprint:
            raise DomainValidationError("after preview settings_fingerprint must match confirmed develop state")

        master_id = request.master_id or uuid4().hex
        revision = 1 if request.master_id is None else self.store.next_master_revision(session_id, master_id)
        master = StyleMasterRecord(
            master_id=master_id,
            revision=revision,
            session_id=session_id,
            status=MasterStatus.CONFIRMED,
            photo_ref=photo,
            target=target,
            confirmed_develop=develop,
            before_preview=before.preview,
            after_preview=after.preview,
            before_histogram=before.histogram,
            after_histogram=after.histogram,
            parameter_policy=request.parameter_policy,
            agent_info=request.agent_info,
            confirmed_at=self.clock(),
            confirmed_by=request.confirmed_by,
        )
        self.store.save_master(master)
        ensure_session_transition(session.state, SessionState.MASTER_CONFIRMED)
        session.current_master_ref = MasterRef(master_id=master_id, revision=revision)
        session.state = SessionState.MASTER_CONFIRMED
        session.updated_at = master.confirmed_at
        self.store.save_session(session)
        return master
```

Create `services/companion/src/lr_style_companion/api/analysis.py`:
```python
from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

from ..domain.errors import DomainValidationError
from ..domain.models import HistogramRecord
from .deps import require_token

router = APIRouter(prefix="/v1/sessions", tags=["analysis"], dependencies=[Depends(require_token)])

_MAX_PREVIEW_BYTES = 20 * 1024 * 1024


@router.post("/{session_id}/previews", response_model=HistogramRecord, status_code=201)
def analyze_preview(
    session_id: str,
    request: Request,
    photo_key: str = Form(...),
    settings_fingerprint: str = Form(...),
    file: UploadFile = File(...),
) -> HistogramRecord:
    image_bytes = file.file.read(_MAX_PREVIEW_BYTES + 1)
    if len(image_bytes) > _MAX_PREVIEW_BYTES:
        raise DomainValidationError("preview file exceeds 20 MiB limit")
    return request.app.state.preview_service.analyze(session_id, photo_key, settings_fingerprint, image_bytes)


@router.get("/{session_id}/histograms/{preview_id}", response_model=HistogramRecord)
def get_histogram(session_id: str, preview_id: str, request: Request) -> HistogramRecord:
    return request.app.state.store.load_histogram(session_id, preview_id)
```

Modify `services/companion/src/lr_style_companion/api/sessions.py`: add imports and route:
```python
from ..domain.models import StyleMasterConfirmRequest, StyleMasterRecord
```
```python
@router.post("/{session_id}/masters/confirm", response_model=StyleMasterRecord, status_code=201)
def confirm_master(session_id: str, payload: StyleMasterConfirmRequest, request: Request) -> StyleMasterRecord:
    return request.app.state.master_service.confirm(session_id, payload)
```

Modify `services/companion/src/lr_style_companion/app.py`: add imports:
```python
from .adapters.imaging.histogram import PillowHistogramAnalyzer
from .api import analysis, health, sessions
from .application.analysis import PreviewService
from .application.master import MasterService
```
In `create_app` after `app.state.session_service = SessionService(store)`:
```python
    app.state.master_service = MasterService(store)
    app.state.preview_service = PreviewService(store, PillowHistogramAnalyzer())
```
And include router:
```python
    app.include_router(analysis.router)
```

- [ ] **Step 4: 运行测试确认通过**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run pytest tests/unit/test_analysis_and_master.py tests/unit/test_sessions_api.py -v
```
Expected: 全部 passed。

- [ ] **Step 5: 提交**

```bash
git add services/companion
git commit -m "feat: add preview histogram analysis and immutable style master confirmation"
```

---

### Task 5: 调整计划校验与确认

**Files:**
- Create: `services/companion/src/lr_style_companion/application/planning.py`
- Create: `services/companion/src/lr_style_companion/api/plans.py`
- Modify: `services/companion/src/lr_style_companion/app.py`
- Modify: `services/companion/tests/support.py`
- Test: `services/companion/tests/unit/test_plan_validation.py`

**Interfaces:**
- Consumes: `validate_actions`、`ensure_session_transition`、已确认 Master 与 session `develop_states`。
- Produces: `PlanService.validate_and_create(session_id, draft) -> AdjustmentPlan`；`PlanService.confirm(session_id, plan_id) -> AdjustmentPlan`；`POST /v1/sessions/{id}/plans/validate`、`POST /v1/sessions/{id}/plans/{plan_id}/confirm`、`GET /v1/sessions/{id}/plans/{plan_id}`；测试辅助 `plan_draft(ctx, items=None)` 与 `create_confirmed_plan(client, headers, ctx, items=None)`。

- [ ] **Step 1: 写失败测试并扩展测试辅助**

Append to `services/companion/tests/support.py`:
```python
def plan_draft(ctx, items=None) -> dict[str, Any]:
    if items is None:
        items = [
            {
                "photo_key": key,
                "baseline_fingerprint": info["fingerprint"],
                "actions": [
                    {"field": "Exposure2012", "value": 0.5, "source": "adaptive", "reason": "match master exposure"},
                    {"field": "Contrast2012", "value": 12, "source": "shared", "reason": "master style"},
                ],
            }
            for key, info in ctx["others"].items()
        ]
    return {
        "master_id": ctx["master"]["master_id"],
        "master_revision": ctx["master"]["revision"],
        "excluded_fields": ["MaskGroupBasedCorrections"],
        "items": items,
    }


def create_confirmed_plan(client, headers, ctx, items=None) -> dict[str, Any]:
    draft = plan_draft(ctx, items)
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/plans/validate",
        json=draft,
        headers=headers,
    )
    assert response.status_code == 201, response.text
    plan = response.json()
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/plans/{plan['plan_id']}/confirm",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()
```

Create `services/companion/tests/unit/test_plan_validation.py`:
```python
import copy

from tests.support import create_confirmed_plan, plan_draft, setup_confirmed_session


def _validate(client, headers, ctx, draft):
    return client.post(
        f"/v1/sessions/{ctx['session_id']}/plans/validate",
        json=draft,
        headers=headers,
    )


def test_validate_and_confirm_plan(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    draft = plan_draft(ctx)
    response = _validate(client, auth_headers, ctx, draft)
    assert response.status_code == 201, response.text
    plan = response.json()
    assert plan["status"] == "validated"
    assert plan["master_ref"] == {"master_id": ctx["master"]["master_id"], "revision": 1}
    assert len(plan["items"]) == 1
    item = plan["items"][0]
    assert item["photo_ref"]["photo_key"] == "p2"
    assert item["baseline_fingerprint"] == ctx["others"]["p2"]["fingerprint"]
    assert [action["field"] for action in item["actions"]] == ["Exposure2012", "Contrast2012"]

    session = client.get(f"/v1/sessions/{ctx['session_id']}", headers=auth_headers).json()
    assert session["state"] == "batch_planned"

    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/plans/{plan['plan_id']}/confirm",
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "confirmed"

    fetched = client.get(
        f"/v1/sessions/{ctx['session_id']}/plans/{plan['plan_id']}",
        headers=auth_headers,
    )
    assert fetched.status_code == 200
    assert fetched.json()["status"] == "confirmed"


def test_plan_rejects_wrong_source_range_and_baseline(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)

    wrong_source = copy.deepcopy(plan_draft(ctx))
    wrong_source["items"][0]["actions"][0]["source"] = "shared"
    response = _validate(client, auth_headers, ctx, wrong_source)
    assert response.status_code == 422
    errors = response.json()["error"]["details"]["errors"]
    assert any("cannot use shared source" in message for message in errors)

    out_of_range = copy.deepcopy(plan_draft(ctx))
    out_of_range["items"][0]["actions"][0]["value"] = 9.0
    response = _validate(client, auth_headers, ctx, out_of_range)
    assert response.status_code == 422
    errors = response.json()["error"]["details"]["errors"]
    assert any("above maximum" in message for message in errors)

    wrong_baseline = copy.deepcopy(plan_draft(ctx))
    wrong_baseline["items"][0]["baseline_fingerprint"] = "0" * 64
    response = _validate(client, auth_headers, ctx, wrong_baseline)
    assert response.status_code == 422
    errors = response.json()["error"]["details"]["errors"]
    assert any("baseline fingerprint" in message for message in errors)


def test_plan_rejects_duplicate_photo_and_second_plan_after_batch_planned(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    duplicate_items = plan_draft(ctx)["items"] * 2
    draft = plan_draft(ctx, duplicate_items)
    response = _validate(client, auth_headers, ctx, draft)
    assert response.status_code == 422
    assert any("duplicate photo_key" in message for message in response.json()["error"]["details"]["errors"])

    create_confirmed_plan(client, auth_headers, ctx)
    response = _validate(client, auth_headers, ctx, plan_draft(ctx))
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_state"
```

- [ ] **Step 2: 运行测试确认失败**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run pytest tests/unit/test_plan_validation.py -v
```
Expected: FAIL（plans 路由不存在，404）。

- [ ] **Step 3: 实现计划服务与路由**

Create `services/companion/src/lr_style_companion/application/planning.py`:
```python
from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

from ..domain.enums import PlanStatus, SessionState
from ..domain.errors import DomainValidationError, InvalidStateError, NotFoundError
from ..domain.models import AdjustmentPlan, PlanDraft, PlanItem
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
```

Create `services/companion/src/lr_style_companion/api/plans.py`:
```python
from fastapi import APIRouter, Depends, Request

from ..domain.models import AdjustmentPlan, PlanDraft
from .deps import require_token

router = APIRouter(prefix="/v1/sessions", tags=["plans"], dependencies=[Depends(require_token)])


@router.post("/{session_id}/plans/validate", response_model=AdjustmentPlan, status_code=201)
def validate_plan(session_id: str, draft: PlanDraft, request: Request) -> AdjustmentPlan:
    return request.app.state.plan_service.validate_and_create(session_id, draft)


@router.post("/{session_id}/plans/{plan_id}/confirm", response_model=AdjustmentPlan)
def confirm_plan(session_id: str, plan_id: str, request: Request) -> AdjustmentPlan:
    return request.app.state.plan_service.confirm(session_id, plan_id)


@router.get("/{session_id}/plans/{plan_id}", response_model=AdjustmentPlan)
def get_plan(session_id: str, plan_id: str, request: Request) -> AdjustmentPlan:
    return request.app.state.store.load_plan(session_id, plan_id)
```

Modify `services/companion/src/lr_style_companion/app.py`: import `from .api import analysis, health, plans, sessions` and `from .application.planning import PlanService`; in `create_app` after `preview_service` add `app.state.plan_service = PlanService(store)`; include `app.include_router(plans.router)`.

- [ ] **Step 4: 运行测试确认通过**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run pytest tests/unit/test_plan_validation.py tests/unit/test_analysis_and_master.py -v
```
Expected: 全部 passed。

- [ ] **Step 5: 提交**

```bash
git add services/companion
git commit -m "feat: validate and confirm per-photo adjustment plans"
```

---

### Task 6: 执行回执、读回差异与计划状态

**Files:**
- Create: `services/companion/src/lr_style_companion/application/review.py`
- Modify: `services/companion/src/lr_style_companion/api/plans.py`
- Modify: `services/companion/src/lr_style_companion/app.py`
- Modify: `services/companion/tests/support.py`
- Test: `services/companion/tests/unit/test_receipts.py`

**Interfaces:**
- Consumes: `PlanService`、已确认计划、`SessionRepository.list_receipts`。
- Produces: `ReceiptService.record(session_id, plan_id, data) -> ApplyReceipt`；`POST /v1/sessions/{id}/plans/{plan_id}/receipts`、`GET /v1/sessions/{id}/plans/{plan_id}/receipts`；`latest_receipts(plan, receipts) -> dict[str, ApplyReceipt]`（Task 7/8 复用）。

- [ ] **Step 1: 写失败测试并扩展测试辅助**

Append to `services/companion/tests/support.py`:
```python
def receipt_payload(
    photo_key: str,
    requested_actions: list[dict[str, Any]],
    readback_actions: list[dict[str, Any]],
    *,
    status: str = "applied",
    restore_point: bool = True,
    error_code: str | None = None,
) -> dict[str, Any]:
    return {
        "photo_key": photo_key,
        "restore_point": (
            {"kind": "lr_snapshot", "ref": f"snap-{photo_key}", "before_values": {"Exposure2012": 0.2}}
            if restore_point
            else None
        ),
        "requested_actions": requested_actions,
        "readback_actions": readback_actions,
        "status": status,
        "error_code": error_code,
        "error_message": None,
        "adapter_path": "applyDevelopSettings",
        "started_at": "2026-12-18T10:10:00+00:00",
        "finished_at": "2026-12-18T10:10:01+00:00",
    }
```

Create `services/companion/tests/unit/test_receipts.py`:
```python
from tests.support import (
    create_confirmed_plan,
    receipt_payload,
    setup_confirmed_session,
)

REQUESTED = [
    {"field": "Exposure2012", "value": 0.5},
    {"field": "Contrast2012", "value": 12},
]


def test_verified_receipt_marks_plan_applied(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    plan = create_confirmed_plan(client, auth_headers, ctx)
    session_id = ctx["session_id"]
    response = client.post(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/receipts",
        json=receipt_payload("p2", REQUESTED, REQUESTED),
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    receipt = response.json()
    assert receipt["status"] == "verified"
    assert receipt["error_code"] is None
    assert len(receipt["diffs"]) == 2
    assert all(diff["matched"] for diff in receipt["diffs"])
    assert receipt["duration_ms"] == 1000
    assert receipt["photo_ref"]["photo_key"] == "p2"

    updated = client.get(f"/v1/sessions/{session_id}/plans/{plan['plan_id']}", headers=auth_headers).json()
    assert updated["status"] == "applied"
    session = client.get(f"/v1/sessions/{session_id}", headers=auth_headers).json()
    assert session["state"] == "applying"

    listed = client.get(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/receipts",
        headers=auth_headers,
    )
    assert listed.status_code == 200
    assert [item["receipt_id"] for item in listed.json()] == [receipt["receipt_id"]]


def test_readback_mismatch_is_failed_and_plan_partial_failed(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    plan = create_confirmed_plan(client, auth_headers, ctx)
    readback = [
        {"field": "Exposure2012", "value": 0.4},
        {"field": "Contrast2012", "value": 12},
    ]
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/plans/{plan['plan_id']}/receipts",
        json=receipt_payload("p2", REQUESTED, readback),
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    receipt = response.json()
    assert receipt["status"] == "failed"
    assert receipt["error_code"] == "readback_mismatch"
    assert receipt["diffs"][0]["matched"] is False
    assert receipt["diffs"][1]["matched"] is True
    plan_now = client.get(
        f"/v1/sessions/{ctx['session_id']}/plans/{plan['plan_id']}",
        headers=auth_headers,
    ).json()
    assert plan_now["status"] == "partial_failed"


def test_missing_restore_point_cannot_be_verified(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    plan = create_confirmed_plan(client, auth_headers, ctx)
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/plans/{plan['plan_id']}/receipts",
        json=receipt_payload("p2", REQUESTED, REQUESTED, restore_point=False),
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    receipt = response.json()
    assert receipt["status"] == "failed"
    assert receipt["error_code"] == "snapshot_unavailable"


def test_receipt_rejects_unconfirmed_plan(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    draft = client.post(
        f"/v1/sessions/{ctx['session_id']}/plans/validate",
        json={
            "master_id": ctx["master"]["master_id"],
            "master_revision": ctx["master"]["revision"],
            "excluded_fields": ["MaskGroupBasedCorrections"],
            "items": [
                {
                    "photo_key": "p2",
                    "baseline_fingerprint": ctx["others"]["p2"]["fingerprint"],
                    "actions": [
                        {"field": "Exposure2012", "value": 0.5, "source": "adaptive", "reason": "exposure"},
                        {"field": "Contrast2012", "value": 12, "source": "shared", "reason": "look"},
                    ],
                }
            ],
        },
        headers=auth_headers,
    )
    assert draft.status_code == 201
    plan = draft.json()
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/plans/{plan['plan_id']}/receipts",
        json=receipt_payload("p2", REQUESTED, REQUESTED),
        headers=auth_headers,
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_state"
```

- [ ] **Step 2: 运行测试确认失败**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run pytest tests/unit/test_receipts.py -v
```
Expected: FAIL（404 或 `application.review` 不存在）。

- [ ] **Step 3: 实现回执用例与路由**

Create `services/companion/src/lr_style_companion/application/review.py`（本任务先实现回执部分与 `latest_receipts`，Task 7 再追加 `ReviewService`）:
```python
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
```

Modify `services/companion/src/lr_style_companion/api/plans.py`: add imports:
```python
from ..domain.models import AdjustmentPlan, ApplyReceipt, PlanDraft, ReceiptInput
```
Add routes:
```python
@router.post("/{session_id}/plans/{plan_id}/receipts", response_model=ApplyReceipt, status_code=201)
def record_receipt(session_id: str, plan_id: str, payload: ReceiptInput, request: Request) -> ApplyReceipt:
    return request.app.state.receipt_service.record(session_id, plan_id, payload)


@router.get("/{session_id}/plans/{plan_id}/receipts", response_model=list[ApplyReceipt])
def list_receipts(session_id: str, plan_id: str, request: Request) -> list[ApplyReceipt]:
    return request.app.state.store.list_receipts(session_id, plan_id)
```

Modify `services/companion/src/lr_style_companion/app.py`: import `from .application.review import ReceiptService`; in `create_app` after `plan_service` add `app.state.receipt_service = ReceiptService(store)`.

- [ ] **Step 4: 运行测试确认通过**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run pytest tests/unit/test_receipts.py tests/unit/test_plan_validation.py -v
```
Expected: 全部 passed。

- [ ] **Step 5: 提交**

```bash
git add services/companion
git commit -m "feat: record apply receipts with readback mismatch and restore-point checks"
```

---

### Task 7: 参数与色阶基础复核

**Files:**
- Modify: `services/companion/src/lr_style_companion/application/review.py`
- Create: `services/companion/src/lr_style_companion/api/reviews.py`
- Modify: `services/companion/src/lr_style_companion/app.py`
- Modify: `services/companion/tests/support.py`
- Test: `services/companion/tests/unit/test_review.py`

**Interfaces:**
- Consumes: `latest_receipts`、`SessionRepository.load_histogram/list_receipts`、Master 的 `after_histogram`、`after_preview`。
- Produces: `ReviewService.evaluate(session_id, request) -> ReviewReport`；`POST /v1/sessions/{id}/reviews`；测试辅助 `apply_plan_and_upload_after_preview(client, headers, ctx, plan, color=(180,180,180)) -> dict`。

- [ ] **Step 1: 写失败测试并扩展测试辅助**

Append to `services/companion/tests/support.py`:
```python
def apply_plan_and_upload_after_preview(
    client,
    headers,
    ctx,
    plan,
    *,
    color: tuple[int, int, int] = (180, 180, 180),
) -> dict[str, Any]:
    session_id = ctx["session_id"]
    requested = [
        {"field": "Exposure2012", "value": 0.5},
        {"field": "Contrast2012", "value": 12},
    ]
    response = client.post(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/receipts",
        json=receipt_payload("p2", requested, requested),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    receipt_response = response
    snapshot = make_snapshot("p2", {"Exposure2012": 0.5, "Contrast2012": 12})
    response = client.put(
        f"/v1/sessions/{session_id}/photos/p2/develop-state",
        json=snapshot,
        headers=headers,
    )
    assert response.status_code == 200, response.text
    preview = upload_preview(client, headers, session_id, "p2", snapshot["settings_fingerprint"], color)
    return {
        "receipt": receipt_response.json(),
        "preview": preview,
        "snapshot": snapshot,
    }
```

Create `services/companion/tests/unit/test_review.py`:
```python
from tests.support import (
    apply_plan_and_upload_after_preview,
    create_confirmed_plan,
    make_snapshot,
    receipt_payload,
    setup_confirmed_session,
    upload_preview,
)

REQUESTED = [
    {"field": "Exposure2012", "value": 0.5},
    {"field": "Contrast2012", "value": 12},
]


def _review(client, headers, ctx, plan, photo_histograms, thresholds=None):
    body = {"plan_id": plan["plan_id"], "photo_histograms": photo_histograms}
    if thresholds is not None:
        body["thresholds"] = thresholds
    return client.post(
        f"/v1/sessions/{ctx['session_id']}/reviews",
        json=body,
        headers=headers,
    )


def test_review_passes_when_receipts_and_histogram_match_master(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    plan = create_confirmed_plan(client, auth_headers, ctx)
    applied = apply_plan_and_upload_after_preview(client, auth_headers, ctx, plan)
    preview_id = applied["preview"]["preview"]["preview_id"]
    response = _review(client, auth_headers, ctx, plan, {"p2": preview_id})
    assert response.status_code == 201, response.text
    report = response.json()
    assert report["status"] == "pass"
    assert report["photo_results"] == [{"photo_key": "p2", "status": "pass", "issues": []}]
    session = client.get(f"/v1/sessions/{ctx['session_id']}", headers=auth_headers).json()
    assert session["state"] == "review"


def test_review_flags_histogram_difference(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    plan = create_confirmed_plan(client, auth_headers, ctx)
    applied = apply_plan_and_upload_after_preview(client, auth_headers, ctx, plan, color=(30, 30, 30))
    preview_id = applied["preview"]["preview"]["preview_id"]
    response = _review(client, auth_headers, ctx, plan, {"p2": preview_id})
    assert response.status_code == 201, response.text
    report = response.json()
    assert report["status"] == "needs_review"
    result = report["photo_results"][0]
    assert result["status"] == "needs_review"
    codes = {issue["code"] for issue in result["issues"]}
    assert "histogram_luma_mean" in codes


def test_review_flags_missing_histogram_and_failed_receipt(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers)
    plan = create_confirmed_plan(client, auth_headers, ctx)
    applied = apply_plan_and_upload_after_preview(client, auth_headers, ctx, plan)
    response = _review(client, auth_headers, ctx, plan, {})
    assert response.status_code == 201, response.text
    report = response.json()
    assert report["status"] == "needs_review"
    assert {issue["code"] for issue in report["photo_results"][0]["issues"]} == {"histogram_missing"}

    ctx2 = setup_confirmed_session(client, auth_headers)
    plan2 = create_confirmed_plan(client, auth_headers, ctx2)
    failed = receipt_payload("p2", REQUESTED, REQUESTED, status="failed", error_code="apply_failed")
    response = client.post(
        f"/v1/sessions/{ctx2['session_id']}/plans/{plan2['plan_id']}/receipts",
        json=failed,
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    response = _review(client, auth_headers, ctx2, plan2, {"p2": ctx2["others"]["p2"]["preview_id"]})
    assert response.status_code == 201, response.text
    report = response.json()
    assert report["status"] == "fail"
    codes = {issue["code"] for issue in report["photo_results"][0]["issues"]}
    assert "receipt_not_verified" in codes


def test_review_flags_group_outlier(client, auth_headers):
    ctx = setup_confirmed_session(client, auth_headers, extra_photos=1)
    plan = create_confirmed_plan(client, auth_headers, ctx)
    preview_ids = {}
    for key, color in (("p2", (180, 180, 180)), ("p3", (30, 30, 30))):
        response = client.post(
            f"/v1/sessions/{ctx['session_id']}/plans/{plan['plan_id']}/receipts",
            json=receipt_payload(key, REQUESTED, REQUESTED),
            headers=auth_headers,
        )
        assert response.status_code == 201, response.text
        snapshot = make_snapshot(key, {"Exposure2012": 0.5, "Contrast2012": 12})
        response = client.put(
            f"/v1/sessions/{ctx['session_id']}/photos/{key}/develop-state",
            json=snapshot,
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        preview = upload_preview(client, auth_headers, ctx["session_id"], key, snapshot["settings_fingerprint"], color)
        preview_ids[key] = preview["preview"]["preview_id"]
    response = _review(client, auth_headers, ctx, plan, preview_ids)
    assert response.status_code == 201, response.text
    report = response.json()
    results = {result["photo_key"]: result for result in report["photo_results"]}
    assert results["p2"]["status"] == "pass"
    p3_codes = {issue["code"] for issue in results["p3"]["issues"]}
    assert "histogram_outlier" in p3_codes
    assert "histogram_luma_mean" in p3_codes
```

- [ ] **Step 2: 运行测试确认失败**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run pytest tests/unit/test_review.py -v
```
Expected: FAIL（reviews 路由不存在，404）。

- [ ] **Step 3: 追加 `ReviewService` 与路由**

Modify `services/companion/src/lr_style_companion/application/review.py`: add imports:
```python
import statistics

from ..domain.enums import ParameterClass, ReviewStatus
from ..domain.models import (
    PhotoReviewResult,
    ReviewIssue,
    ReviewRequest,
    ReviewReport,
)
from ..domain.policies import value_errors
```
Append class:
```python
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
```

Create `services/companion/src/lr_style_companion/api/reviews.py`:
```python
from fastapi import APIRouter, Depends, Request

from ..domain.models import ReviewReport, ReviewRequest
from .deps import require_token

router = APIRouter(prefix="/v1/sessions", tags=["reviews"], dependencies=[Depends(require_token)])


@router.post("/{session_id}/reviews", response_model=ReviewReport, status_code=201)
def create_review(session_id: str, payload: ReviewRequest, request: Request) -> ReviewReport:
    return request.app.state.review_service.evaluate(session_id, payload)


@router.get("/{session_id}/reviews/{review_id}", response_model=ReviewReport)
def get_review(session_id: str, review_id: str, request: Request) -> ReviewReport:
    return request.app.state.store.load_review(session_id, review_id)
```

Modify `services/companion/src/lr_style_companion/app.py`: import `reviews` and `ReviewService`; add `app.state.review_service = ReviewService(store)` after `receipt_service`; include `app.include_router(reviews.router)`.

- [ ] **Step 4: 运行测试确认通过**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run pytest tests/unit/test_review.py tests/unit/test_receipts.py -v
```
Expected: 全部 passed。

- [ ] **Step 5: 提交**

```bash
git add services/companion
git commit -m "feat: review parameter readbacks and histogram consistency against style master"
```

---

### Task 8: 精修交接清单（HandoffManifest）

**Files:**
- Create: `services/companion/src/lr_style_companion/application/handoff.py`
- Create: `services/companion/src/lr_style_companion/api/handoffs.py`
- Modify: `services/companion/src/lr_style_companion/app.py`
- Test: `services/companion/tests/unit/test_handoff.py`

**Interfaces:**
- Consumes: `latest_receipts`、`FilesystemSessionStore.load_master/load_target/load_review/load_histogram`、`Settings`。
- Produces: `HandoffService.build(session_id, request) -> HandoffManifest`；`POST /v1/sessions/{id}/handoffs`、`GET /v1/sessions/{id}/handoffs/{handoff_id}`。

- [ ] **Step 1: 写失败测试**

Create `services/companion/tests/unit/test_handoff.py`:
```python
from tests.support import (
    apply_plan_and_upload_after_preview,
    create_confirmed_plan,
    setup_confirmed_session,
)


def _prepare_export_ready(client, headers):
    ctx = setup_confirmed_session(client, headers)
    plan = create_confirmed_plan(client, headers, ctx)
    applied = apply_plan_and_upload_after_preview(client, headers, ctx, plan)
    preview_id = applied["preview"]["preview"]["preview_id"]
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/reviews",
        json={"plan_id": plan["plan_id"], "photo_histograms": {"p2": preview_id}},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    review = response.json()
    assert review["status"] == "pass"
    return ctx, plan, applied, preview_id, review


def _handoff_request(ctx, plan, preview_id, review, *, user_confirmed=True):
    return {
        "plan_id": plan["plan_id"],
        "review_id": review["review_id"],
        "exports": [
            {
                "photo_key": "p2",
                "exported_path": "E:/exports/group/p2.tif",
                "export_settings": {"format": "TIFF", "bit_depth": 16},
                "exported_at": "2026-12-18T10:20:00+00:00",
            }
        ],
        "photo_histograms": {"p2": preview_id},
        "plugin_version": "0.1.0",
        "user_confirmed": user_confirmed,
        "confirmed_by": "tester",
    }


def test_handoff_requires_explicit_user_confirmation(client, auth_headers):
    ctx, plan, applied, preview_id, review = _prepare_export_ready(client, auth_headers)
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/handoffs",
        json=_handoff_request(ctx, plan, preview_id, review, user_confirmed=False),
        headers=auth_headers,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"
    session = client.get(f"/v1/sessions/{ctx['session_id']}", headers=auth_headers).json()
    assert session["state"] == "review"


def test_handoff_manifest_contains_required_links(client, auth_headers, settings):
    ctx, plan, applied, preview_id, review = _prepare_export_ready(client, auth_headers)
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/handoffs",
        json=_handoff_request(ctx, plan, preview_id, review),
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    manifest = response.json()
    assert manifest["session_id"] == ctx["session_id"]
    assert manifest["plan_id"] == plan["plan_id"]
    assert manifest["review_id"] == review["review_id"]
    assert manifest["master_ref"] == {"master_id": ctx["master"]["master_id"], "revision": 1}
    assert manifest["target"]["target_id"] == ctx["master"]["target"]["target_id"]
    assert manifest["plugin_version"] == "0.1.0"
    assert manifest["service_version"] == "0.1.0"
    assert manifest["schema_version"] == "1.0"
    assert manifest["user_confirmed"] is True
    assert len(manifest["items"]) == 1
    item = manifest["items"][0]
    assert item["photo_ref"]["photo_key"] == "p2"
    assert item["export"]["exported_path"] == "E:/exports/group/p2.tif"
    assert item["after_histogram_preview_id"] == preview_id
    assert item["review_status"] == "pass"
    assert item["receipt_id"]
    assert item["final_develop"]["settings_fingerprint"] == applied["snapshot"]["settings_fingerprint"]

    manifest_path = settings.workspace_dir / "sessions" / ctx["session_id"] / "handoff" / manifest["handoff_id"] / "manifest.json"
    assert manifest_path.is_file()
    fetched = client.get(
        f"/v1/sessions/{ctx['session_id']}/handoffs/{manifest['handoff_id']}",
        headers=auth_headers,
    )
    assert fetched.status_code == 200
    assert fetched.json()["handoff_id"] == manifest["handoff_id"]
    session = client.get(f"/v1/sessions/{ctx['session_id']}", headers=auth_headers).json()
    assert session["state"] == "exported"
```

- [ ] **Step 2: 运行测试确认失败**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run pytest tests/unit/test_handoff.py -v
```
Expected: FAIL（handoffs 路由不存在，404）。

- [ ] **Step 3: 实现交接服务与路由**

Create `services/companion/src/lr_style_companion/application/handoff.py`:
```python
from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

from ..config import Settings
from ..domain.enums import SessionState
from ..domain.errors import DomainValidationError, InvalidStateError, NotFoundError
from ..domain.models import HandoffItem, HandoffManifest, HandoffRequest, MasterRef
from ..domain.state_machines import ensure_session_transition
from ..ports.repositories import SessionRepository
from .review import latest_receipts


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class HandoffService:
    def __init__(
        self,
        store: SessionRepository,
        settings: Settings,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.store = store
        self.settings = settings
        self.clock = clock or _utcnow

    def build(self, session_id: str, request: HandoffRequest) -> HandoffManifest:
        session = self.store.get_session(session_id)
        if session.state != SessionState.REVIEW:
            raise InvalidStateError("handoff requires session in review state")
        if not request.user_confirmed:
            raise DomainValidationError("user_confirmed must be true")
        plan = self.store.load_plan(session_id, request.plan_id)
        review = self.store.load_review(session_id, request.review_id)
        if review.plan_id != plan.plan_id:
            raise DomainValidationError("review does not belong to plan")
        if session.current_master_ref is None:
            raise InvalidStateError("session has no confirmed master")
        master = self.store.load_master(
            session_id,
            session.current_master_ref.master_id,
            session.current_master_ref.revision,
        )
        target = self.store.load_target(session_id)
        if target is None:
            raise InvalidStateError("session has no style target")
        photos = {photo.photo_key: photo for photo in session.photos}
        review_by_photo = {result.photo_key: result.status for result in review.photo_results}
        receipts = latest_receipts(plan, self.store.list_receipts(session_id, plan.plan_id))
        seen_exports: set[str] = set()
        items: list[HandoffItem] = []
        for export in request.exports:
            photo_key = export.photo_key
            if photo_key in seen_exports:
                raise DomainValidationError(f"duplicate export for photo '{photo_key}'")
            seen_exports.add(photo_key)
            photo = photos.get(photo_key)
            if photo is None:
                raise NotFoundError(f"photo {photo_key} not in session {session_id}")
            if photo_key not in review_by_photo:
                raise DomainValidationError(f"photo '{photo_key}' has no review result")
            preview_id = request.photo_histograms.get(photo_key)
            if preview_id is None:
                raise DomainValidationError(f"photo '{photo_key}' requires an after histogram")
            histogram_record = self.store.load_histogram(session_id, preview_id)
            if histogram_record.histogram.photo_key != photo_key:
                raise DomainValidationError(f"histogram {preview_id} does not belong to photo {photo_key}")
            receipt = receipts.get(photo_key)
            items.append(
                HandoffItem(
                    export=export,
                    photo_ref=photo,
                    final_develop=session.develop_states.get(photo_key),
                    after_histogram_preview_id=preview_id,
                    review_status=review_by_photo[photo_key],
                    receipt_id=receipt.receipt_id if receipt is not None else None,
                )
            )
        now = self.clock()
        manifest = HandoffManifest(
            handoff_id=uuid4().hex,
            session_id=session_id,
            plan_id=plan.plan_id,
            review_id=review.review_id,
            created_at=now,
            target=target,
            master_ref=MasterRef(master_id=master.master_id, revision=master.revision),
            plugin_version=request.plugin_version,
            service_version=self.settings.service_version,
            schema_version=self.settings.schema_version,
            user_confirmed=request.user_confirmed,
            confirmed_by=request.confirmed_by,
            items=items,
        )
        ensure_session_transition(session.state, SessionState.EXPORTED)
        session.state = SessionState.EXPORTED
        session.updated_at = now
        self.store.save_handoff(manifest)
        self.store.save_session(session)
        return manifest
```

Create `services/companion/src/lr_style_companion/api/handoffs.py`:
```python
from fastapi import APIRouter, Depends, Request

from ..domain.models import HandoffManifest, HandoffRequest
from .deps import require_token

router = APIRouter(prefix="/v1/sessions", tags=["handoffs"], dependencies=[Depends(require_token)])


@router.post("/{session_id}/handoffs", response_model=HandoffManifest, status_code=201)
def create_handoff(session_id: str, payload: HandoffRequest, request: Request) -> HandoffManifest:
    return request.app.state.handoff_service.build(session_id, payload)


@router.get("/{session_id}/handoffs/{handoff_id}", response_model=HandoffManifest)
def get_handoff(session_id: str, handoff_id: str, request: Request) -> HandoffManifest:
    return request.app.state.store.load_handoff(session_id, handoff_id)
```

Modify `services/companion/src/lr_style_companion/app.py`: import `handoffs` and `HandoffService`; in `create_app` after `review_service` add `app.state.handoff_service = HandoffService(store, settings)`; include `app.include_router(handoffs.router)`.

- [ ] **Step 4: 运行测试确认通过**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run pytest tests/unit/test_handoff.py tests/unit/test_review.py -v
```
Expected: 全部 passed。

- [ ] **Step 5: 提交**

```bash
git add services/companion
git commit -m "feat: build handoff manifests from confirmed master, receipts and review reports"
```

---

### Task 9: 离线端到端契约测试与服务使用说明

**Files:**
- Create: `services/companion/tests/contract/__init__.py`
- Create: `services/companion/tests/contract/test_offline_flow.py`
- Create: `services/companion/README.md`

**Interfaces:**
- Consumes: 全部 Plan 1 API。
- Produces: 完整离线流程回归测试；可执行的本地启动说明。

- [ ] **Step 1: 写端到端契约测试**

Create `services/companion/tests/contract/__init__.py` (empty).

Create `services/companion/tests/contract/test_offline_flow.py`:
```python
from tests.support import (
    apply_plan_and_upload_after_preview,
    create_confirmed_plan,
    setup_confirmed_session,
)


def test_complete_offline_contract_flow(client, auth_headers, settings):
    ctx = setup_confirmed_session(client, auth_headers)
    session_id = ctx["session_id"]
    plan = create_confirmed_plan(client, auth_headers, ctx)
    applied = apply_plan_and_upload_after_preview(client, auth_headers, ctx, plan)
    preview_id = applied["preview"]["preview"]["preview_id"]

    response = client.post(
        f"/v1/sessions/{session_id}/reviews",
        json={"plan_id": plan["plan_id"], "photo_histograms": {"p2": preview_id}},
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    review = response.json()
    assert review["status"] == "pass"

    response = client.post(
        f"/v1/sessions/{session_id}/handoffs",
        json={
            "plan_id": plan["plan_id"],
            "review_id": review["review_id"],
            "exports": [
                {
                    "photo_key": "p2",
                    "exported_path": "/exports/p2.tif",
                    "export_settings": {"format": "TIFF"},
                    "exported_at": "2026-12-18T10:30:00+00:00",
                }
            ],
            "photo_histograms": {"p2": preview_id},
            "plugin_version": "0.1.0",
            "user_confirmed": True,
            "confirmed_by": "tester",
        },
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    manifest = response.json()
    assert manifest["items"][0]["review_status"] == "pass"
    assert manifest["items"][0]["receipt_id"] == applied["receipt"]["receipt_id"]

    session = client.get(f"/v1/sessions/{session_id}", headers=auth_headers).json()
    assert session["state"] == "exported"

    session_dir = settings.workspace_dir / "sessions" / session_id
    assert (session_dir / "session.json").is_file()
    assert (session_dir / "target.json").is_file()
    assert (session_dir / "master" / ctx["master"]["master_id"] / "1.json").is_file()
    assert (session_dir / "plans" / f"{plan['plan_id']}.json").is_file()
    assert (session_dir / "reviews" / f"{review['review_id']}.json").is_file()
    assert (session_dir / "handoff" / manifest["handoff_id"] / "manifest.json").is_file()
    assert not any(path.suffix.lower() == ".cr3" for path in session_dir.rglob("*"))
```

- [ ] **Step 2: 运行端到端测试并确认通过**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run pytest tests/contract/test_offline_flow.py -v
```
Expected: PASS（Task 1–8 的实现已就绪；本步是集成验收，不要求先失败；若失败，先修复真实缺陷再继续）。

- [ ] **Step 3: 编写 README**

Create `services/companion/README.md`:
```markdown
# LR Style Companion（Plan 1 离线核心）

本地 FastAPI 服务，提供 LR 风格打样流程的离线契约核心：会话、不可变 Style Master、预览色阶、调整计划校验、执行回执、基础复核和 HandoffManifest。

## 启动

```bash
cd services/companion
uv sync
LR_STYLE_WORKSPACE="../../var" LR_STYLE_TOKEN="local-dev-token" uv run python -m lr_style_companion --host 127.0.0.1 --port 8765
```

PowerShell:

```powershell
cd services/companion
uv sync
$env:LR_STYLE_WORKSPACE = "..\..\var"
$env:LR_STYLE_TOKEN = "local-dev-token"
uv run python -m lr_style_companion --host 127.0.0.1 --port 8765
```

健康检查（不需要 token）：

```bash
curl http://127.0.0.1:8765/v1/health
```

其余 `/v1/*` 接口均需请求头 `Authorization: Bearer local-dev-token`。

## 测试

```bash
cd services/companion
uv run pytest -q
```

## API 概览

- `GET /v1/health`
- `POST /v1/sessions`、`GET /v1/sessions/{session_id}`
- `POST /v1/sessions/{session_id}/photos`
- `POST /v1/sessions/{session_id}/sampling`
- `POST /v1/sessions/{session_id}/target`
- `PUT /v1/sessions/{session_id}/photos/{photo_key}/develop-state`
- `POST /v1/sessions/{session_id}/previews`（multipart：`photo_key`、`settings_fingerprint`、`file`）
- `GET /v1/sessions/{session_id}/histograms/{preview_id}`
- `POST /v1/sessions/{session_id}/masters/confirm`
- `POST /v1/sessions/{session_id}/plans/validate`
- `POST /v1/sessions/{session_id}/plans/{plan_id}/confirm`
- `GET /v1/sessions/{session_id}/plans/{plan_id}`
- `POST /v1/sessions/{session_id}/plans/{plan_id}/receipts`
- `GET /v1/sessions/{session_id}/plans/{plan_id}/receipts`
- `POST /v1/sessions/{session_id}/reviews`
- `GET /v1/sessions/{session_id}/reviews/{review_id}`
- `POST /v1/sessions/{session_id}/handoffs`
- `GET /v1/sessions/{session_id}/handoffs/{handoff_id}`

## 边界

- 不调用 LR SDK、不读写 LR Catalog、不修改原始照片。
- 运行数据写入用户可写的 `sessions/<session_id>/`；仓库内 `var/` 仅用于开发且不提交。
- 尚未实现 LR 插件、真实 LR 适配、AgentProvider、VLM 和 M0b 真机验证。
```

- [ ] **Step 4: 运行全量测试与启动入口检查**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run pytest -q
uv run python -m lr_style_companion --help
```
Expected: 全量测试 passed；`--help` 打印 `LR Style Companion service` 用法并退出 0。

- [ ] **Step 5: 提交**

```bash
git add services/companion
git commit -m "test: add offline end-to-end contract coverage and service README"
```

---

## Plan 1 完成定义

- `services/companion` 可通过 `uv sync` 安装，`uv run pytest -q` 全绿。
- 完整离线链路可执行：创建会话 → 加照片 → sampling → 设置目标 → 上传预览/色阶 → 确认 Style Master（修订不可变）→ 校验并确认计划 → 记录回执与回读 → 复核 → 生成 HandoffManifest 并进入 `exported`。
- 所有共享契约在 `shared/schemas/v1/` 与 Pydantic 模型一致。
- 不包含且不声称完成：LR Lua 插件、LR 真机读写、Agent/VLM、M0b 真机验证。
