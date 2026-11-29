import json
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import numpy as np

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
            image_sizes=[types.SimpleNamespace(x=8, y=4)],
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

        with patch.object(server, "TimeoutSession", Session), \
                patch.object(server.streetview, "find_panorama_by_id", find_by_id), \
                patch.object(server, "download_one", return_value="done"):
            server.background_download_worker(
                self.status, types.SimpleNamespace(is_set=lambda: False),
                "test", self.tour_dir, [types.SimpleNamespace(id="p1")]
            )

        self.assertEqual([call[1] for call in calls], [True, False])
        self.assertIs(calls[0][2], calls[1][2])
        depth_path = os.path.join(self.tour_dir, "depth", "pano_001.npz")
        with np.load(depth_path) as saved:
            np.testing.assert_array_equal(saved["depth"], self.depth_data)
        with open(os.path.join(self.tour_dir, "tour_data.json"), encoding="utf-8") as file:
            self.assertEqual(json.load(file)[0]["file"], "pano_001.jpg")

    def test_trim_removes_matching_depth_map(self):
        previous_tours_dir = server.TOURS_DIR
        server.TOURS_DIR = tempfile.mkdtemp()
        try:
            tour_dir = os.path.join(server.TOURS_DIR, "test")
            depth_dir = os.path.join(tour_dir, "depth")
            os.makedirs(depth_dir)
            for name in ("pano_001.jpg", "pano_002.jpg"):
                with open(os.path.join(tour_dir, name), "wb") as file:
                    file.write(b"image")
            depth_path = os.path.join(depth_dir, "pano_001.npz")
            with open(depth_path, "wb") as file:
                file.write(b"depth")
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
        finally:
            server.TOURS_DIR = previous_tours_dir


if __name__ == "__main__":
    unittest.main()
