import http.server
import io
import json
import os
import subprocess
import sys
import threading
import unittest

import instance_probe
import request_utils
import version_info


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Versions(unittest.TestCase):
    def test_created_version_is_never_overwritten(self):
        info = {"created_with_version": "4.0.0", "schema_version": 1}
        version_info.stamp_info(info, creating=True)
        self.assertEqual(
            (info["created_with_version"], info["last_modified_with_version"]),
            ("4.0.0", version_info.APP_VERSION)
        )

    def test_new_tour_gets_created_version_only(self):
        info = version_info.stamp_info({}, modifying=False, creating=True)
        self.assertEqual(sorted(info), ["created_with_version", "schema_version"])
        self.assertEqual(info["created_with_version"], version_info.APP_VERSION)

    def test_old_or_legacy_tour_never_gets_a_made_up_created_version(self):
        for start in ({}, {"schema_version": 1, "capture_year": 2019}):
            info = version_info.stamp_info(dict(start))
            self.assertNotIn("created_with_version", info)
            self.assertEqual(info["last_modified_with_version"], version_info.APP_VERSION)

    def test_legacy_stamp_has_no_state_or_year(self):
        info = version_info.stamp_info({})
        self.assertEqual(
            sorted(info),
            ["last_modified_with_version", "schema_version"]
        )
        self.assertNotIn("capture_year", info)
        self.assertNotIn("state", info)

    def test_newer_schema_is_not_downgraded(self):
        self.assertEqual(version_info.stamp_info({"schema_version": 7})["schema_version"], 7)

    def test_bool_schema_is_replaced(self):
        self.assertEqual(version_info.stamp_info({"schema_version": True})["schema_version"], 1)

    def test_streetlevel_version_falls_back(self):
        self.assertTrue(version_info.streetlevel_version())


class Body(unittest.TestCase):
    def parse(self, raw, length=None, limit=100):
        headers = {"Content-Length": str(len(raw) if length is None else length)}
        return request_utils.read_json_body(headers, io.BytesIO(raw), limit)

    def test_cases(self):
        self.assertEqual(self.parse(b'{"a":1}')[0], {"a": 1})
        for raw, code in (
            (b"{bad", 400),
            (b"[1]", 400),
            (b"\xff\xfe", 400),
            (b'{"a":"' + b"x" * 200 + b'"}', 413)
        ):
            self.assertEqual(self.parse(raw)[1][1], code, raw)
        self.assertEqual(
            request_utils.read_json_body({"Content-Length": "abc"}, io.BytesIO(b""))[1][1],
            400
        )
        self.assertEqual(request_utils.read_json_body({}, io.BytesIO(b""))[0], {})

    def test_text_field(self):
        self.assertEqual(request_utils.text_field({"n": " a "}, "n")[0], "a")
        self.assertIsNotNone(request_utils.text_field({"n": 5}, "n")[1])
        self.assertIsNotNone(request_utils.text_field({"n": "  "}, "n")[1])
        self.assertEqual(
            request_utils.text_field({}, "n", required=False),
            ("", None)
        )


class Probe(unittest.TestCase):
    def test_finds_studio_and_ignores_others(self):
        class Studio(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = (
                    json.dumps(instance_probe.ping_payload("4.1.0")).encode()
                    if self.path == "/api/ping" else b"no"
                )
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        class Other(Studio):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"<html>some other app</html>")

        servers = []
        for handler in (Other, Studio):
            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
            servers.append(server)
            threading.Thread(target=server.serve_forever, daemon=True).start()

        def stop_servers():
            for server in servers:
                server.shutdown()
                server.server_close()

        self.addCleanup(stop_servers)
        ports = [server.server_address[1] for server in servers]
        self.assertEqual(instance_probe.find_running_instance(ports), ports[1])
        self.assertIsNone(instance_probe.find_running_instance([ports[0], 1]))


class LazyStartup(unittest.TestCase):
    def test_server_starts_when_pillow_is_missing(self):
        script = """
import importlib.abc
import io
import sys
import types

class BlockPillow(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "PIL" or fullname.startswith("PIL."):
            raise ModuleNotFoundError("blocked PIL for startup test")

sys.meta_path.insert(0, BlockPillow())
import server
assert server.Image is None
assert "blocked PIL" in server.DOWNLOADER_IMPORT_ERROR

def handler_for(path, body=b"{}"):
    handler = object.__new__(server.StudioHandler)
    handler.path = path
    handler.headers = {
        "Host": "localhost:8080",
        "Content-Type": "application/json",
        "Content-Length": str(len(body))
    }
    handler.server = types.SimpleNamespace(server_address=("127.0.0.1", 8080))
    handler.rfile = io.BytesIO(body)
    handler.response = {}
    handler.send_json = lambda payload, code=200: handler.response.update(
        payload=payload, code=code
    )
    return handler

post_handler = handler_for("/api/download")
server.StudioHandler.do_POST(post_handler)
assert post_handler.response["code"] == 501
assert post_handler.rfile.read() == b""

bad_handler = handler_for("/api/download", b"{")
server.StudioHandler.do_POST(bad_handler)
assert bad_handler.response["code"] == 400
assert bad_handler.response["payload"]["code"] == "bad_request"

get_handler = handler_for("/api/ping")
server.StudioHandler.do_GET(get_handler)
assert get_handler.response["payload"] == {
    "app": "streetview-studio",
    "version": server.version_info.APP_VERSION
}
"""
        result = subprocess.run(
            [sys.executable, "-c", script],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
