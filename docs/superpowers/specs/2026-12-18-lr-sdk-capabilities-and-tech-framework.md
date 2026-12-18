# LR SDK 能力整理与技术架构框架

> 日期：2026-12-18  
> 状态：离线梳理；SDK 能力来自 Lightroom Classic 14.3 镜像文档，不代表目标版本真机已通过。  
> 相关文档：`m0a-lr-sdk-capability.md`、`docs/superpowers/specs/2026-12-18-lr-style-plugin-interface-design.md`

## 1. 当前 SDK 能力整理

### 1.1 可信度说明

当前资料是个人镜像的 Adobe Lightroom Classic 14.3 SDK，包含 SDK Guide、API Reference 和 Sample Plugins。以下能力只表示**文档中存在接口或说明**，目标 LR 版本和实际行为仍属于 M0b 真机验证。

### 1.2 照片与目录访问

| 能力 | 文档接口 | 关键约束 |
|---|---|---|
| 获取当前选区 | `catalog:getTargetPhotos()`、`catalog:getTargetPhoto()` | 无选区时 `getTargetPhotos()` 会返回胶片带照片，不能作为“用户已选组”的可靠依据 |
| 获取集合成员 | `collection:getPhotos()` | 需在 `LrTasks` 异步任务中调用；不保证顺序 |
| 按 UUID 查照片 | `catalog:findPhotoByUuid()` | 需异步任务；虚拟副本的唯一性待真机确认 |
| 枚举目录照片 | `catalog:getAllPhotos()` | 需异步任务；不适合作为全库自动分析入口 |
| 插件元数据读取 | `catalog:batchGetPropertyForPlugin()`、`catalog:findPhotosWithProperty()` | 可用于状态回查；部分调用需异步任务或写权限上下文 |
| 虚拟副本 | `catalog:createVirtualCopies()` | 对当前选中照片创建，新副本会被选中，需要异步任务 |

**结论**：读取选区、收藏夹和照片对象具备 API 基础；必须做空选区保护、顺序固定和虚拟副本身份验证。

### 1.3 元数据与拍摄信息

| 能力 | 文档接口 | 关键约束 |
|---|---|---|
| 原始元数据 | `photo:getRawMetadata(key)` | 需在 `LrTasks` 任务中调用；可读取 EXIF、文件名、关键词等字段 |
| 展示用元数据 | `photo:getFormattedMetadata(key)` | 官方提醒返回的是展示字符串，不应解析它来获得业务数据 |
| 写入原生元数据 | `photo:setRawMetadata()` | 需写访问门；可写评分、标签、标题等受支持字段 |
| 写入插件自定义字段 | `photo:setPropertyForPlugin()` | 需先声明字段，需写访问门；值类型受元数据声明约束 |
| 写入关键词 | `photo:addKeyword()` | 需写访问门 |

**结论**：EXIF 和状态标记读取可行；自定义业务状态优先使用插件专用字段，不污染原始 EXIF。

### 1.4 Develop 参数读取

| 能力 | 文档接口 | 关键约束 |
|---|---|---|
| 读取当前 Develop 设置 | `photo:getDevelopSettings()` | 需 `LrTasks` 异步任务；文档标注为实验性 API，字段不保证跨版本稳定 |
| 读取当前参数值 | `LrDevelopController.getValue()` | 部分接口要求 Develop 模块激活，并面向当前照片 |
| 读取参数范围 | `LrDevelopController.getRange()` | 部分接口要求 Develop 模块激活 |
| 读取处理版本 | `LrDevelopController.getProcessVersion()` | 会影响部分功能可用性；需要真机核对 |

**结论**：可以在打样后保存参数快照和原片参数，但必须按 LR 版本建立字段白名单，不能把完整设置表视为稳定协议。

### 1.5 Develop 参数写入

| 路径 | 文档接口 | 文档限制与风险 |
|---|---|---|
| 直接应用设置表（首选候选） | `photo:applyDevelopSettings(settings, historyName, flattenAutoNow)` | 文档说明按图片对象调用；但写访问门、异步上下文、历史行为和完整字段覆盖未说明，必须真机验证 |
| 隐藏预设 + 应用预设 | `LrApplication.addDevelopPresetForPlugin()`、`photo:applyDevelopPreset()` | 预设字段以 `LrDevelopPreset:getSetting()` 为准；预设应用需写访问门；部分 API 名称/说明存在文档不一致 |
| DevelopController（交互式备选） | `LrDevelopController.setValue()`、`increment()`、`resetToDefault()` | 很多操作针对当前照片且要求 Develop 模块激活，没有按照片 ID 批量写入的参数 |
| 粘贴设置 | `photo:pasteSettings()` | 从当前 UI 复制/粘贴上下文获取，不接受任意设置表；依赖界面上下文 |

**结论**：写入是最大技术不确定性。架构必须用适配器隔离三种实现路径，优先验证 `applyDevelopSettings`；不能假设可以在后台静默批量修改所有照片。

### 1.6 快照、恢复与版本

| 能力 | 文档接口 | 关键约束 |
|---|---|---|
| 创建快照 | `photo:createDevelopSnapshot()` | 需写访问门；可传入同名覆盖策略 |
| 获取快照列表 | `photo:getDevelopSnapshots()` | 用于找到恢复点和检查点 |
| 应用快照 | `photo:applyDevelopSnapshot(id)` | 用于恢复；对蒙版和 AI 设置的覆盖完整性待验证 |
| 删除快照 | `photo:deleteDevelopSnapshot(id)` | 删除前必须确保不破坏当前恢复点 |
| 虚拟副本 | `catalog:createVirtualCopies()` | 可作为额外备份，但会改变目录照片数量和选中状态 |

**结论**：文档提供快照恢复接口，但没有查到完整的 Develop 操作历史读取/重放 API。MVP 采用“写入前快照 + 参数快照 + 回执”的回退方式，复杂历史回放不作为前提。

### 1.7 预览、直方图与图像分析

| 能力 | 文档接口 | 关键约束 |
|---|---|---|
| 获取 JPEG 预览 | `photo:requestJpegThumbnail(width, height, callback)` | 需 `LrTasks` 异步任务；请求尺寸是下限，实际返回可能更大；回调返回 JPEG 或错误 |
| 直方图 | 未查到直接返回直方图的 API | 从 JPEG 预览在本地服务中计算，不在 LR 插件内做像素扫描 |
| 色彩空间 | 文档未给出统一保证 | 必须通过真机测试确认预览色彩空间、Develop 修改后刷新时机及缓存失效 |
| 高分辨率细节 | 预览接口只是缩略图/JPEG 预览 | 不用于精修后的纹理、磨皮、液化或身份质量判定 |

**结论**：LR 阶段的色阶分析基于统一预览即可，但必须记录预览尺寸、色彩口径和设置指纹，避免把旧预览或不同尺寸预览混入同一组分析。

### 1.8 插件 UI、异步任务与模块控制

| 能力 | 文档接口 | 关键约束 |
|---|---|---|
| 启动异步任务 | `LrTasks.startAsyncTask()`、`startAsyncTaskWithoutErrorHandler()` | 协作式任务运行在主线程环境，不是独立线程；长任务必须主动让出 |
| 让出和等待 | `LrTasks.yield()`、`LrTasks.sleep()` | 只让出当前任务；不应在任务中做重计算或长时间同步等待 |
| 执行外部命令 | `LrTasks.execute()` | 可启动外部程序，但阻塞当前任务；macOS App Store 沙箱限制外部二进制 |
| 切换模块 | `LrApplicationView.switchToModule()` | 可切换到 Library/Develop 等模块；会改变用户视图，需谨慎 |
| 当前模块查询 | `LrApplicationView.getCurrentModuleName()` | 用于判定某些交互式后备路径是否可用 |
| 插件面板/交互 | SDK UI 与插件面板能力 | 适合做选区确认、计划确认、进度和失败重试；复杂图表可交给浏览器静态页 |

**结论**：LR 插件应当是“协调器”，只做 SDK 调用和轻量 UI。色阶计算、模型推理、Agent 请求和复杂报告放到外部本地服务，避免阻塞 LR UI。

### 1.9 外部服务与本地通信

| 方式 | 文档依据 | 适用性与风险 |
|---|---|---|
| 本地 HTTP（推荐候选） | `LrHttp.get()`、`post()`、`postMultipart()` | 只可在异步任务中调用；适合 localhost JSON API；需实测超时、取消和 UI 响应 |
| 本地 Socket | `LrSocket.bind()` | 文档以 localhost 绑定为主，接收/发送模式和消息限制不完整；作为备选 |
| 外部 CLI/进程 | `LrTasks.execute()` | 可启动本地服务或 CLI；沙箱、生命周期和打包方式需要验证 |
| 直接文件交换 | 插件写 session 目录，服务读预览/JSON | 最简单可靠；需注意路径所有权、权限、文件锁和原子写 |

**建议**：首版采用“本地 HTTP 控制面 + 共享 session 目录交换预览/JSON”，不把图像二进制塞进大 JSON 或 Base64。

### 1.10 导出与交接

| 能力 | 文档接口 | 关键约束 |
|---|---|---|
| 创建导出会话 | `LrExportSession({ photosToExport, exportSettings })` | 两个参数必填；导出设置与 LR 导出面板口径一致 |
| 获取渲染项 | `exportSession:renditions()` | 可逐项处理；支持进度上下文和取消检查 |
| 当前任务导出 | `doExportOnCurrentTask()` | 必须在异步任务内调用并会阻塞当前任务 |
| 新任务导出 | `doExportOnNewTask()` | 立即返回，不等待渲染完成 |
| 移除照片 | `removePhoto()` | 迭代器持有照片列表快照，移除行为需按文档小心处理 |

**结论**：导出精修文件可继续依赖 LR 原生导出，保持色彩和文件命名一致；导出后由插件或服务生成 HandoffManifest。

### 1.11 SDK 当前不直接提供的能力

以下能力不在当前已查到的 SDK 接口中，应由外部本地服务或明确的 AI/分析组件实现：

- 自动判断“像不像参考风格”的审美/语义评价；
- 全组风格的自动规划与逐张补偿算法；
- 直方图/色阶指标计算、肤色/纹理/身份质量分析；
- VLM/LLM 请求、提示词管理、模型缓存和结构化输出校验；
- 独立于 LR 的图像处理引擎；
- 精修后的完整操作日志、漂移定位和自动回滚。

### 1.12 真机验证优先级

M0b 必须优先确认：

1. 显式选区和集合读取，空选区保护；
2. `getDevelopSettings` 字段、`applyDevelopSettings` 的写入路径与实际生效字段；
3. 写访问门、异步任务、Develop 模块要求；
4. 快照创建、恢复和失败回滚；
5. 预览尺寸、色彩空间、修改后刷新和缓存失效；
6. 至少 3 张照片的逐张差异调整及失败隔离；
7. 本地服务通信期间 LR UI 是否可响应；
8. 插件元数据/关键词写回和 LR 导出交接。

## 2. 技术架构框架

### 2.1 总体分层

```text
Lightroom Classic
  └─ Lua 插件（.lrdevplugin）
       ├─ UI / 选区确认 / 进度与恢复入口
       ├─ LrBridge 适配层
       │    ├─ 目录、选片、元数据与预览
       │    ├─ Develop 读写与快照恢复
       │    └─ 导出、标记与能力探测
       └─ 本地 HTTP RPC 客户端
            ↓ loopback + token
本地 Companion Service（独立进程）
  ├─ HTTP API + 任务状态机
  ├─ 预览/色阶分析
  ├─ Style Master / AdjustmentPlan / Receipt 存储
  ├─ AgentProvider（可替换）
  ├─ Review Engine
  └─ Handoff Builder
       ↓ 可选、显式配置
外部 LLM/VLM API（只在用户允许时发送目标/预览/必要数据）
```

核心思想：**LR 管照片，插件做桥接，本地服务做分析和编排，Agent 只提出受 schema 约束的建议。**

### 2.2 主要技术框架候选

| 层 | 推荐方案 | 备选方案 | 选择理由 |
|---|---|---|---|
| LR 插件语言 | Lightroom SDK 提供的 Lua | 无（由 LR 插件平台决定） | 这是 LR Classic 插件支持的运行方式 |
| 插件 UI | LR 原生面板 + 进度/确认对话框 | 浏览器静态 HTML 报告；后续再评估 WebView | 轻量、贴近 LR 工作流，降低 UI 复杂度 |
| 本地服务语言 | Python + FastAPI + Pydantic v2（已选定） | Node.js + TypeScript + Fastify/Zod；Go/`net/http` | 选用 Python 主要因为 Pydantic 严格校验、图像/ML/Agent 生态和开发成本；不承诺性能优于 Node，重图像任务需离开事件循环 |
| HTTP 接口 | JSON REST；长任务返回 `job_id`，插件轮询状态 | gRPC/WebSocket/SSE | `LrHttp` 是异步请求式接口，轮询更易适配 LR；不建议依赖浏览器式长连接 |
| 图像处理 | Pillow + NumPy；必要时 OpenCV | libvips/sharp（Node 方案） | 仅处理 LR JPEG 预览，轻量足够；避免把 RAW 解码放进插件 |
| 数据校验 | Pydantic v2 / JSON Schema | TypeScript Zod | 强制 Agent 输出受限字段、类型和范围；计划先校验再写入 LR |
| 本地存储 | 文件系统 session 目录 + 原子 JSON 文件 | SQLite；对象存储 | MVP 会话级数据量小，文件易追溯、易打包交接；JSON 不用于高频并发任务，必要时再引 SQLite |
| Agent 接入 | Provider 接口抽象；结构化 JSON 输出 | LangChain/LlamaIndex 等框架 | 先保留最少调用流程，不把业务绑死在某个 Agent 框架 |
| VLM/视觉复核 | 可插拔 Provider，默认关闭；发送前显式确认 | 仅人工复核 | 核心流程必须不依赖 VLM；VLM 只提供补充意见 |
| 预览/直方图 | 统一 JPEG 预览、统一色彩处理、NumPy 计算 | LR 插件内计算（不推荐） | 避免阻塞 LR UI，便于离线测试和缓存 |
| 日志与审计 | 每 session JSONL/结构化 JSON；ApplyReceipt | 云日志 | 本地优先，便于排错和后续交接 |
| 测试 | pytest + 契约测试 + `FakeLrBridge` | Node Vitest/Jest | 在没有 LR 的环境验证业务逻辑；Mock 只验证核心，不代替 M0b |
| 打包分发 | `.lrdevplugin` 插件目录 + 本地服务可执行文件 | 服务单独安装/手动启动 | Windows 优先；可用 PyInstaller/Nuitka 或对应运行时打包，启动方式需真机验证 |

### 2.3 已选型 MVP 技术组合（Python + FastAPI）

```text
LR Classic 插件：Lua + Lightroom SDK
本地服务：Python + FastAPI + Pydantic v2
图像：Pillow + NumPy
通信：127.0.0.1 HTTP/JSON + 会话 token；插件轮询长任务
数据：session 目录 JSON + JPEG 预览 + 色阶 JSON
Agent：Provider 适配层 + JSON Schema 校验；VLM 可选
UI：LR 原生面板/对话框 + 可选静态 HTML 报告
测试：pytest + FakeLrBridge + 真实 LR 的 M0b 契约测试
```

性能说明：Python + FastAPI 并不天然快于 Node.js。本项目的瓶颈更可能来自 LR 插件写入、图像解码和外部模型调用；选择 Python 主要因为 Pydantic 严格校验、图像/Agent 生态和开发成本。实现时需遵守：

- FastAPI 事件循环不执行阻塞式 Pillow/NumPy 长任务；CPU 工作使用同步任务或受控线程/进程执行器。
- 图像重任务不放在 LR Lua 插件中，预览分析用原生库，避免纯 Python 逐像素循环。
- 常驻本地服务并复用依赖；首次启动和模型加载不作为每次请求成本。
- Node.js + TypeScript + Fastify + Zod + sharp 仅作为团队偏好备选，不改变协议和 LrBridge 契约。

### 2.4 推荐不采用的方案

- 不在 LR Lua 插件里做像素级分析、模型推理或大文件 HTTP 上传。
- 不让 Agent 直接调用任意 LR 脚本或任意文件写入；Agent 只输出通过 Pydantic/JSON Schema 校验的 `AdjustmentPlan` 候选。
- 不把完整 LR Develop 设置表直接当作稳定跨版本接口。
- 不把全量原图/RAW 送入预览分析；默认只用 LR 预览和少量参考图。
- 不为 MVP 建独立全局资产数据库；LR 是资产事实源，session 文件保存证据和交接信息。
- 不先做 Electron 管理后台、云同步、复杂规则 DSL 或自动修图引擎。

### 2.5 进程与生命周期建议

1. 插件加载后检查本地服务是否可达；不可达时显示“可启动本地服务/离线可用”状态，不静默失败。
2. 本地服务绑定 `127.0.0.1` 随机端口或配置端口，首次启动生成会话 token；插件配置中保存端口和 token（敏感信息不写日志）。
3. 长任务（预览分析、Agent 建议、批量计划）立即返回任务 ID，插件异步轮询进度；支持取消和超时。
4. 服务异常退出时保留 session 和 plan 文件，插件重新连接后继续查询；不自动重放未确认的 LR 写入。
5. 每个 session 只允许一个活跃 ApplyPlan，避免并发写入 LR catalog。

### 2.6 建议的项目目录结构（设计提案，尚未创建）

```text
shot-skill-package/
├─ AGENTS.md
├─ demand.md
├─ requirements.md
├─ m0a-lr-sdk-capability.md
├─ docs/
│  └─ superpowers/
│     └─ specs/
├─ lightroom-plugin/
│  └─ LrStyleAssistant.lrdevplugin/
│     ├─ Info.lua
│     ├─ Init.lua
│     ├─ bridge/
│     │  ├─ init.lua
│     │  ├─ capabilities.lua
│     │  ├─ selection.lua
│     │  ├─ develop.lua
│     │  ├─ preview.lua
│     │  ├─ snapshots.lua
│     │  ├─ metadata.lua
│     │  └─ export.lua
│     ├─ client/
│     │  ├─ http.lua
│     │  └─ jobs.lua
│     ├─ session/
│     │  └─ coordinator.lua
│     ├─ ui/
│     │  ├─ panel.lua
│     │  ├─ dialogs.lua
│     │  └─ progress.lua
│     └─ locales/
├─ services/
│  └─ companion/
│     ├─ pyproject.toml
│     ├─ src/
│     │  └─ lr_style_companion/
│     │     ├─ __main__.py
│     │     ├─ app.py
│     │     ├─ config.py
│     │     ├─ api/
│     │     │  ├─ deps.py
│     │     │  ├─ health.py
│     │     │  ├─ sessions.py
│     │     │  ├─ analysis.py
│     │     │  ├─ plans.py
│     │     │  ├─ reviews.py
│     │     │  └─ handoffs.py
│     │     ├─ domain/
│     │     │  ├─ models.py
│     │     │  ├─ enums.py
│     │     │  ├─ errors.py
│     │     │  ├─ policies.py
│     │     │  └─ state_machines.py
│     │     ├─ application/
│     │     │  ├─ sessions.py
│     │     │  ├─ master.py
│     │     │  ├─ planning.py
│     │     │  ├─ review.py
│     │     │  └─ handoff.py
│     │     ├─ ports/
│     │     │  ├─ agent.py
│     │     │  ├─ histogram.py
│     │     │  └─ repositories.py
│     │     └─ adapters/
│     │        ├─ agent/
│     │        ├─ imaging/
│     │        └─ storage/
│     └─ tests/
│        ├─ unit/
│        ├─ contract/
│        └─ fixtures/
├─ shared/
│  └─ schemas/
│     └─ v1/
├─ scripts/
├─ packaging/
├─ tests/
│  ├─ contracts/
│  └─ fixtures/
└─ var/                     # 开发期运行时目录，加入 .gitignore
   ├─ sessions/
   ├─ cache/
   └─ logs/
```

### 2.7 目录边界规则

1. **三块职责不混放**
   - `lightroom-plugin/` 只放 Lua 插件、SDK 适配、插件 UI 和本地服务调用，不放 Python 代码。
   - `services/companion/` 只放 Python 服务，不直接依赖 LR SDK 或照片目录。
   - `shared/schemas/` 只放版本化交换契约，不放个人照片、运行状态或业务数据。

2. **单向依赖**
   - `api → application → domain`
   - `adapters → ports` 由应用组装；`domain` 不依赖 FastAPI、Pillow、HTTP 或 LR SDK。
   - 插件业务层只调用 `bridge/` 和 `client/`，不直接散落 SDK 调用。

3. **SDK 隔离**
   - `bridge/` 是唯一接触 LR SDK 的位置。
   - `applyDevelopSettings`、隐藏预设、`LrDevelopController` 三条候选写入路径都在 `bridge/develop.lua` 后面。
   - SDK 能力探测结果由 `capabilities.lua` 暴露，业务层不自行判断 LR 版本。

4. **共享契约**
   - `shared/schemas/v1/` 保存 `session`、`style-master`、`adjustment-plan`、`apply-receipt`、`handoff-manifest` 等 JSON Schema。
   - Python Pydantic 模型与共享 schema 通过契约测试保持一致；Lua 端只保留轻量字段/类型守卫，不复制整套业务规则。
   - 协议有破坏性变化时新增版本目录，不原地改 `v1`。

5. **运行数据**
   - 仓库内 `var/` 仅用于开发，不提交 session、预览、日志或个人样片；测试夹具使用合成或脱敏小图。
   - 正式安装运行目录使用系统用户可写目录（如平台的 user data 目录），不写 `.lrdevplugin` 安装目录，也不写 LR Catalog 包内部。
   - 原始照片不复制到项目目录；session 只保存必要预览、参数和报告。

6. **部署单元**
   - `.lrdevplugin` 目录独立打包，不包含 Python 源码或模型。
   - Companion Service 独立打包为本地可执行程序，通过固定端口/token 配置与插件握手；监听 `127.0.0.1`。
   - 插件与服务的 API 版本、Schema 版本和自身版本分别上报，握手不兼容时明确拒绝执行，不静默降级。

## 3. 仍待确认的问题

1. 2.6/2.7 的目录结构是否采纳（`lightroom-plugin/`、`services/companion/`、`shared/schemas/`、`tests/`、`var/`）；确认后再创建目录和脚手架。
2. Agent/VLM 是默认使用外部 API，还是要求全部本地运行？这会影响配置、隐私和打包方式。
3. 首批目标平台是否只需 Windows + 某一版本 LR Classic，还是必须同时支持 macOS？

已定事项：本地 Companion Service 使用 Python + FastAPI + Pydantic v2；LR 插件仅负责 Lua SDK 适配与 UI；运行时数据默认本地，session 使用文件系统存储。

在这些问题确认后，再冻结接口契约并进入实现计划；当前不写插件代码，也不创建脚手架。
