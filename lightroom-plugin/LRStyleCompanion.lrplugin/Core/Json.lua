local Json = {}

local NULL = {}
Json.null = NULL

local ARRAY_MT = { __jsontype = "array" }
local OBJECT_MT = { __jsontype = "object" }

local function mark_array(t)
  return setmetatable(t or {}, ARRAY_MT)
end

local function mark_object(t)
  return setmetatable(t or {}, OBJECT_MT)
end

function Json.array(t)
  return mark_array(t)
end

function Json.object(t)
  return mark_object(t)
end

function Json.is_array(t)
  if type(t) ~= "table" then
    return false
  end
  local mt = getmetatable(t)
  if mt == ARRAY_MT then
    return true
  end
  if mt == OBJECT_MT then
    return false
  end
  local count = 0
  local max = 0
  for k in pairs(t) do
    if type(k) ~= "number" or k < 1 or math.floor(k) ~= k then
      return false
    end
    count = count + 1
    if k > max then
      max = k
    end
  end
  if count == 0 then
    return false
  end
  return max == count
end

local function fail_encode(message)
  error({ code = "json_encode_failed", message = message }, 0)
end

local ESCAPES = {
  ['"'] = '\\"',
  ["\\"] = "\\\\",
  ["\b"] = "\\b",
  ["\f"] = "\\f",
  ["\n"] = "\\n",
  ["\r"] = "\\r",
  ["\t"] = "\\t",
}

local function encode_string(value)
  local out = { '"' }
  for i = 1, #value do
    local char = value:sub(i, i)
    local byte = string.byte(char)
    local escaped = ESCAPES[char]
    if escaped then
      out[#out + 1] = escaped
    elseif byte < 32 then
      out[#out + 1] = string.format("\\u%04x", byte)
    else
      out[#out + 1] = char
    end
  end
  out[#out + 1] = '"'
  return table.concat(out)
end

local function encode_number(value)
  if value ~= value or value == math.huge or value == -math.huge then
    fail_encode("cannot encode non-finite number")
  end
  if value == 0 then
    return "0"
  end
  return tostring(value)
end

local function encode_value(value, seen)
  if value == nil or value == NULL then
    return "null"
  end
  local value_type = type(value)
  if value_type == "boolean" then
    return value and "true" or "false"
  end
  if value_type == "number" then
    return encode_number(value)
  end
  if value_type == "string" then
    return encode_string(value)
  end
  if value_type ~= "table" then
    fail_encode("unsupported value type: " .. value_type)
  end
  if seen[value] then
    fail_encode("cannot encode cyclic table")
  end
  seen[value] = true
  local parts = {}
  if Json.is_array(value) then
    for index = 1, #value do
      parts[#parts + 1] = encode_value(value[index], seen)
    end
    seen[value] = nil
    return "[" .. table.concat(parts, ",") .. "]"
  end
  local keys = {}
  for key in pairs(value) do
    if type(key) ~= "string" then
      seen[value] = nil
      fail_encode("object keys must be strings")
    end
    keys[#keys + 1] = key
  end
  table.sort(keys)
  for _, key in ipairs(keys) do
    parts[#parts + 1] = encode_string(key) .. ":" .. encode_value(value[key], seen)
  end
  seen[value] = nil
  return "{" .. table.concat(parts, ",") .. "}"
end

function Json.encode(value)
  local ok, result = pcall(encode_value, value, {})
  if not ok then
    if type(result) == "table" and result.code then
      return nil, result
    end
    return nil, { code = "json_encode_failed", message = tostring(result) }
  end
  return result
end

local function utf8_encode(code)
  if code < 0 or code > 0x10FFFF or (code >= 0xD800 and code <= 0xDFFF) then
    return nil
  end
  if code < 0x80 then
    return string.char(code)
  end
  if code < 0x800 then
    return string.char(0xC0 + math.floor(code / 0x40), 0x80 + (code % 0x40))
  end
  if code < 0x10000 then
    return string.char(
      0xE0 + math.floor(code / 0x1000),
      0x80 + (math.floor(code / 0x40) % 0x40),
      0x80 + (code % 0x40)
    )
  end
  return string.char(
    0xF0 + math.floor(code / 0x40000),
    0x80 + (math.floor(code / 0x1000) % 0x40),
    0x80 + (math.floor(code / 0x40) % 0x40),
    0x80 + (code % 0x40)
  )
end

function Json.decode(text)
  if type(text) ~= "string" then
    return nil, { code = "invalid_json", message = "expected a JSON string" }
  end

  local pos = 1
  local length = #text

  local function decode_error(at, message)
    error({ code = "invalid_json", message = "json decode error at " .. tostring(at) .. ": " .. message }, 0)
  end

  local function skip_whitespace()
    while pos <= length do
      local char = text:sub(pos, pos)
      if char == " " or char == "\t" or char == "\r" or char == "\n" then
        pos = pos + 1
      else
        break
      end
    end
  end

  local function parse_hex4(at)
    local chunk = text:sub(at, at + 3)
    if #chunk ~= 4 or not chunk:match("^[0-9a-fA-F]+$") then
      return nil
    end
    return tonumber(chunk, 16)
  end

  local parse_value

  local function parse_string()
    pos = pos + 1
    local out = {}
    local map = {
      ['"'] = '"',
      ["\\"] = "\\",
      ["/"] = "/",
      ["b"] = "\b",
      ["f"] = "\f",
      ["n"] = "\n",
      ["r"] = "\r",
      ["t"] = "\t",
    }
    while pos <= length do
      local char = text:sub(pos, pos)
      if char == '"' then
        pos = pos + 1
        return table.concat(out)
      end
      if char == "\\" then
        pos = pos + 1
        if pos > length then
          decode_error(pos, "unterminated escape")
        end
        local escaped = text:sub(pos, pos)
        if map[escaped] then
          out[#out + 1] = map[escaped]
          pos = pos + 1
        elseif escaped == "u" then
          local code = parse_hex4(pos + 1)
          if not code then
            decode_error(pos, "invalid unicode escape")
          end
          pos = pos + 5
          if code >= 0xD800 and code <= 0xDBFF then
            if text:sub(pos, pos + 1) ~= "\\u" then
              decode_error(pos, "unpaired high surrogate")
            end
            local low = parse_hex4(pos + 2)
            if not low or low < 0xDC00 or low > 0xDFFF then
              decode_error(pos, "invalid low surrogate")
            end
            pos = pos + 6
            code = 0x10000 + (code - 0xD800) * 0x400 + (low - 0xDC00)
          elseif code >= 0xDC00 and code <= 0xDFFF then
            decode_error(pos, "unpaired low surrogate")
          end
          local encoded = utf8_encode(code)
          if not encoded then
            decode_error(pos, "invalid unicode code point")
          end
          out[#out + 1] = encoded
        else
          decode_error(pos, "invalid escape sequence")
        end
      else
        if string.byte(char) < 32 then
          decode_error(pos, "control character in string")
        end
        out[#out + 1] = char
        pos = pos + 1
      end
    end
    decode_error(pos, "unterminated string")
  end

  local function parse_number()
    local rest = text:sub(pos)
    local number_text = rest:match("^-?%d+%.%d+[eE][+-]?%d+")
      or rest:match("^-?%d+%.%d+")
      or rest:match("^-?%d+[eE][+-]?%d+")
      or rest:match("^-?%d+")
    if not number_text then
      decode_error(pos, "invalid number")
    end
    local value = tonumber(number_text)
    if not value then
      decode_error(pos, "invalid number")
    end
    pos = pos + #number_text
    return value
  end

  local function parse_object()
    pos = pos + 1
    local result = mark_object({})
    skip_whitespace()
    if text:sub(pos, pos) == "}" then
      pos = pos + 1
      return result
    end
    while true do
      skip_whitespace()
      if text:sub(pos, pos) ~= '"' then
        decode_error(pos, "expected string key")
      end
      local key = parse_string()
      skip_whitespace()
      if text:sub(pos, pos) ~= ":" then
        decode_error(pos, "expected ':'")
      end
      pos = pos + 1
      result[key] = parse_value()
      skip_whitespace()
      local separator = text:sub(pos, pos)
      if separator == "," then
        pos = pos + 1
      elseif separator == "}" then
        pos = pos + 1
        return result
      else
        decode_error(pos, "expected ',' or '}'")
      end
    end
  end

  local function parse_array()
    pos = pos + 1
    local result = mark_array({})
    skip_whitespace()
    if text:sub(pos, pos) == "]" then
      pos = pos + 1
      return result
    end
    while true do
      result[#result + 1] = parse_value()
      skip_whitespace()
      local separator = text:sub(pos, pos)
      if separator == "," then
        pos = pos + 1
      elseif separator == "]" then
        pos = pos + 1
        return result
      else
        decode_error(pos, "expected ',' or ']'")
      end
    end
  end

  parse_value = function()
    skip_whitespace()
    if pos > length then
      decode_error(pos, "unexpected end of input")
    end
    local char = text:sub(pos, pos)
    if char == "{" then
      return parse_object()
    elseif char == "[" then
      return parse_array()
    elseif char == '"' then
      return parse_string()
    elseif char == "t" then
      if text:sub(pos, pos + 3) ~= "true" then
        decode_error(pos, "invalid literal")
      end
      pos = pos + 4
      return true
    elseif char == "f" then
      if text:sub(pos, pos + 4) ~= "false" then
        decode_error(pos, "invalid literal")
      end
      pos = pos + 5
      return false
    elseif char == "n" then
      if text:sub(pos, pos + 3) ~= "null" then
        decode_error(pos, "invalid literal")
      end
      pos = pos + 4
      return NULL
    elseif char == "-" or char:match("%d") then
      return parse_number()
    end
    decode_error(pos, "unexpected character '" .. char .. "'")
  end

  local ok, result = pcall(function()
    local value = parse_value()
    skip_whitespace()
    if pos <= length then
      decode_error(pos, "trailing characters")
    end
    return value
  end)
  if not ok then
    if type(result) == "table" and result.code then
      return nil, result
    end
    return nil, { code = "invalid_json", message = tostring(result) }
  end
  return result
end

return Json
