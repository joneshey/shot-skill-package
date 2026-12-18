def test_json_roundtrip_nested_values(lua):
    lua.execute(
        """
        local Json = require("Core.Json")
        local source = Json.object({
          name = "demo",
          count = 2,
          enabled = true,
          ratio = 0.5,
          tags = Json.array({ "a", "b" }),
          nested = Json.object({
            empty = Json.array({}),
            nothing = Json.null,
          }),
        })
        local encoded = Json.encode(source)
        assert(encoded == '{"count":2,"enabled":true,"name":"demo","nested":{"empty":[],"nothing":null},"ratio":0.5,"tags":["a","b"]}')
        local decoded = Json.decode(encoded)
        assert(decoded.name == "demo" and decoded.count == 2 and decoded.enabled == true)
        assert(Json.is_array(decoded.tags) and decoded.tags[2] == "b")
        assert(Json.is_array(decoded.nested.empty) and #decoded.nested.empty == 0)
        assert(decoded.nested.nothing == Json.null)
        assert(Json.encode(decoded) == encoded)
        """
    )


def test_json_string_escapes_and_unicode(lua):
    lua.execute(
        r"""
        local Json = require("Core.Json")
        local raw = 'line1\n"quoted"\t\\slash'
        local encoded = Json.encode(raw)
        assert(encoded == '"line1\\n\\"quoted\\"\\t\\\\slash"')
        assert(Json.decode(encoded) == raw)

        local decoded = Json.decode('{"zh":"\\u4e2d","emoji":"\\ud83d\\ude00"}')
        assert(decoded.zh == "\228\184\173")
        assert(decoded.emoji == "\240\159\152\128")

        local zh = "\228\184\173\230\150\135"
        assert(Json.decode(Json.encode(zh)) == zh)
        """
    )


def test_json_empty_array_and_object_distinction(lua):
    lua.execute(
        """
        local Json = require("Core.Json")
        assert(Json.encode({}) == "{}")
        assert(Json.encode(Json.array({})) == "[]")
        assert(Json.encode({ 1, 2, 3 }) == "[1,2,3]")
        assert(Json.encode(Json.object({ a = 1 })) == '{"a":1}')
        assert(Json.is_array(Json.decode("[1,2]")) == true)
        assert(Json.is_array(Json.decode("{}")) == false)
        assert(Json.is_array(Json.decode("[]")) == true)
        """
    )


def test_json_rejects_invalid_input_and_types(lua):
    lua.execute(
        """
        local Json = require("Core.Json")
        local value, err = Json.decode("not json")
        assert(value == nil and err and err.code == "invalid_json")
        local value2, err2 = Json.decode('{"a":1} trailing')
        assert(value2 == nil and err2.code == "invalid_json")
        local value3, err3 = Json.decode('"unterminated')
        assert(value3 == nil and err3.code == "invalid_json")

        local enc, eerr = Json.encode(function() end)
        assert(enc == nil and type(eerr) == "table" and eerr.code == "json_encode_failed")
        local enc2, eerr2 = Json.encode(0 / 0)
        assert(enc2 == nil and eerr2.code == "json_encode_failed")
        local enc3, eerr3 = Json.encode({ [true] = "bad" })
        assert(enc3 == nil and eerr3.code == "json_encode_failed")
        """
    )
