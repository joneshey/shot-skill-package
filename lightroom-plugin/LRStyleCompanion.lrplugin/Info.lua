return {
  LrSdkVersion = 14.3,
  LrSdkMinimumVersion = 14.0,
  LrToolkitIdentifier = "com.lrstylecompanion.plugin",
  LrPluginName = "LR Style Companion",
  LrPluginInfoProvider = "PluginInfoProvider.lua",
  VERSION = { major = 0, minor = 1, revision = 0, build = 1 },
  LrLibraryMenuItems = {
    {
      title = "LR Style Companion: M0b Probe...",
      file = "ProbeMenu.lua",
      enabledWhen = "photoSelected",
    },
    {
      title = "LR Style Companion: Check Service Health...",
      file = "HealthMenu.lua",
    },
  },
}
