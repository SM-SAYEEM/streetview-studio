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
                types.SimpleNamespace(x=(index + 1) * 8, y=(index + 1) * 4)
                for index in range(6)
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
                            types.SimpleNamespace(x=(index + 1) * 8, y=(index + 1) * 4)
                            for index in range(6)
                        ],
                    )
                ]
            )

        self.assertEqual([call[1] for call in calls], [True, False])
        self.assertIs(calls[0][2], calls[1][2])
        self.assertEqual(download_calls[0][2:], (3, 95))
        make_copy.assert_called_once_with(
            os.path.join(self.tour_dir, "pano_001.jpg"),
            os.path.join(self.tour_dir, "view", "pano_001.jpg")
        )
        depth_path = os.path.join(self.tour_dir, "depth", "pano_001.npz")
        with np.load(depth_path) as saved:
            np.testing.assert_array_equal(saved["depth"], self.depth_data)
        with open(os.path.join(self.tour_dir, "tour_data.json"), encoding="utf-8") as file:
            entry = json.load(file)[0]
        self.assertEqual((entry["file"], entry["width"], entry["height"]), ("pano_001.jpg", 32, 16))
        with open(os.path.join(self.tour_dir, "meta", "pano_001.json"), encoding="utf-8") as file:
            metadata = json.load(file)
        self.assertEqual((metadata["width"], metadata["height"]), (32, 16))
        self.assertTrue(any("average image size: 2.0 MB" in message for message in progress_messages))

    def test_current_imagery_date_does_not_year_lock_tour_or_block_extend(self):
        self.full.date = types.SimpleNamespace(year=2022, month=3, day=1)
        tour_name = "TestingResume"
        tour_path = os.path.join(self.tour_dir, tour_name)

        class Session:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        def fake_download(_pano, path, *_args, **_kwargs):
            with open(path, "wb") as file:
                file.write(b"image")
            return "done"

        with patch.object(server, "TOURS_DIR", self.tour_dir), \
                patch.object(server, "TimeoutSession", Session), \
                patch.object(server.streetview, "find_panorama_by_id", return_value=self.full), \
                patch.object(server, "download_one", side_effect=fake_download), \
                patch.object(server, "make_view_copy", return_value=False):
            server.background_download_worker(
                self.status, types.SimpleNamespace(is_set=lambda: False),
                tour_name, tour_path, [
                    types.SimpleNamespace(id="p1", image_sizes=self.full.image_sizes)
                ]
            )

        with open(os.path.join(tour_path, "tour_data.json"), encoding="utf-8") as file:
            entry = json.load(file)[0]
        self.assertNotIn("capture_year", entry)
        with open(os.path.join(tour_path, "meta", "pano_001.json"), encoding="utf-8") as file:
            self.assertEqual(json.load(file)["capture_year"], 2022)

        get_responses = []
        get_handler = types.SimpleNamespace(
            path="/api/tours",
            request_allowed=lambda: True,
            send_json=lambda payload, code=200: get_responses.append((payload, code)),
        )
        extend_body = json.dumps({"name": tour_name, "extra": 1}).encode("utf-8")
        post_responses = []
        post_handler = types.SimpleNamespace(
            path="/api/extend",
            headers={
                "Content-Length": str(len(extend_body)),
                "Content-Type": "application/json",
            },
            request_allowed=lambda: True,
            rfile=io.BytesIO(extend_body),
            send_json=lambda payload, code=200: post_responses.append((payload, code)),
        )
        post_handler.reject_year_tour_extension = (
            lambda name: server.StudioHandler.reject_year_tour_extension(post_handler, name)
        )
        with patch.object(server, "TOURS_DIR", self.tour_dir), \
                patch.object(server.jobs, "start_job", return_value=True) as start_job:
            server.StudioHandler.do_GET(get_handler)
            server.StudioHandler.do_POST(post_handler)

        listed_tour = next(
            tour for tour in get_responses[0][0]["tours"]
            if tour["name"] == tour_name
        )
        self.assertNotIn("capture_year", listed_tour)
        self.assertEqual(post_responses, [({"ok": True}, 200)])
        self.assertEqual(start_job.call_args.args[:2], ("extend", tour_name))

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
            self.assertEqual(write_json.call_count, 2)
            self.assertEqual(
                {os.path.basename(call[0][0]) for call in write_json.call_args_list},
                {"tour_data.json", "tour_info.json"}
            )
        finally:
            server.TOURS_DIR = previous_tours_dir


class ScanTracing(unittest.TestCase):
    def setUp(self):
        self.panos = [
            types.SimpleNamespace(id=f"p{index}", lat=index * 0.001, lon=0.0, links=[])
            for index in range(5)
        ]
        for current, following in zip(self.panos, self.panos[1:]):
            current.links.append(types.SimpleNamespace(pano=following, direction=0.0))

    def trace(self, end_index=4, end_found=True, max_limit=20, cancel=None,
              initial_bearing=None, broken_id=None):
        start = self.panos[0]
        end = self.panos[end_index] if end_found else None
        end_lat, end_lon = self.panos[end_index].lat, self.panos[end_index].lon
        by_id = {pano.id: pano for pano in self.panos}

        def find_panorama(lat, lon, session=None):
            if (lat, lon) == (start.lat, start.lon):
                return start
            if (lat, lon) == (end_lat, end_lon):
                return end
            return None

        def find_by_id(pano_id, session=None):
            if pano_id == broken_id:
                raise OSError("lookup timed out")
            return by_id.get(pano_id)

        report = {}
        with patch.object(server.streetview, "find_panorama", side_effect=find_panorama), \
                patch.object(server.streetview, "find_panorama_by_id", side_effect=find_by_id):
            result = server.trace_road_panos(
                start.lat, start.lon, end_lat, end_lon,
                initial_bearing=initial_bearing, max_limit=max_limit,
                report=report, session=object(), cancel=cancel
            )
        self.assertIn("end_pano_found", report)
        self.assertEqual(report["destination_reached"], report["stop"] == "reached")
        return result, report

    def test_trace_reports_every_stop_reason_and_end_presence(self):
        _, report = self.trace()
        self.assertEqual(report["stop"], "reached")
        self.assertTrue(report["end_pano_found"])

        _, report = self.trace(max_limit=2)
        self.assertEqual(report["stop"], "limit")
        self.assertFalse(report["destination_reached"])
        self.assertIsNone(server.trace_failure_message({"stop": "limit"}, has_destination=False))

        self.panos[2].links.clear()
        _, report = self.trace(end_index=4, end_found=False)
        self.assertEqual(report["stop"], "dead_end")
        self.assertFalse(report["end_pano_found"])

        sharp = types.SimpleNamespace(id="sharp", lat=1.0, lon=1.0, links=[])
        self.panos[0].links = [types.SimpleNamespace(pano=sharp, direction=3.141592653589793)]
        _, report = self.trace(end_found=False, initial_bearing=0.0)
        self.assertEqual(report["stop"], "no_forward_link")

        self.panos[0].links = [types.SimpleNamespace(pano=self.panos[1], direction=0.0)]
        self.panos[1].links = [types.SimpleNamespace(pano=self.panos[2], direction=0.0)]
        self.panos[2].links = [types.SimpleNamespace(pano=self.panos[3], direction=0.0)]
        self.panos[3].links = [
            types.SimpleNamespace(pano=self.panos[2], direction=3.141592653589793),
            types.SimpleNamespace(pano=self.panos[0], direction=3.141592653589793),
        ]
        _, report = self.trace(end_index=4, end_found=False)
        self.assertEqual(report["stop"], "loop")

        _, report = self.trace(broken_id="p1")
        self.assertEqual(report["stop"], "lookup_failed")
        self.assertIn("lookup_error", report)

        _, report = self.trace(cancel=types.SimpleNamespace(is_set=lambda: True))
        self.assertEqual(report["stop"], "cancelled")

        with patch.object(server.streetview, "find_panorama", return_value=None):
            report = {}
            result = server.trace_road_panos(0.0, 0.0, report=report, session=object())
        self.assertEqual((result, report["stop"], report["end_pano_found"]), ([], "no_start_pano", False))


class HistoryRouteTracing(unittest.TestCase):
    def test_via_legs_join_without_duplicate_ids_and_require_each_leg(self):
        points = [(0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 2.0)]
        panos = {
            name: types.SimpleNamespace(id=name, lat=index, lon=index, links=[])
            for index, name in enumerate(("p0", "p1", "p2", "p3"))
        }
        calls = []

        def reached_leg(start_lat, start_lon, end_lat, end_lon, report, **kwargs):
            calls.append(((start_lat, start_lon), (end_lat, end_lon)))
            index = len(calls) - 1
            report.update(stop="reached", end_pano_found=True, destination_reached=True)
            return [
                panos[f"p{index}"],
                panos[f"p{index + 1}"],
            ]

        status = server.jobs.idle_status()
        with patch.object(server, "trace_road_panos", side_effect=reached_leg):
            route, report = server.trace_history_route(
                points, status, types.SimpleNamespace(is_set=lambda: False)
            )
        self.assertEqual(calls, list(zip(points, points[1:])))
        self.assertEqual([pano.id for pano in route], ["p0", "p1", "p2", "p3"])
        self.assertEqual(report["stop"], "reached")

        calls.clear()

        def failed_middle_leg(start_lat, start_lon, end_lat, end_lon, report, **kwargs):
            calls.append(((start_lat, start_lon), (end_lat, end_lon)))
            if len(calls) == 1:
                report.update(stop="reached", end_pano_found=True, destination_reached=True)
                return [panos["p0"], panos["p1"]]
            report.update(stop="dead_end", end_pano_found=True, destination_reached=False)
            return [panos["p1"], panos["p2"]]

        with patch.object(server, "trace_road_panos", side_effect=failed_middle_leg):
            route, report = server.trace_history_route(
                points, status, types.SimpleNamespace(is_set=lambda: False)
            )
        self.assertEqual(len(calls), 2)
        self.assertEqual([pano.id for pano in route], ["p0", "p1", "p2"])
        self.assertEqual(report["stop"], "dead_end")
        self.assertFalse(report["end_pano_found"])
        self.assertFalse(report["destination_reached"])


class ScanValidation(unittest.TestCase):
    def post(self, path, payload):
        body = json.dumps(payload).encode("utf-8")
        handler = types.SimpleNamespace(
            path=path,
            headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
            request_allowed=lambda: True,
            rfile=io.BytesIO(body),
            send_json=lambda data, code=200: setattr(handler, "response", (data, code)),
        )
        handler.reject_year_tour_extension = (
            lambda name: server.StudioHandler.reject_year_tour_extension(handler, name)
        )
        server.StudioHandler.do_POST(handler)
        return handler.response

    def test_scan_accepts_zero_and_reports_destination_status(self):
        def trace(start_lat, start_lon, end_lat, end_lon, max_limit, report):
            self.assertEqual((start_lat, start_lon), (0.0, 0.0))
            self.assertEqual((end_lat, end_lon), (0.0, 1.0))
            report.update(stop="reached", end_pano_found=True, destination_reached=True)
            return [types.SimpleNamespace(image_sizes=[types.SimpleNamespace(x=100, y=50)])]

        with patch.object(server, "trace_road_panos", side_effect=trace):
            response, code = self.post("/api/scan", {
                "start_link": "https://maps.google.com/maps/@0,0,3z",
                "end_link": "https://maps.google.com/maps/@0,1,3z",
            })
        self.assertEqual(code, 200)
        self.assertTrue(response["destination_reached"])
        self.assertEqual(response["report"]["stop"], "reached")

    def test_short_links_and_out_of_range_points_have_distinct_errors(self):
        start = "https://maps.google.com/maps/@23,90,3z"
        end = "https://maps.google.com/maps/@91,90,3z"
        short, short_code = self.post("/api/scan", {
            "start_link": "https://maps.app.goo.gl/example",
            "end_link": end,
        })
        out_of_range, range_code = self.post("/api/download", {
            "name": "test",
            "start_link": start,
            "end_link": end,
        })
        extend, extend_code = self.post("/api/extend", {
            "name": "test",
            "end_link": "https://maps.google.com/maps/@91,90,3z",
        })
        prepend, prepend_code = self.post("/api/prepend", {
            "name": "test",
            "end_link": "https://maps.app.goo.gl/example",
        })

        self.assertEqual((short_code, range_code, extend_code, prepend_code), (400, 400, 400, 400))
        self.assertIn("short maps.app.goo.gl", short["error"])
        self.assertIn("out of range", out_of_range["error"])
        self.assertIn("out of range", extend["error"])
        self.assertIn("short maps.app.goo.gl", prepend["error"])

    def test_scan_distinguishes_missing_end_and_incomplete_route(self):
        def trace(*args, report, **kwargs):
            report.update(stop="dead_end", end_pano_found=False, destination_reached=False)
            return []

        with patch.object(server, "trace_road_panos", side_effect=trace):
            no_end, no_end_code = self.post("/api/scan", {
                "start_link": "https://maps.google.com/maps/@23,90,3z",
                "end_link": "https://maps.google.com/maps/@23,91,3z",
            })
        self.assertEqual(no_end_code, 404)
        self.assertIn("No Street View panorama found at the End", no_end["error"])

        def no_start_trace(*args, report, **kwargs):
            report.update(stop="no_start_pano", end_pano_found=False, destination_reached=False)
            return []

        with patch.object(server, "trace_road_panos", side_effect=no_start_trace):
            no_start, no_start_code = self.post("/api/scan", {
                "start_link": "https://maps.google.com/maps/@23,90,3z",
                "end_link": "https://maps.google.com/maps/@23,91,3z",
            })
        self.assertEqual(no_start_code, 404)
        self.assertIn("No Street View panorama found at the Start", no_start["error"])

        def loop_trace(*args, report, **kwargs):
            report.update(stop="loop", end_pano_found=True, destination_reached=False)
            return []

        with patch.object(server, "trace_road_panos", side_effect=loop_trace):
            loop, loop_code = self.post("/api/scan", {
                "start_link": "https://maps.google.com/maps/@23,90,3z",
                "end_link": "https://maps.google.com/maps/@23,91,3z",
            })
        self.assertEqual(loop_code, 422)
        self.assertIn("loop was detected", loop["error"])
        self.assertFalse(loop["report"]["destination_reached"])


class HistoricalScan(unittest.TestCase):
    def post(self, payload):
        body = json.dumps(payload).encode("utf-8")
        handler = types.SimpleNamespace(
            path="/api/history/scan",
            headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
            request_allowed=lambda: True,
            rfile=io.BytesIO(body),
            send_json=lambda data, code=200: setattr(handler, "response", (data, code)),
        )
        server.StudioHandler.do_POST(handler)
        return handler.response

    def test_history_scan_job_stores_inventory_and_returns_scan_id(self):
        current = types.SimpleNamespace(
            id="current",
            lat=0.0,
            lon=0.0,
            links=[],
            historical=[types.SimpleNamespace(
                id="old",
                lat=0.0,
                lon=0.0,
                date="2022-03",
                is_third_party=False,
            )],
            image_sizes=[types.SimpleNamespace(x=(index + 1) * 1000, y=1000) for index in range(6)],
            date="2025-01",
            is_third_party=False,
        )
        historical = types.SimpleNamespace(
            id="old",
            lat=0.0,
            lon=0.0,
            links=[],
            historical=[],
            image_sizes=[types.SimpleNamespace(x=(index + 1) * 1000, y=1000) for index in range(6)],
            date="2022-03",
            is_third_party=False,
        )
        original_tours_dir = server.TOURS_DIR
        temporary_tours_dir = tempfile.mkdtemp()
        server.TOURS_DIR = temporary_tours_dir
        started = []
        trace_calls = []
        scan_id = None

        def start_job(kind, name, work):
            started.append((kind, name, work))
            return True

        def trace(start_lat, start_lon, end_lat, end_lon, max_limit, report, cancel):
            trace_calls.append((start_lat, start_lon, end_lat, end_lon))
            report.update(stop="reached", end_pano_found=True, destination_reached=True)
            return [current]

        try:
            with patch.object(server.jobs, "start_job", side_effect=start_job), \
                    patch.object(server, "trace_road_panos", side_effect=trace), \
                    patch.object(server.streetview, "find_panorama_by_id", return_value=historical) as fetch, \
                    patch.dict(server.CONFIG, {"default_zoom_level": 3}):
                response, code = self.post({
                    "name": "Test Place",
                    "start_link": "https://maps.google.com/maps/@0,0,3z",
                    "end_link": "",
                    "via_links": [
                        "https://maps.google.com/maps/@0,0.25,3z",
                        "https://maps.google.com/maps/@0,0.5,3z",
                    ],
                    "note": "reference note",
                })
                self.assertEqual((response, code), ({"ok": True}, 200))
                self.assertEqual(started[0][:2], ("history_scan", "Test Place"))
                status = server.jobs.idle_status()
                started[0][2](status, types.SimpleNamespace(is_set=lambda: False))

            scan_id = status["result"]["scan_id"]
            self.assertEqual(trace_calls, [(0.0, 0.0, 0.0, 0.25), (0.0, 0.25, 0.0, 0.5)])
            result = server.get_history_scan_result(scan_id)
            self.assertEqual(result["name"], "Test Place")
            self.assertEqual(result["note"], "reference note")
            self.assertEqual(result["stop_reason"], "reached")
            self.assertTrue(result["destination_reached"])
            self.assertTrue(result["end_pano_found"])
            self.assertEqual([year["year"] for year in result["years"]], [2022, 2025])
            self.assertEqual(result["route"], [{"route_index": 0, "lat": 0.0, "lon": 0.0}])
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(os.listdir(server.TOURS_DIR), [])

            get_handler = types.SimpleNamespace(
                path=f"/api/history/result?scan_id={scan_id}",
                request_allowed=lambda: True,
                send_json=lambda data, code=200: setattr(get_handler, "response", (data, code)),
            )
            server.StudioHandler.do_GET(get_handler)
            self.assertEqual(get_handler.response, (result, 200))
        finally:
            server.TOURS_DIR = original_tours_dir
            if scan_id is not None:
                with server.HISTORY_SCAN_LOCK:
                    server.HISTORY_SCAN_RESULTS.pop(scan_id, None)
            os.rmdir(temporary_tours_dir)

    def test_history_result_expires_after_24_hours(self):
        result = {"scan_id": "expired-test"}
        with patch.object(server.time, "time", return_value=1000):
            server.store_history_scan_result(result)
        with patch.object(server.time, "time", return_value=1000 + server.HISTORY_SCAN_TTL_SECONDS):
            self.assertIsNone(server.get_history_scan_result("expired-test"))

    def test_scan_plainly_reports_when_no_historical_captures_exist(self):
        current = types.SimpleNamespace(
            id="current",
            lat=23.0,
            lon=90.0,
            links=[],
            historical=[],
            image_sizes=[types.SimpleNamespace(x=1000, y=500)],
            date="2025-01",
            is_third_party=False,
        )
        status = server.jobs.idle_status()
        scan_id = None

        def trace(*args, report, **kwargs):
            report.update(stop="reached", end_pano_found=True, destination_reached=True)
            return [current]

        try:
            with patch.object(server, "trace_road_panos", side_effect=trace):
                server.history_scan_worker(
                    status,
                    types.SimpleNamespace(is_set=lambda: False),
                    "Place",
                    "",
                    [(23.0, 90.0), (23.1, 90.0)]
                )
            scan_id = status["result"]["scan_id"]
            result = server.get_history_scan_result(scan_id)
            self.assertEqual(result["message"], "No historical captures were found along this route.")
            self.assertEqual([year["year"] for year in result["years"]], [2025])
        finally:
            if scan_id is not None:
                with server.HISTORY_SCAN_LOCK:
                    server.HISTORY_SCAN_RESULTS.pop(scan_id, None)


class ScanZoomEstimate(unittest.TestCase):
    def test_scan_estimate_uses_the_configured_tier(self):
        sizes = [types.SimpleNamespace(x=(index + 1) * 1000, y=1000) for index in range(6)]
        pano = types.SimpleNamespace(image_sizes=sizes)

        def trace(*args, report, **kwargs):
            report.update(stop="reached", end_pano_found=True, destination_reached=True)
            return [pano]

        expected_mb = {3: 0.8, 4: 1.0, 5: 1.2}
        with patch.object(server, "trace_road_panos", side_effect=trace):
            for zoom, expected in expected_mb.items():
                with patch.dict(server.CONFIG, {"default_zoom_level": zoom}):
                    body = json.dumps({
                        "start_link": "https://maps.google.com/maps/@23,90,3z",
                        "end_link": "https://maps.google.com/maps/@23,91,3z",
                    }).encode("utf-8")
                    handler = types.SimpleNamespace(
                        path="/api/scan",
                        headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
                        request_allowed=lambda: True,
                        rfile=io.BytesIO(body),
                        send_json=lambda data, code=200: setattr(handler, "response", (data, code)),
                    )
                    server.StudioHandler.do_POST(handler)
                    self.assertEqual(handler.response[0]["est_mb"], expected)


if __name__ == "__main__":
    unittest.main()
