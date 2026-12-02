import io
import json
import os
import tempfile
import threading
import types
import unittest
from unittest.mock import patch

from PIL import Image

import server


def job_status():
    return {
        "current": 0,
        "total": 0,
        "message": "",
        "result": None,
    }


def tour_entry(filename="pano_001.jpg", pano_id="pano-1", **fields):
    entry = {
        "id": pano_id,
        "file": filename,
        "lat": 23.0,
        "lon": 90.0,
        "heading": 0.0,
        "links": [],
    }
    entry.update(fields)
    return entry


def file_state(path):
    with open(path, "rb") as file:
        contents = file.read()
    return contents, os.stat(path).st_mtime_ns


class VerifyTour(unittest.TestCase):
    def setUp(self):
        self.tours_dir = tempfile.mkdtemp()
        self.tour_dir = os.path.join(self.tours_dir, "Place__2022")
        os.makedirs(self.tour_dir)

    def write_json(self, filename, data):
        path = os.path.join(self.tour_dir, filename)
        with open(path, "w", encoding="utf-8") as file:
            json.dump(data, file)
        return path

    def test_healthy_complete_tour_is_reported_without_modifying_files(self):
        image_path = os.path.join(self.tour_dir, "pano_001.jpg")
        Image.new("RGB", (20, 10)).save(image_path)
        view_path = os.path.join(self.tour_dir, "view", "pano_001.jpg")
        os.makedirs(os.path.dirname(view_path))
        Image.new("RGB", (20, 10)).save(view_path)
        entry = tour_entry(
            capture_year=2022, route_index=0, width=20, height=10,
            view_file="view/pano_001.jpg"
        )
        data_path = self.write_json("tour_data.json", [entry])
        info_path = self.write_json("tour_info.json", {
            "capture_year": 2022,
            "state": "complete",
            "plan": [{
                "id": entry["id"],
                "file": entry["file"],
                "route_index": 0,
                "status": "done",
            }],
        })
        before = {
            path: file_state(path)
            for path in (image_path, view_path, data_path, info_path)
        }
        status = job_status()

        server.verify_tour_worker(
            status, threading.Event(), "Place__2022", self.tour_dir
        )

        self.assertTrue(status["result"]["healthy"])
        self.assertEqual(status["result"]["image_count"], 1)
        self.assertEqual(status["result"]["checked_images"], 1)
        self.assertEqual(status["result"]["issues"], [])
        self.assertEqual(status["message"], "Verified: All 1 images and metadata are healthy.")
        for path, state in before.items():
            self.assertEqual(file_state(path), state)

    def test_reports_duplicate_corrupt_mismatched_and_missing_assets(self):
        with open(os.path.join(self.tour_dir, "pano_001.jpg"), "wb") as file:
            file.write(b"truncated image")
        Image.new("RGB", (20, 10)).save(os.path.join(self.tour_dir, "pano_002.jpg"))
        entries = [
            tour_entry(
                capture_year=2021, route_index=3, width=20,
                view_file="view/missing.jpg"
            ),
            tour_entry(capture_year=2022, route_index=2),
            tour_entry(
                filename="pano_002.jpg", pano_id="pano-3",
                capture_year=2022, route_index=4, width=19, height=10
            ),
        ]
        self.write_json("tour_data.json", entries)
        self.write_json("tour_info.json", {
            "capture_year": 2022,
            "state": "complete",
            "plan": [
                {"id": "pano-1", "file": "pano_001.jpg", "status": "done"},
                {"id": "pano-2", "file": "missing.jpg", "status": "failed"},
            ],
        })
        status = job_status()

        server.verify_tour_worker(
            status, threading.Event(), "Place__2022", self.tour_dir
        )

        self.assertFalse(status["result"]["healthy"])
        messages = [issue["message"] for issue in status["result"]["issues"]]
        self.assertTrue(any("Duplicate file name" in message for message in messages))
        self.assertTrue(any("Duplicate panorama ID" in message for message in messages))
        self.assertTrue(any("strictly increasing" in message for message in messages))
        self.assertTrue(any("capture_year does not match" in message for message in messages))
        self.assertTrue(any("fully decoded" in message for message in messages))
        self.assertTrue(any("Stored width 19" in message for message in messages))
        self.assertTrue(any("view_file" in message for message in messages))
        self.assertTrue(any("status is not 'done'" in message for message in messages))
        self.assertTrue(any("missing image file" in message for message in messages))

    def test_reports_invalid_tour_json_instead_of_failing_the_job(self):
        with open(os.path.join(self.tour_dir, "tour_data.json"), "w", encoding="utf-8") as file:
            file.write("{")
        status = job_status()

        server.verify_tour_worker(
            status, threading.Event(), "Place__2022", self.tour_dir
        )

        self.assertFalse(status["result"]["healthy"])
        self.assertEqual(status["result"]["issues"][0]["file"], "tour_data.json")
        self.assertIn("Could not parse JSON", status["result"]["issues"][0]["message"])

    def test_reports_when_a_valid_saved_plan_can_be_resumed(self):
        self.write_json("tour_data.json", [])
        self.write_json("tour_info.json", {
            "capture_year": 2022,
            "state": "incomplete",
            "est_mb": 0,
            "route": [{"route_index": 0, "lat": 23.0, "lon": 90.0}],
            "plan": [{
                "id": "pano-1",
                "capture_year": 2022,
                "route_index": 0,
                "file": "pano_001.jpg",
                "status": "pending",
            }],
        })
        status = job_status()

        server.verify_tour_worker(
            status, threading.Event(), "Place__2022", self.tour_dir
        )

        self.assertTrue(status["result"]["resumable"])

    def test_verify_api_starts_a_background_job(self):
        os.makedirs(os.path.join(self.tour_dir, "view"))
        body = json.dumps({"name": "Place__2022"}).encode("utf-8")
        responses = []
        handler = types.SimpleNamespace(
            path="/api/verify",
            headers={
                "Content-Length": str(len(body)),
                "Content-Type": "application/json",
            },
            request_allowed=lambda: True,
            rfile=io.BytesIO(body),
            send_json=lambda data, code=200: responses.append((data, code)),
        )
        with patch.object(server, "TOURS_DIR", self.tours_dir), \
                patch.object(server.jobs, "start_job", return_value=True) as start_job:
            server.StudioHandler.do_POST(handler)

        self.assertEqual(responses, [({"ok": True}, 200)])
        self.assertEqual(start_job.call_args.args[:2], ("verify", "Place__2022"))
        self.assertTrue(callable(start_job.call_args.args[2]))


if __name__ == "__main__":
    unittest.main()
