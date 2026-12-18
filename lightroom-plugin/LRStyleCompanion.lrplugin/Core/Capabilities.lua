local Capabilities = {}

Capabilities.SCHEMA_VERSION = "1.0"

Capabilities.STATUS = {
  supported = true,
  experimental = true,
  unsupported = true,
  unverified = true,
}

Capabilities.WRITE_PATH_PRIORITY = {
  "apply_develop_settings",
  "plugin_preset",
  "develop_controller",
}

Capabilities.FIELDS = {
  {
    name = "Exposure2012",
    classification = "adaptive",
    value_type = "number",
    minimum = -5,
    maximum = 5,
  },
  {
    name = "Contrast2012",
    classification = "shared",
    value_type = "int",
    minimum = -100,
    maximum = 100,
  },
  {
    name = "Saturation",
    classification = "shared",
    value_type = "int",
    minimum = -100,
    maximum = 100,
  },
}

Capabilities.FORBIDDEN_FIELDS = {
  MaskGroupBasedCorrections = true,
}

local write_path_names = {
  apply_develop_settings = "applyDevelopSettings",
  plugin_preset = "plugin preset",
  develop_controller = "LrDevelopController",
}

local function copy_table(source)
  local target = {}
  for key, value in pairs(source) do
    if type(value) == "table" then
      target[key] = copy_table(value)
    else
      target[key] = value
    end
  end
  return target
end

local function validation_error(message)
  return nil, { code = "validation_failed", message = message }
end

function Capabilities.default_report(meta)
  meta = meta or {}
  local report = {
    schema_version = Capabilities.SCHEMA_VERSION,
    verified = false,
    m0b_passed = false,
    metadata = {
      lr_version = meta.lr_version,
      platform = meta.platform,
    },
    write_paths = {},
    fields = {},
  }
  for _, id in ipairs(Capabilities.WRITE_PATH_PRIORITY) do
    report.write_paths[#report.write_paths + 1] = {
      id = id,
      name = write_path_names[id],
      status = "unverified",
    }
  end
  for _, spec in ipairs(Capabilities.FIELDS) do
    report.fields[#report.fields + 1] = {
      name = spec.name,
      classification = spec.classification,
      value_type = spec.value_type,
      minimum = spec.minimum,
      maximum = spec.maximum,
      status = "unverified",
    }
  end
  return report
end

function Capabilities.field(report, name)
  if type(report) ~= "table" or type(report.fields) ~= "table" then
    return nil
  end
  for _, entry in ipairs(report.fields) do
    if entry.name == name then
      return entry
    end
  end
  return nil
end

function Capabilities.write_path(report, id)
  if type(report) ~= "table" or type(report.write_paths) ~= "table" then
    return nil
  end
  for _, entry in ipairs(report.write_paths) do
    if entry.id == id then
      return entry
    end
  end
  return nil
end

function Capabilities.is_field_writable(report, name)
  if Capabilities.FORBIDDEN_FIELDS[name] then
    return false
  end
  local entry = Capabilities.field(report, name)
  return entry ~= nil and entry.status == "supported"
end

function Capabilities.apply_probe_results(report, observations)
  if type(report) ~= "table" then
    return validation_error("report must be a table")
  end
  if type(observations) ~= "table" then
    return validation_error("observations must be a table")
  end
  local updated = copy_table(report)
  if updated.metadata == nil then
    updated.metadata = {}
  end
  if observations.lr_version ~= nil then
    if type(observations.lr_version) ~= "string" then
      return validation_error("lr_version must be a string")
    end
    updated.metadata.lr_version = observations.lr_version
  end
  if observations.platform ~= nil then
    if type(observations.platform) ~= "string" then
      return validation_error("platform must be a string")
    end
    updated.metadata.platform = observations.platform
  end
  if observations.write_paths ~= nil then
    if type(observations.write_paths) ~= "table" then
      return validation_error("write_paths observations must be a table")
    end
    for id, status in pairs(observations.write_paths) do
      if type(id) ~= "string" or type(status) ~= "string" or not Capabilities.STATUS[status] then
        return validation_error("invalid write path observation: " .. tostring(id))
      end
      local entry = Capabilities.write_path(updated, id)
      if entry == nil then
        return validation_error("unknown write path: " .. id)
      end
      entry.status = status
    end
  end
  if observations.fields ~= nil then
    if type(observations.fields) ~= "table" then
      return validation_error("fields observations must be a table")
    end
    for name, status in pairs(observations.fields) do
      if type(name) ~= "string" or type(status) ~= "string" or not Capabilities.STATUS[status] then
        return validation_error("invalid field observation: " .. tostring(name))
      end
      if Capabilities.FORBIDDEN_FIELDS[name] then
        return validation_error("forbidden field cannot be observed: " .. name)
      end
      local entry = Capabilities.field(updated, name)
      if entry == nil then
        return validation_error("unknown field: " .. name)
      end
      entry.status = status
    end
  end
  updated.schema_version = Capabilities.SCHEMA_VERSION
  updated.verified = false
  updated.m0b_passed = false
  return updated
end

function Capabilities.choose_write_path(report)
  for _, id in ipairs(Capabilities.WRITE_PATH_PRIORITY) do
    local entry = Capabilities.write_path(report, id)
    if entry ~= nil and entry.status == "supported" then
      return entry
    end
  end
  return nil, {
    code = "capability_missing",
    message = "no supported develop write path has been verified",
  }
end

return Capabilities
