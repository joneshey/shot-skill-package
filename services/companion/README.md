# LR Style Companion（离线核心）

本地 FastAPI 服务，提供 LR 风格打样流程的离线契约核心：会话、不可变 Style Master、预览色阶、调整计划校验、执行回执、基础复核和 HandoffManifest，以及 M1 单张打样离线核心（目标参考图、Agent 提案、多轮打样/恢复、证据链 Style Master 确认）。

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
- `PUT /v1/sessions/{session_id}/parameter-policy`
- `POST /v1/sessions/{session_id}/proofing/proposals`
- `GET /v1/sessions/{session_id}/proofing/proposals/{proposal_id}`
- `POST /v1/sessions/{session_id}/proofing/rounds`
- `GET /v1/sessions/{session_id}/proofing/rounds`（可选 `photo_key` 查询参数）
- `GET /v1/sessions/{session_id}/proofing/rounds/{round_id}`
- `POST /v1/sessions/{session_id}/proofing/masters/confirm`
- `POST /v1/sessions/{session_id}/plans/validate`
- `POST /v1/sessions/{session_id}/plans/{plan_id}/confirm`
- `POST /v1/sessions/{session_id}/plans/{plan_id}/cancel`（可选 `{"reason": "..."}`；保留已完成回执，为未处理项生成 `skipped` 回执）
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
- LR 插件壳、Lua Core 模块（含设置对话框与 M0b 报告 JSON 导出）、LrBridge 隔离层与 M0b 探针已离线实现并通过假 LR 环境测试；Companion 已实现 M1 单张打样离线核心并通过假插件契约测试。真实 LR 插件打样流程、真实 SDK 适配、外部 AgentProvider、VLM 和 M0b/M1 真机验证尚未完成；M0b G1–G3 通过前不得声称 M1 真机闭环通过。真机 M0b 操作步骤与故障排查见 `../../lightroom-plugin/README.md`。
- 参考图输入只读取源文件计算 SHA-256 并生成派生 JPEG 预览缓存（`sessions/<session_id>/references/<target_id>.jpg`），不复制原始参考图或照片，不修改原图。
- `parameter_policy`、提案和轮次在首轮打样前/过程中受状态约束；确认 Style Master 需要连续轮次链和当前 develop 状态匹配。
- 已确认/执行中的批量计划可取消；取消后仅接受 `restored` 回执，且必须引用该照片先前回执中的同一恢复点。取消与恢复目前只是 Companion 离线契约，真实 Lightroom 批量写入、取消时点及快照恢复仍待 M0b G2–G5 真机门禁与 Plan 4 实现验证。
