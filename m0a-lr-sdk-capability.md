# M0a：Lightroom Classic SDK 离线能力清单

> 状态：离线文档调研完成，尚未在真实 Lightroom Classic 中验证。  
> 日期：2026-12-18

## 1. 资料范围与可信度

本轮以个人镜像仓库 [mingchuno/lightroom-classic-sdk](https://github.com/mingchuno/lightroom-classic-sdk) 为资料源：

- Readme 标识为 Adobe Lightroom Classic 14.3 SDK，构建标识 `202504141032-10373aad`。
- 包含 `Manual/Lightroom Classic SDK Guide.pdf`、`API Reference/` 和 `Sample Plugins/`。
- 仓库是个人镜像，非 Adobe 官方组织，GitHub 未声明许可证，Readme 只有 Adobe 版权声明。
- 因此只用于阅读和离线核对，不复制 SDK 文档或示例到项目中，也不将其视为已获得再分发授权。
- 官方入口为 [Adobe Lightroom Classic Developer](https://developer.adobe.com/lightroom-classic/)，后续正式版本应以目标 LR 环境对应的官方 SDK 核对。

以下“已确认”仅表示 **SDK 14.3 镜像文档中存在对应接口或说明**，不代表目标 LR 版本已经实测通过。

## 2. 能力矩阵

| 能力 | 文档中的接口 | 文档明确约束 | 结论/风险 |
|---|---|---|---|
| 获取当前选片 | `catalog:getTargetPhotos()`、`catalog:getTargetPhoto()` | 没有选区时，`getTargetPhotos()` 返回胶片带全部照片；`getTargetPhoto()` 无选区时为 `nil` | 不能只靠 `getTargetPhotos()` 判断用户是否选组，必须显式检查选区 |
| 读取集合成员 | `collection:getPhotos()` | 必须在 `LrTasks` 异步任务中调用；文档不保证返回顺序 | 适合作为显式照片组输入，但需要自行固定顺序 |
| 查找/枚举照片 | `catalog:findPhotoByUuid()`、`catalog:getAllPhotos()` | 必须在 `LrTasks` 异步任务中调用 | 可作为交接引用和完整性检查，不应默认扫描全目录分析 |
| 读取 EXIF/元数据 | `photo:getRawMetadata(key)`、`photo:getFormattedMetadata(key)` | 需在 `LrTasks` 任务中调用；`getFormattedMetadata` 返回展示字符串，官方提醒不要解析 | EXIF 用 raw metadata；不要解析格式化文本 |
| 读取 Develop 参数 | `photo:getDevelopSettings()` | 必须在 `LrTasks` 任务中调用；设置 API 为实验性，字段不保证跨 LR 版本兼容 | 可用于生成 Master 参数快照，但要记录 LR 版本并建立字段白名单 |
| 直接写入设置表（候选主路径） | `photo:applyDevelopSettings(settings, optHistoryName, optFlattenAutoNow)` | 照片必须是图像而非视频；页面未说明写访问门、异步任务和撤销行为；设置字段属于实验性体系 | 若真机可用，是逐张批量迁移最干净的候选路径；M0b 必须验证 |
| 写入当前照片参数（备选） | `LrDevelopController.setValue()`、`increment()` 等 | 大量函数要求 Develop 模块激活，且操作 current photo，没有照片 ID 参数 | 只能作为需要切换选中照片和模块的交互式备选，不等于静默后台批处理 |
| 插件隐藏预设写入（备选） | `LrApplication.addDevelopPresetForPlugin()` + 预设应用接口 | 预设值允许字段参考 `LrDevelopPreset:getSetting()`；隐藏预设不出现在面板；应用预设需在写访问门内 | 可为不同照片生成/应用预设，但字段覆盖范围和文档命名差异需 M0b 核对 |
| 读取/写入快照 | `photo:createDevelopSnapshot()`、`getDevelopSnapshots()`、`applyDevelopSnapshot()` | 创建快照需在写访问门内；创建支持同名覆盖控制 | 可建立批量操作前基准；快照是否完整覆盖全部参数/蒙版需真机确认 |
| 创建虚拟副本 | `catalog:createVirtualCopies(copyName)` | 需在 `LrTasks` 异步任务中调用；对当前选中照片创建并选中新副本 | 可作为保守回退方案，但会制造额外 LR 照片 |
| 获取预览 | `photo:requestJpegThumbnail(width, height, callback)` | 需在 `LrTasks` 异步任务中调用；尺寸是最小值，实际可能更大；回调成功/失败；须保留请求对象直到回调 | 用于计算色阶图，不必读取原始 RAW；色彩空间和修改后刷新需验证 |
| 色阶图/直方图 | 本轮未查到直接返回直方图的 API | 可从 JPEG 预览由插件或本地服务计算 | 需固定预览尺寸、色彩处理口径和算法版本 |
| 插件元数据写入 | `photo:setPropertyForPlugin(plugin, fieldId, value, optVersion)` | 必须在写访问门内调用；字段需提前声明；值为字符串并与字段类型匹配 | 适合保存复核状态、Style Master 标识、执行 ID 等 |
| 写入原生评分/关键词 | `photo:setRawMetadata()`、`photo:addKeyword()` | 必须在写访问门内调用 | 可用于 `drift`、`pending-review` 等 LR 可见标记 |
| 外部 HTTP 服务 | `LrHttp.get()`、`LrHttp.post()`、`LrHttp.postMultipart()` | 只能在异步任务中调用；`post` 有更具体的异步任务上下文要求；有响应、错误和超时语义 | 可作为本地 Agent/分析服务通信候选，但不得长时间占用 LR 任务 |
| 本地 Socket | `LrSocket.bind()` | 文档描述绑定 localhost，发送/接收模式与回调；公开文档没有完整说明主动连接其他服务及消息限制 | 优先级低于本地 HTTP，需真机验证 |
| 启动外部进程 | `LrTasks.execute(cmd)` | 只阻塞当前任务而非整个应用；macOS App Store 沙箱下外部二进制调用受限 | 可在目标系统验证启动后台分析服务；插件本身不跑重计算 |
| 导出精修文件 | `LrExportSession({ photosToExport, exportSettings })`、`renditions()`、`doExportOnNewTask()` | 构造参数必填；`doExportOnCurrentTask()` 必须在异步任务内且阻塞当前任务；逐项处理必须正确迭代 | 用于 LR 确认版导出及生成交接文件；实际导出设置需从 LR 导出对话框口径核对 |

## 3. 关键实现约束

### 3.1 批量写入优先级

建议把写入能力封装成适配层，M0b 按以下顺序验证，而不是现在锁定实现：

1. **`photo:applyDevelopSettings(settings)`**  
   如果可对任意 `LrPhoto` 稳定应用全局设置、出现在 LR 历史中并且可恢复，则作为逐张迁移主路径。

2. **插件隐藏预设 + 逐张应用**  
   用于直接设置表受字段限制时的替代方案；需要验证动态创建预设、逐张应用和参数覆盖范围。

3. **选片切换 + `LrDevelopController`**  
   需要 Develop 模块激活并操作当前照片，可能产生 UI 切换和等待，只作为交互式备选，不承诺静默后台执行。

无论走哪条路径，都必须记录实际写入后的参数回读结果，不能把“API 调用无报错”当作“所有字段已生效”。

### 3.2 选组安全

- 用户没有选片时必须阻止批处理，不能把 `getTargetPhotos()` 的胶片带回退结果当成已选照片组。
- 优先支持显式收藏夹输入，并固定成员顺序；`LrCollection:getPhotos()` 不保证顺序。
- 每次计划绑定照片 ID 列表，执行前再次核对实际对象，避免 LR 选片变化影响批次。

### 3.3 协作式任务和非阻塞

`LrTasks` 是协作式任务，不是独立线程。插件不能在任务中长时间做像素扫描、网络等待或模型推理，否则可能阻塞 LR UI；应：

- 插件只做参数读写、状态管理和轻量进度更新；
- 色阶计算、Agent 请求和模型任务交给本地服务；
- 长时间循环中定期 `yield()`，显示可取消进度；
- M0b 实测主线程动作期间 LR 是否仍可响应，以及取消后的恢复行为。

### 3.4 预览与色阶一致性

- 同一批次使用统一尺寸和色彩处理口径。
- `requestJpegThumbnail` 返回尺寸可能大于请求值，不能假设固定像素尺寸。
- Develop 参数修改后预览的刷新时机、缓存是否失效、JPEG 是否带统一 sRGB 信息必须真机验证。
- 首版色阶图只作为 LR 阶段复核依据，不宣称全分辨率质量评价。

### 3.5 回退与实验性风险

- 在批量执行前创建命名快照或记录完整原始参数；优先用 LR 快照恢复。
- `getDevelopSettings`、`applyDevelopSettings` 和 `LrDevelopPreset` 设置表均属实验性接口，字段名称可能随 LR 版本变化。
- 采用“读取当前版本 → 解析白名单 → 写入 → 回读 → 校验”的适配层，不把字段名硬编码散落到业务逻辑。
- `getDevelopSettings` 返回包含 `MaskGroupBasedCorrections` 等复杂数据，不代表第一版应迁移蒙版；MVP 仍只处理全局参数白名单。

## 4. 建议的插件接口边界

以下为逻辑职责，不是已完成的代码接口：

| 适配层能力 | 输入 | 输出/约束 |
|---|---|---|
| 读取选区 | 无 | 返回明确照片对象；空选区报错 |
| 读取照片信息 | 照片对象 | LR 标识、原始元数据、当前参数快照 |
| 获取预览 | 照片对象、统一尺寸 | JPEG 数据/路径、错误信息 |
| 应用调整计划 | 照片对象、白名单设置表、操作名 | 实际生效字段、失败原因、历史/快照信息 |
| 创建/恢复快照 | 照片对象、会话名 | 快照 ID、恢复结果 |
| 写入复核标记 | 照片对象、字段、值 | 写访问结果、回读值 |
| 导出交接 | 照片列表、导出设置、目录 | 导出文件路径、状态、失败项 |

插件业务层不得直接依赖某一个 Develop 写入方法；通过适配层隔离 `applyDevelopSettings`、隐藏预设和 Controller 三条候选路径。

## 5. M0b 真机验证清单（后置）

| 优先级 | 验证项 | 通过条件 |
|---|---|---|
| P0 | 目标 LR Classic 版本和操作系统确认 | 可加载 `.lrdevplugin`，记录版本、SDK 对照差异 |
| P0 | 选区与收藏夹读取 | 空选区被阻止；集合成员与顺序可控 |
| P0 | Develop 参数读取、回读 | 能读取真实照片的全局参数并保存快照；字段差异有清单 |
| P0 | 单张直接应用设置表 | `applyDevelopSettings` 若可用，单字段修改成功、参数回读一致、LR 历史可查看 |
| P0 | 写入门/异步约束 | 明确哪些接口需要 `LrTasks`、写访问门、Develop 模块 |
| P0 | 快照恢复 | 修改后应用快照能恢复修改前状态，原文件未被改动 |
| P1 | 多张逐张应用 | 至少 3 张照片使用不同参数计划，互不串数据、失败可定位 |
| P1 | 预览一致性 | 修改前后预览获取成功，尺寸/色彩空间可控，刷新时机明确 |
| P1 | 本地 HTTP 与 UI 响应 | 后台请求可取消，LR UI 在分析期间保持可操作 |
| P2 | 插件元数据/关键词写入 | 自定义状态可写入、读取并在 LR 界面可见 |
| P2 | 导出与交接 | 导出文件反映最终 Develop 状态，顺序和路径可追踪 |

## 6. M0a 结论

**文档层面存在完成“读取选区与参数、保存快照、逐张应用白名单调整、获取预览、写回复核信息、导出”的接口基础，方案有条件可行。**

目前不能下结论的部分是：`applyDevelopSettings` 的真实可用性和写入上下文、预览刷新与色彩口径、批量执行对 LR UI 的影响、快照恢复完整性，以及不同 LR 版本上的字段兼容性。以上全部保留为 M0b 真机验证项，不以文档或 Mock 代替。
