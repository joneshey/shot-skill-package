local Capabilities = require("Core.Capabilities")
local Json = require("Core.Json")

local Probe = {}

local PROBE_NOTE =
  "M0b requires manual sign-off in Lightroom Classic; automated probe results are evidence only and remain unverified."

local GATE_NAMES = {
  G1 = "Selection and PhotoRef",
  G2 = "Develop settings read, write and restore",
  G3 = "Preview retrieval",
  G4 = "Batch write isolation",
  G5 = "Local HTTP health and UI responsiveness",
  G6 = "Review mark and export handoff",
}

local function now_iso()
  return os.date("!%Y-%m-%dT%H:%M:%SZ")
end

local function make_check(name, status, detail)
  return { name = name, status = status, detail = detail }
end

local function gate_status(checks)
  local fail_count = 0
  local pass_count = 0
  local skipped_count = 0
  for _, item in ipairs(checks) do
    if item.status == "fail" then
      fail_count = fail_count + 1
    elseif item.status == "pass" then
      pass_count = pass_count + 1
    elseif item.status == "skipped" then
      skipped_count = skipped_count + 1
    end
  end
  if fail_count > 0 then
    return "fail"
  end
  if pass_count == 0 then
    return "skipped"
  end
  if skipped_count > 0 then
    return "partial"
  end
  return "pass"
end

local function make_gate(id, name, checks)
  return {
    id = id,
    name = name or GATE_NAMES[id],
    status = gate_status(checks),
    checks = checks,
  }
end

local function skipped_gate(id, reason)
  return make_gate(id, GATE_NAMES[id], {
    make_check("selection_unavailable", "skipped", reason),
  })
end

local function error_detail(err, fallback)
  if type(err) == "table" then
    local code = err.code and tostring(err.code) or "error"
    local message = err.message and tostring(err.message) or ""
    if message ~= "" then
      return code .. ": " .. message
    end
    return code
  end
  if err ~= nil then
    return tostring(err)
  end
  return fallback or "unknown error"
end

local function append_checks(target, source)
  for _, item in ipairs(source) do
    target[#target + 1] = item
  end
end

local function field_spec(name)
  for _, spec in ipairs(Capabilities.FIELDS) do
    if spec.name == name then
      return spec
    end
  end
  return nil
end

local function choose_probe_value(original, spec, avoid_value)
  local delta = 0.25
  if spec.value_type == "int" then
    delta = 1
  end
  local candidates = {
    original + delta,
    original - delta,
    original + delta * 2,
    original - delta * 2,
  }
  for _, candidate in ipairs(candidates) do
    local within = candidate >= spec.minimum and candidate <= spec.maximum
    local distinct = candidate ~= original and (avoid_value == nil or candidate ~= avoid_value)
    if within and distinct then
      return candidate
    end
  end
  for _, candidate in ipairs({ spec.minimum, spec.maximum }) do
    local distinct = candidate ~= original and (avoid_value == nil or candidate ~= avoid_value)
    if distinct then
      return candidate
    end
  end
  return nil
end

local function run_write_probe(bridge, photo, probe_field, original_value, spec, snapshot_name, avoid_value, prefix)
  prefix = prefix or ""
  local checks = {}
  local function add(name, status, detail)
    checks[#checks + 1] = make_check(prefix .. name, status, detail)
  end
  local probe_value = choose_probe_value(original_value, spec, avoid_value)
  if probe_value == nil then
    add("probe_value", "fail", "cannot choose a distinct probe value within the allowed range")
    return { ok = false, checks = checks, value = nil }
  end
  add("probe_value", "pass", probe_field .. "=" .. tostring(probe_value))

  local restore_point, restore_point_err = bridge:create_restore_point(photo, snapshot_name)
  if restore_point == nil then
    add("create_restore_point", "fail", error_detail(restore_point_err))
    return { ok = false, checks = checks, value = probe_value }
  end
  add("create_restore_point", "pass", "created snapshot " .. tostring(restore_point.ref))

  local history_name = "LR Style Companion M0b Probe " .. probe_field
  local actions = {
    {
      field = probe_field,
      value = probe_value,
      source = "manual",
      reason = "M0b probe",
    },
  }
  local applied, apply_err = bridge:apply_actions(photo, actions, {
    probe_candidate = true,
    history_name = history_name,
  })
  local apply_ok = applied ~= nil
  if apply_ok then
    add("apply_develop_settings", "pass", history_name)
  else
    add("apply_develop_settings", "fail", error_detail(apply_err))
  end

  if apply_ok then
    local readback, readback_err = bridge:read_back(photo, { probe_field })
    if readback == nil then
      add("readback", "fail", error_detail(readback_err))
    elseif readback[probe_field] == probe_value then
      add("readback", "pass", probe_field .. "=" .. tostring(readback[probe_field]))
    else
      add("readback", "fail", "expected " .. tostring(probe_value) .. " got " .. tostring(readback[probe_field]))
    end
  else
    add("readback", "skipped", "apply did not succeed")
  end

  local restored, restore_err = bridge:restore_snapshot(photo, restore_point)
  if restored then
    add("restore_snapshot", "pass", "restored snapshot " .. tostring(restore_point.ref))
  else
    add("restore_snapshot", "fail", error_detail(restore_err))
  end

  if restored then
    local post_restore, post_err = bridge:read_back(photo, { probe_field })
    if post_restore == nil then
      add("restore_value", "fail", error_detail(post_err))
    elseif post_restore[probe_field] == original_value then
      add("restore_value", "pass", probe_field .. "=" .. tostring(post_restore[probe_field]))
    else
      add("restore_value", "fail",
        "expected " .. tostring(original_value) .. " got " .. tostring(post_restore[probe_field]))
    end
  else
    add("restore_value", "skipped", "restore did not succeed")
  end

  local ok = true
  for _, item in ipairs(checks) do
    if item.status ~= "pass" then
      ok = false
    end
  end
  return { ok = ok, checks = checks, value = probe_value }
end

local function finalize_report(mode, started_at, gates, capabilities, observations)
  if observations ~= nil
    and (observations.write_paths ~= nil or observations.fields ~= nil)
  then
    local updated = Capabilities.apply_probe_results(capabilities, observations)
    if updated ~= nil then
      capabilities = updated
    end
  end
  return {
    schema_version = Capabilities.SCHEMA_VERSION,
    started_at = started_at,
    mode = mode,
    gates = gates,
    capabilities = capabilities,
    verified = false,
    m0b_passed = false,
    note = PROBE_NOTE,
  }
end

function Probe.run(bridge, opts)
  opts = opts or {}
  local allow_writes = opts.allow_writes == true
  local probe_field = opts.probe_field or "Exposure2012"
  local preview_timeout = opts.preview_timeout or 5
  local mode = allow_writes and "read_write" or "read_only"
  local started_at = now_iso()
  local capabilities = bridge:capabilities()
  local spec = field_spec(probe_field)

  local photos, selection_err = bridge:get_selection()
  if photos == nil then
    if type(selection_err) == "table" and selection_err.code == "no_selection" then
      local gates = {
        make_gate("G1", GATE_NAMES.G1, {
          make_check("selection_guard", "pass", "empty selection was blocked with no_selection"),
        }),
      }
      for _, id in ipairs({ "G2", "G3", "G4", "G5", "G6" }) do
        gates[#gates + 1] = skipped_gate(id, "no photo selection is available")
      end
      return finalize_report(mode, started_at, gates, capabilities, nil)
    end
    local reason = "selection failed: " .. error_detail(selection_err)
    local gates = {
      make_gate("G1", GATE_NAMES.G1, {
        make_check("selection_guard", "fail", error_detail(selection_err)),
      }),
    }
    for _, id in ipairs({ "G2", "G3", "G4", "G5", "G6" }) do
      gates[#gates + 1] = skipped_gate(id, reason)
    end
    return finalize_report(mode, started_at, gates, capabilities, nil)
  end

  local photo = photos[1]
  local g1_checks = {}
  g1_checks[#g1_checks + 1] = make_check(
    "selection_guard",
    "pass",
    "explicit selection contains " .. tostring(#photos) .. " photo(s)"
  )
  local primary_ref, photo_ref_err = bridge:photo_ref(photo, 0)
  if primary_ref == nil then
    g1_checks[#g1_checks + 1] = make_check("photo_ref", "fail", error_detail(photo_ref_err))
    g1_checks[#g1_checks + 1] = make_check("selection_order_stable", "skipped", "photo_ref resolution failed")
    local gates = { make_gate("G1", GATE_NAMES.G1, g1_checks) }
    for _, id in ipairs({ "G2", "G3", "G4", "G5", "G6" }) do
      gates[#gates + 1] = skipped_gate(id, "photo reference could not be resolved")
    end
    return finalize_report(mode, started_at, gates, capabilities, nil)
  end
  g1_checks[#g1_checks + 1] = make_check("photo_ref", "pass", primary_ref.photo_key)

  local second_photos, second_selection_err = bridge:get_selection()
  if second_photos == nil then
    g1_checks[#g1_checks + 1] = make_check(
      "selection_order_stable",
      "fail",
      "re-reading selection failed: " .. error_detail(second_selection_err)
    )
  else
    local stable = #second_photos == #photos
    local mismatch_detail = nil
    if stable then
      for index, selected_photo in ipairs(second_photos) do
        local original_ref, original_err = bridge:photo_ref(photos[index], index - 1)
        local reread_ref, reread_err = bridge:photo_ref(selected_photo, index - 1)
        if original_ref == nil then
          stable = false
          mismatch_detail = "original photo_ref failed: " .. error_detail(original_err)
          break
        end
        if reread_ref == nil then
          stable = false
          mismatch_detail = "re-read photo_ref failed: " .. error_detail(reread_err)
          break
        end
        if original_ref.photo_key ~= reread_ref.photo_key then
          stable = false
          mismatch_detail = "selection order changed at position " .. tostring(index)
          break
        end
      end
    else
      mismatch_detail = "selection size changed from " .. tostring(#photos) .. " to " .. tostring(#second_photos)
    end
    if stable then
      g1_checks[#g1_checks + 1] = make_check("selection_order_stable", "pass", "re-read selection kept identity and order")
    else
      g1_checks[#g1_checks + 1] = make_check("selection_order_stable", "fail", mismatch_detail)
    end
  end

  local gates = { make_gate("G1", GATE_NAMES.G1, g1_checks) }

  local observations = {}
  local g2_checks = {}
  local settings, settings_err = bridge:read_develop_settings(photo)
  local settings_ok = settings ~= nil
  if settings_ok then
    g2_checks[#g2_checks + 1] = make_check("read_develop_settings", "pass", "current settings table was read")
  else
    g2_checks[#g2_checks + 1] = make_check("read_develop_settings", "fail", error_detail(settings_err))
  end

  local original_value = nil
  local field_ok = false
  if not settings_ok then
    g2_checks[#g2_checks + 1] = make_check("probe_field_present", "skipped", "settings are unavailable")
  elseif spec == nil then
    g2_checks[#g2_checks + 1] = make_check("probe_field_present", "fail", "probe field is not whitelisted: " .. probe_field)
  elseif settings[probe_field] == nil then
    g2_checks[#g2_checks + 1] = make_check("probe_field_present", "fail", "probe field is missing: " .. probe_field)
  elseif type(settings[probe_field]) ~= "number" then
    g2_checks[#g2_checks + 1] = make_check("probe_field_present", "fail", "probe field is not numeric: " .. probe_field)
  else
    original_value = settings[probe_field]
    field_ok = true
    g2_checks[#g2_checks + 1] = make_check(
      "probe_field_present",
      "pass",
      probe_field .. "=" .. tostring(original_value)
    )
  end

  if allow_writes then
    if field_ok then
      local write_result = run_write_probe(
        bridge,
        photo,
        probe_field,
        original_value,
        spec,
        "LR Style Companion M0b Probe",
        nil,
        ""
      )
      append_checks(g2_checks, write_result.checks)
      local status_value = write_result.ok and "supported" or "unsupported"
      observations.write_paths = { apply_develop_settings = status_value }
      observations.fields = { [probe_field] = status_value }
    else
      g2_checks[#g2_checks + 1] = make_check(
        "write_probe",
        "skipped",
        "probe field is not available for write testing"
      )
    end
  else
    g2_checks[#g2_checks + 1] = make_check("write_probe", "skipped", "allow_writes is false")
  end
  gates[#gates + 1] = make_gate("G2", GATE_NAMES.G2, g2_checks)

  local g3_checks = {}
  local preview_data, preview_err = bridge:request_preview_sync(photo, 512, 512, preview_timeout)
  if type(preview_data) == "string" and preview_data ~= "" then
    g3_checks[#g3_checks + 1] = make_check(
      "preview_bytes",
      "pass",
      "received " .. tostring(#preview_data) .. " preview bytes"
    )
  else
    g3_checks[#g3_checks + 1] = make_check(
      "preview_bytes",
      "fail",
      error_detail(preview_err, "preview did not return JPEG bytes")
    )
  end
  gates[#gates + 1] = make_gate("G3", GATE_NAMES.G3, g3_checks)

  local g4_checks = {}
  if not allow_writes then
    g4_checks[#g4_checks + 1] = make_check("batch_probe", "skipped", "allow_writes is false")
  elseif #photos < 2 then
    g4_checks[#g4_checks + 1] = make_check("batch_probe", "skipped", "requires at least two selected photos")
  else
    local avoid_value = nil
    for index = 1, 2 do
      local target = photos[index]
      local prefix = "photo_" .. tostring(index) .. "_"
      local target_settings, target_read_err = bridge:read_develop_settings(target)
      local target_original = target_settings and target_settings[probe_field] or nil
      if target_settings == nil then
        g4_checks[#g4_checks + 1] = make_check(
          prefix .. "read_develop_settings",
          "fail",
          error_detail(target_read_err)
        )
      elseif spec == nil then
        g4_checks[#g4_checks + 1] = make_check(
          prefix .. "probe_field_present",
          "fail",
          "probe field is not whitelisted: " .. probe_field
        )
      elseif target_original == nil or type(target_original) ~= "number" then
        g4_checks[#g4_checks + 1] = make_check(
          prefix .. "probe_field_present",
          "fail",
          "probe field is missing or non-numeric: " .. probe_field
        )
      else
        local batch_result = run_write_probe(
          bridge,
          target,
          probe_field,
          target_original,
          spec,
          "LR Style Companion M0b Batch " .. tostring(index),
          avoid_value,
          prefix
        )
        append_checks(g4_checks, batch_result.checks)
        if batch_result.value ~= nil and avoid_value == nil then
          avoid_value = batch_result.value
        end
      end
    end
  end
  gates[#gates + 1] = make_gate("G4", GATE_NAMES.G4, g4_checks)

  local g5_checks = {}
  local http = opts.http
  if http == nil then
    g5_checks[#g5_checks + 1] = make_check("service_health", "skipped", "no HTTP client provided")
  else
    local health_call_ok, health_data, health_err = pcall(function()
      return http:health()
    end)
    if not health_call_ok then
      g5_checks[#g5_checks + 1] = make_check(
        "service_health",
        "fail",
        "health check failed: " .. tostring(health_data)
      )
    elseif health_data == nil then
      g5_checks[#g5_checks + 1] = make_check("service_health", "fail", error_detail(health_err))
    elseif type(health_data) ~= "table" then
      g5_checks[#g5_checks + 1] = make_check("service_health", "fail", "health check returned an unexpected response")
    elseif health_data.status ~= nil and health_data.status ~= "ok" then
      g5_checks[#g5_checks + 1] = make_check(
        "service_health",
        "fail",
        "unexpected service status: " .. tostring(health_data.status)
      )
    else
      local detail = "status=" .. tostring(health_data.status or "ok")
      if health_data.service_version ~= nil then
        detail = detail .. ", service_version=" .. tostring(health_data.service_version)
      end
      g5_checks[#g5_checks + 1] = make_check("service_health", "pass", detail)
    end
  end
  g5_checks[#g5_checks + 1] = make_check(
    "ui_responsiveness",
    "manual",
    "verify Lightroom UI remains responsive during local HTTP calls"
  )
  gates[#gates + 1] = make_gate("G5", GATE_NAMES.G5, g5_checks)

  local g6_checks = {}
  if allow_writes then
    local mark_field = opts.review_mark_field or "lr_style_companion_m0b_probe"
    local mark_value = "probe-ok"
    local readback, mark_err = bridge:write_review_mark(photo, mark_field, mark_value)
    if readback == nil then
      g6_checks[#g6_checks + 1] = make_check("review_mark", "fail", error_detail(mark_err))
    elseif readback.value == mark_value then
      local detail = "field=" .. mark_field .. ", value=" .. tostring(readback.value)
      if readback.readback_available == false then
        detail = detail .. " (readback getter unavailable)"
      end
      g6_checks[#g6_checks + 1] = make_check("review_mark", "pass", detail)
    else
      g6_checks[#g6_checks + 1] = make_check(
        "review_mark",
        "fail",
        "expected " .. tostring(mark_value) .. " got " .. tostring(readback.value)
      )
    end
  else
    g6_checks[#g6_checks + 1] = make_check("review_mark", "skipped", "allow_writes is false")
  end
  g6_checks[#g6_checks + 1] = make_check(
    "export_handoff",
    "manual",
    "export handoff requires explicit LR export settings and manual inspection"
  )
  gates[#gates + 1] = make_gate("G6", GATE_NAMES.G6, g6_checks)

  return finalize_report(mode, started_at, gates, capabilities, observations)
end

function Probe.format_json(report)
  if type(report) ~= "table" then
    return nil, { code = "validation_failed", message = "report must be a table" }
  end
  local encoded, encode_err = Json.encode(report)
  if encoded == nil then
    return nil, encode_err or { code = "json_encode_failed", message = "report encoding failed" }
  end
  return encoded
end

function Probe.save_report(report, directory)
  if type(directory) ~= "string" or directory == "" then
    return nil, { code = "validation_failed", message = "report directory must be a non-empty string" }
  end
  local encoded, encode_err = Probe.format_json(report)
  if encoded == nil then
    return nil, encode_err
  end
  if type(io) ~= "table" or type(io.open) ~= "function" then
    return nil, { code = "report_export_failed", message = "Lua file IO is unavailable" }
  end
  local stamp = os.date("!%Y%m%dT%H%M%SZ")
  local mode = "read-only"
  if type(report) == "table" and report.mode == "read_write" then
    mode = "read-write"
  end
  local clean_directory = directory:gsub("[/\\]+$", "")
  local file_name = "lr-style-companion-m0b-" .. mode .. "-" .. stamp .. ".json"
  local path = clean_directory .. "/" .. file_name
  local open_ok, handle, open_err = pcall(io.open, path, "w")
  if not open_ok or handle == nil then
    return nil, {
      code = "report_export_failed",
      message = "cannot open report file: " .. tostring(open_err or path),
    }
  end
  local write_ok, write_err = pcall(function()
    handle:write(encoded)
    handle:write("\n")
    handle:close()
  end)
  if not write_ok then
    pcall(function()
      handle:close()
    end)
    return nil, {
      code = "report_export_failed",
      message = "cannot write report file: " .. tostring(write_err),
    }
  end
  return path
end

function Probe.format_summary(report)
  if type(report) ~= "table" then
    return "LR Style Companion M0b Probe report is unavailable"
  end
  local lines = {
    "LR Style Companion M0b Probe",
    "mode: " .. tostring(report.mode or "unknown"),
    "M0b status: unverified (manual sign-off required)",
  }
  for _, gate in ipairs(report.gates or {}) do
    lines[#lines + 1] = tostring(gate.id) .. " [" .. tostring(gate.status) .. "] " .. tostring(gate.name)
    for _, item in ipairs(gate.checks or {}) do
      if item.status ~= "pass" then
        lines[#lines + 1] = "  - " .. tostring(item.name)
          .. " [" .. tostring(item.status) .. "]: " .. tostring(item.detail or "")
      end
    end
  end
  lines[#lines + 1] = "Note: " .. tostring(report.note or PROBE_NOTE)
  return table.concat(lines, "\n")
end

return Probe
