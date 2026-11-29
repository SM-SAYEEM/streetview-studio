import io
import json
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
from urllib.parse import quote

import numpy as np
from PIL import Image

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import server


class DepthArchive(unittest.TestCase):
    def setUp(self):
        self.tour_dir = tempfile.mkdtemp()
        self.depth_data = np.ones((2, 4), dtype="float32")
        self.full = types.SimpleNamespace(
            id="p1",
            lat=23.0,
            lon=90.0,
            elevation=1,
            heading=0.1,
            pitch=0.0,
            roll=0.0,
            date=None,
            image_sizes=[
                types.SimpleNamespace(x=8, y=4),
                types.SimpleNamespace(x=16, y=8),
            ],
            source=None,
            uploader=None,
            copyright_message=None,
            country_code=None,
            links=[],
            historical=[],
            depth=types.SimpleNamespace(data=self.depth_data),
        )
        self.status = {
            "counts": {"done": 0, "unavailable": 0, "failed": 0, "skipped": 0},
            "finished_tours": [],
        }

    def test_depth_lookup_retries_without_depth_and_saves_map(self):
        calls = []
        download_calls = []
        progress_messages = []

        class Session:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        def find_by_id(pano_id, download_depth, session):
            calls.append((pano_id, download_depth, session))
            if download_depth:
                raise ValueError("depth parsing failed")
            return self.full

        def fake_download(pano, path, zoom, quality):
            download_calls.append((pano, path, zoom, quality))
            with open(path, "wb") as image_file:
                image_file.write(b"x" * (2 * server.MEBIBYTE))
            return "done"

        update_status = server.update_job_status

        def capture_progress(status, **updates):
            if "message" in updates:
                progress_messages.append(updates["message"])
            update_status(status, **updates)

        with patch.object(server, "TimeoutSession", Session), \
                patch.object(server.streetview, "find_panorama_by_id", find_by_id), \
                patch.object(server, "download_one", side_effect=fake_download), \
                patch.object(server, "make_view_copy", return_value=False) as make_copy, \
                patch.object(server, "update_job_status", side_effect=capture_progress), \
                patch.dict(server.CONFIG, {"default_zoom_level": 3}):
            server.background_download_worker(
                self.status, types.SimpleNamespace(is_set=lambda: False),
                "test", self.tour_dir, [
                    types.SimpleNamespace(
                        id="p1",
                        image_sizes=[
                            types.SimpleNamespace(x=8, y=4),
                            types.SimpleNamespace(x=16, y=8),
                        ],
                    )
                ]
            )

        self.assertEqual([call[1] for call in calls], [True, False])
        self.assertIs(calls[0][2], calls[1][2])
        self.assertEqual(download_calls[0][2:], (1, 95))
        make_copy.assert_called_once_with(
            os.path.join(self.tour_dir, "pano_001.jpg"),
            os.path.join(self.tour_dir, "view", "pano_001.jpg")
        )
        depth_path = os.path.join(self.tour_dir, "depth", "pano_001.npz")
        with np.load(depth_path) as saved:
            np.testing.assert_array_equal(saved["depth"], self.depth_data)
        with open(os.path.join(self.tour_dir, "tour_data.json"), encoding="utf-8") as file:
            entry = json.load(file)[0]
        self.assertEqual((entry["file"], entry["width"], entry["height"]), ("pano_001.jpg", 16, 8))
        with open(os.path.join(self.tour_dir, "meta", "pano_001.json"), encoding="utf-8") as file:
            metadata = json.load(file)
        self.assertEqual((metadata["width"], metadata["height"]), (16, 8))
        self.assertTrue(any("average image size: 2.0 MB" in message for message in progress_messages))

    def test_insufficient_free_space_stops_before_creating_tour(self):
        tour_path = os.path.join(self.tour_dir, "not-created")
        route_pano = types.SimpleNamespace(
            id="large",
            image_sizes=[types.SimpleNamespace(x=10000, y=5000)],
        )
        with patch.object(
            server.shutil, "disk_usage", return_value=types.SimpleNamespace(free=server.MEBIBYTE)
        ) as disk_usage, patch.object(server, "download_one") as download:
            with self.assertRaisesRegex(
                RuntimeError, r"1\.0 MB free; 10\.9 MB required"
            ):
                server.background_download_worker(
                    self.status, types.SimpleNamespace(is_set=lambda: False),
                    "test", tour_path, [route_pano]
                )

        disk_usage.assert_called_once_with(server.TOURS_DIR)
        download.assert_not_called()
        self.assertFalse(os.path.exists(tour_path))

    def test_trim_removes_matching_depth_map(self):
        previous_tours_dir = server.TOURS_DIR
        server.TOURS_DIR = tempfile.mkdtemp()
        try:
            tour_dir = os.path.join(server.TOURS_DIR, "test")
            depth_dir = os.path.join(tour_dir, "depth")
            view_dir = os.path.join(tour_dir, "view")
            os.makedirs(depth_dir)
            os.makedirs(view_dir)
            for name in ("pano_001.jpg", "pano_002.jpg"):
                with open(os.path.join(tour_dir, name), "wb") as file:
                    file.write(b"image")
            depth_path = os.path.join(depth_dir, "pano_001.npz")
            with open(depth_path, "wb") as file:
                file.write(b"depth")
            view_path = os.path.join(view_dir, "pano_001.jpg")
            with open(view_path, "wb") as file:
                file.write(b"view")
            with open(os.path.join(tour_dir, "tour_data.json"), "w", encoding="utf-8") as file:
                json.dump([
                    {"file": "pano_001.jpg"},
                    {"file": "pano_002.jpg"},
                ], file)

            class Handler:
                def send_json(self, payload, status=200):
                    self.response = (payload, status)
                    return self.response

            handler = Handler()
            server.StudioHandler._trim_tour_locked(handler, {"name": "test"}, "first")

            self.assertEqual(handler.response[0]["ok"], True)
            self.assertFalse(os.path.exists(depth_path))
            self.assertFalse(os.path.exists(view_path))
        finally:
            server.TOURS_DIR = previous_tours_dir

    def test_existing_tour_view_copy_job_updates_tour_data(self):
        master_path = os.path.join(self.tour_dir, "pano_001.jpg")
        with open(master_path, "wb") as file:
            file.write(b"master")
        json_file = os.path.join(self.tour_dir, "tour_data.json")
        with open(json_file, "w", encoding="utf-8") as file:
            json.dump([{"file": "pano_001.jpg"}], file)

        calls = []

        def fake_view_copy(master, view):
            calls.append((master, view))
            os.makedirs(os.path.dirname(view), exist_ok=True)
            with open(view, "wb") as file:
                file.write(b"view")
            return True

        with patch.object(server, "make_view_copy", side_effect=fake_view_copy):
            server.make_view_copies_worker(
                self.status, types.SimpleNamespace(is_set=lambda: False),
                "test", self.tour_dir
            )

        with open(json_file, encoding="utf-8") as file:
            data = json.load(file)
        self.assertEqual(data[0]["view_file"], "view/pano_001.jpg")
        self.assertEqual(calls, [(master_path, os.path.join(self.tour_dir, "view", "pano_001.jpg"))])
        self.assertEqual(self.status["counts"]["done"], 1)

        with patch.object(server, "make_view_copy", side_effect=AssertionError("copy should be reused")):
            server.make_view_copies_worker(
                self.status, types.SimpleNamespace(is_set=lambda: False),
                "test", self.tour_dir
            )
        self.assertEqual(self.status["counts"]["skipped"], 1)

    def test_view_copy_api_starts_background_job(self):
        previous_tours_dir = server.TOURS_DIR
        server.TOURS_DIR = tempfile.mkdtemp()
        try:
            tour_dir = os.path.join(server.TOURS_DIR, "tour")
            os.makedirs(tour_dir)
            with open(os.path.join(tour_dir, "tour_data.json"), "w", encoding="utf-8") as file:
                json.dump([], file)
            body = json.dumps({"name": "tour"}).encode("utf-8")
            responses = []
            started = []
            handler = types.SimpleNamespace(
                path="/api/view-copies",
                headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
                request_allowed=lambda: True,
                rfile=io.BytesIO(body),
                send_json=lambda payload, code=200: responses.append((payload, code)),
            )

            def start_job(kind, name, work):
                started.append((kind, name, work))
                return True

            with patch.object(server.jobs, "start_job", side_effect=start_job):
                server.StudioHandler.do_POST(handler)

            self.assertEqual(responses, [({"ok": True}, 200)])
            self.assertEqual(started[0][:2], ("view-copies", "tour"))
            self.assertTrue(callable(started[0][2]))
        finally:
            server.TOURS_DIR = previous_tours_dir

    def test_translate_path_falls_back_to_master_and_prefers_existing_view(self):
        previous_tours_dir = server.TOURS_DIR
        server.TOURS_DIR = tempfile.mkdtemp()
        try:
            tour_dir = os.path.join(server.TOURS_DIR, "tour")
            os.makedirs(tour_dir)
            master_path = os.path.join(tour_dir, "pano_001.jpg")
            with open(master_path, "wb") as file:
                file.write(b"master")
            request_path = f"/tours/{quote('tour')}/view/pano_001.jpg"
            handler = types.SimpleNamespace()

            self.assertEqual(
                server.StudioHandler.translate_path(handler, request_path),
                os.path.realpath(master_path)
            )
            view_path = os.path.join(tour_dir, "view", "pano_001.jpg")
            os.makedirs(os.path.dirname(view_path))
            with open(view_path, "wb") as file:
                file.write(b"view")
            self.assertEqual(
                server.StudioHandler.translate_path(handler, request_path),
                os.path.realpath(view_path)
            )
        finally:
            server.TOURS_DIR = previous_tours_dir

    def test_tour_size_includes_subdirectories(self):
        previous_tours_dir = server.TOURS_DIR
        server.TOURS_DIR = tempfile.mkdtemp()
        try:
            tour_dir = os.path.join(server.TOURS_DIR, "tour")
            os.makedirs(os.path.join(tour_dir, "view"))
            with open(os.path.join(tour_dir, "tour_data.json"), "w", encoding="utf-8") as file:
                json.dump([{"lat": 23, "lon": 90}], file)
            with open(os.path.join(tour_dir, "view", "pano_001.jpg"), "wb") as file:
                file.write(b"x" * (1024 * 1024))

            handler = types.SimpleNamespace(
                path="/api/tours",
                request_allowed=lambda: True,
                send_json=lambda payload: setattr(handler, "response", payload),
            )
            server.StudioHandler.do_GET(handler)
            self.assertEqual(handler.response["tours"][0]["size_mb"], 1.0)
        finally:
            server.TOURS_DIR = previous_tours_dir

    def test_tours_api_reports_view_copy_flags_from_disk(self):
        previous_tours_dir = server.TOURS_DIR
        server.TOURS_DIR = tempfile.mkdtemp()
        try:
            for name, width, view_mode in (
                ("needs", 8193, None),
                ("ready", 8193, True),
                ("stale", 8193, False),
                ("small", 8192, None),
            ):
                tour_dir = os.path.join(server.TOURS_DIR, name)
                os.makedirs(tour_dir)
                Image.new("RGB", (width, 2)).save(os.path.join(tour_dir, "pano_001.jpg"))
                entry = {"file": "pano_001.jpg", "lat": 23, "lon": 90}
                if view_mode is not None:
                    entry["view_file"] = "view/pano_001.jpg"
                if view_mode:
                    view_dir = os.path.join(tour_dir, "view")
                    os.makedirs(view_dir)
                    Image.new("RGB", (2, 1)).save(os.path.join(view_dir, "pano_001.jpg"))
                with open(os.path.join(tour_dir, "tour_data.json"), "w", encoding="utf-8") as file:
                    json.dump([entry], file)

            handler = types.SimpleNamespace(
                path="/api/tours",
                request_allowed=lambda: True,
                send_json=lambda payload: setattr(handler, "response", payload),
            )
            server.StudioHandler.do_GET(handler)
            tours = {tour["name"]: tour for tour in handler.response["tours"]}

            self.assertEqual((tours["needs"]["has_view_copies"], tours["needs"]["needs_view_copies"]), (False, True))
            self.assertEqual((tours["ready"]["has_view_copies"], tours["ready"]["needs_view_copies"]), (True, False))
            self.assertEqual((tours["stale"]["has_view_copies"], tours["stale"]["needs_view_copies"]), (False, True))
            self.assertEqual((tours["small"]["has_view_copies"], tours["small"]["needs_view_copies"]), (False, False))
        finally:
            server.TOURS_DIR = previous_tours_dir

    def test_delete_view_copies_endpoint_preserves_masters_and_checks_job_lock(self):
        previous_tours_dir = server.TOURS_DIR
        server.TOURS_DIR = tempfile.mkdtemp()
        try:
            tour_dir = os.path.join(server.TOURS_DIR, "tour")
            view_dir = os.path.join(tour_dir, "view")
            meta_dir = os.path.join(tour_dir, "meta")
            depth_dir = os.path.join(tour_dir, "depth")
            os.makedirs(view_dir)
            os.makedirs(meta_dir)
            os.makedirs(depth_dir)
            master_path = os.path.join(tour_dir, "pano_001.jpg")
            with open(master_path, "wb") as file:
                file.write(b"unchanged-master")
            with open(master_path, "rb") as file:
                master_bytes = file.read()
            with open(os.path.join(view_dir, "pano_001.jpg"), "wb") as file:
                file.write(b"view")
            with open(os.path.join(meta_dir, "pano_001.json"), "w", encoding="utf-8") as file:
                file.write("{}")
            with open(os.path.join(depth_dir, "pano_001.npz"), "wb") as file:
                file.write(b"depth")
            json_file = os.path.join(tour_dir, "tour_data.json")
            with open(json_file, "w", encoding="utf-8") as file:
                json.dump([{"file": "pano_001.jpg", "view_file": "view/pano_001.jpg"}], file)

            def post_handler():
                body = json.dumps({"name": "tour"}).encode("utf-8")
                handler = types.SimpleNamespace(
                    path="/api/delete-view-copies",
                    headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
                    request_allowed=lambda: True,
                    rfile=io.BytesIO(body),
                    send_json=lambda payload, code=200: setattr(handler, "response", (payload, code)),
                )
                server.StudioHandler.do_POST(handler)
                return handler

            with patch.dict(server.jobs.job_status, {"active": True}):
                locked_response = post_handler()
            self.assertEqual(locked_response.response[1], 409)
            self.assertTrue(os.path.isdir(view_dir))

            with patch.object(server, "write_json_atomic", wraps=server.write_json_atomic) as write_json:
                response = post_handler()

            self.assertEqual(response.response, ({"ok": True}, 200))
            self.assertFalse(os.path.exists(view_dir))
            with open(master_path, "rb") as file:
                self.assertEqual(file.read(), master_bytes)
            self.assertTrue(os.path.isfile(os.path.join(meta_dir, "pano_001.json")))
            self.assertTrue(os.path.isfile(os.path.join(depth_dir, "pano_001.npz")))
            with open(json_file, encoding="utf-8") as file:
                self.assertNotIn("view_file", json.load(file)[0])
            write_json.assert_called_once()
        finally:
            server.TOURS_DIR = previous_tours_dir


if __name__ == "__main__":
    unittest.main()
