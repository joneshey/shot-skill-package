def test_default_report_marks_everything_unverified(lua):
    lua.execute(
        """
        local Capabilities = require("Core.Capabilities")
        assert(Capabilities.SCHEMA_VERSION == "1.0")
        local report = Capabilities.default_report({ lr_version = "14.3", platform = "win" })
        assert(report.schema_version == "1.0")
        assert(report.verified == false and report.m0b_passed == false)
        assert(report.metadata.lr_version == "14.3" and report.metadata.platform == "win")
        assert(#report.write_paths == 3)
        for _, path in ipairs(report.write_paths) do
          assert(path.status == "unverified")
        end
        assert(#report.fields == 3)
        for _, field in ipairs(report.fields) do
          assert(field.status == "unverified")
        end
        local chosen, err = Capabilities.choose_write_path(report)
        assert(chosen == nil and err and err.code == "capability_missing")
        """
    )


def test_whitelist_matches_companion_policy_and_forbids_masks(lua):
    lua.execute(
        """
        local Capabilities = require("Core.Capabilities")
        local report = Capabilities.default_report()
        local exposure = Capabilities.field(report, "Exposure2012")
        assert(exposure and exposure.classification == "adaptive" and exposure.value_type == "number")
        assert(exposure.minimum == -5 and exposure.maximum == 5)
        local contrast = Capabilities.field(report, "Contrast2012")
        assert(contrast and contrast.classification == "shared" and contrast.value_type == "int")
        assert(contrast.minimum == -100 and contrast.maximum == 100)
        local saturation = Capabilities.field(report, "Saturation")
        assert(saturation and saturation.classification == "shared" and saturation.value_type == "int")
        assert(saturation.minimum == -100 and saturation.maximum == 100)

        assert(Capabilities.FORBIDDEN_FIELDS.MaskGroupBasedCorrections == true)
        assert(Capabilities.field(report, "MaskGroupBasedCorrections") == nil)
        assert(Capabilities.is_field_writable(report, "MaskGroupBasedCorrections") == false)
        assert(Capabilities.is_field_writable(report, "UnknownField") == false)
        assert(Capabilities.is_field_writable(report, "Exposure2012") == false)
        """
    )


def test_apply_probe_results_updates_only_observed_items(lua):
    lua.execute(
        """
        local Capabilities = require("Core.Capabilities")
        local report = Capabilities.default_report({ lr_version = "14.3" })
        local updated, err = Capabilities.apply_probe_results(report, {
          lr_version = "14.3.1",
          platform = "mac",
          write_paths = { apply_develop_settings = "supported" },
          fields = { Exposure2012 = "supported", Contrast2012 = "unsupported" },
        })
        assert(err == nil and updated ~= nil)
        assert(updated.metadata.lr_version == "14.3.1" and updated.metadata.platform == "mac")
        assert(updated.write_paths[1].status == "supported")
        assert(updated.write_paths[2].status == "unverified")
        assert(updated.write_paths[3].status == "unverified")
        assert(Capabilities.field(updated, "Exposure2012").status == "supported")
        assert(Capabilities.field(updated, "Contrast2012").status == "unsupported")
        assert(Capabilities.field(updated, "Saturation").status == "unverified")
        assert(updated.verified == false and updated.m0b_passed == false)

        assert(report.write_paths[1].status == "unverified")
        assert(Capabilities.field(report, "Exposure2012").status == "unverified")
        assert(report.metadata.platform == nil)
        """
    )


def test_choose_write_path_follows_priority_and_skips_non_supported(lua):
    lua.execute(
        """
        local Capabilities = require("Core.Capabilities")
        local report = Capabilities.default_report()
        local experimental, err = Capabilities.apply_probe_results(report, {
          write_paths = {
            apply_develop_settings = "experimental",
            plugin_preset = "supported",
            develop_controller = "supported",
          },
        })
        assert(err == nil)
        local chosen = Capabilities.choose_write_path(experimental)
        assert(chosen and chosen.id == "plugin_preset")

        local all_supported = Capabilities.apply_probe_results(experimental, {
          write_paths = {
            apply_develop_settings = "supported",
            plugin_preset = "supported",
            develop_controller = "supported",
          },
        })
        assert(Capabilities.choose_write_path(all_supported).id == "apply_develop_settings")
        local only_controller = Capabilities.apply_probe_results(report, {
          write_paths = { develop_controller = "supported" },
        })
        assert(Capabilities.choose_write_path(only_controller).id == "develop_controller")
        local none = Capabilities.apply_probe_results(report, {
          write_paths = {
            apply_develop_settings = "experimental",
            plugin_preset = "unsupported",
          },
        })
        local missing, missing_err = Capabilities.choose_write_path(none)
        assert(missing == nil and missing_err.code == "capability_missing")
        """
    )


def test_rejects_invalid_status_and_unknown_ids(lua):
    lua.execute(
        """
        local Capabilities = require("Core.Capabilities")
        local report = Capabilities.default_report()
        local bad_status, err = Capabilities.apply_probe_results(report, {
          fields = { Exposure2012 = "definitely" },
        })
        assert(bad_status == nil and err.code == "validation_failed")
        local bad_field, field_err = Capabilities.apply_probe_results(report, {
          fields = { NoSuchField = "supported" },
        })
        assert(bad_field == nil and field_err.code == "validation_failed")
        local forbidden, forbidden_err = Capabilities.apply_probe_results(report, {
          fields = { MaskGroupBasedCorrections = "supported" },
        })
        assert(forbidden == nil and forbidden_err.code == "validation_failed")
        local bad_path, path_err = Capabilities.apply_probe_results(report, {
          write_paths = { no_such_path = "supported" },
        })
        assert(bad_path == nil and path_err.code == "validation_failed")
        local bad_obs, obs_err = Capabilities.apply_probe_results(report, "nope")
        assert(bad_obs == nil and obs_err.code == "validation_failed")
        """
    )
