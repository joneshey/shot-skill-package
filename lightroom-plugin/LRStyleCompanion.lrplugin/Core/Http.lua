local Json = require("Core.Json")

local Http = {}
Http.__index = Http

local function is_loopback(base_url)
  return base_url:match("^http://127%.0%.0%.1$") ~= nil
    or base_url:match("^http://127%.0%.0%.1:%d+$") ~= nil
    or base_url:match("^http://localhost$") ~= nil
    or base_url:match("^http://localhost:%d+$") ~= nil
end

function Http.live_transport(LrHttp)
  return {
    request = function(method, url, headers, body, timeout)
      local response_body, response_headers, status
      if method == "GET" then
        response_body, response_headers, status = LrHttp.get(url, headers, timeout)
      elseif method == "POST" then
        response_body, response_headers, status = LrHttp.post(url, body, headers, timeout)
      elseif method == "POST_MULTIPART" then
        response_body, response_headers, status = LrHttp.postMultipart(url, body, headers, timeout)
      else
        return nil, "unsupported HTTP method: " .. tostring(method)
      end
      if response_body == nil and status == nil then
        return nil, "LrHttp returned no response"
      end
      return { status = status, headers = response_headers, body = response_body }
    end,
  }
end

function Http.new(opts)
  opts = opts or {}
  local base_url = opts.base_url or "http://127.0.0.1:8765"
  if type(base_url) ~= "string" or base_url == "" then
    return nil, { code = "validation_failed", message = "base_url must be a non-empty string" }
  end
  base_url = base_url:gsub("/+$", "")
  if not opts.allow_non_loopback and not is_loopback(base_url) then
    return nil, {
      code = "validation_failed",
      message = "base_url must be a loopback http://127.0.0.1 or http://localhost URL",
    }
  end
  local timeout = opts.timeout or 15
  if type(timeout) ~= "number" or timeout <= 0 then
    return nil, { code = "validation_failed", message = "timeout must be a positive number" }
  end
  local transport = opts.transport
  if not transport then
    local ok, LrHttp = pcall(function()
      return import("LrHttp")
    end)
    if not ok or not LrHttp then
      return nil, {
        code = "service_unavailable",
        message = "no HTTP transport provided and LrHttp is unavailable",
      }
    end
    transport = Http.live_transport(LrHttp)
  end
  return setmetatable({
    base_url = base_url,
    token = opts.token or "",
    timeout = timeout,
    transport = transport,
    json = opts.json or Json,
  }, Http)
end

function Http:_headers(extra)
  local headers = { ["Accept"] = "application/json" }
  if self.token and self.token ~= "" then
    headers["Authorization"] = "Bearer " .. self.token
  end
  if extra then
    for key, value in pairs(extra) do
      headers[key] = value
    end
  end
  return headers
end

function Http:_request(method, path, body, extra_headers)
  if type(path) ~= "string" or path:sub(1, 1) ~= "/" then
    return nil, { code = "validation_failed", message = "request path must start with '/'" }
  end
  local url = self.base_url .. path
  local headers = self:_headers(extra_headers)
  local ok, response, transport_error = pcall(function()
    return self.transport.request(method, url, headers, body, self.timeout)
  end)
  if not ok then
    return nil, {
      code = "service_unavailable",
      message = "HTTP transport error: " .. tostring(response),
    }
  end
  if type(response) ~= "table" then
    return nil, {
      code = "service_unavailable",
      message = "HTTP transport error: " .. tostring(transport_error or "no response"),
    }
  end
  local status = response.status
  if type(status) ~= "number" then
    return nil, {
      code = "service_unavailable",
      message = "HTTP transport returned no status",
    }
  end
  local response_body = response.body or ""
  local decoded = {}
  local decode_error = nil
  if response_body ~= "" then
    decoded, decode_error = self.json.decode(response_body)
  end
  if status >= 200 and status < 300 then
    if response_body ~= "" and decoded == nil then
      return nil, {
        code = "invalid_response",
        status = status,
        message = decode_error and decode_error.message or "invalid JSON response",
      }
    end
    return decoded or {}, nil
  end
  local code = "http_error"
  local message = "HTTP " .. tostring(status)
  local details = nil
  if type(decoded) == "table" then
    if type(decoded.error) == "table" then
      code = decoded.error.code or code
      message = decoded.error.message or message
      details = decoded.error.details
    elseif decoded.detail ~= nil then
      if type(decoded.detail) == "string" then
        message = decoded.detail
      end
    end
  elseif response_body ~= "" then
    message = response_body
  end
  return nil, {
    code = code,
    message = message,
    status = status,
    details = details,
  }
end

function Http:get(path)
  return self:_request("GET", path, nil)
end

function Http:post(path, payload)
  local encoded, encode_error = self.json.encode(payload or {})
  if encoded == nil then
    return nil, {
      code = "validation_failed",
      message = encode_error and encode_error.message or "invalid request payload",
    }
  end
  return self:_request("POST", path, encoded, { ["Content-Type"] = "application/json" })
end

function Http:post_multipart(path, parts)
  if type(parts) ~= "table" then
    return nil, { code = "validation_failed", message = "multipart parts must be a table" }
  end
  return self:_request("POST_MULTIPART", path, parts)
end

function Http:health()
  return self:get("/v1/health")
end

return Http
