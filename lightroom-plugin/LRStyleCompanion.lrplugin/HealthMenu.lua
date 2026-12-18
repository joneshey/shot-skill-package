local LrDialogs = import("LrDialogs")
local LrTasks = import("LrTasks")
local LrPrefs = import("LrPrefs")
local LrPathUtils = import("LrPathUtils")
local LrHttp = import("LrHttp")

local function setup_package_path()
  local plugin_root = _PLUGIN and _PLUGIN.path
  if type(plugin_root) ~= "string" then
    return
  end
  package.path = LrPathUtils.child(plugin_root, "?.lua") .. ";" .. package.path
end

setup_package_path()

LrTasks.startAsyncTask(function()
  local ok, err = pcall(function()
    local Config = require("Core.Config")
    local Http = require("Core.Http")
    local prefs = LrPrefs.prefsForPlugin() or {}
    local http, http_err = Config.http(prefs, Http.live_transport(LrHttp))
    if http == nil then
      local detail = "unknown configuration error"
      if http_err ~= nil then
        detail = tostring(http_err.code) .. ": " .. tostring(http_err.message)
      end
      LrDialogs.message(
        "LR Style Companion Health",
        "Health check failed: " .. detail,
        "critical"
      )
      return
    end

    local response, request_err = http:health()
    if response == nil then
      local detail = "unknown service error"
      if request_err ~= nil then
        detail = tostring(request_err.code) .. ": " .. tostring(request_err.message)
      end
      LrDialogs.message(
        "LR Style Companion Health",
        "Health check failed: " .. detail,
        "critical"
      )
      return
    end

    local status = tostring(response.status or "unknown")
    local version = tostring(response.service_version or "unknown")
    local style = "info"
    if response.status ~= "ok" then
      style = "warning"
    end
    LrDialogs.message(
      "LR Style Companion Health",
      "Service status: " .. status .. "\nService version: " .. version,
      style
    )
  end)
  if not ok then
    LrDialogs.message(
      "LR Style Companion Health",
      "Health check failed: " .. tostring(err),
      "critical"
    )
  end
end)
