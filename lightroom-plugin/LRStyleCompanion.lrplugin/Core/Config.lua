local Config = {}

Config.DEFAULT_BASE_URL = "http://127.0.0.1:8765"
Config.DEFAULT_TIMEOUT = 15

local function normalize_base_url(url)
  if type(url) ~= "string" or url == "" then
    return Config.DEFAULT_BASE_URL
  end
  return (url:gsub("/+$", ""))
end

function Config.from_prefs(prefs)
  prefs = prefs or {}
  return {
    base_url = normalize_base_url(prefs.serviceUrl),
    token = prefs.serviceToken or "",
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
