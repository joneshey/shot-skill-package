# LR 插件壳、LrBridge 适配层与 M0b 探针实现计划（Plan 2）

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在没有 Lightroom Classic 真机的情况下实现插件侧代码层：插件清单与菜单壳、Lua JSON/HTTP 客户端、能力矩阵、`LrBridge` SDK 隔离层，以及可注入的 M0b 探针；所有真实 LR 调用只存在于 `LrBridge`，并用假 LR 环境做离线契约测试。

**Architecture:** `lightroom-plugin/LRStyleCompanion.lrplugin/` 是薄 Lua 插件，只做 UI 入口、SDK 读写和本地 HTTP 调用。`Core/Json.lua` 与 `Core/Http.lua` 负责 Companion Service 协议通信；`Core/Capabilities.lua` 维护字段白名单和写路径状态；`Core/Bridge.lua` 通过注入的 LR 环境表隔离所有 SDK API；`Core/Probe.lua` 按 G1–G6 收集证据并输出报告。所有模块兼容 Lua 5.1，通过 `lupa` 嵌入运行时离线测试。

**Tech Stack:** Lua 5.1 兼容语法、Lightroom Classic 14.x 插件 SDK（代码假设，未真机验证）、Python 3.13 + pytest + Lupa（仅测试）。

**Spec:**
- `requirements.md`
- `m0a-lr-sdk-capability.md`
- `docs/superpowers/specs/2026-12-18-lr-style-plugin-interface-design.md`

## Global Constraints

- 没有 Lightroom Classic 环境；**不得**声称 M0a 之外的 M0b 真机验证通过。报告中的 `verified` / `m0b_passed` 默认为 `false`。
- 所有 LR SDK 访问必须隔离在 `Core/Bridge.lua` 的注入环境对象 `env` 中；其他 Lua 模块不得直接使用 LR SDK 全局。
- 插件不进行像素计算、模型推理、长时间网络等待；不读写 LR Catalog，不修改原图。
- 本地服务地址默认 `http://127.0.0.1:8765`，`Core/Http.lua` 默认拒绝非 loopback 地址；token 只放在 `Authorization: Bearer` 请求头。
- Lua 代码必须兼容 Lua 5.1（不使用 `goto`、`//`、位运算操作符、`table.unpack`）。
- 不复制 SDK 文档或示例代码到仓库。
- 使用 `lupa` 的 `lua51` 运行时验证 Lua 模块；不引入系统级 Lua 安装依赖。
- 每个任务先写失败测试，再实现，测试通过后提交。

## 文件地图

| 路径 | 职责 |
|---|---|
| `lightroom-plugin/LRStyleCompanion.lrplugin/Info.lua` | Lightroom 插件清单与菜单注册 |
| `lightroom-plugin/LRStyleCompanion.lrplugin/ProbeMenu.lua` | M0b 探针菜单入口 |
| `lightroom-plugin/LRStyleCompanion.lrplugin/HealthMenu.lua` | Companion 健康检查菜单入口 |
| `lightroom-plugin/LRStyleCompanion.lrplugin/Core/Config.lua` | 从 `LrPrefs` 构造服务配置 |
| `lightroom-plugin/LRStyleCompanion.lrplugin/Core/Json.lua` | Lua JSON 编解码（Lua 5.1 兼容） |
| `lightroom-plugin/LRStyleCompanion.lrplugin/Core/Http.lua` | `LrHttp` 适配、Bearer token、错误解析、multipart |
| `lightroom-plugin/LRStyleCompanion.lrplugin/Core/Capabilities.lua` | 字段白名单、写路径优先级、探针状态合成 |
| `lightroom-plugin/LRStyleCompanion.lrplugin/Core/Bridge.lua` | `LrBridge` SDK 隔离适配层 |
| `lightroom-plugin/LRStyleCompanion.lrplugin/Core/Probe.lua` | G1–G6 探针检查与报告格式化 |
| `lightroom-plugin/README.md` | 插件安装、菜单、M0b 边界说明 |
| `services/companion/pyproject.toml` | dev 依赖增加 `lupa>=2.0` |
| `services/companion/tests/plugin/conftest.py` | Lua 5.1 运行时与插件模块加载 fixture |
| `services/companion/tests/plugin/test_json_lua.py` | JSON 模块测试 |
| `services/companion/tests/plugin/test_http_lua.py` | HTTP 模块测试 |
| `services/companion/tests/plugin/test_capabilities_lua.py` | 能力矩阵测试 |
| `services/companion/tests/plugin/test_bridge_lua.py` | Bridge 假 LR 环境测试 |
| `services/companion/tests/plugin/test_probe_lua.py` | Probe 报告与探针测试 |
| `services/companion/tests/plugin/test_plugin_shell.py` | Info/菜单壳离线加载测试 |

---

### Task 1: 插件清单、配置与 Lua 嵌入测试基线

**Files:**
- Create: `lightroom-plugin/LRStyleCompanion.lrplugin/Info.lua`
- Create: `lightroom-plugin/LRStyleCompanion.lrplugin/Core/Config.lua`
- Modify: `services/companion/pyproject.toml`
- Create: `services/companion/tests/plugin/conftest.py`
- Create: `services/companion/tests/plugin/test_plugin_shell.py`
- Test: `services/companion/tests/plugin/test_plugin_shell.py`

**Interfaces:**
- Produces: `Info.lua` 返回插件清单表；`Config.from_prefs(prefs) -> { base_url, token, timeout }`；`Config.http(prefs, transport) -> Http | nil, err`。
- Produces: pytest fixture `lua` 返回 Lua 5.1 runtime，`package.path` 已包含插件根目录。

- [ ] **Step 1: 写失败测试**

```python
# test_plugin_shell.py 核心断言
def test_info_manifest_metadata(lua):
    lua.execute('''
      local info = dofile(_PLUGIN_ROOT .. "/Info.lua")
      assert(info.LrToolkitIdentifier == "com.lrstylecompanion.plugin")
      assert(info.LrPluginName == "LR Style Companion")
      assert(type(info.LrLibraryMenuItems) == "table" and #info.LrLibraryMenuItems == 2)
      assert(info.LrLibraryMenuItems[1].file == "ProbeMenu.lua")
      assert(info.LrLibraryMenuItems[2].file == "HealthMenu.lua")
    ''')

def test_config_defaults_and_overrides(lua):
    lua.execute('''
      local Config = require("Core.Config")
      local cfg = Config.from_prefs({})
      assert(cfg.base_url == "http://127.0.0.1:8765")
      assert(cfg.token == "")
      assert(cfg.timeout == 15)
      local custom = Config.from_prefs({
        serviceUrl = "http://127.0.0.1:9000/",
        serviceToken = "abc",
        serviceTimeout = 30,
      })
      assert(custom.base_url == "http://127.0.0.1:9000")
      assert(custom.token == "abc" and custom.timeout == 30)
    ''')
```

- [ ] **Step 2: 运行测试确认失败**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv sync
uv run pytest tests/plugin/test_plugin_shell.py -v
```
Expected: FAIL（插件文件与 `lupa` fixture 不存在/模块加载失败）。

- [ ] **Step 3: 实现最小代码**

`Info.lua`：
```lua
return {
  LrSdkVersion = 14.3,
  LrSdkMinimumVersion = 14.0,
  LrToolkitIdentifier = "com.lrstylecompanion.plugin",
  LrPluginName = "LR Style Companion",
  LrPluginInfoProvider = "PluginInfoProvider.lua",
  VERSION = { major = 0, minor = 1, revision = 0, build = 1 },
  LrLibraryMenuItems = {
    { title = "LR Style Companion: M0b Probe...", file = "ProbeMenu.lua", enabledWhen = "photoSelected" },
    { title = "LR Style Companion: Check Service Health...", file = "HealthMenu.lua" },
  },
}
```

`Core/Config.lua`：默认地址、token、超时；`from_prefs` 去除尾部 `/`；`http` 延迟 `require("Core.Http")` 并调用 `Http.new`。

`conftest.py`：用 `lupa.lua51.LuaRuntime(unpack_returned_tuples=True)` 创建 runtime，设置 `package.path` 并把 `_PLUGIN_ROOT` 注入全局变量，fixture 名为 `lua`。

- [ ] **Step 4: 运行测试确认通过**

Run:
```bash
uv run pytest tests/plugin/test_plugin_shell.py -v
```
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add services/companion/pyproject.toml services/companion/uv.lock services/companion/tests/plugin lightroom-plugin
git commit -m "feat: scaffold Lightroom plugin manifest and Lua test harness"
```

---

### Task 2: Lua JSON 编解码模块

**Files:**
- Create: `lightroom-plugin/LRStyleCompanion.lrplugin/Core/Json.lua`
- Test: `services/companion/tests/plugin/test_json_lua.py`

**Interfaces:**
- Produces: `Json.encode(value) -> string`；`Json.decode(text) -> value | error`；`Json.array(t)`；`Json.object(t)`；`Json.null` 哨兵；`Json.is_array(t)`。
- 约定：对象键按字典序输出；数组使用 `Json.array` 或连续整数键识别；空表默认编码为 `{}`；`Json.null` 编码为 `null`。

- [ ] **Step 1: 写失败测试**

测试覆盖：
1. 嵌套对象 + 数组 + bool + number + null 编解码往返；数组顺序保持；`null` 解码为 `Json.null`。
2. 字符串转义（引号、反斜杠、换行、制表符）与 `\u4e2d` 解码为 UTF-8；UTF-8 原样往返。
3. 空数组保留为数组（`Json.array({})`），空对象保留为对象。
4. `Json.decode("not json")` 返回 `nil, err`，`err.code == "invalid_json"`；尾随垃圾字符报错。
5. 顶层非法类型（函数）编码返回 `nil, err`。

- [ ] **Step 2: 运行测试确认失败**

Run:
```bash
uv run pytest tests/plugin/test_json_lua.py -v
```
Expected: FAIL（`Core.Json` 模块不存在）。

- [ ] **Step 3: 实现**

使用递归下降解析器与确定性编码器；Lua 5.1 兼容。实现要点：
- 编码：`nil`/`Json.null` → `null`；boolean；number 拒绝 NaN/Inf；string 逐字节转义控制字符；table 检测数组/对象，对象键排序。
- 解码：跳过空白；解析对象、数组、字符串（含 `\" \\ \/ \b \f \n \r \t \uXXXX` 与代理对）、数字、`true/false/null`；失败返回 `nil, { code = "invalid_json", message = ... }`。
- 不依赖 `LrJson` 或其他 SDK 模块。

- [ ] **Step 4: 运行测试确认通过**

Run:
```bash
uv run pytest tests/plugin/test_json_lua.py -v
```
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add lightroom-plugin/LRStyleCompanion.lrplugin/Core/Json.lua services/companion/tests/plugin/test_json_lua.py
git commit -m "feat: add Lua 5.1 JSON codec for plugin protocol"
```

---

### Task 3: 本地服务 HTTP 客户端

**Files:**
- Create: `lightroom-plugin/LRStyleCompanion.lrplugin/Core/Http.lua`
- Test: `services/companion/tests/plugin/test_http_lua.py`

**Interfaces:**
- Consumes: `Core.Json`。
- Produces:
  - `Http.new(opts) -> http | nil, err`，`opts = { base_url, token, timeout, transport, allow_non_loopback }`；
  - `Http.live_transport(LrHttp) -> transport`；
  - `Http:get(path) -> data | nil, err`；
  - `Http:post(path, payload) -> data | nil, err`；
  - `Http:post_multipart(path, parts) -> data | nil, err`；
  - `Http:health() -> data | nil, err`。
- transport 接口：`transport.request(method, url, headers, body, timeout) -> { status=number, headers=table|nil, body=string } | nil, error_text`。

- [ ] **Step 1: 写失败测试**

测试覆盖：
1. GET 健康检查拼接 URL、携带 `Authorization: Bearer <token>` 与 `Accept: application/json`、解析 JSON。
2. POST 使用 `Content-Type: application/json` 和确定性 JSON body。
3. 非 2xx 解析 Companion 错误体 `{ "error": { "code", "message", "details" } }` 返回 `nil, err`（保留 `status`、`code`）。
4. 无 token 时不发送 `Authorization`。
5. 非 loopback `base_url` 被拒绝为 `validation_failed`；`allow_non_loopback=true` 才允许。
6. transport 抛错/返回 nil 归一为 `service_unavailable`；非 JSON 2xx 响应归一为 `invalid_response`。
7. multipart 将 parts 原样交给 transport 的 `POST_MULTIPART`。

- [ ] **Step 2: 运行测试确认失败**

Run:
```bash
uv run pytest tests/plugin/test_http_lua.py -v
```
Expected: FAIL（`Core.Http` 不存在）。

- [ ] **Step 3: 实现**

要点：
- `base_url` 去尾 `/`，loopback 正则只接受 `http://127.0.0.1[:port]` 与 `http://localhost[:port]`。
- 统一 `_request`：`pcall` 包裹 transport；检查 status；2xx 解析 JSON（空 body 返回 `{}`）；非 2xx 提取 `error` 对象。
- `live_transport(LrHttp)`：`GET` 调 `LrHttp.get(url, headers, timeout)`，`POST` 调 `LrHttp.post(url, body, headers, timeout)`，`POST_MULTIPART` 调 `LrHttp.postMultipart(url, body, headers, timeout)`；返回 `{ status, headers, body }`。
- 不在模块顶层调用 `import`；由调用方注入 transport。

- [ ] **Step 4: 运行测试确认通过**

Run:
```bash
uv run pytest tests/plugin/test_http_lua.py -v
```
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add lightroom-plugin/LRStyleCompanion.lrplugin/Core/Http.lua services/companion/tests/plugin/test_http_lua.py
git commit -m "feat: add loopback HTTP client for companion service"
```

---

### Task 4: 能力矩阵与字段白名单

**Files:**
- Create: `lightroom-plugin/LRStyleCompanion.lrplugin/Core/Capabilities.lua`
- Test: `services/companion/tests/plugin/test_capabilities_lua.py`

**Interfaces:**
- Produces:
  - `Capabilities.SCHEMA_VERSION = "1.0"`；
  - `Capabilities.STATUS`（`supported / experimental / unsupported / unverified`）；
  - `Capabilities.WRITE_PATH_PRIORITY = { "apply_develop_settings", "plugin_preset", "develop_controller" }`；
  - `Capabilities.FIELDS`（`Exposure2012` adaptive number -5..5；`Contrast2012` shared int -100..100；`Saturation` shared int -100..100）；
  - `Capabilities.FORBIDDEN_FIELDS`（`MaskGroupBasedCorrections`）；
  - `Capabilities.default_report(meta) -> report`（所有状态 `unverified`，`verified=false`，`m0b_passed=false`）；
  - `Capabilities.field(report, name) -> entry | nil`；
  - `Capabilities.write_path(report, id) -> entry | nil`；
  - `Capabilities.apply_probe_results(report, observations) -> report | nil, err`；
  - `Capabilities.choose_write_path(report) -> entry | nil, err`（只选 `supported`，按优先级）；
  - `Capabilities.is_field_writable(report, name) -> boolean`（仅 `supported` 且不在 forbidden）。
- observations 结构：`{ lr_version?, platform?, write_paths? = { [id] = status }, fields? = { [name] = status } }`。

- [ ] **Step 1: 写失败测试**

测试覆盖：
1. 默认报告三项写路径均为 `unverified`，`choose_write_path` 失败为 `capability_missing`。
2. 白名单字段与 Companion `policy_payload` 一致（字段名、分类、数值类型、范围）；`MaskGroupBasedCorrections` 不可写。
3. `apply_probe_results` 更新状态并保留未观察项为 `unverified`；保留 `verified=false`、`m0b_passed=false`。
4. `choose_write_path` 只选 `supported`，按 `apply_develop_settings > plugin_preset > develop_controller` 优先级；`experimental` 不会自动选中。
5. 非法 status / 未知字段/写路径 id 返回 `validation_failed`。

- [ ] **Step 2: 运行测试确认失败**

Run:
```bash
uv run pytest tests/plugin/test_capabilities_lua.py -v
```
Expected: FAIL（`Core.Capabilities` 不存在）。

- [ ] **Step 3: 实现**

复制默认报告时做深拷贝；`apply_probe_results` 返回新表不修改入参；状态值必须属于 `Capabilities.STATUS` 集合；字段和写路径 id 必须存在。

- [ ] **Step 4: 运行测试确认通过**

Run:
```bash
uv run pytest tests/plugin/test_capabilities_lua.py -v
```
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add lightroom-plugin/LRStyleCompanion.lrplugin/Core/Capabilities.lua services/companion/tests/plugin/test_capabilities_lua.py
git commit -m "feat: define plugin capability manifest and field whitelist"
```

---

### Task 5: LrBridge 适配层与假 LR 契约测试

**Files:**
- Create: `lightroom-plugin/LRStyleCompanion.lrplugin/Core/Bridge.lua`
- Test: `services/companion/tests/plugin/test_bridge_lua.py`

**Interfaces:**
- Consumes: `Core.Capabilities`。
- Produces: `Bridge.new(env) -> bridge`；`Bridge.lightroom_env() -> env`（只在 LR 中通过全局 `import` 收集 SDK 模块）；
- 方法：
  - `bridge:capabilities() -> report`
  - `bridge:get_selection() -> photos | nil, err`（`getTargetPhoto()` 为 nil 直接 `no_selection`，不读取 `getTargetPhotos()`）
  - `bridge:photo_ref(photo, group_order) -> ref | nil, err`
  - `bridge:read_develop_settings(photo) -> settings | nil, err`
  - `bridge:create_restore_point(photo, name) -> restore_point | nil, err`
  - `bridge:apply_actions(photo, actions, opts) -> actions | nil, err`
  - `bridge:read_back(photo, fields) -> values | nil, err`
  - `bridge:restore_snapshot(photo, snapshot_ref) -> true | nil, err`
  - `bridge:write_review_mark(photo, field_id, value) -> readback | nil, err`
  - `bridge:request_preview(photo, width, height, on_result) -> request_ref | nil, err`
  - `bridge:request_preview_sync(photo, width, height, timeout_seconds) -> bytes | nil, err`
  - `bridge:export_photos(photos, export_settings) -> renditions | nil, err`

- [ ] **Step 1: 写失败测试**

用一个 Lua 假 LR 环境表覆盖：
1. 空选区：`getTargetPhoto()` 返回 nil 时 `get_selection` 返回 `no_selection`，且 `getTargetPhotos()` 未被调用。
2. 有选区：返回两张照片；`photo_ref` 产出 `photo_key / lr_uuid / file_name / original_path / group_order`；缺少身份信息返回 `photo_unresolved`。
3. `read_develop_settings` 返回表；SDK 抛错返回 `service_unavailable`。
4. `create_restore_point` 调用 `createDevelopSnapshot(name, true)` 并保存 `before_values`。
5. `apply_actions`：缺少 capabilities 时拒绝；未支持字段/路径返回 `capability_missing`；`probe_candidate=true` 时允许调用 `applyDevelopSettings(settings, history_name, false)`；SDK 抛错返回 `apply_failed`。
6. `read_back` 只返回请求字段的实际值；`restore_snapshot` 通过 `getDevelopSnapshots` 找到同名快照并调用 `applyDevelopSnapshot`；找不到返回 `snapshot_unavailable`。
7. `write_review_mark` 调用 `setPropertyForPlugin(plugin, field, tostring(value))` 并回读。
8. `request_preview_sync` 对同步回调返回 JPEG 字符串；回调 error 返回 `preview_unavailable`。
9. `export_photos` 调用 `LrExportSession`、执行导出并收集 rendition 路径；缺少模块返回 `capability_missing`。

- [ ] **Step 2: 运行测试确认失败**

Run:
```bash
uv run pytest tests/plugin/test_bridge_lua.py -v
```
Expected: FAIL（`Core.Bridge` 不存在）。

- [ ] **Step 3: 实现**

要点：
- 所有 SDK 调用经 `pcall` 包裹并映射错误码；错误表 `{ code, message, details? }`。
- `photo_ref` 身份优先 `photo:getRawMetadata("uuid")`，回退 `photo.localIdentifier`；`original_path` 与 `file_name` 来自 raw metadata；`photo_key` 由 `lr_uuid` 做字符清洗并截断到 64 字符。
- `apply_actions` 检查字段白名单与 capabilities（除非 `opts.probe_candidate == true`）；只实现 `apply_develop_settings` 路径，其余返回 `capability_missing` 并在 detail 注明未实现。
- `restore_snapshot` 兼容快照对象 `.name` 或 `:getName()`。
- `request_preview` 保存请求引用直到回调，避免被 GC 提前回收。
- `lightroom_env()` 使用 `pcall(import, name)` 收集 `LrApplication`、`LrTasks`、`LrExportSession`、`LrExportSettings`、`LrSystemInfo`、`LrDevelopController`，并把 `_PLUGIN` 放入 `plugin`。

- [ ] **Step 4: 运行测试确认通过**

Run:
```bash
uv run pytest tests/plugin/test_bridge_lua.py -v
```
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add lightroom-plugin/LRStyleCompanion.lrplugin/Core/Bridge.lua services/companion/tests/plugin/test_bridge_lua.py
git commit -m "feat: add LrBridge SDK isolation layer with fake-LR tests"
```

---

### Task 6: M0b 探针与能力观测

**Files:**
- Create: `lightroom-plugin/LRStyleCompanion.lrplugin/Core/Probe.lua`
- Test: `services/companion/tests/plugin/test_probe_lua.py`

**Interfaces:**
- Consumes: `Core.Capabilities`；bridge 接口见 Task 5。
- Produces: `Probe.run(bridge, opts) -> report`；`Probe.format_summary(report) -> string`；
- `opts` 支持 `{ allow_writes = false, probe_field = "Exposure2012", preview_timeout = 5, http = <Core.Http> }`。
- 报告结构：
  - `schema_version`、`started_at`、`mode`（`read_only` | `read_write`）、`gates`（G1–G6）、`capabilities`、`verified=false`、`m0b_passed=false`、`note`。
  - 每个 gate：`{ id, name, status = "pass"|"fail"|"skipped"|"partial", checks = { { name, status, detail } } }`。
  - check 状态：`pass | fail | skipped | manual`。

- [ ] **Step 1: 写失败测试**

测试覆盖：
1. 读模式（`allow_writes=false`）有选区、read settings、preview 正常时：G1/G3 pass；G2 因写检查跳过为 `partial` 或 `pass`（依 checks 定义），未调用 `applyDevelopSettings`/`createDevelopSnapshot`；报告中 `m0b_passed=false`。
2. 无选区时：G1 记录空选区守卫 pass，其余 gate 为 `skipped`；报告仍标记未验证。
3. 写模式（`allow_writes=true`）验证调用顺序：`createRestorePoint -> apply_actions -> read_back -> restore_snapshot`，且探针字段值被临时修改后恢复；回调返回错误时对应 gate `fail`。
4. G5 带 `http` 时调用 `/v1/health`，成功记 pass、失败记 fail；没有 `http` 时记 skipped。
5. `format_summary` 包含每个 gate id 和非 pass 检查详情；不出现“M0b passed”。

- [ ] **Step 2: 运行测试确认失败**

Run:
```bash
uv run pytest tests/plugin/test_probe_lua.py -v
```
Expected: FAIL（`Core.Probe` 不存在）。

- [ ] **Step 3: 实现**

要点：
- G1：选区守卫、`photo_ref` 解析、重取选区顺序稳定性。
- G2：读取 Develop 设置、探针字段存在性；仅 `allow_writes=true` 时执行 `create_restore_point -> apply_actions(probe_candidate=true) -> read_back -> restore_snapshot`，无论成功失败都尝试恢复。
- G3：调用 `request_preview_sync` 检查非空 JPEG 字节。
- G4：仅在写模式且选区不少于 2 张时对前两张使用不同值做同样写/回读/恢复探针，否则 skipped。
- G5：可选 HTTP 健康检查 + 一条 `manual` UI 响应性检查。
- G6：写模式下调用 `write_review_mark` 探针字段；导出检查记录 `manual`（需要显式导出配置）。
- 根据探针观测构造 `Capabilities.apply_probe_results` 参数；仅当写检查通过时标记对应字段/路径 `supported`，失败标记 `unsupported`，未执行保持未观察。报告 `verified` 与 `m0b_passed` 恒为 `false`，`note` 说明需人工 M0b 签核。

- [ ] **Step 4: 运行测试确认通过**

Run:
```bash
uv run pytest tests/plugin/test_probe_lua.py -v
```
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add lightroom-plugin/LRStyleCompanion.lrplugin/Core/Probe.lua services/companion/tests/plugin/test_probe_lua.py
git commit -m "feat: add M0b probe runner and capability observations"
```

---

### Task 7: 插件菜单壳、README 与全量验证

**Files:**
- Create: `lightroom-plugin/LRStyleCompanion.lrplugin/ProbeMenu.lua`
- Create: `lightroom-plugin/LRStyleCompanion.lrplugin/HealthMenu.lua`
- Create: `lightroom-plugin/LRStyleCompanion.lrplugin/PluginInfoProvider.lua`
- Create: `lightroom-plugin/README.md`
- Modify: `services/companion/tests/plugin/test_plugin_shell.py`
- Test: 全量 `services/companion/tests`

**Interfaces:**
- 菜单文件在 Lightroom 中通过 `import` 获取 `LrDialogs`、`LrTasks`、`LrPrefs`、`LrPathUtils`、`LrHttp`；用 `LrTasks.startAsyncTask` 执行探针/健康检查，结果用 `LrDialogs.message` 展示。
- `PluginInfoProvider.lua` 返回 `{ sectionsForTopOfDialog = ... }` 或等价只读信息，展示插件版本与 M0b 未验证提示（按 LR 插件信息提供者约定实现，M0b 真机检查）。

- [ ] **Step 1: 写失败测试**

在 Lupa 中注入假 `import`、`_PLUGIN`、`LrTasks.startAsyncTask`（同步执行）、`LrPrefs.prefsForPlugin`、`LrDialogs.message`、`LrPathUtils.child`，加载并执行 `ProbeMenu.lua` / `HealthMenu.lua`：
- ProbeMenu 触发一次 `Probe.run` 并显示包含 `G1` 的消息；
- HealthMenu 收到健康响应后显示 `ok`；服务错误显示错误消息；
- 加载 `PluginInfoProvider.lua` 不报错。

- [ ] **Step 2: 运行测试确认失败**

Run:
```bash
uv run pytest tests/plugin/test_plugin_shell.py -v
```
Expected: FAIL（菜单文件不存在）。

- [ ] **Step 3: 实现菜单与 README**

菜单入口内联 `setup_package_path`（用 `LrPathUtils.child(_PLUGIN.path, "?.lua")`）；```ProbeMenu.lua``` 默认 `allow_writes = false`（读 prefs 的 `allowWriteProbe == true` 才允许写探针）；```HealthMenu.lua``` 使用 `Config.http(prefs, Http.live_transport(LrHttp))` 调 `/v1/health` 并用 `LrDialogs.message` 显示结果。

`lightroom-plugin/README.md` 说明：
- 安装：将 `LRStyleCompanion.lrplugin` 复制/链接到 Lightroom 插件目录，或通过 Plug-in Manager 添加。
- 菜单功能、服务地址/token 的 `LrPrefs` 键名（`serviceUrl`、`serviceToken`、`serviceTimeout`）。
- 离线已验证范围（JSON/HTTP/Capabilities/Bridge fake/Probe）与未验证范围（真实 LR SDK、M0b G1–G6、真实 HTTP、真实插件加载、导出）。
- 后续 M0b 真机接入步骤：在 LR 中加载 → 运行只读探针 → 勾选写探针并选测试照片 → 恢复与修复记录。

- [ ] **Step 4: 运行全量测试与语法加载检查**

Run:
```bash
cd "E:/personal/newDemo/unused_but_done/shot-skill-package/services/companion"
uv run pytest -q
```
Expected: 全部 passed（原 27 个 + 新增 plugin 测试）。

- [ ] **Step 5: 提交**

```bash
git add lightroom-plugin services/companion
git commit -m "feat: add plugin menu shell and offline plugin verification"
```

---

## Plan 2 完成定义

- 插件目录包含可直接放入 LR 的 `.lrplugin` 结构、菜单入口和 Core 模块。
- Lua 5.1 嵌入运行时下 JSON、HTTP、Capabilities、Bridge、Probe 全部离线测试通过。
- 真实 LR 调用仅存在于 `Bridge.lua`；无任何测试或文档声称 M0b 真机通过。
- 后续拿到 LR 环境后，执行 M0b 探针、修复 SDK 差异，再进入 Plan 3。
