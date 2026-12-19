local Config = {}

Config.DEFAULT_BASE_URL = "http://127.0.0.1:8765"
Config.DEFAULT_TIMEOUT = 15
Config.MAX_TIMEOUT = 120

function Config.is_loopback_url(url)
  if type(url) ~= "string" or url == "" then
    return false
  end
  local host_port = url:match("^http://([^/]+)$")
  if host_port == nil then
    return false
  end
  local host, port = host_port:match("^([^:]+):(%d+)$")
  if host == nil then
    host = host_port
  end
  if host ~= "127.0.0.1" and host ~= "localhost" then
    return false
  end
  if port ~= nil then
    local number = tonumber(port)
    if number == nil or number < 1 or number > 65535 or math.floor(number) ~= number then
      return false
    end
  end
  return true
end

local function normalize_base_url(url)
  if type(url) ~= "string" then
    return Config.DEFAULT_BASE_URL
  end
  local trimmed = url:match("^%s*(.-)%s*$")
  if trimmed == "" then
    return Config.DEFAULT_BASE_URL
  end
  return (trimmed:gsub("/+$", ""))
end

function Config.from_prefs(prefs)
  prefs = prefs or {}
  return {
    base_url = normalize_base_url(prefs.serviceUrl),
    token = type(prefs.serviceToken) == "string" and prefs.serviceToken or "",
    timeout = prefs.serviceTimeout or Config.DEFAULT_TIMEOUT,
  }
end

function Config.http(prefs, transport)
  local Http = require("Core.Http")
  local cfg = Config.from_prefs(prefs)
  return Http.new({
    base_url = cfg.base_url,
    token = cfg.token,
    timeout = cfg.timeout,
    transport = transport,
  })
end

return Config
