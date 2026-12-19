import json


FAKE_PROBE_ENV = r"""
local Bridge = require("Core.Bridge")
local Capabilities = require("Core.Capabilities")

local function copy_table(source)
  local target = {}
  for key, value in pairs(source) do
    if type(value) == "table" then
      target[key] = copy_table(value)
    else
      target[key] = value
    end
  end
  return target
end

local function make_photo(config)
  config = config or {}
  local photo = {
    metadata = {
      uuid = config.uuid or "uuid-1",
      fileName = config.file_name or "IMG_0001.CR3",
      path = config.path or "/photos/IMG_0001.CR3",
    },
    settings = {},
    events = {},
    calls = {},
    snapshots = {},
    properties = {},
    preview_bytes = config.preview_bytes or "fake-jpeg-bytes",
    preview_error = config.preview_error,
    apply_throws = config.apply_throws,
  }
  for key, value in pairs(config.settings or {}) do
    photo.settings[key] = value
  end
  function photo:getRawMetadata(key)
    return self.metadata[key]
  end
  function photo:getDevelopSettings()
    if self.read_throws then error("read failed") end
    return self.settings
  end
  function photo:createDevelopSnapshot(name, force)
    table.insert(self.events, "createDevelopSnapshot")
    table.insert(self.calls, { kind = "createDevelopSnapshot", name = name, force = force })
    if self.snapshot_throws then error("snapshot failed") end
    local snapshot = { name = name, settings = copy_table(self.settings) }
    for index, existing in ipairs(self.snapshots) do
      if existing.name == name then
        self.snapshots[index] = snapshot
        return true
      end
    end
    self.snapshots[#self.snapshots + 1] = snapshot
    return true
  end
  function photo:getDevelopSnapshots()
    return self.snapshots
  end
  function photo:applyDevelopSnapshot(snapshot, force)
    table.insert(self.events, "applyDevelopSnapshot")
    table.insert(self.calls, { kind = "applyDevelopSnapshot", snapshot = snapshot, force = force })
    if self.restore_throws then error("restore failed") end
    self.settings = copy_table(snapshot.settings)
    return true
  end
  function photo:applyDevelopSettings(settings, history_name, flatten)
    table.insert(self.events, "applyDevelopSettings")
    table.insert(self.calls, {
      kind = "applyDevelopSettings",
      settings = copy_table(settings),
      history_name = history_name,
      flatten = flatten,
    })
    if self.apply_throws then error("apply failed") end
    for key, value in pairs(settings) do
      self.settings[key] = value
    end
    return true
  end
  function photo:setPropertyForPlugin(plugin, field_id, value)
    table.insert(self.events, "setPropertyForPlugin")
    self.properties[field_id] = value
    return true
  end
  function photo:getPropertyForPlugin(plugin, field_id)
    return self.properties[field_id]
  end
  function photo:requestJpegThumbnail(width, height, callback)
    table.insert(self.events, "requestJpegThumbnail")
    if self.preview_error then
      callback(nil, self.preview_error)
      return true
    end
    callback(self.preview_bytes, nil)
    return true
  end
  return photo
end

local function make_env(config)
  config = config or {}
  local photos = {}
  local photo_configs = config.photos or {
    { settings = { Exposure2012 = 0.2, Contrast2012 = 5, Saturation = 0 } },
  }
  for _, photo_config in ipairs(photo_configs) do
    photos[#photos + 1] = make_photo(photo_config)
  end
  local primary = photos[1]
  if config.empty then
    primary = nil
  end
  local catalog = {
    target_photo = primary,
    target_photos = config.empty and {} or photos,
    get_target_photo_calls = 0,
    get_target_photos_calls = 0,
  }
  function catalog:getTargetPhoto()
    self.get_target_photo_calls = self.get_target_photo_calls + 1
    return self.target_photo
  end
  function catalog:getTargetPhotos()
    self.get_target_photos_calls = self.get_target_photos_calls + 1
    return self.target_photos
  end
  function catalog:withWriteAccessDo(name, callback)
    callback()
    return true
  end
  local env = {
    LrApplication = { activeCatalog = function() return catalog end },
    plugin = { id = "com.lrstylecompanion.plugin" },
    LrTasks = { sleep = function() end },
    lr_version = "14.3",
    platform = "win",
  }
  return env, catalog, photos, Bridge.new(env)
end

local function find_gate(report, id)
  for _, gate in ipairs(report.gates) do
    if gate.id == id then
      return gate
    end
  end
  return nil
end

local function find_check(gate, name)
  for _, item in ipairs(gate.checks) do
    if item.name == name then
      return item
    end
  end
  return nil
end
"""


def test_read_only_probe_skips_writes_and_marks_g2_partial(lua):
    lua.execute(
        FAKE_PROBE_ENV
        + r"""
        local Probe = require("Core.Probe")
        local Capabilities = require("Core.Capabilities")
        local env, catalog, photos, bridge = make_env({})
        local report = Probe.run(bridge, { allow_writes = false, preview_timeout = 1 })
        assert(report.schema_version == "1.0")
        assert(report.mode == "read_only")
        assert(type(report.started_at) == "string" and #report.started_at > 0)
        assert(report.verified == false and report.m0b_passed == false)
        assert(#report.gates == 6)

        assert(find_gate(report, "G1").status == "pass")
        assert(find_gate(report, "G2").status == "partial")
        assert(find_gate(report, "G3").status == "pass")
        assert(find_gate(report, "G4").status == "skipped")
        assert(find_gate(report, "G5").status == "skipped")
        assert(find_gate(report, "G6").status == "skipped")

        local g5_health = find_check(find_gate(report, "G5"), "service_health")
        assert(g5_health and g5_health.status == "skipped")
        local g2_write = find_check(find_gate(report, "G2"), "write_probe")
        assert(g2_write and g2_write.status == "skipped")

        local photo = photos[1]
        for _, event in ipairs(photo.events) do
          assert(event ~= "applyDevelopSettings"
            and event ~= "createDevelopSnapshot"
            and event ~= "applyDevelopSnapshot"
            and event ~= "setPropertyForPlugin")
        end
        assert(photo.settings.Exposure2012 == 0.2)
        assert(Capabilities.field(report.capabilities, "Exposure2012").status == "unverified")
        assert(Capabilities.write_path(report.capabilities, "apply_develop_settings").status == "unverified")
        """
    )


def test_empty_selection_marks_g1_guard_pass_and_rest_skipped(lua):
    lua.execute(
        FAKE_PROBE_ENV
        + r"""
        local Probe = require("Core.Probe")
        local env, catalog, photos, bridge = make_env({ empty = true })
        local report = Probe.run(bridge, { allow_writes = true, preview_timeout = 1 })
        local g1 = find_gate(report, "G1")
        assert(g1.status == "pass")
        local guard = find_check(g1, "selection_guard")
        assert(guard and guard.status == "pass")
        for _, id in ipairs({ "G2", "G3", "G4", "G5", "G6" }) do
          assert(find_gate(report, id).status == "skipped")
        end
        assert(catalog.get_target_photos_calls == 0)
        assert(report.verified == false and report.m0b_passed == false)
        """
    )


def test_write_mode_probe_runs_snapshot_apply_readback_restore_and_marks_capabilities(lua):
    lua.execute(
        FAKE_PROBE_ENV
        + r"""
        local Probe = require("Core.Probe")
        local Capabilities = require("Core.Capabilities")
        local env, catalog, photos, bridge = make_env({})
        local report = Probe.run(bridge, { allow_writes = true, preview_timeout = 1 })
        local photo = photos[1]
        assert(report.mode == "read_write")
        assert(find_gate(report, "G2").status == "pass")
        assert(photo.settings.Exposure2012 == 0.2)

        local create_index, apply_index, restore_index
        for index, event in ipairs(photo.events) do
          if event == "createDevelopSnapshot" then create_index = index end
          if event == "applyDevelopSettings" then apply_index = index end
          if event == "applyDevelopSnapshot" then restore_index = index end
        end
        assert(create_index and apply_index and restore_index)
        assert(create_index < apply_index and apply_index < restore_index)

        local apply_call
        for _, call in ipairs(photo.calls) do
          if call.kind == "applyDevelopSettings" then
            apply_call = call
          end
        end
        assert(apply_call and apply_call.settings.Exposure2012 ~= 0.2)
        assert(apply_call.flatten == false)

        assert(Capabilities.field(report.capabilities, "Exposure2012").status == "supported")
        assert(Capabilities.write_path(report.capabilities, "apply_develop_settings").status == "supported")
        assert(Capabilities.field(report.capabilities, "Contrast2012").status == "unverified")
        assert(find_gate(report, "G6").status == "pass")
        assert(photo.properties.lr_style_companion_m0b_probe == "probe-ok")
        assert(report.verified == false and report.m0b_passed == false)
        """
    )


def test_write_failure_marks_g2_fail_restores_snapshot_and_capability_unsupported(lua):
    lua.execute(
        FAKE_PROBE_ENV
        + r"""
        local Probe = require("Core.Probe")
        local Capabilities = require("Core.Capabilities")
        local env, catalog, photos, bridge = make_env({
          photos = {
            { settings = { Exposure2012 = 0.2 }, apply_throws = true },
          },
        })
        local report = Probe.run(bridge, { allow_writes = true, preview_timeout = 1 })
        local g2 = find_gate(report, "G2")
        assert(g2.status == "fail")
        local apply_check = find_check(g2, "apply_develop_settings")
        assert(apply_check and apply_check.status == "fail")
        assert(apply_check.detail:find("apply_failed", 1, true) ~= nil)

        local photo = photos[1]
        local restore_count = 0
        for _, event in ipairs(photo.events) do
          if event == "applyDevelopSnapshot" then restore_count = restore_count + 1 end
        end
        assert(restore_count == 1)
        assert(photo.settings.Exposure2012 == 0.2)
        assert(Capabilities.field(report.capabilities, "Exposure2012").status == "unsupported")
        assert(Capabilities.write_path(report.capabilities, "apply_develop_settings").status == "unsupported")
        assert(report.verified == false and report.m0b_passed == false)
        """
    )


def test_preview_callback_error_marks_g3_fail(lua):
    lua.execute(
        FAKE_PROBE_ENV
        + r"""
        local Probe = require("Core.Probe")
        local env, catalog, photos, bridge = make_env({
          photos = {
            { settings = { Exposure2012 = 0.2 }, preview_error = "thumbnail failed" },
          },
        })
        local report = Probe.run(bridge, { allow_writes = false, preview_timeout = 1 })
        local g3 = find_gate(report, "G3")
        assert(g3.status == "fail")
        local preview_check = find_check(g3, "preview_bytes")
        assert(preview_check and preview_check.status == "fail")
        assert(preview_check.detail:find("thumbnail failed", 1, true) ~= nil)
        assert(report.verified == false and report.m0b_passed == false)
        """
    )


def test_g5_health_check_success_failure_and_missing_http(lua):
    lua.execute(
        FAKE_PROBE_ENV
        + r"""
        local Probe = require("Core.Probe")
        local Http = require("Core.Http")
        local env, catalog, photos, bridge = make_env({})
        local calls = {}
        local transport = {
          request = function(method, url, headers, body, timeout)
            table.insert(calls, { method = method, url = url, headers = headers })
            return { status = 200, headers = {}, body = '{"status":"ok","service_version":"0.1.0"}' }
          end,
        }
        local http = Http.new({ base_url = "http://127.0.0.1:8765", token = "tok", transport = transport })
        local ok_report = Probe.run(bridge, { allow_writes = false, preview_timeout = 1, http = http })
        assert(find_gate(ok_report, "G5").status == "pass")
        local ok_health = find_check(find_gate(ok_report, "G5"), "service_health")
        assert(ok_health and ok_health.status == "pass")
        assert(#calls == 1 and calls[1].method == "GET")
        assert(calls[1].url == "http://127.0.0.1:8765/v1/health")
        assert(calls[1].headers["Authorization"] == "Bearer tok")

        local failing_transport = {
          request = function(method, url, headers, body, timeout)
            return {
              status = 503,
              headers = {},
              body = '{"error":{"code":"service_unavailable","message":"service is down"}}',
            }
          end,
        }
        local failing_http = Http.new({
          base_url = "http://127.0.0.1:8765",
          token = "tok",
          transport = failing_transport,
        })
        local fail_report = Probe.run(bridge, {
          allow_writes = false,
          preview_timeout = 1,
          http = failing_http,
        })
        assert(find_gate(fail_report, "G5").status == "fail")
        local fail_health = find_check(find_gate(fail_report, "G5"), "service_health")
        assert(fail_health and fail_health.status == "fail")
        assert(fail_health.detail:find("service_unavailable", 1, true) ~= nil)

        local no_http_report = Probe.run(bridge, { allow_writes = false, preview_timeout = 1 })
        assert(find_gate(no_http_report, "G5").status == "skipped")
        """
    )


def test_batch_probe_uses_distinct_values_for_two_photos_and_restores_both(lua):
    lua.execute(
        FAKE_PROBE_ENV
        + r"""
        local Probe = require("Core.Probe")
        local env, catalog, photos, bridge = make_env({
          photos = {
            { uuid = "uuid-1", settings = { Exposure2012 = 0.2 } },
            { uuid = "uuid-2", settings = { Exposure2012 = 0.4 } },
          },
        })
        local report = Probe.run(bridge, { allow_writes = true, preview_timeout = 1 })
        assert(find_gate(report, "G4").status == "pass")
        assert(photos[1].settings.Exposure2012 == 0.2)
        assert(photos[2].settings.Exposure2012 == 0.4)

        local p1_applies, p2_applies = {}, {}
        for _, call in ipairs(photos[1].calls) do
          if call.kind == "applyDevelopSettings" then
            p1_applies[#p1_applies + 1] = call
          end
        end
        for _, call in ipairs(photos[2].calls) do
          if call.kind == "applyDevelopSettings" then
            p2_applies[#p2_applies + 1] = call
          end
        end
        assert(#p1_applies == 2 and #p2_applies == 1)
        local batch_value_1 = p1_applies[2].settings.Exposure2012
        local batch_value_2 = p2_applies[1].settings.Exposure2012
        assert(batch_value_1 ~= nil and batch_value_2 ~= nil and batch_value_1 ~= batch_value_2)
        """
    )


def test_format_summary_lists_gates_and_non_pass_details_without_claiming_pass(lua):
    lua.execute(
        FAKE_PROBE_ENV
        + r"""
        local Probe = require("Core.Probe")
        local env, catalog, photos, bridge = make_env({
          photos = {
            { settings = { Exposure2012 = 0.2 }, preview_error = "thumbnail failed" },
          },
        })
        local report = Probe.run(bridge, { allow_writes = false, preview_timeout = 1 })
        local summary = Probe.format_summary(report)
        for _, id in ipairs({ "G1", "G2", "G3", "G4", "G5", "G6" }) do
          assert(summary:find(id, 1, true) ~= nil)
        end
        assert(summary:find("allow_writes is false", 1, true) ~= nil)
        assert(summary:find("thumbnail failed", 1, true) ~= nil)
        assert(summary:find("unverified", 1, true) ~= nil)
        assert(summary:lower():find("m0b passed", 1, true) == nil)
        """
    )


def test_probe_format_json_and_save_report(lua, tmp_path):
    lua.globals()._TEST_TEMP_DIR = tmp_path.as_posix()
    lua.execute(
        r"""
        local Probe = require("Core.Probe")

        local bad, bad_err = Probe.format_json("not a report")
        assert(bad == nil and bad_err.code == "validation_failed")

        local report = {
          schema_version = "m0b-probe-v1",
          mode = "read_write",
          verified = false,
          m0b_passed = false,
          gates = { { id = "G1", status = "pass", checks = {} } },
          capabilities = { fields = {} },
        }
        local encoded, encode_err = Probe.format_json(report)
        assert(encode_err == nil and type(encoded) == "string")
        assert(encoded:find('"mode":"read_write"', 1, true) ~= nil)
        assert(encoded:find('"m0b_passed":false', 1, true) ~= nil)

        local no_dir, no_dir_err = Probe.save_report(report, "")
        assert(no_dir == nil and no_dir_err.code == "validation_failed")

        local path, save_err = Probe.save_report(report, _TEST_TEMP_DIR)
        assert(save_err == nil and type(path) == "string")
        assert(path:find("lr-style-companion-m0b-read-write-", 1, true) ~= nil)

        local missing, missing_err = Probe.save_report(report, _TEST_TEMP_DIR .. "/missing/sub")
        assert(missing == nil and missing_err.code == "report_export_failed")
        """
    )
    reports = list(tmp_path.glob("lr-style-companion-m0b-read-write-*.json"))
    assert len(reports) == 1
    payload = json.loads(reports[0].read_text(encoding="utf-8"))
    assert payload["mode"] == "read_write"
    assert payload["verified"] is False and payload["m0b_passed"] is False
    assert payload["gates"][0]["id"] == "G1"
