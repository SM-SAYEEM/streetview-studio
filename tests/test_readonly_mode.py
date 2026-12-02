import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

import server


POST_ENDPOINTS = (
    "/api/upload-audio",
    "/api/catalog/repair",
    "/api/catalog/sync",
    "/api/catalog/import",
    "/api/catalog/note",
    "/api/catalog/remove",
    "/api/tour/remove",
    "/api/delete",
    "/api/cancel",
    "/api/select-audio",
    "/api/delete-audio",
    "/api/config",
    "/api/view-copies",
    "/api/delete-view-copies",
    "/api/history/scan",
    "/api/history/download",
    "/api/history/resume",
    "/api/verify",
    "/api/scan",
    "/api/download",
    "/api/extend",
    "/api/prepend",
    "/api/trim",
    "/api/rename",
    "/api/open-folder",
)


class FakeHandler:
    def __init__(self, path, body=b"{}"):
        self.path = path
        self.headers = {
            "Content-Type": "application/json",
            "Content-Length": str(len(body)),
        }
        self.rfile = io.BytesIO(body)
        self.response = None
        self.wfile = io.BytesIO()

    def request_allowed(self):
        return True

    def send_json(self, payload, status=200):
        self.response = (payload, status)
        return self.response

    def send_response(self, status):
        self.response_status = status

    def send_header(self, *_):
        pass

    def end_headers(self):
        pass


def directory_snapshot(directory):
    snapshot = {}
    for root, _, filenames in os.walk(directory):
        for filename in filenames:
            path = os.path.join(root, filename)
            relative = os.path.relpath(path, directory)
            with open(path, "rb") as file:
                digest = hashlib.sha256(file.read()).hexdigest()
            stat = os.stat(path)
            snapshot[relative] = (stat.st_mtime_ns, stat.st_size, digest)
    return snapshot


class ReadOnlyMode(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.tours_dir = self.temp_dir.name
        tour_dir = os.path.join(self.tours_dir, "Saved Tour")
        os.makedirs(tour_dir)
        with open(os.path.join(tour_dir, "tour_data.json"), "w", encoding="utf-8") as file:
            json.dump([{"file": "pano_001.jpg", "width": 8192}], file)
        with open(os.path.join(tour_dir, "pano_001.jpg"), "wb") as file:
            file.write(b"unchanged image")
        with open(os.path.join(self.tours_dir, "catalog.json"), "w", encoding="utf-8") as file:
            json.dump({"catalog_version": 1, "entries": []}, file)
        self.original_snapshot = directory_snapshot(self.tours_dir)
        self.tours_dir_patch = patch.object(server, "TOURS_DIR", self.tours_dir)
        self.tours_dir_patch.start()
        self.addCleanup(self.tours_dir_patch.stop)
        self.addCleanup(self.temp_dir.cleanup)

    def test_every_post_endpoint_is_forbidden_without_modifying_tour_files(self):
        expected = {
            "ok": False,
            "error": "Viewer-only mode: changes are disabled.",
            "code": "read_only",
        }
        with patch.object(server, "READ_ONLY", True):
            for path in POST_ENDPOINTS:
                with self.subTest(path=path):
                    handler = FakeHandler(path, b"not-json")
                    server.StudioHandler.do_POST(handler)
                    self.assertEqual(handler.response, (expected, 403))
                    self.assertEqual(handler.rfile.read(), b"not-json")

        self.assertEqual(directory_snapshot(self.tours_dir), self.original_snapshot)

    def test_browse_folder_is_forbidden_and_config_advertises_read_only(self):
        with patch.object(server, "READ_ONLY", True):
            browse = FakeHandler("/api/browse-folder")
            server.StudioHandler.do_GET(browse)
            self.assertEqual(browse.response[1], 403)
            self.assertEqual(browse.response[0]["code"], "read_only")

            config = FakeHandler("/api/config")
            server.StudioHandler.do_GET(config)
            self.assertTrue(config.response[0]["capabilities"]["read_only"])

    def test_catalog_export_remains_available(self):
        with patch.object(server, "READ_ONLY", True), \
                patch.object(server, "catalog_status", return_value=(
                    {"catalog_version": 1, "entries": []}, "missing"
                )):
            handler = FakeHandler("/api/catalog/export")
            server.StudioHandler.do_GET(handler)
            self.assertEqual(handler.response_status, 200)
            self.assertIn(b'"catalog_version": 1', handler.wfile.getvalue())

    def test_tour_quality_uses_saved_zoom_or_infers_from_first_width(self):
        examples = {
            "width-12000": ([{"file": "pano.jpg", "width": 12000}], None, 5),
            "width-6000": ([{"file": "pano.jpg", "width": 6000}], None, 4),
            "width-1": ([{"file": "pano.jpg", "width": 1}], None, 3),
            "width-0": ([{"file": "pano.jpg", "width": 0}], None, None),
            "saved-zoom": ([{"file": "pano.jpg", "width": 13000}], {"quality": {"zoom": 3}}, 3),
        }
        for name, (tour_data, tour_info, _) in examples.items():
            path = os.path.join(self.tours_dir, name)
            os.makedirs(path)
            with open(os.path.join(path, "tour_data.json"), "w", encoding="utf-8") as file:
                json.dump(tour_data, file)
            if tour_info is not None:
                with open(os.path.join(path, "tour_info.json"), "w", encoding="utf-8") as file:
                    json.dump(tour_info, file)

        handler = FakeHandler("/api/tours")
        with patch.object(server, "READ_ONLY", True):
            server.StudioHandler.do_GET(handler)
        zoom_by_name = {tour["name"]: tour["zoom_level"] for tour in handler.response[0]["tours"]}
        for name, (_, _, expected_zoom) in examples.items():
            with self.subTest(name=name):
                self.assertEqual(zoom_by_name[name], expected_zoom)

    def test_startup_skips_deleting_folder_sweep(self):
        class FakeServer:
            server_address = ("127.0.0.1", 8080)

            def serve_forever(self):
                raise KeyboardInterrupt

            def server_close(self):
                pass

        output = io.StringIO()
        with patch.object(server, "READ_ONLY", True), \
                patch.object(server, "setup_log_file"), \
                patch.object(server.instance_probe, "find_running_instance", return_value=None), \
                patch.object(server.control_core, "pick_run_mode", return_value="headless"), \
                patch.object(server, "create_http_server", return_value=FakeServer()), \
                patch.object(server.tour_removal, "sweep_deleting") as sweep, \
                contextlib.redirect_stdout(output):
            server.main([])

        sweep.assert_not_called()
        self.assertIn("Viewer-only mode active", output.getvalue())
