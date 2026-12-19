def test_http_get_health_with_bearer_token(lua):
    lua.execute(
        """
        local Http = require("Core.Http")
        local calls = {}
        local transport = {
          request = function(method, url, headers, body, timeout)
            table.insert(calls, { method = method, url = url, headers = headers, body = body, timeout = timeout })
            return { status = 200, headers = {}, body = '{"status":"ok","service_version":"0.1.0"}' }
          end,
        }
        local http, err = Http.new({
          base_url = "http://127.0.0.1:8765/",
          token = "tok",
          timeout = 5,
          transport = transport,
        })
        assert(http and not err)
        local data, request_err = http:health()
        assert(request_err == nil and data.status == "ok" and data.service_version == "0.1.0")
        local call = calls[1]
        assert(call.method == "GET" and call.url == "http://127.0.0.1:8765/v1/health")
        assert(call.headers["Authorization"] == "Bearer tok")
        assert(call.headers["Accept"] == "application/json")
        assert(call.timeout == 5)
        """
    )


def test_http_post_json_and_parse_error_body(lua):
    lua.execute(
        """
        local Http = require("Core.Http")
        local calls = {}
        local responses = {
          { status = 201, body = '{"session_id":"abc","state":"draft"}' },
          { status = 422, body = '{"error":{"code":"validation_failed","message":"bad input","details":{"field":"name"}}}' },
        }
        local transport = {
          request = function(method, url, headers, body, timeout)
            table.insert(calls, { method = method, url = url, headers = headers, body = body, timeout = timeout })
            return responses[#calls]
          end,
        }
        local http = Http.new({ base_url = "http://127.0.0.1:8765", token = "tok", transport = transport })
        local data, err = http:post("/v1/sessions", { name = "demo" })
        assert(err == nil and data.session_id == "abc" and data.state == "draft")
        assert(calls[1].method == "POST")
        assert(calls[1].headers["Content-Type"] == "application/json")
        assert(calls[1].body == '{"name":"demo"}')

        local bad, bad_err = http:post("/v1/sessions", {})
        assert(bad == nil and bad_err.code == "validation_failed")
        assert(bad_err.message == "bad input" and bad_err.status == 422)
        assert(bad_err.details.field == "name")
        """
    )


def test_http_omits_authorization_without_token(lua):
    lua.execute(
        """
        local Http = require("Core.Http")
        local calls = {}
        local transport = {
          request = function(method, url, headers, body, timeout)
            table.insert(calls, { headers = headers })
            return { status = 200, body = '{"ok":true}' }
          end,
        }
        local http = Http.new({ base_url = "http://localhost:8765", token = "", transport = transport })
        local data, err = http:get("/v1/health")
        assert(err == nil and data.ok == true)
        assert(calls[1].headers["Authorization"] == nil)
        assert(calls[1].headers["Accept"] == "application/json")
        """
    )


def test_http_rejects_non_loopback_base_url(lua):
    lua.execute(
        """
        local Http = require("Core.Http")
        local transport = { request = function() return { status = 200, body = "{}" } end }
        local bad, err = Http.new({
          base_url = "http://192.168.0.10:8765",
          token = "x",
          transport = transport,
        })
        assert(bad == nil and err and err.code == "validation_failed")

        local bad_https, https_err = Http.new({
          base_url = "https://example.com",
          token = "x",
          transport = transport,
        })
        assert(bad_https == nil and https_err.code == "validation_failed")

        local bad_port, port_err = Http.new({
          base_url = "http://127.0.0.1:99999",
          token = "x",
          transport = transport,
        })
        assert(bad_port == nil and port_err.code == "validation_failed")

        local bad_path, path_err = Http.new({
          base_url = "http://127.0.0.1:8765/path",
          token = "x",
          transport = transport,
        })
        assert(bad_path == nil and path_err.code == "validation_failed")
        """
    )


def test_http_allows_explicit_non_loopback_override(lua):
    lua.execute(
        """
        local Http = require("Core.Http")
        local transport = { request = function() return { status = 200, body = "{}" } end }
        local ok, err = Http.new({
          base_url = "https://example.com",
          token = "x",
          transport = transport,
          allow_non_loopback = true,
        })
        assert(ok and not err)

        local bad_timeout, timeout_err = Http.new({
          base_url = "http://127.0.0.1:8765",
          transport = transport,
          timeout = 0,
        })
        assert(bad_timeout == nil and timeout_err.code == "validation_failed")
        """
    )


def test_http_normalizes_transport_and_decode_errors(lua):
    lua.execute(
        """
        local Http = require("Core.Http")
        local throwing = { request = function() error("boom") end }
        local h1 = Http.new({ base_url = "http://127.0.0.1:8765", transport = throwing })
        local d1, e1 = h1:get("/v1/health")
        assert(d1 == nil and e1.code == "service_unavailable" and e1.message:find("boom", 1, true))

        local returning_nil = { request = function() return nil, "no response" end }
        local h2 = Http.new({ base_url = "http://127.0.0.1:8765", transport = returning_nil })
        local d2, e2 = h2:get("/v1/health")
        assert(d2 == nil and e2.code == "service_unavailable")

        local bad_json = { request = function() return { status = 200, body = "not json" } end }
        local h3 = Http.new({ base_url = "http://127.0.0.1:8765", transport = bad_json })
        local d3, e3 = h3:get("/v1/health")
        assert(d3 == nil and e3.code == "invalid_response" and e3.status == 200)
        """
    )


def test_http_multipart_parts_pass_through(lua):
    lua.execute(
        """
        local Http = require("Core.Http")
        local calls = {}
        local transport = {
          request = function(method, url, headers, body, timeout)
            table.insert(calls, { method = method, url = url, headers = headers, body = body, timeout = timeout })
            return { status = 201, body = '{"preview_id":"p1"}' }
          end,
        }
        local http = Http.new({ base_url = "http://127.0.0.1:8765", token = "tok", transport = transport })
        local parts = {
          { name = "photo_key", value = "p1" },
          { name = "file", filePath = "/tmp/p1.jpg" },
        }
        local data, err = http:post_multipart("/v1/sessions/s/previews", parts)
        assert(err == nil and data.preview_id == "p1")
        assert(calls[1].method == "POST_MULTIPART")
        assert(calls[1].url == "http://127.0.0.1:8765/v1/sessions/s/previews")
        assert(calls[1].body[1].name == "photo_key" and calls[1].body[2].filePath == "/tmp/p1.jpg")
        assert(calls[1].headers["Content-Type"] == nil)
        """
    )


def test_http_live_transport_wraps_lr_http(lua):
    lua.execute(
        """
        local Http = require("Core.Http")
        local calls = {}
        local fake_lr_http = {
          get = function(url, headers, timeout)
            table.insert(calls, { method = "GET", url = url, headers = headers, timeout = timeout })
            return '{"status":"ok"}', {}, 200
          end,
          post = function(url, body, headers, timeout)
            table.insert(calls, { method = "POST", url = url, body = body, headers = headers, timeout = timeout })
            return '{"ok":true}', {}, 201
          end,
          postMultipart = function(url, parts, headers, timeout)
            table.insert(calls, { method = "POST_MULTIPART", url = url, parts = parts, headers = headers, timeout = timeout })
            return '{"uploaded":true}', {}, 201
          end,
        }
        local transport = Http.live_transport(fake_lr_http)
        local http = Http.new({ base_url = "http://127.0.0.1:8765", token = "tok", transport = transport })
        local health, err = http:health()
        assert(err == nil and health.status == "ok")
        assert(calls[1].method == "GET" and calls[1].url == "http://127.0.0.1:8765/v1/health")

        local created, post_err = http:post("/v1/sessions", { name = "demo" })
        assert(post_err == nil and created.ok == true)
        assert(calls[2].method == "POST" and calls[2].body == '{"name":"demo"}')

        local uploaded, upload_err = http:post_multipart("/v1/sessions/s/previews", { { name = "photo_key", value = "p1" } })
        assert(upload_err == nil and uploaded.uploaded == true)
        assert(calls[3].method == "POST_MULTIPART")
        """
    )
