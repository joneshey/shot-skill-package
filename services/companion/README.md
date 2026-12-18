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
- LR 插件壳、Lua Core 模块、LrBridge 隔离层与 M0b 探针已离线实现并通过假 LR 环境测试；真实 LR 插件加载/SDK 适配、AgentProvider、VLM 和 M0b 真机验证尚未完成。
