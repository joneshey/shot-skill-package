# LR Style Companion Lightroom Classic Plug-in

本目录包含可放入 Lightroom Classic 的 `.lrplugin` 插件骨架及离线验证过的 Lua 核心模块。

> **当前状态：未在真实 Lightroom Classic 中加载或验证。**
> 现有验证仅基于 Lupa 的 Lua 5.1 运行时与注入的假 LR 环境。`verified` 与 `m0b_passed` 始终为 `false`；M0b 的 G1–G6 仍需真机接入后人工门禁确认。

> **Companion 侧 Plan 3 已提供 M1 单张打样离线 API（参考图目标、Agent 提案、多轮打样/回退与 Style Master 确认），但插件内的单张打样菜单/流程尚未接入；需等 M0b G1–G3 真机门禁通过后再实现真实 Lightroom 打样链路。**

## 目录结构

- `LRStyleCompanion.lrplugin/Info.lua`：插件清单、SDK 版本声明、菜单入口。
- `LRStyleCompanion.lrplugin/Core/Config.lua`：读取 `LrPrefs` 并构造 loopback HTTP 客户端；包含 loopback URL 校验。
- `LRStyleCompanion.lrplugin/Core/Settings.lua`：首选项默认值、校验、规范化与保存。
- `LRStyleCompanion.lrplugin/Core/Json.lua`：Lua 5.1 兼容 JSON 编解码。
- `LRStyleCompanion.lrplugin/Core/Http.lua`：仅 loopback 的 HTTP 客户端及 `LrHttp` 适配。
- `LRStyleCompanion.lrplugin/Core/Capabilities.lua`：字段白名单、写路径优先级、能力报告。
- `LRStyleCompanion.lrplugin/Core/Bridge.lua`：真实 LR SDK 调用的唯一隔离层。
- `LRStyleCompanion.lrplugin/Core/Probe.lua`：M0b 探针、G1–G6 摘要与报告 JSON 导出。
- `LRStyleCompanion.lrplugin/SettingsMenu.lua`：插件设置对话框。
- `LRStyleCompanion.lrplugin/ProbeMenu.lua`：M0b 探针菜单入口；自动把报告 JSON 写入系统 Documents 目录。
- `LRStyleCompanion.lrplugin/HealthMenu.lua`：本地服务健康检查菜单入口。
- `LRStyleCompanion.lrplugin/PluginInfoProvider.lua`：插件信息对话框中的版本与未验证提示。

## 安装与启动

1. 先启动本地 Companion 服务，默认监听 `http://127.0.0.1:8765`（启动方式见 `../services/companion/README.md`）：

   ```bash
   curl http://127.0.0.1:8765/v1/health
   ```

2. 插件清单声明 `LrSdkVersion = 14.3`、`LrSdkMinimumVersion = 14.0`，需要 Lightroom Classic 14.0 或更高版本。若 Plug-in Manager 报版本不兼容，请先记录当前 LR 版本与报错。
3. 在 Lightroom Classic 中打开 `File > Plug-in Manager`，点击 `Add` 选择 `LRStyleCompanion.lrplugin` 文件夹；确认状态为 Enabled。
4. 在 `Library > Plug-in Extras` 中可见三个菜单：
   - `LR Style Companion: Settings...`：配置服务地址、Bearer token、超时和写探针开关。
   - `LR Style Companion: M0b Probe...`：运行 M0b 探针，显示 G1–G6 摘要，并尝试把 JSON 报告保存到系统 Documents 目录。
   - `LR Style Companion: Check Service Health...`：调用 `/v1/health` 并显示服务状态与版本。

插件不进行像素计算、模型推理或长时间网络等待；不直接读写 Lightroom Catalog 数据库，不修改原始照片。

## 菜单功能

- **Settings**：模态对话框显示当前配置；`Save` 时先规范化再保存到 `LrPrefs.prefsForPlugin()`。校验失败不写入并弹出 `critical` 消息；保存成功只回显 URL、超时与写探针开关，不回显 token。
- **M0b Probe**：在 `LrTasks.startAsyncTask` 中运行 `Probe.run` 并以 `LrDialogs.message` 展示摘要。默认只读；仅当 `allowWriteProbe == true` 时才执行快照/写入/回读/恢复/复核标记/批量隔离等写探针。报告会尝试写入系统 Documents 目录下的 `lr-style-companion-m0b-read-only-<UTC时间>.json` 或 `lr-style-companion-m0b-read-write-<UTC时间>.json`；写入失败不影响摘要显示。
- **Check Service Health**：通过 `Config.http(prefs, Http.live_transport(LrHttp))` 调用 `/v1/health`，成功显示 `status` 与 `service_version`，失败显示错误码和消息。
- **Plugin Info**：只读展示版本 `0.1.0` 与 `M0b status: unverified` 提示。

## 插件首选项（LrPrefs）

推荐通过 `LR Style Companion: Settings...` 修改；键直接保存在 Lightroom 插件首选项 `LrPrefs.prefsForPlugin()` 中：

| 键 | 默认值 | 校验与说明 |
|---|---|---|
| `serviceUrl` | `http://127.0.0.1:8765` | 仅允许 `http://127.0.0.1[:port]` 或 `http://localhost[:port]`；拒绝路径、https 与非 loopback 主机；端口范围 1–65535 |
| `serviceToken` | 空字符串 | Bearer token；仅放入 `Authorization: Bearer ...` 请求头；以明文保存在本机 LR 插件首选项中，确认消息不回显 |
| `serviceTimeout` | `15` | HTTP 请求超时（秒），必须是 1–120 的整数 |
| `allowWriteProbe` | `false` | 必须显式为 `true`，探针才执行写检查 |

## 离线已验证范围（Lupa Lua 5.1 + 假 LR 环境）

- Lua 5.1 兼容 JSON 编解码。
- loopback HTTP 客户端：GET/POST/multipart、Bearer token、超时、错误体解析、`LrHttp` 传输包装、非法 loopback URL/端口/路径拒绝。
- `Core/Settings.lua` 默认值、校验、规范化与保存。
- 能力矩阵：`Exposure2012`（adaptive, -5..5）、`Contrast2012` / `Saturation`（shared int, -100..100）、禁止 `MaskGroupBasedCorrections`；默认状态均为 `unverified`。
- `LrBridge` 注入假 LR 环境的契约：选区守卫、PhotoRef（含 `photo.uuid` / raw `localIdentifier` 回退）、参数读取、快照（含字符串快照名回退与属性 `snapshot.name`）、写入、回读、恢复、预览、复核标记、导出调用、能力版本/平台回退、写访问门与错误码映射。
- `Probe` 假 LR 环境的 G1–G6 报告：只读/写模式、失败后恢复、能力观测合成、摘要不含误导性通过文案。
- 探针报告 `Probe.format_json` / `Probe.save_report`：JSON 内容、只读/写文件名、临时目录写入与写入失败错误码。
- 菜单/信息提供者壳：在注入假 `import`、`_PLUGIN`、`LrTasks`、`LrPrefs`、`LrDialogs`、`LrFunctionContext`、`LrView`、`LrBinding`、`LrPathUtils`、`LrHttp` 后的加载与消息断言；包括设置保存/取消/非法 URL 拒绝、Probe 菜单保存报告。

## 尚未验证（必须在 M0b 真机阶段确认）

- 真实 Lightroom Classic 14.x 是否接受插件清单、三个菜单入口与 `PluginInfoProvider` 展示。
- 设置对话框用到的真实 SDK 接口与行为：`LrFunctionContext.postAsyncTaskWithContext`、`LrBinding.makePropertyTable`、`LrView.osFactory`、`f:column` / `f:edit_field` / `f:checkbox` / `f:control_spacing`、`LrView.bind`、`LrDialogs.presentModalDialog` 的返回值与保存后首选项持久化。
- 报告导出用到的 `LrPathUtils.getStandardFilePath("documents")` 与 Lua `io.open` 在真实 Lightroom 沙箱内是否可写；若不可写，对话框应显示 `Report save failed:` 或 `Report not saved:`。
- 真实 SDK 模块与接口：`LrApplication.activeCatalog()`、`getTargetPhoto()` / `getTargetPhotos()`、`getRawMetadata("uuid" / "fileName" / "path" / "copyName")`、`getDevelopSettings()`、`applyDevelopSettings(settings, historyName, false)`、`createDevelopSnapshot()` / `getDevelopSnapshots()` / `applyDevelopSnapshot(snapshot, true)`、`setPropertyForPlugin()` / `getPropertyForPlugin()`、`requestJpegThumbnail()`、`LrExportSession` 及其 rendition / `waitForRender()` 接口；以及 `LrApplication.versionString()`、`LrSystemInfo.osPlatform()` / `lrVersion()`、`photo.uuid` / `photo.localIdentifier` 等回退字段是否真实存在。
- `catalog:withWriteAccessDo` 的真实行为、超时与拒绝语义。
- 字段键名、类型、范围是否匹配目标 LR 版本；`applyDevelopSettings` 是否真实修改参数并生成历史记录。
- 快照创建/恢复是否覆盖白名单字段；恢复后值是否一致。
- 真实 `LrHttp` 的参数顺序、响应元组与超时行为，以及真实 HTTP 往返（目前仅假传输测试通过）。
- 真实异步回调时序、预览 JPEG 内容/色彩空间/指纹一致性、HTTP 期间 UI 响应性。
- 真实导出会话执行、rendition 路径收集与导出交接。
- M0b G1–G6 全部真机门禁及手工检查（UI 响应、导出交接）。

## 真机 M0b 接入步骤

1. 启动 Companion 服务，确认 `GET /v1/health` 返回 `ok`。
2. 在 Lightroom Classic 的 Plug-in Manager 中加载插件；确认无报错且插件信息显示 `0.1.0` 与 `unverified`。
3. 打开 `Library > Plug-in Extras > LR Style Companion: Settings...`：
   - 保持默认 `serviceUrl`（或填写实际 loopback 地址）；
   - 填入与 Companion 启动时 `LR_STYLE_TOKEN` 一致的 `serviceToken`，超时建议先保持 `15`；
   - 先不要勾选写探针，保存后确认未回显 token。
4. 运行 `Check Service Health...`，确认弹出 `info` 且包含 `ok` 与 `service_version`；若为 `critical`，记录错误码和消息。
5. 选中 1 张测试照片（推荐虚拟副本或可恢复副本），保持写探针关闭运行 `M0b Probe...`，记录 G1–G6 摘要，并确认 Documents 目录出现 `lr-style-companion-m0b-read-only-*.json`。只读模式下写检查/G4/G6 显示 skipped、G5 的 UI 项为 manual 属预期；`verified` 与 `m0b_passed` 应保持 `false`。
6. 确认只读结果无异常且照片是测试副本后，在 Settings 中勾选写探针，选中至少 2 张测试照片运行 `M0b Probe...`，逐项检查 G1–G6、写入历史、恢复后的原始参数值及 G4 批量隔离；人工确认 G5 UI 响应与 G6 导出交接，并保存 `lr-style-companion-m0b-read-write-*.json`。
7. 若任一门禁失败：保留失败弹窗文字/截图与 JSON 报告，记录 LR 版本、操作步骤和对应项，再回到 `Core/Bridge.lua` 适配并补假 LR 回归测试。在所有 M0b 门禁完成人工签核前，不要把 `verified` / `m0b_passed` 改为 `true`。
8. 能力白名单与字段映射冻结后，再进入后续批量打样/批处理计划。

## 故障排查

- **菜单未出现或插件未启用**：检查 Lightroom Classic 版本是否满足 14.0+，确认添加的是 `LRStyleCompanion.lrplugin` 文件夹本身，并查看 Plug-in Manager 的状态/错误信息。
- **Health 显示 `unauthorized`**：Settings 中的 token 与服务端 `LR_STYLE_TOKEN` 不一致，重新填写保存后再试。
- **Health 显示 `service_unavailable`**：确认 Companion 已启动、端口一致、地址仅使用 loopback；查看服务终端日志。
- **对话框报 `Settings dialog failed`**：记录完整错误文本；属于真实 SDK 接口差异，需要据此修复 `SettingsMenu.lua`。
- **报告未写入**：记录对话框中的 `Report save failed:` 或 `Report not saved:` 文本；不影响摘要，但需要根据错误修复导出路径或权限。
- **写探针失败或参数异常**：立即停止后续写探针；在 Lightroom 中检查该测试照片的历史记录/快照，必要时用快照恢复或放弃该虚拟副本的更改。
