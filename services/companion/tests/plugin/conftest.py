from pathlib import Path

import lupa.lua51 as lupa
import pytest

PLUGIN_ROOT = (
    Path(__file__).resolve().parents[4]
    / "lightroom-plugin"
    / "LRStyleCompanion.lrplugin"
)


@pytest.fixture
def lua():
    runtime = lupa.LuaRuntime(unpack_returned_tuples=True)
    root = PLUGIN_ROOT.as_posix()
    runtime.globals()._PLUGIN_ROOT = root
    runtime.execute(
        'package.path = _PLUGIN_ROOT .. "/?.lua;" .. _PLUGIN_ROOT .. "/?/init.lua;" .. package.path'
    )
    return runtime
