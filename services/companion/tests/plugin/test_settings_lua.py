def test_settings_normalize_and_defaults(lua):
    lua.execute(
        r"""
        local Config = require("Core.Config")
        local Settings = require("Core.Settings")

        assert(Config.is_loopback_url("http://127.0.0.1:8765") == true)
        assert(Config.is_loopback_url("http://localhost") == true)
        assert(Config.is_loopback_url("http://127.0.0.1:99999") == false)
        assert(Config.is_loopback_url("http://127.0.0.1:0") == false)
        assert(Config.is_loopback_url("http://192.168.1.2:8765") == false)
        assert(Config.is_loopback_url("https://127.0.0.1:8765") == false)
        assert(Config.is_loopback_url("http://127.0.0.1:8765/path") == false)

        local defaults = Settings.defaults()
        assert(defaults.serviceUrl == "http://127.0.0.1:8765")
        assert(defaults.serviceToken == "" and defaults.serviceTimeout == 15
          and defaults.allowWriteProbe == false)

        local normalized, err = Settings.normalize({
          serviceUrl = " http://127.0.0.1:9000/// ",
          serviceToken = " tok-123 ",
          serviceTimeout = "30",
          allowWriteProbe = true,
        })
        assert(err == nil and normalized.serviceUrl == "http://127.0.0.1:9000")
        assert(normalized.serviceToken == "tok-123" and normalized.serviceTimeout == 30)
        assert(normalized.allowWriteProbe == true)

        local bad_url, bad_url_err = Settings.normalize({
          serviceUrl = "http://example.com:8765",
          serviceTimeout = 15,
        })
        assert(bad_url == nil and bad_url_err.code == "validation_failed")

        local bad_timeout, timeout_err = Settings.normalize({
          serviceUrl = "http://localhost:8765",
          serviceTimeout = "not-a-number",
        })
        assert(bad_timeout == nil and timeout_err.code == "validation_failed")

        local too_slow, slow_err = Settings.normalize({
          serviceUrl = "http://localhost:8765",
          serviceTimeout = 121,
        })
        assert(too_slow == nil and slow_err.code == "validation_failed")

        local fractional, fractional_err = Settings.normalize({
          serviceUrl = "http://localhost:8765",
          serviceTimeout = 1.5,
        })
        assert(fractional == nil and fractional_err.code == "validation_failed")

        local prefs = { serviceUrl = "not-a-url", serviceTimeout = 500, allowWriteProbe = "yes" }
        local current = Settings.for_dialog(prefs)
        assert(current.serviceUrl == "http://127.0.0.1:8765")
        assert(current.serviceTimeout == 15 and current.allowWriteProbe == false)

        local saved, save_err = Settings.save(prefs, normalized)
        assert(saved == true and save_err == nil)
        assert(prefs.serviceUrl == "http://127.0.0.1:9000"
          and prefs.serviceToken == "tok-123"
          and prefs.serviceTimeout == 30
          and prefs.allowWriteProbe == true)
        """
    )


def test_settings_menu_saves_normalized_preferences_without_exposing_token(lua):
    lua.execute(
        r"""
        local dialogs = {}
        local prefs = {}
        local seen_dialog = nil
        local fake_modules = {
          LrDialogs = {
            message = function(title, message, style)
              dialogs[#dialogs + 1] = { title = title, message = message, style = style }
            end,
            presentModalDialog = function(options)
              seen_dialog = options
              local properties = options.contents.bind_to_object
              properties.serviceUrl = "http://127.0.0.1:9000/"
              properties.serviceToken = "  new-token-123  "
              properties.serviceTimeoutText = "30"
              properties.allowWriteProbe = true
              return "ok"
            end,
          },
          LrFunctionContext = {
            postAsyncTaskWithContext = function(name, fn)
              assert(type(name) == "string" and #name > 0)
              fn({})
            end,
          },
          LrPathUtils = {
            child = function(parent, child) return parent .. "/" .. child end,
          },
          LrPrefs = {
            prefsForPlugin = function() return prefs end,
          },
          LrView = {
            osFactory = function()
              local f = {}
              function f:column(t) return t end
              function f:static_text(t) return t end
              function f:edit_field(t) return t end
              function f:checkbox(t) return t end
              function f:control_spacing() return 4 end
              return f
            end,
            bind = function(key) return { key = key } end,
          },
          LrBinding = {
            makePropertyTable = function(context) return {} end,
          },
        }
        function import(name)
          local module = fake_modules[name]
          if module == nil then error("unknown module: " .. tostring(name)) end
          return module
        end
        _PLUGIN = { path = _PLUGIN_ROOT }

        dofile(_PLUGIN_ROOT .. "/SettingsMenu.lua")
        assert(seen_dialog ~= nil)
        assert(seen_dialog.title == "LR Style Companion Settings")
        assert(seen_dialog.actionVerb == "Save" and seen_dialog.cancelVerb == "Cancel")
        assert(prefs.serviceUrl == "http://127.0.0.1:9000")
        assert(prefs.serviceToken == "new-token-123")
        assert(prefs.serviceTimeout == 30)
        assert(prefs.allowWriteProbe == true)
        assert(#dialogs == 1 and dialogs[1].style == "info")
        assert(dialogs[1].message:find("Settings saved.", 1, true) ~= nil)
        assert(dialogs[1].message:find("write probe: enabled", 1, true) ~= nil)
        assert(dialogs[1].message:find("new-token-123", 1, true) == nil)
        """
    )


def test_settings_menu_cancels_without_writing(lua):
    lua.execute(
        r"""
        local messages = {}
        local prefs = { serviceUrl = "http://127.0.0.1:8765", serviceTimeout = 15 }
        local fake_modules = {
          LrDialogs = {
            message = function(title, message, style)
              messages[#messages + 1] = { title = title, message = message, style = style }
            end,
            presentModalDialog = function(options)
              return "cancel"
            end,
          },
          LrFunctionContext = {
            postAsyncTaskWithContext = function(name, fn) fn({}) end,
          },
          LrPathUtils = {
            child = function(parent, child) return parent .. "/" .. child end,
          },
          LrPrefs = { prefsForPlugin = function() return prefs end },
          LrView = {
            osFactory = function()
              local f = {}
              function f:column(t) return t end
              function f:static_text(t) return t end
              function f:edit_field(t) return t end
              function f:checkbox(t) return t end
              function f:control_spacing() return 4 end
              return f
            end,
            bind = function(key) return { key = key } end,
          },
          LrBinding = { makePropertyTable = function(context) return {} end },
        }
        function import(name)
          local module = fake_modules[name]
          if module == nil then error("unknown module: " .. tostring(name)) end
          return module
        end
        _PLUGIN = { path = _PLUGIN_ROOT }

        dofile(_PLUGIN_ROOT .. "/SettingsMenu.lua")
        assert(#messages == 0)
        assert(prefs.serviceUrl == "http://127.0.0.1:8765" and prefs.serviceTimeout == 15)
        """
    )


def test_settings_menu_rejects_invalid_url_without_writing(lua):
    lua.execute(
        r"""
        local dialogs = {}
        local prefs = { serviceUrl = "http://127.0.0.1:8765", serviceTimeout = 15 }
        local fake_modules = {
          LrDialogs = {
            message = function(title, message, style)
              dialogs[#dialogs + 1] = { title = title, message = message, style = style }
            end,
            presentModalDialog = function(options)
              local properties = options.contents.bind_to_object
              properties.serviceUrl = "http://192.168.1.20:8765"
              return "ok"
            end,
          },
          LrFunctionContext = { postAsyncTaskWithContext = function(name, fn) fn({}) end },
          LrPathUtils = {
            child = function(parent, child) return parent .. "/" .. child end,
          },
          LrPrefs = { prefsForPlugin = function() return prefs end },
          LrView = {
            osFactory = function()
              local f = {}
              function f:column(t) return t end
              function f:static_text(t) return t end
              function f:edit_field(t) return t end
              function f:checkbox(t) return t end
              function f:control_spacing() return 4 end
              return f
            end,
            bind = function(key) return { key = key } end,
          },
          LrBinding = { makePropertyTable = function(context) return {} end },
        }
        function import(name)
          local module = fake_modules[name]
          if module == nil then error("unknown module: " .. tostring(name)) end
          return module
        end
        _PLUGIN = { path = _PLUGIN_ROOT }

        dofile(_PLUGIN_ROOT .. "/SettingsMenu.lua")
        assert(#dialogs == 1 and dialogs[1].style == "critical")
        assert(dialogs[1].message:find("loopback", 1, true) ~= nil)
        assert(prefs.serviceUrl == "http://127.0.0.1:8765")
        """
    )
