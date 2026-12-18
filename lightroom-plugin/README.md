# LR Style Companion Lightroom Classic Plug-in

本目录包含可放入 Lightroom Classic 的 `.lrplugin` 插件骨架及离线验证过的 Lua 核心模块。

> **当前状态：未在真实 Lightroom Classic 中加载或验证。**
> 现有验证仅基于 Lupa 的 Lua 5.1 运行时与注入的假 LR 环境。`verified` 与 `m0b_passed` 始终为 `false`；M0b 的 G1–G6 仍需真机接入后人工门禁确认。

> **Companion 侧 Plan 3 已提供 M1 单张打样离线 API（参考图目标、Agent 提案、多轮打样/回退与 Style Master 确认），但插件内的单张打样菜单/流程尚未接入；需等 M0b G1–G3 真机门禁通过后再实现真实 Lightroom 打样链路。**

## 目录结构

- `LRStyleCompanion.lrplugin/Info.lua`：插件清单、SDK 版本声明、菜单入口。
- `LRStyleCompanion.lrplugin/Core/Config.lua`：从 `LrPrefs` 读取服务地址、token、超时。
- `LRStyleCompanion.lrplugin/Core/Json.lua`：Lua 5.1 兼容 JSON 编解码。
- `LRStyleCompanion.lrplugin/Core/Http.lua`：仅 loopback 的 HTTP 客户端及 `LrHttp` 适配。
- `LRStyleCompanion.lrplugin/Core/Capabilities.lua`：字段白名单、写路径优先级、能力报告。
- `LRStyleCompanion.lrplugin/Core/Bridge.lua`：真实 LR SDK 调用的唯一隔离层。
- `LRStyleCompanion.lrplugin/Core/Probe.lua`：M0b 探针与 G1–G6 摘要输出。
- `LRStyleCompanion.lrplugin/ProbeMenu.lua`：M0b 探针菜单入口。
- `LRStyleCompanion.lrplugin/HealthMenu.lua`：本地服务健康检查菜单入口。
- `LRStyleCompanion.lrplugin/PluginInfoProvider.lua`：插件信息对话框中的版本与未验证提示。

## 安装与启动

1. 先启动本地 Companion 服务，默认监听 `http://127.0.0.1:8765`（启动方式见 `../services/companion/README.md`）：

   ```bash
   curl http://127.0.0.1:8765/v1/health
   ```

2. 将 `LRStyleCompanion.lrplugin` 复制或链接到 Lightroom Classic 的插件目录，或在 Lightroom Classic 中打开 `File > Plug-in Manager`，点击 `Add` 选择 `LRStyleCompanion.lrplugin` 文件夹。
3. 在 `Library > Plug-in Extras` 中可见两个菜单：
   - `LR Style Companion: M0b Probe...`：运行 M0b 探针并显示 G1–G6 摘要。
   - `LR Style Companion: Check Service Health...`：调用 `/v1/health` 并显示服务状态与版本。

插件不进行像素计算、模型推理或长时间网络等待；不直接读写 Lightroom Catalog 数据库，不修改原始照片。

## 菜单功能

- **M0b Probe**：在 `LrTasks.startAsyncTask` 中运行 `Probe.run` 并以 `LrDialogs.message` 展示摘要。默认只读；仅当 `allowWriteProbe == true` 时才执行快照/写入/回读/恢复/复核标记/批量隔离等写探针。
- **Check Service Health**：通过 `Config.http(prefs, Http.live_transport(LrHttp))` 调用 `/v1/health`，成功显示 `status` 与 `service_version`，失败显示错误码和消息。
- **Plugin Info**：只读展示版本 `0.1.0` 与 `M0b status: unverified` 提示。

## 插件首选项（LrPrefs）

菜单从 `LrPrefs.prefsForPlugin()` 读取以下键（当前尚未提供首选项编辑界面）：

| 键 | 默认值 | 说明 |
|---|---|---|
| `serviceUrl` | `http://127.0.0.1:8765` | 本地服务地址；默认仅允许 `http://127.0.0.1[:port]` 或 `http://localhost[:port]` |
| `serviceToken` | 空字符串 | Bearer token；仅放入 `Authorization: Bearer ...` 请求头 |
| `serviceTimeout` | `15` | HTTP 请求超时（秒） |
| `allowWriteProbe` | `false` | 必须显式为 `true`，探针才执行写检查 |

## 离线已验证范围（Lupa Lua 5.1 + 假 LR 环境）

- Lua 5.1 兼容 JSON 编解码。
- loopback HTTP 客户端：GET/POST/multipart、Bearer token、超时、错误体解析、`LrHttp` 传输包装。
- 能力矩阵：`Exposure2012`（adaptive, -5..5）、`Contrast2012` / `Saturation`（shared int, -100..100）、禁止 `MaskGroupBasedCorrections`；默认状态均为 `unverified`。
- `LrBridge` 注入假 LR 环境的契约：选区守卫、PhotoRef、参数读取、快照、写入、回读、恢复、预览、复核标记、导出调用、写访问门与错误码映射。
- `Probe` 假 LR 环境的 G1–G6 报告：只读/写模式、失败后恢复、能力观测合成、摘要不含误导性通过文案。
- 菜单/信息提供者壳：在注入假 `import`、`_PLUGIN`、`LrTasks`、`LrPrefs`、`LrDialogs`、`LrPathUtils`、`LrHttp` 后的同步加载与消息断言。

## 尚未验证（必须在 M0b 真机阶段确认）

- 真实 Lightroom Classic 14.x 是否接受插件清单、菜单入口与 `PluginInfoProvider` 展示。
- 真实 SDK 模块与接口：`LrApplication.activeCatalog()`、`getTargetPhoto()` / `getTargetPhotos()`、`getRawMetadata("uuid" / "fileName" / "path" / "copyName")`、`getDevelopSettings()`、`applyDevelopSettings(settings, historyName, false)`、`createDevelopSnapshot()` / `getDevelopSnapshots()` / `applyDevelopSnapshot(snapshot, true)`、`setPropertyForPlugin()` / `getPropertyForPlugin()`、`requestJpegThumbnail()`、`LrExportSession` 及其 rendition / `waitForRender()` 接口。
- `catalog:withWriteAccessDo` 的真实行为、超时与拒绝语义。
- 字段键名、类型、范围是否匹配目标 LR 版本；`applyDevelopSettings` 是否真实修改参数并生成历史记录。
- 快照创建/恢复是否覆盖白名单字段；恢复后值是否一致。
- 真实 `LrHttp` 的参数顺序、响应元组与超时行为，以及真实 HTTP 往返（目前仅假传输测试通过）。
- 真实异步回调时序、预览 JPEG 内容/色彩空间/指纹一致性、HTTP 期间 UI 响应性。
- 真实导出会话执行、rendition 路径收集与导出交接。
- M0b G1–G6 全部真机门禁及手工检查（UI 响应、导出交接）。

## 后续 M0b 真机接入步骤

1. 本地启动 Companion 服务，确认 `GET /v1/health` 返回 `ok`。
2. 在真实 Lightroom Classic 中加载插件，确认菜单与插件信息出现；先运行 `Check Service Health...` 验证 `LrHttp` 与 `serviceUrl` / `serviceToken` / `serviceTimeout`。
3. 选中 1 张测试照片（建议先保留可还原副本/虚拟副本），保持 `allowWriteProbe=false` 运行只读 `M0b Probe...`，记录 G1–G6 摘要；重点核对 G1 选区守卫、G3 预览、G5 健康检查，此时 G2 为 partial、G4/G6 为 skipped 属预期。
4. 确认快照/恢复行为安全后，在插件首选项中设置 `allowWriteProbe=true`（当前无首选项 UI，需在真机接入时补充或临时调试设置），选中至少 2 张测试照片运行 `M0b Probe...`，逐项检查 G1–G6、写入历史、恢复后的原始参数值及 G4 批量隔离；人工确认 G5 UI 响应与 G6 导出交接。
5. 记录真实 SDK 差异与失败项，修复 `Core/Bridge.lua` 对应适配并补假 LR 回归测试。在所有 M0b 门禁完成人工签核前，不要把 `verified` / `m0b_passed` 改为 `true`。
6. 能力白名单与字段映射冻结后，再进入后续批量打样/批处理计划。
