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
    local Probe = require("Core.Probe")
    local Bridge = require("Core.Bridge")

    local prefs = LrPrefs.prefsForPlugin() or {}
    local allow_writes = prefs.allowWriteProbe == true
    local http, http_err = Config.http(prefs, Http.live_transport(LrHttp))
    local bridge = Bridge.new(Bridge.lightroom_env())
    local report = Probe.run(bridge, {
      allow_writes = allow_writes,
      http = http,
    })
    local message = Probe.format_summary(report)
    local documents_dir = nil
    if type(LrPathUtils.getStandardFilePath) == "function" then
      local path_ok, resolved = pcall(function()
        return LrPathUtils.getStandardFilePath("documents")
      end)
      if path_ok and type(resolved) == "string" and resolved ~= "" then
        documents_dir = resolved
      end
    end
    if documents_dir ~= nil then
      local report_path, report_err = Probe.save_report(report, documents_dir)
      if report_path ~= nil then
        message = message .. "\n\nReport saved: " .. report_path
      else
        message = message
          .. "\n\nReport save failed: "
          .. tostring(report_err and report_err.message or "unknown error")
      end
    else
      message = message .. "\n\nReport not saved: documents path is unavailable"
    end
    if http == nil and http_err ~= nil then
      message = message
        .. "\nHTTP configuration error: "
        .. tostring(http_err.code)
        .. ": "
        .. tostring(http_err.message)
    end
    LrDialogs.message("LR Style Companion M0b Probe", message, "info")
  end)
  if not ok then
    LrDialogs.message(
      "LR Style Companion M0b Probe",
      "Probe failed: " .. tostring(err),
      "critical"
    )
  end
end)
