# LR 风格插件适配层与数据契约设计（离线设计草案）

> 日期：2026-12-18  
> 状态：M0a 后离线设计，待评审；不含插件实现，不代表 M0b 已通过。  
> 依据：`requirements.md`、`m0a-lr-sdk-capability.md`

## 1. 设计目标

1. 把 Lightroom 相关行为隔离在 `LrBridge` 后面，业务逻辑不直接依赖未验证的 SDK 写接口。
2. 用一份轻量的会话数据契约承载 Style Target、Style Master、逐张调整计划、执行回执和复核结果。
3. LR 始终是照片与最终 Develop 状态的事实来源；本系统只保存执行证据、克隆的基准信息和派生预览，不建独立资产库。
4. 没有 LR 的环境也能开发和验证参数规则、数据校验、色阶算法、状态机和文件交接；Mock 只证明核心逻辑，不证明 LR 兼容。
5. 所有真实 LR 能力都由 M0b 验证后再选择适配实现。

## 2. 核心设计决策

- **插件薄、服务重**：Lua 插件只负责 UI、选区、调用桥接和展示进度；色阶计算、Agent 调用、计划生成和模型任务在插件之外的本地服务执行。
- **能力探测而非版本猜测**：适配层启动时返回能力清单；业务层按能力选择路径，不对所有 LR 版本假设实验性字段一致。
- **设置表受控**：从 LR 读回的原始设置只用于审计和基准，真正提交给 LR 的只能是能力清单与版本白名单中的字段。
- **先快照后写入**：每次修改前保存恢复点；优先使用 LR 快照，虚拟副本只作为 M0b 验证后的替代方案。
- **入口不使用模糊选区**：没有明确选片时必须阻止，不能将 `getTargetPhotos()` 的胶片带回退误认为照片组。
- **确认不可变**：Style Master 每次人工确认生成不可变修订；后续继续调整创建新修订，不原地覆盖已确认基准。
- **写后回读**：调用成功不等于字段生效，计划、回执和复核必须保存实际回读值。
- **默认本地与按需外发**：预览和本地文件默认只到本地服务；调用外部 Agent/VLM 前由配置和用户动作决定发送范围。

## 3. 组件与职责

```text
LR Classic
  ↕ LrBridge（唯一 LR 接触层）
LR 插件 UI / 会话协调
  ↕ 本地进程接口（优先验证 localhost HTTP）
本地服务
  ├─ Session Store
  ├─ Preview / Histogram Analyzer
  ├─ Plan Validator
  ├─ AgentProvider（可替换）
  ├─ Review Engine
  └─ Handoff Builder
  ↕ 可选
外部 Agent / VLM（默认不发送原始文件）
```

### 3.1 LR 插件

- 选区/收藏夹输入、明确显示将处理的照片。
- 通过 `LrBridge` 读元数据、设置、预览，创建快照，应用计划和写复核标记。
- 展示确认、进度、逐张状态和失败恢复入口。
- 不做像素计算、模型推理或长时间网络等待。

### 3.2 本地服务

- 读取插件保存的 JPEG 预览并计算色阶。
- 保存 session、Style Master、计划、回执和报告文件。
- 调用可替换的 AgentProvider；未配置 Agent 时仍能由规则或人工提供参数。
- 不直接读写 LR catalog 数据库，不修改源照片文件。

### 3.3 AgentProvider

- 输入结构化目标、Master 参数/色阶和候选照片信息。
- 输出受 schema 限制的调整建议和原因；不得输出任意命令、脚本或未声明字段。
- 服务端校验字段、范围与类型后，才变为可提交的 AdjustmentPlan。
- Agent 不可用时，人工仍可在 LR 中调整，并重新提取基准。

## 4. 数据契约

所有 JSON 带 `schema_version`；ID 在创建后不可复用；时间使用带时区 ISO 8601；路径尽量为 session 目录内相对路径；外部引用保存绝对定位信息与哈希。所有写入采用临时文件后原子替换。

### 4.1 PhotoRef

LR 标识由适配层解释，业务层只持有引用。

| 字段 | 说明 |
|---|---|
| `photo_key` | session 内稳定键，由适配层生成并持久化映射 |
| `lr_uuid` | 从 LR 读取的照片标识；虚拟副本是否唯一必须 M0b 验证 |
| `copy_name` | 可用于区分虚拟副本；普通照片为空 |
| `file_name` | 展示和人工核对用的文件名 |
| `capture_time` | 排序候选字段 |
| `group_order` | 显式记录在组内顺序，不依赖集合返回顺序 |
| `original_path` | 只读外部引用，不作为唯一身份 |

持久化后重新打开 session 时，适配层必须能由 `PhotoRef` 重新解析到唯一 LR 照片；解析失败标记为 `photo_unresolved`，不得自动换绑到同名文件。

### 4.2 StyleTarget

- `target_id`、`created_at`。
- `theme_description`：目标主题文字，可选。
- `reference_image`：可选，保存原路径或引用、SHA-256、派生预览路径。
- `constraints`：例如自然肤色、保护高光、限制饱和度；属于人工约束而非评分。
- `source`：用户提供或从 LR 选择。

参考图表达方向；Style Master 才是批量调整的主要执行基准。

### 4.3 DevelopStateSnapshot

| 字段 | 说明 |
|---|---|
| `photo_key` | 对应照片 |
| `lr_version` | 采集时 LR 版本 |
| `captured_at` | 采集时间 |
| `raw_settings` | `getDevelopSettings()` 结果的可审计副本，不直接作为全量写回输入 |
| `normalized_fields` | 当前能力清单能识别的字段集合 |
| `unknown_fields` | 当前白名单无法识别的字段键或计数，不强写 |
| `settings_fingerprint` | 对规范化设置计算出的稳定摘要，用于关联预览/回执与检测漂移 |

完整设置表可能包含蒙版、AI 设置等复杂内容；MVP 只使用全局参数子集，复杂键保留但不迁移。

### 4.4 PreviewSpec 与 HistogramSpec

`PreviewSpec` 至少记录：

- `preview_id`、`photo_key`、`settings_fingerprint`；
- 请求宽高、实际宽高、MIME、字节数、缓存/获取时间；
- 声明的色彩空间、假设或被验证的色彩变换版本；
- 来源是预览接口返回或导出生成。

`HistogramSpec` 至少记录：

- `algorithm_version`、输入 `preview_id` 与 `PreviewSpec`；
- 工作色彩空间、通道（亮度及 RGB）、bin 数、范围、归一化方式；
- 是否使用全部像素、边缘裁剪策略及无数据时的行为。

初始实现建议对统一尺寸、统一色彩处理的 sRGB 预览计算归一化亮度/RGB 分布；最终工作色彩空间和 bin 规格必须在 M0b 预览验证后冻结。直方图不作为唯一风格判断，也不要求不同照片完全一致。

### 4.5 StyleMasterRecord

每次确认产生不可变修订，字段包括：

| 字段 | 说明 |
|---|---|
| `master_id`、`revision` | 稳定标识与不可变修订号 |
| `status` | `draft / confirmed / superseded` |
| `photo_ref` | 代表照片 |
| `target` | StyleTarget 引用 |
| `confirmed_develop` | 人工确认时的实际 Develop 状态快照 |
| `before_histogram`、`after_histogram` | 修前、修后色阶及算法规格 |
| `preview_before`、`preview_after` | 对应预览引用 |
| `parameter_policy` | 共享字段、逐张适配字段、禁用字段及允许范围 |
| `agent_info` | 可选 Agent、模型、提示/规则版本及人工修订记录 |
| `confirmed_at`、`confirmed_by` | 人工确认信息 |

`parameter_policy` 的字段来自能力清单和白名单，不从字段名称自动猜测“共享”或“逐张”属性。第一版按语义分组维护，例如共享风格类与逐张曝光/白平衡类；具体 LR 键名在 M0b 后冻结。

### 4.6 AdjustmentPlan

一次用户确认过的批量计划，包含：

- `plan_id`、`session_id`、`master_ref`。
- `status`：`proposed / validated / confirmed / applying / applied / partial_failed / cancelled / rejected`。
- `items[]`：每张照片的 `photo_ref`、基准 `settings_fingerprint`、动作列表及原因。
- 每个 action：`field_id`、`value`、类型、来源 `shared / adaptive / manual`、依据。
- `excluded_fields`、验证告警、生成器版本和确认状态。

计划只描述目标值，不直接携带 SDK 调用方法。LR 适配层负责把它们转换为受支持的应用路径。

### 4.7 ApplyReceipt 与恢复点

每张照片产生唯一执行回执：

- `receipt_id`、`plan_id`、`photo_ref`。
- 执行前 `restore_point`：快照 ID/类型，以及白名单字段的修改前值。
- `requested_actions`、`readback_actions`、逐字段差异。
- `status`：`pending / snapshot_saved / applied / verified / failed / skipped / restored`。
- 错误码、错误信息、耗时、实际使用的适配器路径。

恢复点优先为 LR 快照；若目标 LR 中快照不能可靠恢复，再评估虚拟副本。任何恢复都需要单独回执，不能只改业务状态。

### 4.8 ReviewMark 与 HandoffManifest

`ReviewMark` 可写入插件专用元数据，至少包含 `session_id`、`plan_id`、`receipt_id`、`review_status` 和简短结果版本；原始详细证据保存在 session 中。

`HandoffManifest` 在导出精修时生成，包含：

- session、target、Style Master 的引用及版本；
- LR 版本、插件版本、导出设置；
- 每张导出文件路径、来源 PhotoRef、最终参数快照/色阶、复核状态；
- 人工确认状态和时间；
- 后续偏离控制所需但**不应重新猜测**的来源关系。

## 5. LrBridge 适配接口

`LrBridge` 是逻辑接口，不要求业务层知道使用 `applyDevelopSettings`、隐藏预设还是 `LrDevelopController`。

| 操作 | 契约 |
|---|---|
| `capabilities()` | 返回每个写路径和字段的 `supported / experimental / unsupported`、限制说明和探针时间 |
| `getSelection()` | 返回明确选区；空选区返回 `no_selection`，不回退胶片带 |
| `getGroupMembers(input)` | 读取收藏夹或显式列表；固定并返回成员顺序 |
| `resolvePhoto(photoRef)` | 返回唯一 LR 照片或 `photo_unresolved` |
| `readMetadata(photoRef)` | 返回原始元数据必要字段 |
| `readDevelopState(photoRef)` | 返回 DevelopStateSnapshot；异步和实验性限制由适配器封装 |
| `requestPreview(photoRef, spec)` | 返回 JPEG、实际尺寸、错误及关联的 settings_fingerprint |
| `createRestorePoint(photoRef, name)` | 返回可恢复引用和类型 |
| `applyActions(photoRef, actions, operationName)` | 应用白名单动作，返回请求值，不乐观宣称已验证 |
| `readBack(photoRef, fields)` | 返回实际回读字段，用于判定生效 |
| `restore(receiptRef)` | 恢复指定照片，返回恢复回执 |
| `writeReviewMark(photoRef, mark)` | 写入并回读标记 |
| `exportPhotos(refs, settings)` | 通过 LR 导出并返回文件结果 |

### 5.1 写入路径排序

1. **候选主路径**：`photo:applyDevelopSettings(settings, historyName, false)`，直接按照片应用设置表。
2. **候选备选**：插件隐藏预设 + 按照片应用，字段覆盖范围以 `LrDevelopPreset:getSetting` 和真机结果为准。
3. **交互回退**：切换到照片并调用 `LrDevelopController`，可能要求 Develop 模块和 UI 操作。

适配器必须在 `capabilities()` 中记录采用路径，并支持能力回退；业务层不混用三条路径。

### 5.2 适配层不变量

- 每次写入必须绑定 `photo_key`，不能因为 UI 当前选区变化写错照片。
- `applyActions` 只在存在恢复点后调用。
- 未列入白名单的字段直接拒绝，不发给 LR。
- `readBack` 与请求不一致时，回执标记 `readback_mismatch`，不标记 `verified`。
- 异常必须保留可读错误码，不吞掉原 SDK 错误。

## 6. 本地服务接口与状态机

### 6.1 服务接口

- `PreviewAnalysis.analyze(previewRef, histogramSpec) -> Histogram`：确定性、本地、可缓存。
- `PlanService.propose(session, master, photoState) -> PlanDraft`：规则或 Agent 生成；校验前不可执行。
- `PlanService.validate(draft, capabilities) -> ValidatedPlan`：字段白名单、类型、范围、基线一致性校验。
- `ReviewEngine.evaluate(plan, receipts, histograms, spec) -> ReviewReport`：参数与色阶基础复核。
- `AgentProvider.review(...)`：可选 VLM 意见，不得单独将失败改为通过。
- `HandoffService.build(session, exports) -> HandoffManifest`。

本地服务监听回环地址，启用会话随机 token 与请求大小限制；不得暴露公网。插件通过受控异步任务访问服务，所有长任务可取消、可超时。

### 6.2 Session 状态

```text
draft → sampling → master_confirmed → batch_planned
      → applying → review → exported
```

- `applying` 可有 `partial_failed` 分支，用户可重试失败项、恢复已应用项或跳过。
- `master_confirmed` 前不能生成正式批量计划和执行。
- 可取消未执行计划；取消不删除历史回执。
- 会话中断恢复时以 LR 当前状态为准核对，不盲目重放已标记 `verified` 的动作。

### 6.3 Style Master 确认

1. 用户选择组内代表图并输入目标。
2. Agent 提议草稿，用户在 LR 中多轮确认或手动调整。
3. 读取最终参数、修前快照和修后预览/色阶。
4. 人工确认生成不可变 `StyleMasterRecord`。
5. 后续改风格必须创建新修订，旧版保留供历史计划引用。

## 7. 批量执行与恢复流程

1. **预检**：检查显式选区/集合、LR 在线照片、能力清单、主参考已确认。
2. **采集**：读取待处理照片参数与指纹；缺照片或读取失败列出，不阻断其余预检。
3. **生成计划**：共享风格字段来自 Master policy；逐张字段根据当前状态计算，全部经过 schema 和范围校验。
4. **用户确认**：展示将修改字段、排除字段、照片数量和不可处理项。
5. **逐张执行**：按固定顺序执行 `快照/恢复点 → applyActions → readBack → 回执`；第一版不假设可并发写 LR。
6. **失败处理**：单张可恢复错误记录后继续或在用户设置下暂停；系统性错误（能力消失、写门失败、catalog 不可写）立即停止后续项。
7. **预览复核**：确认预览已对应最新设置指纹，再计算色阶；陈旧预览不可用。
8. **人工处理**：写复核标记，用户可在 LR 中手动修正；修正后重新采集，不覆盖旧回执。
9. **导出交接**：仅导出用户确认的版本，生成 HandoffManifest。

### 7.1 中断与取消

- 取消只发生在两张之间或等待/回调让出点，不留下未记录的部分状态。
- 重启时读取会话状态和 LR 实际状态；对 `applied` 未回读项重新回读，对状态不一致项标 `diverged`。
- 默认不自动重试写操作；用户确认后重新执行并创建新回执。

## 8. 数据落地布局

使用配置的用户可写工作目录，不写入插件只读安装目录或 LR catalog 包内部：

```text
sessions/<session_id>/
  session.json
  target.json
  master/<master_id>/<revision>.json
  previews/<photo_key>/<settings_fingerprint>/<preview_id>.jpg
  histograms/<preview_id>.json
  plans/<plan_id>.json
  receipts/<receipt_id>.json
  reviews/<review_id>.json
  handoff/<export_id>/manifest.json
```

- 不建立跨项目全局资产库或通用版本树；session 是工作单元。
- 原图不复制；仅派生预览和参考图小型副本保存在 session 中。
- session 可随导出交接目录一起归档；路径失效时明确报告，不静默猜测。
- 预览键包含设置指纹与尺寸/算法版本，Develop 改变后自然不命中旧缓存。

## 9. 错误分类

| 错误码 | 含义与处理 |
|---|---|
| `no_selection` | 没有显式选区；阻止执行并提示选组 |
| `photo_unresolved` | PhotoRef 无法唯一解析；不换绑同名照片 |
| `photo_offline` | 源文件离线；跳过并提示 |
| `capability_missing` | 当前 LR 不支持所需读写路径/字段；停止相应计划 |
| `write_denied` | 写访问门或权限失败；停止后续系统操作 |
| `apply_failed` | 单张 API 失败；可恢复点需明确 |
| `readback_mismatch` | 请求与实际生效不一致；不标记成功 |
| `preview_stale` | 预览未绑定最新设置；刷新后重试 |
| `snapshot_unavailable` | 无法创建可靠恢复点；不得执行修改 |
| `service_unavailable` | 本地服务不可达；保留待处理状态 |
| `export_failed` | LR 导出失败；保留失败清单 |

## 10. 离线可验证与 M0b 分界

### 10.1 不需要 LR 即可验证

- 数据 schema、不可变 Style Master 修订、字段白名单和计划校验；
- 色阶计算在标准样本上的确定性与缓存键；
- Session/Plan/Receipt 状态机、取消、失败和恢复逻辑；
- HandoffManifest 完整性；
- `FakeLrBridge` 契约测试与故障注入。

以上只证明核心逻辑正确，**不能证明 LR 兼容性**。

### 10.2 M0b 真机门（后置）

| 门 | 必须验证 | 未通过时处理 |
|---|---|---|
| G1 | 显式选区/集合、PhotoRef 重解析、虚拟副本身份 | 收紧输入方式并修 PhotoRef |
| G2 | `getDevelopSettings` 白名单字段、恢复点、直接应用设置表、回读 | 更换写入路径；全部失败则暂停插件方案 |
| G3 | 预览尺寸/色彩空间/修改后刷新/指纹关联 | 调整色阶输入口径或改用导出代理图 |
| G4 | 至少 3 张不同调整计划、单张失败、取消和恢复 | 缩小批量模式或改为交互式逐张 |
| G5 | 本地 HTTP 请求期间 LR UI 响应、取消和超时 | 改由外部任务协调并降低插件在线时间 |
| G6 | 插件元数据/关键词回写、LR 导出和交接文件 | 调整标记方式或交接边界 |

## 11. 待确认问题

1. 目标 LR Classic 版本与操作系统；镜像仅对应 14.3 SDK 文档。
2. 虚拟副本的 `lr_uuid` 是否唯一，PhotoRef 应以 UUID 还是组合键持久化。
3. `applyDevelopSettings` 是否需要写访问门/异步任务，是否完整进入 LR 历史，能否独立回读。
4. 快照是否覆盖所有计划字段及 AI/蒙版状态，失败时能否可靠恢复。
5. `requestJpegThumbnail` 的固定预览规格、色彩空间及 Develop 更新后何时失效。
6. 本地服务通信选择：优先本地 HTTP；`LrSocket` 仅作为待验证备选。
7. 首批全局参数白名单和共享/逐张类别，在 M0b 字段实测后冻结。
