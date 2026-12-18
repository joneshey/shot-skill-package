def test_info_manifest_metadata(lua):
    lua.execute(
        """
        local info = dofile(_PLUGIN_ROOT .. "/Info.lua")
        assert(info.LrToolkitIdentifier == "com.lrstylecompanion.plugin")
        assert(info.LrPluginName == "LR Style Companion")
        assert(type(info.LrLibraryMenuItems) == "table" and #info.LrLibraryMenuItems == 2)
        assert(info.LrLibraryMenuItems[1].file == "ProbeMenu.lua")
        assert(info.LrLibraryMenuItems[2].file == "HealthMenu.lua")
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
