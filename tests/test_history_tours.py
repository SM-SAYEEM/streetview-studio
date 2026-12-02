import io
import json
import os
import tempfile
import types
import unittest
from unittest.mock import patch

import server


YEAR_ERROR = (
    "Cannot extend or prepend a year-specific historical tour because it would mix capture years."
)


def tour_handler(path, payload):
    body = json.dumps(payload).encode("utf-8")
    responses = []
    handler = types.SimpleNamespace(
        path=path,
        headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
        request_allowed=lambda: True,
        rfile=io.BytesIO(body),
        send_json=lambda data, code=200: responses.append((data, code)),
    )
    handler.reject_year_tour_extension = (
        lambda name: server.StudioHandler.reject_year_tour_extension(handler, name)
    )
    return handler, responses


class HistoricalTours(unittest.TestCase):
    def setUp(self):
        self.tours_dir = tempfile.mkdtemp()

    def test_extend_and_prepend_reject_year_specific_tours(self):
        for endpoint in ("/api/extend", "/api/prepend"):
            for source in ("tour_info", "tour_data"):
                with self.subTest(endpoint=endpoint, source=source):
                    folder = os.path.join(self.tours_dir, f"{endpoint.rsplit('/', 1)[-1]}_{source}")
                    os.makedirs(folder, exist_ok=True)
                    entry = {
                        "id": "pano-id",
                        "file": "pano_001.jpg",
                        "lat": 23.0,
                        "lon": 90.0,
                        "heading": 0.0,
                        "links": [],
                    }
                    if source == "tour_data":
                        entry["capture_year"] = 2022
                        entry["route_index"] = 0
                    with open(os.path.join(folder, "tour_data.json"), "w", encoding="utf-8") as file:
                        json.dump([entry], file)
                    if source == "tour_info":
                        with open(os.path.join(folder, "tour_info.json"), "w", encoding="utf-8") as file:
                            json.dump({"capture_year": 2022}, file)

                    name = os.path.basename(folder)
                    handler, responses = tour_handler(endpoint, {"name": name})
                    with patch.object(server, "TOURS_DIR", self.tours_dir), \
                            patch.object(server.jobs, "start_job") as start_job:
                        server.StudioHandler.do_POST(handler)

                    self.assertEqual(responses[0][1], 400)
                    self.assertEqual(responses[0][0]["error"], YEAR_ERROR)
                    start_job.assert_not_called()

    def test_trim_updates_year_metadata_and_skips_trimmed_plan_item(self):
        folder = os.path.join(self.tours_dir, "Place__2022")
        os.makedirs(folder)
        entries = [
            {
                "id": f"pano-{index}",
                "file": f"pano_{index + 1:03d}.jpg",
                "lat": 23.0,
                "lon": 90.0,
                "heading": 0.0,
                "links": [],
                "capture_year": 2022,
                "route_index": index,
            }
            for index in range(2)
        ]
        for entry in entries:
            with open(os.path.join(folder, entry["file"]), "wb") as file:
                file.write(b"image")
        with open(os.path.join(folder, "tour_data.json"), "w", encoding="utf-8") as file:
            json.dump(entries, file)
        tour_info = {
            "capture_year": 2022,
            "state": "complete",
            "positions_covered": 2,
            "missing_route_indices": [],
            "plan": [
                {
                    "id": entry["id"],
                    "route_index": entry["route_index"],
                    "file": entry["file"],
                    "status": "done",
                }
                for entry in entries
            ],
        }
        with open(os.path.join(folder, "tour_info.json"), "w", encoding="utf-8") as file:
            json.dump(tour_info, file)

        responses = []
        handler = types.SimpleNamespace(
            send_json=lambda data, code=200: responses.append((data, code))
        )
        with patch.object(server, "TOURS_DIR", self.tours_dir):
            server.StudioHandler._trim_tour_locked(
                handler, {"name": "Place__2022"}, "first"
            )

        self.assertEqual(responses[0][1], 200)
        with open(os.path.join(folder, "tour_info.json"), encoding="utf-8") as file:
            updated_info = json.load(file)
        self.assertEqual(updated_info["positions_covered"], 1)
        self.assertEqual(updated_info["missing_route_indices"], [0])
        self.assertEqual(updated_info["plan"][0]["status"], "trimmed")
        self.assertEqual(updated_info["state"], "incomplete")
        self.assertTrue(updated_info["trimmed"])
        server.validate_resumable_history_plan(updated_info["plan"], 2022)
        self.assertEqual(updated_info["plan"][0]["status"], "trimmed")
        with open(os.path.join(folder, "tour_data.json"), encoding="utf-8") as file:
            self.assertEqual(len(json.load(file)), 1)

    def test_tours_endpoint_adds_year_fields_and_ignores_bad_tour_info(self):
        historical = os.path.join(self.tours_dir, "Place__2022")
        legacy = os.path.join(self.tours_dir, "Legacy")
        planned = os.path.join(self.tours_dir, "Planned__2023")
        corrupt = os.path.join(self.tours_dir, "Corrupt")
        for folder in (historical, legacy, planned, corrupt):
            os.makedirs(folder)
        entry = {"id": "pano", "file": "pano.jpg", "lat": 23.0, "lon": 90.0}
        for folder in (historical, legacy):
            with open(os.path.join(folder, "tour_data.json"), "w", encoding="utf-8") as file:
                json.dump([entry], file)
        with open(os.path.join(historical, "tour_info.json"), "w", encoding="utf-8") as file:
            json.dump({
                "capture_year": 2022,
                "place_name": "Place",
                "state": "incomplete",
            }, file)
        with open(os.path.join(legacy, "tour_info.json"), "w", encoding="utf-8") as file:
            file.write("{")
        with open(os.path.join(planned, "tour_info.json"), "w", encoding="utf-8") as file:
            json.dump({
                "capture_year": 2023,
                "place_name": "Planned",
                "state": "cancelled",
                "route": [
                    {"route_index": 0, "lat": 23.0, "lon": 90.0},
                    {"route_index": 1, "lat": 23.1, "lon": 90.1},
                ],
            }, file)
        with open(os.path.join(corrupt, "tour_data.json"), "w", encoding="utf-8") as file:
            file.write("{")

        responses = []
        handler = types.SimpleNamespace(
            path="/api/tours",
            request_allowed=lambda: True,
            send_json=lambda data, code=200: responses.append((data, code)),
        )
        with patch.object(server, "TOURS_DIR", self.tours_dir):
            server.StudioHandler.do_GET(handler)

        tours = {tour["name"]: tour for tour in responses[0][0]["tours"]}
        self.assertEqual(tours["Place__2022"]["capture_year"], 2022)
        self.assertEqual(tours["Place__2022"]["place_name"], "Place")
        self.assertEqual(tours["Place__2022"]["state"], "incomplete")
        self.assertNotIn("capture_year", tours["Legacy"])
        self.assertEqual(tours["Planned__2023"]["count"], 0)
        self.assertEqual(tours["Planned__2023"]["state"], "cancelled")
        self.assertEqual(tours["Planned__2023"]["start_lat"], 23.0)
        self.assertEqual(tours["Planned__2023"]["end_lon"], 90.1)
        self.assertIn("Corrupt", tours)
        self.assertEqual(tours["Corrupt"]["count"], 0)

    def test_tours_marks_noncomplete_states_and_short_plans_incomplete(self):
        test_tours = {
            "Downloading__2022": {
                "capture_year": 2022,
                "state": "downloading",
                "plan": [{"status": "pending"}],
            },
            "Interrupted__2023": {
                "capture_year": 2023,
                "state": "interrupted",
                "plan": [{"status": "pending"}],
            },
            "Failed__2024": {
                "capture_year": 2024,
                "state": "failed",
                "plan": [{"status": "pending"}],
            },
            "Incomplete__2025": {
                "capture_year": 2025,
                "state": "incomplete",
                "plan": [{"status": "pending"}],
            },
            "Unstated__2026": {
                "capture_year": 2026,
                "plan": [{"status": "pending"}],
            },
            "CompleteButShort__2027": {
                "capture_year": 2027,
                "state": "complete",
                "plan": [{"status": "done"}, {"status": "trimmed"}],
            },
            "Complete__2028": {
                "capture_year": 2028,
                "state": "complete",
                "plan": [{"status": "done"}],
            },
            "CurrentCompleteButShort": {
                "capture_year": None,
                "state": "complete",
                "planned_count": 2,
                "items": [
                    {"pano_id": "current-1", "status": "done"},
                    {"pano_id": "current-2", "status": "pending"},
                ],
            },
        }
        for name, info in test_tours.items():
            folder = os.path.join(self.tours_dir, name)
            os.makedirs(folder)
            with open(os.path.join(folder, "tour_info.json"), "w", encoding="utf-8") as file:
                json.dump(info, file)
            with open(os.path.join(folder, "tour_data.json"), "w", encoding="utf-8") as file:
                json.dump(
                    [{"id": "pano", "file": "pano.jpg"}] if name == "Complete__2028" else [],
                    file,
                )

        responses = []
        handler = types.SimpleNamespace(
            path="/api/tours",
            request_allowed=lambda: True,
            send_json=lambda data, code=200: responses.append((data, code)),
        )
        with patch.object(server, "TOURS_DIR", self.tours_dir):
            server.StudioHandler.do_GET(handler)

        tours = {tour["name"]: tour for tour in responses[0][0]["tours"]}
        for name in test_tours:
            with self.subTest(name=name):
                self.assertEqual(
                    tours[name]["incomplete"],
                    name != "Complete__2028",
                )
        self.assertTrue(tours["CurrentCompleteButShort"]["incomplete"])

    def test_tour_siblings_match_place_name_or_yearless_folder_base(self):
        folders = {
            "Main__2022": {
                "info": {
                    "capture_year": 2022,
                    "place_name": "Main Road",
                    "scan_id": "shared-scan",
                },
                "count": 2,
                "entry_year": 2022,
            },
            "ArchiveAlias__2024": {
                "info": {
                    "capture_year": 2024,
                    "place_name": "Main Road",
                    "scan_id": "shared-scan",
                },
                "count": 3,
                "entry_year": 2024,
            },
            "Main__2025": {
                "info": None,
                "count": 1,
                "entry_year": 2025,
            },
            "Main__2024": {
                "info": {"capture_year": 2024, "place_name": "Different metadata label"},
                "count": 1,
                "entry_year": 2024,
            },
            "Other__2024": {
                "info": {"capture_year": 2024, "place_name": "Other Road"},
                "count": 1,
                "entry_year": 2024,
            },
            "MainCopy__2022": {
                "info": {"capture_year": 2022, "place_name": "Main Road"},
                "count": 1,
                "entry_year": 2022,
            },
        }
        for name, details in folders.items():
            folder = os.path.join(self.tours_dir, name)
            os.makedirs(folder)
            entries = [
                {"capture_year": details["entry_year"]}
                for _ in range(details["count"])
            ]
            with open(os.path.join(folder, "tour_data.json"), "w", encoding="utf-8") as file:
                json.dump(entries, file)
            if details["info"] is not None:
                with open(os.path.join(folder, "tour_info.json"), "w", encoding="utf-8") as file:
                    json.dump(details["info"], file)

        handler = types.SimpleNamespace(
            path="/api/tour-siblings?name=Main__2022",
            request_allowed=lambda: True,
            send_json=lambda data, code=200: setattr(handler, "response", (data, code)),
        )
        with patch.object(server, "TOURS_DIR", self.tours_dir):
            server.StudioHandler.do_GET(handler)

        payload, code = handler.response
        self.assertEqual(code, 200)
        self.assertEqual(payload["current"]["scan_id"], "shared-scan")
        self.assertEqual(
            payload["siblings"],
            [
                {
                    "folder_name": "ArchiveAlias__2024",
                    "capture_year": 2024,
                    "count": 3,
                    "scan_id": "shared-scan",
                },
                {
                    "folder_name": "Main__2024",
                    "capture_year": 2024,
                    "count": 1,
                    "scan_id": None,
                },
                {
                    "folder_name": "Main__2025",
                    "capture_year": 2025,
                    "count": 1,
                    "scan_id": None,
                },
            ],
        )

    def test_open_folder_uses_the_native_file_manager(self):
        folder = os.path.join(self.tours_dir, "Place__2022")
        os.makedirs(folder)
        handler, responses = tour_handler(
            "/api/open-folder", {"name": "Place__2022"}
        )

        with patch.object(server, "TOURS_DIR", self.tours_dir), \
                patch.object(server.subprocess, "Popen") as launch, \
                patch.object(server.os, "startfile", create=True) as startfile:
            server.StudioHandler.do_POST(handler)

        payload, code = responses[0]
        self.assertEqual(code, 200)
        self.assertTrue(payload["ok"])
        if os.name == "nt":
            startfile.assert_called_once_with(os.path.realpath(folder))
            launch.assert_not_called()
        else:
            startfile.assert_not_called()
            command = "open" if server.sys.platform == "darwin" else "xdg-open"
            launch.assert_called_once_with([command, os.path.realpath(folder)])

    def test_open_folder_rejects_unsafe_and_missing_tours(self):
        for name, expected_code in (("../outside", 400), ("Missing", 404)):
            with self.subTest(name=name):
                handler, responses = tour_handler(
                    "/api/open-folder", {"name": name}
                )
                with patch.object(server, "TOURS_DIR", self.tours_dir):
                    server.StudioHandler.do_POST(handler)
                self.assertEqual(responses[0][1], expected_code)

    def test_open_folder_returns_json_when_file_manager_fails(self):
        folder = os.path.join(self.tours_dir, "Place__2022")
        os.makedirs(folder)
        handler, responses = tour_handler(
            "/api/open-folder", {"name": "Place__2022"}
        )

        with patch.object(server, "TOURS_DIR", self.tours_dir), \
                patch.object(server.subprocess, "Popen") as launch, \
                patch.object(server.os, "startfile", create=True) as startfile:
            if os.name == "nt":
                startfile.side_effect = OSError("file manager unavailable")
            else:
                launch.side_effect = OSError("file manager unavailable")
            server.StudioHandler.do_POST(handler)

        payload, code = responses[0]
        self.assertEqual(code, 500)
        self.assertFalse(payload["ok"])
        self.assertIn("file manager unavailable", payload["error"])


if __name__ == "__main__":
    unittest.main()
