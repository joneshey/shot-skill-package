local LrDialogs = import("LrDialogs")
local LrFunctionContext = import("LrFunctionContext")
local LrPathUtils = import("LrPathUtils")
local LrPrefs = import("LrPrefs")
local LrView = import("LrView")
local LrBinding = import("LrBinding")

local function setup_package_path()
  local plugin_root = _PLUGIN and _PLUGIN.path
  if type(plugin_root) ~= "string" then
    return
  end
  package.path = LrPathUtils.child(plugin_root, "?.lua") .. ";" .. package.path
end

setup_package_path()

LrFunctionContext.postAsyncTaskWithContext("LR Style Companion Settings", function(context)
  local ok, err = pcall(function()
    local Settings = require("Core.Settings")

    local prefs = LrPrefs.prefsForPlugin() or {}
    local current = Settings.for_dialog(prefs)
    local f = LrView.osFactory()
    local properties = LrBinding.makePropertyTable(context)
    properties.serviceUrl = current.serviceUrl
    properties.serviceToken = current.serviceToken
    properties.serviceTimeoutText = tostring(current.serviceTimeout)
    properties.allowWriteProbe = current.allowWriteProbe

    local result = LrDialogs.presentModalDialog({
      title = "LR Style Companion Settings",
      contents = f:column({
        bind_to_object = properties,
        spacing = f:control_spacing(),
        f:static_text({ title = "Companion service URL (loopback only):" }),
        f:edit_field({ value = LrView.bind("serviceUrl"), width_in_chars = 48 }),
        f:static_text({ title = "Bearer token (stored in Lightroom plugin preferences):" }),
        f:edit_field({ value = LrView.bind("serviceToken"), width_in_chars = 48 }),
        f:static_text({ title = "HTTP timeout in seconds (1-120):" }),
        f:edit_field({ value = LrView.bind("serviceTimeoutText"), width_in_chars = 8 }),
        f:checkbox({
          title = "Enable M0b write probe (snapshot, apply, readback, restore)",
          value = LrView.bind("allowWriteProbe"),
        }),
        f:static_text({
          title = "The write probe modifies a whitelisted Develop field on the selected photo and restores a snapshot. Use test photos or virtual copies.",
        }),
      }),
      actionVerb = "Save",
      cancelVerb = "Cancel",
    })
    if result ~= "ok" then
      return
    end

    local normalized, normalize_err = Settings.normalize({
      serviceUrl = properties.serviceUrl,
      serviceToken = properties.serviceToken,
      serviceTimeout = properties.serviceTimeoutText,
      allowWriteProbe = properties.allowWriteProbe,
    })
    if normalized == nil then
      LrDialogs.message(
        "LR Style Companion Settings",
        "Settings were not saved: " .. tostring(normalize_err and normalize_err.message or "invalid input"),
        "critical"
      )
      return
    end

    local saved, save_err = Settings.save(prefs, normalized)
    if not saved then
      LrDialogs.message(
        "LR Style Companion Settings",
        "Settings were not saved: " .. tostring(save_err and save_err.message or "unknown error"),
        "critical"
      )
      return
    end

    LrDialogs.message(
      "LR Style Companion Settings",
      "Settings saved.\nService URL: " .. normalized.serviceUrl
        .. "\nTimeout: " .. tostring(normalized.serviceTimeout) .. "s"
        .. "\nM0b write probe: " .. (normalized.allowWriteProbe and "enabled" or "disabled"),
      "info"
    )
  end)
  if not ok then
    LrDialogs.message(
      "LR Style Companion Settings",
      "Settings dialog failed: " .. tostring(err),
      "critical"
    )
  end
end)
