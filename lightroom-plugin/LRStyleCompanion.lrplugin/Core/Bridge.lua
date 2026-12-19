local Capabilities = require("Core.Capabilities")

local Bridge = {}
Bridge.__index = Bridge

local function err(code, message, details)
  return nil, { code = code, message = message, details = details }
end

local function method_of(object, name)
  if object == nil then
    return nil
  end
  local ok, method = pcall(function()
    return object[name]
  end)
  if ok and type(method) == "function" then
    return method
  end
  return nil
end

local function raw_metadata(photo, key)
  local method = method_of(photo, "getRawMetadata")
  if not method then
    return nil
  end
  local ok, value = pcall(function()
    return method(photo, key)
  end)
  if ok then
    return value
  end
  return nil
end

local function sanitize_photo_key(lr_uuid)
  local cleaned = lr_uuid:gsub("[^A-Za-z0-9_-]", "_")
  return cleaned:sub(1, 64)
end

local function snapshot_name(snapshot)
  if snapshot == nil then
    return nil
  end
  if type(snapshot) == "string" then
    return snapshot
  end
  local ok, name = pcall(function()
    return snapshot.name
  end)
  if ok and name ~= nil then
    return name
  end
  local getter = method_of(snapshot, "getName")
  if getter then
    local get_ok, resolved = pcall(function()
      return snapshot:getName()
    end)
    if get_ok then
      return resolved
    end
  end
  return nil
end

local function find_snapshot(snapshots, name)
  if type(snapshots) ~= "table" then
    return nil
  end
  for _, snapshot in ipairs(snapshots) do
    if snapshot_name(snapshot) == name then
      return snapshot
    end
  end
  return nil
end

local function field_spec(name)
  for _, spec in ipairs(Capabilities.FIELDS) do
    if spec.name == name then
      return spec
    end
  end
  return nil
end

local function validate_action_value(spec, value)
  if type(value) ~= "number" or value ~= value or value == math.huge or value == -math.huge then
    return false, "value must be a finite number"
  end
  if spec.value_type == "int" and math.floor(value) ~= value then
    return false, "value must be an integer"
  end
  if value < spec.minimum or value > spec.maximum then
    return false, "value is outside the allowed range"
  end
  return true
end

function Bridge.lightroom_env()
  local env = {}
  local function import_optional(name)
    if type(import) ~= "function" then
      return nil
    end
    local ok, module = pcall(import, name)
    if ok then
      return module
    end
    return nil
  end
  env.LrApplication = import_optional("LrApplication")
  env.LrTasks = import_optional("LrTasks")
  env.LrExportSession = import_optional("LrExportSession")
  env.LrExportSettings = import_optional("LrExportSettings")
  env.LrSystemInfo = import_optional("LrSystemInfo")
  env.LrDevelopController = import_optional("LrDevelopController")
  local plugin_ok, plugin = pcall(function()
    return _PLUGIN
  end)
  if plugin_ok then
    env.plugin = plugin
  end
  return env
end

function Bridge.new(env)
  if env == nil then
    env = Bridge.lightroom_env()
  end
  return setmetatable({
    env = env,
    _preview_requests = {},
  }, Bridge)
end

function Bridge:_catalog_optional()
  local application = self.env.LrApplication
  if application == nil then
    return nil
  end
  local ok, catalog = pcall(function()
    return application.activeCatalog()
  end)
  if ok then
    return catalog
  end
  return nil
end

function Bridge:_require_catalog()
  local application = self.env.LrApplication
  if application == nil then
    return err("service_unavailable", "LrApplication module is unavailable")
  end
  local ok, catalog = pcall(function()
    return application.activeCatalog()
  end)
  if not ok then
    return err("service_unavailable", "LrApplication.activeCatalog failed: " .. tostring(catalog))
  end
  if catalog == nil then
    return err("service_unavailable", "no active Lightroom catalog is available")
  end
  return catalog
end

function Bridge:_with_write_access(label, fn)
  local catalog, catalog_err = self:_require_catalog()
  if not catalog then
    return nil, catalog_err
  end
  local gate = method_of(catalog, "withWriteAccessDo")
  if gate == nil then
    return err("capability_missing", "catalog:withWriteAccessDo is unavailable")
  end
  local box = { ran = false }
  local gate_ok, gate_result = pcall(function()
    return gate(catalog, label, function()
      box.ran = true
      box.value, box.err = fn()
    end, { timeout = 30 })
  end)
  if not gate_ok then
    return err("write_denied", "write access failed: " .. tostring(gate_result))
  end
  if gate_result == false then
    return err("write_denied", "write access was denied by Lightroom")
  end
  if not box.ran then
    return err("write_denied", "write access callback did not run")
  end
  return box.value, box.err
end

function Bridge:capabilities()
  local lr_version = self.env.lr_version
  local platform = self.env.platform
  local application = self.env.LrApplication
  local system_info = self.env.LrSystemInfo
  if lr_version == nil and type(application) == "table" and type(application.versionString) == "function" then
    local ok, value = pcall(function()
      return application.versionString()
    end)
    if ok and value ~= nil then
      lr_version = tostring(value)
    end
  end
  if lr_version == nil and type(system_info) == "table" and type(system_info.lrVersion) == "function" then
    local ok, value = pcall(function()
      return system_info.lrVersion()
    end)
    if ok and value ~= nil then
      lr_version = tostring(value)
    end
  end
  if platform == nil and type(system_info) == "table" then
    local probes = { "osPlatform", "platform" }
    for _, name in ipairs(probes) do
      if platform == nil and type(system_info[name]) == "function" then
        local ok, value = pcall(function()
          return system_info[name]()
        end)
        if ok and value ~= nil then
          platform = tostring(value)
        end
      end
    end
  end
  return Capabilities.default_report({
    lr_version = lr_version,
    platform = platform,
  })
end

function Bridge:get_selection()
  local catalog, catalog_err = self:_require_catalog()
  if not catalog then
    return nil, catalog_err
  end
  local photo_call = method_of(catalog, "getTargetPhoto")
  if not photo_call then
    return err("capability_missing", "catalog:getTargetPhoto is unavailable")
  end
  local ok, primary = pcall(function()
    return photo_call(catalog)
  end)
  if not ok then
    return err("service_unavailable", "getTargetPhoto failed: " .. tostring(primary))
  end
  if primary == nil then
    return err("no_selection", "no explicit photo selection is active")
  end
  local photos_call = method_of(catalog, "getTargetPhotos")
  if not photos_call then
    return { primary }
  end
  local photos_ok, photos = pcall(function()
    return photos_call(catalog)
  end)
  if not photos_ok or type(photos) ~= "table" or #photos == 0 then
    return { primary }
  end
  return photos
end

function Bridge:photo_ref(photo, group_order)
  if photo == nil then
    return err("photo_unresolved", "photo is nil")
  end
  local lr_uuid = raw_metadata(photo, "uuid")
  if type(lr_uuid) ~= "string" or lr_uuid == "" then
    lr_uuid = nil
    for _, key in ipairs({ "localIdentifier", "uuid" }) do
      if lr_uuid == nil then
        local ok, value = pcall(function()
          return photo[key]
        end)
        if ok and type(value) == "string" and value ~= "" then
          lr_uuid = value
        end
      end
    end
  end
  if lr_uuid == nil then
    local raw_identifier = raw_metadata(photo, "localIdentifier")
    if type(raw_identifier) == "string" and raw_identifier ~= "" then
      lr_uuid = raw_identifier
    end
  end
  if lr_uuid == nil then
    return err("photo_unresolved", "photo identity (uuid or localIdentifier) is missing")
  end
  local file_name = raw_metadata(photo, "fileName")
  if type(file_name) ~= "string" or file_name == "" then
    return err("photo_unresolved", "photo file name is missing", { lr_uuid = lr_uuid })
  end
  local original_path = raw_metadata(photo, "path")
  if type(original_path) ~= "string" or original_path == "" then
    return err("photo_unresolved", "photo original path is missing", { lr_uuid = lr_uuid })
  end
  local photo_key = sanitize_photo_key(lr_uuid)
  if photo_key == "" then
    return err("photo_unresolved", "photo key cannot be derived from identity")
  end
  local copy_name = raw_metadata(photo, "copyName")
  if type(copy_name) ~= "string" or copy_name == "" then
    copy_name = nil
  end
  return {
    photo_key = photo_key,
    lr_uuid = lr_uuid,
    copy_name = copy_name,
    file_name = file_name,
    original_path = original_path,
    group_order = group_order or 0,
  }
end

function Bridge:read_develop_settings(photo)
  if photo == nil then
    return err("photo_unresolved", "photo is nil")
  end
  local ok, settings = pcall(function()
    return photo:getDevelopSettings()
  end)
  if not ok then
    return err("service_unavailable", "getDevelopSettings failed: " .. tostring(settings))
  end
  if type(settings) ~= "table" then
    return err("service_unavailable", "getDevelopSettings returned no settings table")
  end
  return settings
end

function Bridge:create_restore_point(photo, name)
  if photo == nil then
    return err("photo_unresolved", "photo is nil")
  end
  name = name or "LR Style Companion Restore"
  if type(name) ~= "string" or name == "" then
    return err("validation_failed", "restore point name must be a non-empty string")
  end
  local settings, settings_err = self:read_develop_settings(photo)
  if not settings then
    return nil, settings_err
  end
  local before_values = {}
  for _, spec in ipairs(Capabilities.FIELDS) do
    if settings[spec.name] ~= nil then
      before_values[spec.name] = settings[spec.name]
    end
  end
  if not method_of(photo, "createDevelopSnapshot") then
    return err("capability_missing", "photo:createDevelopSnapshot is unavailable")
  end
  return self:_with_write_access("Create LR Style Companion snapshot", function()
    local ok, result = pcall(function()
      return photo:createDevelopSnapshot(name, true)
    end)
    if not ok then
      return err("snapshot_unavailable", "createDevelopSnapshot failed: " .. tostring(result))
    end
    if result == false then
      return err("snapshot_unavailable", "createDevelopSnapshot returned false")
    end
    return {
      kind = "lr_snapshot",
      ref = name,
      before_values = before_values,
    }
  end)
end

function Bridge:apply_actions(photo, actions, opts)
  if photo == nil then
    return err("photo_unresolved", "photo is nil")
  end
  opts = opts or {}
  if type(actions) ~= "table" or #actions == 0 then
    return err("validation_failed", "actions must be a non-empty array")
  end
  local settings = {}
  local requested = {}
  for _, action in ipairs(actions) do
    if type(action) ~= "table" then
      return err("validation_failed", "each action must be a table")
    end
    local field = action.field or action.field_id
    if type(field) ~= "string" or field == "" then
      return err("validation_failed", "action field must be a non-empty string")
    end
    if Capabilities.FORBIDDEN_FIELDS[field] then
      return err("capability_missing", "field is forbidden: " .. field, { field = field })
    end
    local spec = field_spec(field)
    if spec == nil then
      return err("capability_missing", "field is not in the plugin whitelist: " .. field, { field = field })
    end
    local valid, validation_message = validate_action_value(spec, action.value)
    if not valid then
      return err("validation_failed", validation_message .. ": " .. field, { field = field })
    end
    settings[field] = action.value
    requested[#requested + 1] = action
  end

  if opts.probe_candidate ~= true then
    local report = opts.capabilities or self.env.capabilities
    if report == nil then
      report = self:capabilities()
    end
    local selected, path_err = Capabilities.choose_write_path(report)
    if not selected then
      return nil, path_err
    end
    if selected.id ~= "apply_develop_settings" then
      return err("capability_missing", "write path is not implemented: " .. tostring(selected.id), {
        path_id = selected.id,
      })
    end
    for field in pairs(settings) do
      if not Capabilities.is_field_writable(report, field) then
        return err("capability_missing", "field is not writable in the capability report: " .. field, {
          field = field,
        })
      end
    end
  end

  if not method_of(photo, "applyDevelopSettings") then
    return err("capability_missing", "photo:applyDevelopSettings is unavailable")
  end
  local history_name = opts.history_name or opts.operation_name or "LR Style Companion"
  return self:_with_write_access("LR Style Companion apply actions", function()
    local ok, result = pcall(function()
      return photo:applyDevelopSettings(settings, history_name, false)
    end)
    if not ok then
      return err("apply_failed", "applyDevelopSettings failed: " .. tostring(result))
    end
    if result == false then
      return err("apply_failed", "applyDevelopSettings returned false")
    end
    return requested
  end)
end

function Bridge:read_back(photo, fields)
  if type(fields) ~= "table" then
    return err("validation_failed", "fields must be a table")
  end
  local names = {}
  for _, item in ipairs(fields) do
    local field = item
    if type(item) == "table" then
      field = item.field or item.field_id
    end
    if type(field) ~= "string" or field == "" then
      return err("validation_failed", "field names must be non-empty strings")
    end
    names[#names + 1] = field
  end
  local settings, settings_err = self:read_develop_settings(photo)
  if not settings then
    return nil, settings_err
  end
  local values = {}
  for _, field in ipairs(names) do
    if settings[field] ~= nil then
      values[field] = settings[field]
    end
  end
  return values
end

function Bridge:restore_snapshot(photo, snapshot_ref)
  if photo == nil then
    return err("photo_unresolved", "photo is nil")
  end
  local target_name = snapshot_ref
  if type(snapshot_ref) == "table" then
    target_name = snapshot_ref.ref or snapshot_ref.name
  end
  if type(target_name) ~= "string" or target_name == "" then
    return err("validation_failed", "snapshot reference must be a non-empty string")
  end
  local ok, snapshots = pcall(function()
    return photo:getDevelopSnapshots()
  end)
  if not ok then
    return err("snapshot_unavailable", "getDevelopSnapshots failed: " .. tostring(snapshots))
  end
  local snapshot = find_snapshot(snapshots, target_name)
  if snapshot == nil then
    return err("snapshot_unavailable", "snapshot was not found: " .. target_name)
  end
  if not method_of(photo, "applyDevelopSnapshot") then
    return err("capability_missing", "photo:applyDevelopSnapshot is unavailable")
  end
  return self:_with_write_access("Restore LR Style Companion snapshot", function()
    local apply_ok, result = pcall(function()
      return photo:applyDevelopSnapshot(snapshot, true)
    end)
    if not apply_ok then
      return err("apply_failed", "applyDevelopSnapshot failed: " .. tostring(result))
    end
    if result == false then
      return err("apply_failed", "applyDevelopSnapshot returned false")
    end
    return true
  end)
end

function Bridge:write_review_mark(photo, field_id, value)
  if photo == nil then
    return err("photo_unresolved", "photo is nil")
  end
  if type(field_id) ~= "string" or field_id == "" then
    return err("validation_failed", "review mark field must be a non-empty string")
  end
  if value == nil then
    return err("validation_failed", "review mark value must not be nil")
  end
  local plugin = self.env.plugin
  if plugin == nil then
    plugin = self.env._PLUGIN
  end
  if plugin == nil then
    return err("capability_missing", "plugin reference is unavailable")
  end
  if not method_of(photo, "setPropertyForPlugin") then
    return err("capability_missing", "photo:setPropertyForPlugin is unavailable")
  end
  local value_text = tostring(value)
  return self:_with_write_access("Write LR Style Companion review mark", function()
    local ok, result = pcall(function()
      return photo:setPropertyForPlugin(plugin, field_id, value_text)
    end)
    if not ok then
      return err("apply_failed", "setPropertyForPlugin failed: " .. tostring(result))
    end
    if result == false then
      return err("write_denied", "setPropertyForPlugin returned false")
    end
    if method_of(photo, "getPropertyForPlugin") then
      local read_ok, readback = pcall(function()
        return photo:getPropertyForPlugin(plugin, field_id)
      end)
      if not read_ok then
        return err("apply_failed", "getPropertyForPlugin failed: " .. tostring(readback))
      end
      return {
        field = field_id,
        value = readback,
        readback_available = true,
      }
    end
    return {
      field = field_id,
      value = value_text,
      readback_available = false,
    }
  end)
end

function Bridge:request_preview(photo, width, height, on_result)
  if photo == nil then
    return err("photo_unresolved", "photo is nil")
  end
  if type(width) ~= "number" or width <= 0 or type(height) ~= "number" or height <= 0 then
    return err("validation_failed", "preview width and height must be positive numbers")
  end
  if type(on_result) ~= "function" then
    return err("validation_failed", "preview callback must be a function")
  end
  if not method_of(photo, "requestJpegThumbnail") then
    return err("capability_missing", "photo:requestJpegThumbnail is unavailable")
  end
  local request = {
    photo = photo,
    width = width,
    height = height,
    settled = false,
  }
  self._preview_requests[request] = true
  local function callback(jpeg_data, error_message)
    if request.settled then
      return
    end
    request.settled = true
    self._preview_requests[request] = nil
    request.sdk_request = nil
    if type(jpeg_data) ~= "string" or jpeg_data == "" then
      local message = error_message
      if message == nil and type(jpeg_data) == "string" and jpeg_data ~= "" then
        message = jpeg_data
      end
      if message == nil then
        message = "preview request did not return JPEG bytes"
      end
      local preview_err = { code = "preview_unavailable", message = tostring(message) }
      request.error = preview_err
      pcall(on_result, nil, preview_err)
      return
    end
    request.result = jpeg_data
    pcall(on_result, jpeg_data, nil)
  end
  local ok, sdk_request = pcall(function()
    return photo:requestJpegThumbnail(width, height, callback)
  end)
  if not ok then
    request.settled = true
    self._preview_requests[request] = nil
    return err("preview_unavailable", "requestJpegThumbnail failed: " .. tostring(sdk_request))
  end
  if not request.settled then
    request.sdk_request = sdk_request
    self._preview_requests[request] = sdk_request or true
  end
  return request
end

function Bridge:request_preview_sync(photo, width, height, timeout_seconds)
  local timeout = timeout_seconds or 5
  if type(timeout) ~= "number" or timeout <= 0 then
    return err("validation_failed", "preview timeout must be a positive number")
  end
  local box = { done = false }
  local request, request_err = self:request_preview(photo, width, height, function(data, callback_err)
    box.done = true
    box.data = data
    box.err = callback_err
  end)
  if not request then
    return nil, request_err
  end
  if not box.done then
    local tasks = self.env.LrTasks
    local sleep = nil
    if type(tasks) == "table" then
      sleep = method_of(tasks, "sleep")
    end
    if not sleep then
      self._preview_requests[request] = nil
      request.settled = true
      return err("preview_unavailable", "preview did not complete and LrTasks.sleep is unavailable")
    end
    local now_fn = self.env.now
    local function now_seconds()
      if type(now_fn) == "function" then
        local now_ok, now_value = pcall(now_fn)
        if now_ok and type(now_value) == "number" then
          return now_value
        end
      end
      return os.time()
    end
    local started = now_seconds()
    while not box.done do
      if now_seconds() - started >= timeout then
        self._preview_requests[request] = nil
        request.settled = true
        return err("preview_unavailable", "preview request timed out")
      end
      pcall(sleep, 0.05)
    end
  end
  if box.err then
    return nil, box.err
  end
  if type(box.data) ~= "string" or box.data == "" then
    return err("preview_unavailable", "preview returned no JPEG bytes")
  end
  return box.data
end

local function collect_renditions(session)
  local renditions_method = method_of(session, "renditions")
  if not renditions_method then
    return nil, "export session has no renditions method"
  end
  local call_ok, iterator = pcall(function()
    return renditions_method(session)
  end)
  if not call_ok then
    return nil, "renditions() failed: " .. tostring(iterator)
  end
  local items = {}
  local iterate_ok, iterate_err = pcall(function()
    local iterator_mt = type(iterator) == "table" and getmetatable(iterator) or nil
    if type(iterator) == "function" or (iterator_mt and iterator_mt.__call) then
      for _, rendition in iterator do
        items[#items + 1] = rendition
      end
    elseif type(iterator) == "table" then
      for _, rendition in ipairs(iterator) do
        items[#items + 1] = rendition
      end
    else
      error("renditions() returned no iterator")
    end
  end)
  if not iterate_ok then
    return nil, "renditions iteration failed: " .. tostring(iterate_err)
  end
  local paths = {}
  for _, rendition in ipairs(items) do
    local wait_method = method_of(rendition, "waitForRender")
    if not wait_method then
      return nil, "rendition has no waitForRender method"
    end
    local wait_ok, success, path_or_message = pcall(function()
      return wait_method(rendition)
    end)
    if not wait_ok then
      return nil, "waitForRender failed: " .. tostring(success)
    end
    if not success then
      return nil, tostring(path_or_message or "rendition render failed")
    end
    if type(path_or_message) ~= "string" or path_or_message == "" then
      return nil, "rendition returned no output path"
    end
    paths[#paths + 1] = path_or_message
  end
  return paths, nil
end

function Bridge:export_photos(photos, export_settings)
  if type(photos) ~= "table" or #photos == 0 then
    return err("validation_failed", "photos must be a non-empty array")
  end
  if type(export_settings) ~= "table" then
    return err("validation_failed", "export_settings must be a table")
  end
  local export_session_module = self.env.LrExportSession
  if export_session_module == nil then
    return err("capability_missing", "LrExportSession module is unavailable")
  end
  local ok, session = pcall(function()
    return export_session_module({
      photosToExport = photos,
      exportSettings = export_settings,
    })
  end)
  if not ok then
    return err("export_failed", "LrExportSession creation failed: " .. tostring(session))
  end
  if session == nil then
    return err("export_failed", "LrExportSession returned no session")
  end
  local execute_method = method_of(session, "doExportOnCurrentTask")
    or method_of(session, "doExportOnNewTask")
  if not execute_method then
    return err("export_failed", "export session has no export method")
  end
  local exec_ok, exec_result = pcall(function()
    return execute_method(session)
  end)
  if not exec_ok then
    return err("export_failed", "export execution failed: " .. tostring(exec_result))
  end
  if exec_result == false then
    return err("export_failed", "export execution returned false")
  end
  local paths, renditions_err = collect_renditions(session)
  if paths == nil then
    return err("export_failed", renditions_err or "rendition collection failed")
  end
  return paths
end

return Bridge
