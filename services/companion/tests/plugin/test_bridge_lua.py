def test_empty_selection_does_not_read_target_photos(lua):
    lua.execute(
        r"""
        local Bridge = require("Core.Bridge")
        local calls = {}
        local catalog = {
          target_photo = nil,
          target_photos = { "should-not-be-read" },
        }
        function catalog:getTargetPhoto()
          calls.getTargetPhoto = (calls.getTargetPhoto or 0) + 1
          return self.target_photo
        end
        function catalog:getTargetPhotos()
          calls.getTargetPhotos = (calls.getTargetPhotos or 0) + 1
          return self.target_photos
        end
        local env = {
          LrApplication = { activeCatalog = function() return catalog end },
          plugin = { id = "com.lrstylecompanion.plugin" },
        }
        local bridge = Bridge.new(env)
        local photos, err = bridge:get_selection()
        assert(photos == nil and err and err.code == "no_selection")
        assert(calls.getTargetPhoto == 1)
        assert(calls.getTargetPhotos == nil)
        """
    )


def test_selection_and_photo_ref_identity_fields(lua):
    lua.execute(
        r"""
        local Bridge = require("Core.Bridge")
        local function raw_photo(meta, local_id)
          local photo = { metadata = meta, localIdentifier = local_id, calls = {} }
          function photo:getRawMetadata(key)
            return self.metadata[key]
          end
          return photo
        end
        local p1 = raw_photo({
          uuid = "abc-123",
          fileName = "IMG_0001.CR3",
          path = "/photos/IMG_0001.CR3",
          copyName = "Edit 1",
        })
        local p2 = raw_photo({
          fileName = "IMG_0002.CR3",
          path = "/photos/IMG_0002.CR3",
        }, "local-id-9")
        local catalog = {
          target_photo = p1,
          target_photos = { p1, p2 },
        }
        function catalog:getTargetPhoto() return self.target_photo end
        function catalog:getTargetPhotos() return self.target_photos end
        local env = {
          LrApplication = { activeCatalog = function() return catalog end },
          plugin = { id = "com.lrstylecompanion.plugin" },
        }
        local bridge = Bridge.new(env)
        local photos, err = bridge:get_selection()
        assert(err == nil and #photos == 2 and photos[1] == p1 and photos[2] == p2)

        local ref1 = bridge:photo_ref(p1, 2)
        assert(ref1.photo_key == "abc-123")
        assert(ref1.lr_uuid == "abc-123")
        assert(ref1.copy_name == "Edit 1")
        assert(ref1.file_name == "IMG_0001.CR3")
        assert(ref1.original_path == "/photos/IMG_0001.CR3")
        assert(ref1.group_order == 2)

        local ref2 = bridge:photo_ref(p2, 0)
        assert(ref2.lr_uuid == "local-id-9" and ref2.photo_key == "local-id-9")
        assert(ref2.copy_name == nil and ref2.group_order == 0)

        local raw = raw_photo({
          uuid = "bad key/with:chars and more than sixty four characters 0123456789",
          fileName = "long.jpg",
          path = "/photos/long.jpg",
        })
        local long_ref = bridge:photo_ref(raw, 1)
        assert(#long_ref.photo_key == 64)
        assert(long_ref.photo_key:match("^[A-Za-z0-9_-]+$") ~= nil)

        local no_identity = raw_photo({ fileName = "x.jpg", path = "/x.jpg" })
        local bad, bad_err = bridge:photo_ref(no_identity, 0)
        assert(bad == nil and bad_err.code == "photo_unresolved")
        local no_path = raw_photo({ uuid = "id-1", fileName = "x.jpg" })
        local bad2, bad_err2 = bridge:photo_ref(no_path, 0)
        assert(bad2 == nil and bad_err2.code == "photo_unresolved")
        """
    )


def test_read_develop_settings_success_and_sdk_error(lua):
    lua.execute(
        r"""
        local Bridge = require("Core.Bridge")
        local catalog = {
          target_photo = nil,
          target_photos = {},
        }
        function catalog:getTargetPhoto() return nil end
        local env = {
          LrApplication = { activeCatalog = function() return catalog end },
          plugin = { id = "com.lrstylecompanion.plugin" },
        }
        local bridge = Bridge.new(env)
        local photo = {
          settings = { Exposure2012 = 0.25, Contrast2012 = 10 },
        }
        function photo:getDevelopSettings()
          if self.throw_read then error("read failed") end
          return self.settings
        end
        local settings, err = bridge:read_develop_settings(photo)
        assert(err == nil and settings.Exposure2012 == 0.25 and settings.Contrast2012 == 10)

        photo.throw_read = true
        local failed, failed_err = bridge:read_develop_settings(photo)
        assert(failed == nil and failed_err.code == "service_unavailable")
        assert(failed_err.message:find("read failed", 1, true) ~= nil)
        """
    )


def test_create_restore_point_saves_whitelist_before_values_and_snapshot(lua):
    lua.execute(
        r"""
        local Bridge = require("Core.Bridge")
        local catalog = { gate_calls = {} }
        function catalog:withWriteAccessDo(name, callback)
          table.insert(self.gate_calls, name)
          callback()
          return true
        end
        local env = {
          LrApplication = { activeCatalog = function() return catalog end },
          plugin = { id = "com.lrstylecompanion.plugin" },
        }
        local bridge = Bridge.new(env)
        local photo = {
          settings = {
            Exposure2012 = 0.2,
            Contrast2012 = 5,
            Saturation = 3,
            MaskGroupBasedCorrections = { nested = true },
          },
          calls = {},
        }
        function photo:getDevelopSettings() return self.settings end
        function photo:createDevelopSnapshot(name, force)
          table.insert(self.calls, { name = name, force = force })
          return true
        end
        local point, err = bridge:create_restore_point(photo, "m0b-probe")
        assert(err == nil and point.kind == "lr_snapshot" and point.ref == "m0b-probe")
        assert(point.before_values.Exposure2012 == 0.2)
        assert(point.before_values.Contrast2012 == 5)
        assert(point.before_values.Saturation == 3)
        assert(point.before_values.MaskGroupBasedCorrections == nil)
        assert(#photo.calls == 1 and photo.calls[1].name == "m0b-probe" and photo.calls[1].force == true)
        assert(#catalog.gate_calls == 1)
        """
    )


def test_apply_actions_enforces_capabilities_whitelist_and_probe_candidate(lua):
    lua.execute(
        r"""
        local Bridge = require("Core.Bridge")
        local Capabilities = require("Core.Capabilities")
        local catalog = { gate_calls = {} }
        function catalog:withWriteAccessDo(name, callback)
          table.insert(self.gate_calls, name)
          callback()
          return true
        end
        local env = {
          LrApplication = { activeCatalog = function() return catalog end },
          plugin = { id = "com.lrstylecompanion.plugin" },
        }
        local bridge = Bridge.new(env)
        local photo = {
          settings = { Exposure2012 = 0.1, Contrast2012 = 0, Saturation = 0 },
          calls = {},
        }
        function photo:getDevelopSettings() return self.settings end
        function photo:applyDevelopSettings(settings, history_name, flatten)
          table.insert(self.calls, {
            settings = settings,
            history_name = history_name,
            flatten = flatten,
          })
          if self.apply_throws then error("apply boom") end
          if self.apply_returns_false then return false end
          for field, value in pairs(settings) do
            self.settings[field] = value
          end
          return true
        end
        local actions = { { field = "Exposure2012", value = 0.5 } }

        local default_applied, default_err = bridge:apply_actions(photo, actions)
        assert(default_applied == nil and default_err.code == "capability_missing")
        assert(#photo.calls == 0)

        local capability_report = Capabilities.apply_probe_results(Capabilities.default_report(), {
          write_paths = { apply_develop_settings = "supported" },
          fields = { Exposure2012 = "supported" },
        })
        env.capabilities = capability_report

        local unknown, unknown_err = bridge:apply_actions(photo, {
          { field = "NoSuchField", value = 1 },
        })
        assert(unknown == nil and unknown_err.code == "capability_missing")

        local forbidden, forbidden_err = bridge:apply_actions(photo, {
          { field = "MaskGroupBasedCorrections", value = "bad" },
        })
        assert(forbidden == nil and forbidden_err.code == "capability_missing")

        local unsupported_field, unsupported_err = bridge:apply_actions(photo, {
          { field = "Saturation", value = 10 },
        })
        assert(unsupported_field == nil and unsupported_err.code == "capability_missing")

        local applied, err = bridge:apply_actions(photo, actions, { history_name = "Apply plan" })
        assert(err == nil and applied[1].field == "Exposure2012" and applied[1].value == 0.5)
        assert(#photo.calls == 1)
        assert(photo.calls[1].settings.Exposure2012 == 0.5)
        assert(photo.calls[1].history_name == "Apply plan")
        assert(photo.calls[1].flatten == false)
        assert(photo.settings.Exposure2012 == 0.5)

        local preset_report = Capabilities.apply_probe_results(Capabilities.default_report(), {
          write_paths = { plugin_preset = "supported" },
        })
        env.capabilities = preset_report
        local preset_applied, preset_err = bridge:apply_actions(photo, actions)
        assert(preset_applied == nil and preset_err.code == "capability_missing")
        assert(preset_err.message:find("not implemented", 1, true) ~= nil)

        env.capabilities = nil
        local probe_applied, probe_err = bridge:apply_actions(photo, actions, {
          probe_candidate = true,
          history_name = "M0b probe",
        })
        assert(probe_err == nil and probe_applied[1].field == "Exposure2012")
        assert(#photo.calls == 2)
        assert(photo.calls[2].history_name == "M0b probe"
          and photo.calls[2].flatten == false
          and photo.calls[2].settings.Exposure2012 == 0.5)

        local probe_forbidden, probe_forbidden_err = bridge:apply_actions(photo, {
          { field = "MaskGroupBasedCorrections", value = "bad" },
        }, { probe_candidate = true })
        assert(probe_forbidden == nil and probe_forbidden_err.code == "capability_missing")

        photo.apply_throws = true
        local failed, failed_err = bridge:apply_actions(photo, actions, {
          probe_candidate = true,
          history_name = "M0b probe",
        })
        assert(failed == nil and failed_err.code == "apply_failed")
        assert(failed_err.message:find("apply boom", 1, true) ~= nil)

        photo.apply_throws = false
        photo.apply_returns_false = true
        local false_result, false_err = bridge:apply_actions(photo, actions, {
          probe_candidate = true,
          history_name = "M0b probe",
        })
        assert(false_result == nil and false_err.code == "apply_failed")
        """
    )


def test_read_back_and_restore_snapshot(lua):
    lua.execute(
        r"""
        local Bridge = require("Core.Bridge")
        local catalog = { gate_calls = {} }
        function catalog:withWriteAccessDo(name, callback)
          table.insert(self.gate_calls, name)
          callback()
          return true
        end
        local env = {
          LrApplication = { activeCatalog = function() return catalog end },
          plugin = { id = "com.lrstylecompanion.plugin" },
        }
        local bridge = Bridge.new(env)
        local named = { name = "snap-by-field" }
        local method_snapshot = {}
        function method_snapshot:getName() return "snap-by-method" end
        local photo = {
          settings = { Exposure2012 = 0.4, Contrast2012 = 7, Saturation = 1 },
          snapshots = { named, method_snapshot },
          restored = {},
        }
        function photo:getDevelopSettings() return self.settings end
        function photo:getDevelopSnapshots() return self.snapshots end
        function photo:applyDevelopSnapshot(snapshot, force)
          table.insert(self.restored, { snapshot = snapshot, force = force })
          return true
        end

        local values, err = bridge:read_back(photo, { "Exposure2012", "Saturation" })
        assert(err == nil and values.Exposure2012 == 0.4 and values.Saturation == 1)
        assert(values.Contrast2012 == nil)

        local ok1, restore_err1 = bridge:restore_snapshot(photo, "snap-by-field")
        assert(ok1 == true and restore_err1 == nil)
        assert(#photo.restored == 1 and photo.restored[1].snapshot == named)
        assert(photo.restored[1].force == true)

        local ok2, restore_err2 = bridge:restore_snapshot(photo, "snap-by-method")
        assert(ok2 == true and restore_err2 == nil)
        assert(#photo.restored == 2 and photo.restored[2].snapshot == method_snapshot)

        local missing, missing_err = bridge:restore_snapshot(photo, "no-such-snapshot")
        assert(missing == nil and missing_err.code == "snapshot_unavailable")
        assert(#photo.restored == 2)
        """
    )


def test_write_review_mark_uses_plugin_property_and_reads_back(lua):
    lua.execute(
        r"""
        local Bridge = require("Core.Bridge")
        local plugin = { id = "com.lrstylecompanion.plugin" }
        local catalog = { gate_calls = {} }
        function catalog:withWriteAccessDo(name, callback)
          table.insert(self.gate_calls, name)
          callback()
          return true
        end
        local env = {
          LrApplication = { activeCatalog = function() return catalog end },
          plugin = plugin,
        }
        local bridge = Bridge.new(env)
        local photo = {
          calls = {},
          properties = {},
        }
        function photo:setPropertyForPlugin(target_plugin, field, value)
          table.insert(self.calls, { kind = "set", plugin = target_plugin, field = field, value = value })
          self.properties[field] = value
          return true
        end
        function photo:getPropertyForPlugin(target_plugin, field)
          table.insert(self.calls, { kind = "get", plugin = target_plugin, field = field })
          return self.properties[field]
        end
        local readback, err = bridge:write_review_mark(photo, "review_status", "pass")
        assert(err == nil and readback.field == "review_status")
        assert(readback.value == "pass" and readback.readback_available == true)
        assert(#photo.calls == 2)
        assert(photo.calls[1].kind == "set" and photo.calls[1].plugin == plugin
          and photo.calls[1].field == "review_status" and photo.calls[1].value == "pass")
        assert(photo.calls[2].kind == "get" and photo.calls[2].plugin == plugin
          and photo.calls[2].field == "review_status")

        local numeric_readback, numeric_err = bridge:write_review_mark(photo, "review_version", 2)
        assert(numeric_err == nil and numeric_readback.value == "2")
        """
    )


def test_request_preview_sync_returns_bytes_or_preview_error(lua):
    lua.execute(
        r"""
        local Bridge = require("Core.Bridge")
        local env = {
          LrApplication = { activeCatalog = function() return {} end },
          plugin = { id = "com.lrstylecompanion.plugin" },
          LrTasks = { sleep = function() end },
        }
        local bridge = Bridge.new(env)
        local photo = {
          preview_bytes = "jpeg-bytes",
          calls = {},
        }
        function photo:requestJpegThumbnail(width, height, callback)
          table.insert(self.calls, { width = width, height = height })
          if self.preview_error then
            callback(nil, self.preview_error)
            return true
          end
          callback(self.preview_bytes, nil)
          return true
        end
        local data, err = bridge:request_preview_sync(photo, 256, 256, 1)
        assert(err == nil and data == "jpeg-bytes")
        assert(#photo.calls == 1 and photo.calls[1].width == 256 and photo.calls[1].height == 256)

        photo.preview_error = "thumbnail failed"
        local failed, failed_err = bridge:request_preview_sync(photo, 256, 256, 1)
        assert(failed == nil and failed_err.code == "preview_unavailable")
        assert(failed_err.message:find("thumbnail failed", 1, true) ~= nil)
        """
    )


def test_request_preview_retains_sdk_request_until_async_callback(lua):
    lua.execute(
        r"""
        local Bridge = require("Core.Bridge")
        local env = {
          LrApplication = { activeCatalog = function() return {} end },
          plugin = { id = "com.lrstylecompanion.plugin" },
          LrTasks = { sleep = function() end },
        }
        local bridge = Bridge.new(env)
        local photo = {}
        function photo:requestJpegThumbnail(width, height, callback)
          self.pending = callback
          return { id = "sdk-request-1" }
        end
        local received = {}
        local request, err = bridge:request_preview(photo, 128, 128, function(data, callback_err)
          received.data = data
          received.err = callback_err
        end)
        assert(err == nil and request ~= nil)
        assert(request.sdk_request.id == "sdk-request-1")
        assert(bridge._preview_requests[request] ~= nil)
        photo.pending("async-jpeg", nil)
        assert(received.data == "async-jpeg" and received.err == nil)
        assert(bridge._preview_requests[request] == nil)
        """
    )


def test_export_photos_executes_session_and_collects_rendition_paths(lua):
    lua.execute(
        r"""
        local Bridge = require("Core.Bridge")
        local captured = {}
        local executed = false
        local session = {}
        function session:doExportOnCurrentTask()
          executed = true
          return true
        end
        function session:renditions()
          local items = {
            { waitForRender = function() return true, "/out/a.jpg" end },
            { waitForRender = function() return true, "/out/b.jpg" end },
          }
          local index = 0
          return function()
            index = index + 1
            if items[index] then return index, items[index] end
          end
        end
        local env = {
          LrApplication = { activeCatalog = function() return {} end },
          plugin = { id = "com.lrstylecompanion.plugin" },
          LrExportSession = function(params)
            captured.params = params
            return session
          end,
        }
        local bridge = Bridge.new(env)
        local photos = { { id = "p1" }, { id = "p2" } }
        local settings = { LR_export_destinationPathPrefix = "/out" }
        local paths, err = bridge:export_photos(photos, settings)
        assert(err == nil and #paths == 2 and paths[1] == "/out/a.jpg" and paths[2] == "/out/b.jpg")
        assert(executed == true)
        assert(captured.params.photosToExport == photos and captured.params.exportSettings == settings)

        local failing_session = {}
        function failing_session:doExportOnCurrentTask() return true end
        function failing_session:renditions()
          local items = {
            { waitForRender = function() return false, "disk full" end },
          }
          local index = 0
          return function()
            index = index + 1
            if items[index] then return index, items[index] end
          end
        end
        env.LrExportSession = function() return failing_session end
        local failed, failed_err = bridge:export_photos(photos, settings)
        assert(failed == nil and failed_err.code == "export_failed")
        assert(failed_err.message:find("disk full", 1, true) ~= nil)

        env.LrExportSession = nil
        local missing, missing_err = bridge:export_photos(photos, settings)
        assert(missing == nil and missing_err.code == "capability_missing")
        """
    )


def test_lightroom_env_collects_sdk_modules_via_pcall_import(lua):
    lua.execute(
        r"""
        local imported = {}
        function import(name)
          table.insert(imported, name)
          if name == "LrExportSettings" then
            error("module unavailable")
          end
          return { module = name }
        end
        _PLUGIN = { path = "/fake/plugin" }
        local Bridge = require("Core.Bridge")
        local env = Bridge.lightroom_env()
        assert(#imported == 6)
        assert(env.LrApplication.module == "LrApplication")
        assert(env.LrTasks.module == "LrTasks")
        assert(env.LrExportSession.module == "LrExportSession")
        assert(env.LrExportSettings == nil)
        assert(env.LrSystemInfo.module == "LrSystemInfo")
        assert(env.LrDevelopController.module == "LrDevelopController")
        assert(env.plugin == _PLUGIN)
        """
    )


def test_capabilities_report_defaults_to_unverified(lua):
    lua.execute(
        r"""
        local Bridge = require("Core.Bridge")
        local env = {
          LrApplication = { activeCatalog = function() return {} end },
          plugin = { id = "com.lrstylecompanion.plugin" },
          lr_version = "14.3",
          platform = "win",
        }
        local bridge = Bridge.new(env)
        local report = bridge:capabilities()
        assert(report.verified == false and report.m0b_passed == false)
        assert(report.metadata.lr_version == "14.3" and report.metadata.platform == "win")
        for _, path in ipairs(report.write_paths) do
          assert(path.status == "unverified")
        end
        """
    )


def test_capabilities_collects_lr_version_and_platform_from_sdk_fallbacks(lua):
    lua.execute(
        r"""
        local Bridge = require("Core.Bridge")
        local env = {
          LrApplication = {
            activeCatalog = function() return {} end,
            versionString = function() return "15.0" end,
          },
          LrSystemInfo = {
            osPlatform = function() return "Windows" end,
          },
          plugin = { id = "com.lrstylecompanion.plugin" },
        }
        local bridge = Bridge.new(env)
        local report = bridge:capabilities()
        assert(report.metadata.lr_version == "15.0")
        assert(report.metadata.platform == "Windows")
        assert(report.verified == false and report.m0b_passed == false)
        """
    )


def test_write_access_requires_catalog_gate_instead_of_running_unguarded(lua):
    lua.execute(
        r"""
        local Bridge = require("Core.Bridge")
        local applied = false
        local photo = {
          settings = { Exposure2012 = 0.1, Contrast2012 = 0, Saturation = 0 },
        }
        function photo:getDevelopSettings() return self.settings end
        function photo:applyDevelopSettings(settings)
          applied = true
          for key, value in pairs(settings) do self.settings[key] = value end
          return true
        end
        local env = {
          LrApplication = {
            activeCatalog = function()
              return { getTargetPhoto = function() return nil end }
            end,
          },
          plugin = { id = "com.lrstylecompanion.plugin" },
        }
        local bridge = Bridge.new(env)
        local result, err = bridge:apply_actions(photo, {
          { field = "Exposure2012", value = 0.5 },
        }, { probe_candidate = true })
        assert(result == nil and err and err.code == "capability_missing")
        assert(applied == false)

        local env_no_catalog = {
          LrApplication = { activeCatalog = function() return nil end },
          plugin = { id = "com.lrstylecompanion.plugin" },
        }
        local bridge_no_catalog = Bridge.new(env_no_catalog)
        local result2, err2 = bridge_no_catalog:apply_actions(photo, {
          { field = "Exposure2012", value = 0.5 },
        }, { probe_candidate = true })
        assert(result2 == nil and err2 and err2.code == "service_unavailable")
        assert(applied == false)
        """
    )


def test_photo_ref_and_snapshot_handle_sdk_identity_and_string_snapshot_fallbacks(lua):
    lua.execute(
        r"""
        local Bridge = require("Core.Bridge")
        local write_gate_calls = 0
        local catalog = {}
        function catalog:withWriteAccessDo(label, callback)
          write_gate_calls = write_gate_calls + 1
          callback()
        end
        local env = {
          LrApplication = {
            activeCatalog = function() return catalog end,
          },
          plugin = { id = "com.lrstylecompanion.plugin" },
        }
        local bridge = Bridge.new(env)

        local photo = {
          uuid = "prop-uuid-7",
          metadata = { fileName = "IMG_7.CR3", path = "/photos/IMG_7.CR3" },
          snapshots = { "snap-by-name" },
          restored = {},
        }
        function photo:getRawMetadata(key) return self.metadata[key] end
        function photo:getDevelopSnapshots() return self.snapshots end
        function photo:applyDevelopSnapshot(snapshot, force)
          table.insert(self.restored, { snapshot = snapshot, force = force })
          return true
        end

        local ref, ref_err = bridge:photo_ref(photo, 0)
        assert(ref_err == nil and ref.photo_key == "prop-uuid-7" and ref.lr_uuid == "prop-uuid-7")

        local ok, restore_err = bridge:restore_snapshot(photo, "snap-by-name")
        assert(ok == true and restore_err == nil)
        assert(#photo.restored == 1 and photo.restored[1].snapshot == "snap-by-name")
        assert(photo.restored[1].force == true)
        assert(write_gate_calls == 1)
        """
    )
