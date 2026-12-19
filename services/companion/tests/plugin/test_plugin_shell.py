import json


def test_info_manifest_metadata(lua):
    lua.execute(
        """
        local info = dofile(_PLUGIN_ROOT .. "/Info.lua")
        assert(info.LrToolkitIdentifier == "com.lrstylecompanion.plugin")
        assert(info.LrPluginName == "LR Style Companion")
        assert(type(info.LrLibraryMenuItems) == "table" and #info.LrLibraryMenuItems == 3)
        assert(info.LrLibraryMenuItems[1].file == "SettingsMenu.lua")
        assert(info.LrLibraryMenuItems[2].file == "ProbeMenu.lua")
        assert(info.LrLibraryMenuItems[3].file == "HealthMenu.lua")
        """
    )


def test_config_defaults_and_overrides(lua):
    lua.execute(
        """
        local Config = require("Core.Config")
        local cfg = Config.from_prefs({})
        assert(cfg.base_url == "http://127.0.0.1:8765")
        assert(cfg.token == "")
        assert(cfg.timeout == 15)
        local custom = Config.from_prefs({
          serviceUrl = "http://127.0.0.1:9000/",
          serviceToken = "abc",
          serviceTimeout = 30,
        })
        assert(custom.base_url == "http://127.0.0.1:9000")
        assert(custom.token == "abc" and custom.timeout == 30)
        """
    )


def test_probe_menu_runs_probe_in_async_task_and_shows_summary(lua, tmp_path):
    lua.globals()._TEST_TEMP_DIR = tmp_path.as_posix()
    lua.execute(
        r"""
        local dialogs, imported, http_calls = {}, {}, {}
        local write_called = false
        local catalog = {}
        local photo = {
          metadata = { uuid = "menu-uuid-1", fileName = "IMG_0001.CR3", path = "/photos/IMG_0001.CR3" },
          settings = { Exposure2012 = 0.2, Contrast2012 = 5, Saturation = 0 },
        }
        function photo:getRawMetadata(key) return self.metadata[key] end
        function photo:getDevelopSettings() return self.settings end
        function photo:requestJpegThumbnail(width, height, callback)
          callback("fake-jpeg-bytes", nil)
          return true
        end
        function photo:createDevelopSnapshot() write_called = true; return true end
        function photo:applyDevelopSettings() write_called = true; return true end
        function photo:setPropertyForPlugin() write_called = true; return true end
        catalog.target_photo = photo
        catalog.target_photos = { photo }
        function catalog:getTargetPhoto() return self.target_photo end
        function catalog:getTargetPhotos() return self.target_photos end
        function catalog:withWriteAccessDo(name, callback) callback(); return true end

        local prefs = {
          serviceUrl = "http://127.0.0.1:8765",
          serviceToken = "tok",
          serviceTimeout = 5,
          allowWriteProbe = false,
        }
        local fake_modules = {
          LrApplication = { activeCatalog = function() return catalog end },
          LrExportSession = {},
          LrExportSettings = {},
          LrSystemInfo = { lrVersion = function() return "14.3" end },
          LrDevelopController = {},
          LrDialogs = {
            message = function(title, message, style)
              dialogs[#dialogs + 1] = { title = title, message = message, style = style }
            end,
          },
          LrTasks = {
            startAsyncTask = function(fn) fn() end,
            sleep = function() end,
          },
          LrPrefs = { prefsForPlugin = function() return prefs end },
          LrPathUtils = {
            child = function(parent, child) return parent .. "/" .. child end,
            getStandardFilePath = function(kind)
              assert(kind == "documents")
              return _TEST_TEMP_DIR
            end,
          },
          LrHttp = {
            get = function(url, headers, timeout)
              http_calls[#http_calls + 1] = { url = url, headers = headers, timeout = timeout }
              return '{"status":"ok","service_version":"0.1.0"}', {}, 200
            end,
            post = function() error("unexpected post") end,
            postMultipart = function() error("unexpected postMultipart") end,
          },
        }
        function import(name)
          imported[#imported + 1] = name
          local module = fake_modules[name]
          if module == nil then error("unknown module: " .. tostring(name)) end
          return module
        end
        _PLUGIN = { path = _PLUGIN_ROOT }

        dofile(_PLUGIN_ROOT .. "/ProbeMenu.lua")
        assert(#dialogs == 1)
        assert(dialogs[1].title:find("Probe", 1, true) ~= nil)
        assert(dialogs[1].message:find("G1", 1, true) ~= nil)
        assert(dialogs[1].message:find("G5", 1, true) ~= nil)
        assert(dialogs[1].message:find("unverified", 1, true) ~= nil)
        assert(dialogs[1].message:lower():find("m0b passed", 1, true) == nil)
        assert(dialogs[1].message:find("Report saved:", 1, true) ~= nil)
        assert(write_called == false)
        assert(#http_calls == 1)
        assert(http_calls[1].url == "http://127.0.0.1:8765/v1/health")
        assert(http_calls[1].headers["Authorization"] == "Bearer tok")
        assert(http_calls[1].timeout == 5)
        """
    )
    reports = list(tmp_path.glob("lr-style-companion-m0b-read-only-*.json"))
    assert len(reports) == 1
    payload = json.loads(reports[0].read_text(encoding="utf-8"))
    assert payload["mode"] == "read_only"
    assert payload["verified"] is False and payload["m0b_passed"] is False
    assert [gate["id"] for gate in payload["gates"]] == ["G1", "G2", "G3", "G4", "G5", "G6"]


def test_health_menu_shows_service_ok(lua):
    lua.execute(
        r"""
        local dialogs, http_calls = {}, {}
        local fake_modules = {
          LrDialogs = {
            message = function(title, message, style)
              dialogs[#dialogs + 1] = { title = title, message = message, style = style }
            end,
          },
          LrTasks = { startAsyncTask = function(fn) fn() end },
          LrPrefs = {
            prefsForPlugin = function()
              return {
                serviceUrl = "http://127.0.0.1:8765",
                serviceToken = "tok",
                serviceTimeout = 5,
              }
            end,
          },
          LrPathUtils = { child = function(parent, child) return parent .. "/" .. child end },
          LrHttp = {
            get = function(url, headers, timeout)
              http_calls[#http_calls + 1] = { url = url, headers = headers, timeout = timeout }
              return '{"status":"ok","service_version":"0.1.0"}', {}, 200
            end,
          },
        }
        function import(name)
          local module = fake_modules[name]
          if module == nil then error("unknown module: " .. tostring(name)) end
          return module
        end
        _PLUGIN = { path = _PLUGIN_ROOT }

        dofile(_PLUGIN_ROOT .. "/HealthMenu.lua")
        assert(#dialogs == 1)
        assert(dialogs[1].style == "info")
        assert(dialogs[1].message:find("ok", 1, true) ~= nil)
        assert(dialogs[1].message:find("0.1.0", 1, true) ~= nil)
        assert(#http_calls == 1 and http_calls[1].url == "http://127.0.0.1:8765/v1/health")
        assert(http_calls[1].headers["Authorization"] == "Bearer tok")
        """
    )


def test_health_menu_shows_service_error(lua):
    lua.execute(
        r"""
        local dialogs = {}
        local fake_modules = {
          LrDialogs = {
            message = function(title, message, style)
              dialogs[#dialogs + 1] = { title = title, message = message, style = style }
            end,
          },
          LrTasks = { startAsyncTask = function(fn) fn() end },
          LrPrefs = {
            prefsForPlugin = function()
              return { serviceUrl = "http://127.0.0.1:8765", serviceToken = "tok", serviceTimeout = 5 }
            end,
          },
          LrPathUtils = { child = function(parent, child) return parent .. "/" .. child end },
          LrHttp = {
            get = function(url, headers, timeout)
              local body = '{"error":{"code":"service_unavailable","message":"service down"}}'
              return body, {}, 503
            end,
          },
        }
        function import(name)
          local module = fake_modules[name]
          if module == nil then error("unknown module: " .. tostring(name)) end
          return module
        end
        _PLUGIN = { path = _PLUGIN_ROOT }

        dofile(_PLUGIN_ROOT .. "/HealthMenu.lua")
        assert(#dialogs == 1)
        assert(dialogs[1].style == "critical")
        assert(dialogs[1].message:find("service_unavailable", 1, true) ~= nil)
        assert(dialogs[1].message:find("service down", 1, true) ~= nil)
        """
    )


def test_plugin_info_provider_loads_and_shows_version_and_unverified_notice(lua):
    lua.execute(
        r"""
        local provider = dofile(_PLUGIN_ROOT .. "/PluginInfoProvider.lua")
        assert(type(provider) == "table")
        assert(type(provider.sectionsForTopOfDialog) == "function")
        local factory = {
          static_text = function(self, props) return props end,
        }
        local sections = provider.sectionsForTopOfDialog(factory, {})
        assert(type(sections) == "table" and #sections >= 1)
        local text = tostring(sections[1].title or "")
        for _, item in ipairs(sections[1]) do
          if type(item) == "table" and item.title then
            text = text .. "\n" .. tostring(item.title)
          end
        end
        assert(text:find("0.1.0", 1, true) ~= nil)
        assert(text:find("unverified", 1, true) ~= nil)
        assert(text:lower():find("m0b passed", 1, true) == nil)
        """
    )
