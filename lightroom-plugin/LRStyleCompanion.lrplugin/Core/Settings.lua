local Config = require("Core.Config")

local Settings = {}

local function validation_error(message)
  return nil, { code = "validation_failed", message = message }
end

function Settings.defaults()
  return {
    serviceUrl = Config.DEFAULT_BASE_URL,
    serviceToken = "",
    serviceTimeout = Config.DEFAULT_TIMEOUT,
    allowWriteProbe = false,
  }
end

function Settings.for_dialog(prefs)
  prefs = prefs or {}
  local cfg = Config.from_prefs(prefs)
  local base_url = cfg.base_url
  if not Config.is_loopback_url(base_url) then
    base_url = Config.DEFAULT_BASE_URL
  end
  local timeout = cfg.timeout
  if type(timeout) ~= "number"
    or timeout ~= timeout
    or timeout < 1
    or timeout > Config.MAX_TIMEOUT
  then
    timeout = Config.DEFAULT_TIMEOUT
  end
  return {
    serviceUrl = base_url,
    serviceToken = cfg.token,
    serviceTimeout = timeout,
    allowWriteProbe = prefs.allowWriteProbe == true,
  }
end

function Settings.normalize(input)
  if type(input) ~= "table" then
    return validation_error("settings input must be a table")
  end
  if type(input.serviceUrl) ~= "string" then
    return validation_error("service URL must be a string")
  end
  local url = input.serviceUrl:match("^%s*(.-)%s*$")
  url = url:gsub("/+$", "")
  if url == "" then
    return validation_error("service URL is required")
  end
  if not Config.is_loopback_url(url) then
    return validation_error(
      "service URL must be loopback http://127.0.0.1[:port] or http://localhost[:port]"
    )
  end

  local token = input.serviceToken
  if token == nil then
    token = ""
  end
  if type(token) ~= "string" then
    return validation_error("service token must be a string")
  end
  token = token:match("^%s*(.-)%s*$")

  local timeout = input.serviceTimeout
  if type(timeout) == "string" then
    timeout = tonumber(timeout:match("^%s*(.-)%s*$"))
  end
  if type(timeout) ~= "number"
    or timeout ~= timeout
    or math.floor(timeout) ~= timeout
    or timeout < 1
    or timeout > Config.MAX_TIMEOUT
  then
    return validation_error(
      "timeout must be an integer between 1 and " .. tostring(Config.MAX_TIMEOUT)
    )
  end

  local allow_write = input.allowWriteProbe
  if allow_write == nil then
    allow_write = false
  end
  if type(allow_write) ~= "boolean" then
    return validation_error("allowWriteProbe must be a boolean")
  end

  return {
    serviceUrl = url,
    serviceToken = token,
    serviceTimeout = timeout,
    allowWriteProbe = allow_write,
  }
end

function Settings.save(prefs, normalized)
  if type(prefs) ~= "table" then
    return validation_error("prefs table is unavailable")
  end
  if type(normalized) ~= "table" then
    return validation_error("normalized settings must be a table")
  end
  local checked, err = Settings.normalize(normalized)
  if checked == nil then
    return nil, err
  end
  prefs.serviceUrl = checked.serviceUrl
  prefs.serviceToken = checked.serviceToken
  prefs.serviceTimeout = checked.serviceTimeout
  prefs.allowWriteProbe = checked.allowWriteProbe
  return true
end

return Settings
