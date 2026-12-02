import io
import json
import os
import tempfile
import types
import unittest
from unittest.mock import patch

from PIL import Image

import server


def make_panorama(pano_id, year, month=3):
    date = types.SimpleNamespace(year=year, month=month, day=1)
    return types.SimpleNamespace(
        id=pano_id,
        lat=23.0,
        lon=90.0,
        elevation=1,
        heading=0.25,
        pitch=0.0,
        roll=0.0,
        date=date,
        image_sizes=[types.SimpleNamespace(x=16, y=8)],
        source=None,
        uploader=None,
        copyright_message=None,
        country_code=None,
        links=[],
        historical=[],
        depth=None,
    )


def make_scan_result(years):
    return {
        "scan_id": "scan-123",
        "created_at": "2026-11-30T00:00:00Z",
        "stop_reason": "reached",
        "destination_reached": True,
        "positions_total": 1,
        "route": [{"route_index": 0, "lat": 23.0, "lon": 90.0}],
        "years": years,
    }


class HistoricalDownload(unittest.TestCase):
    def setUp(self):
        self.tours_dir = tempfile.mkdtemp()
        self.scan_result = make_scan_result([
            {
                "year": 2022,
                "positions_covered": 1,
                "positions_total": 1,
                "missing_route_indices": [],
                "large_gaps": [],
                "alternates": [],
                "est_mb": 0.1,
                "sequence": [
                    {"id": "pano-2022", "route_index": 0, "month": 3}
                ],
            },
            {
                "year": 2015,
                "positions_covered": 1,
                "positions_total": 1,
                "missing_route_indices": [],
                "large_gaps": [],
                "alternates": [],
                "est_mb": 0.1,
                "sequence": [
                    {"id": "pano-2015", "route_index": 0, "month": 6}
                ],
            },
        ])
        self.status = {
            "counts": {"done": 0, "unavailable": 0, "failed": 0, "skipped": 0},
            "finished_tours": [],
            "result": None,
        }

    def run_worker(self, years, folder_names=None, conflict_mode=None, lookup=None, zoom_config=5):
        folders = folder_names or {
            str(year): os.path.join(self.tours_dir, f"Place__{year}")
            for year in years
        }
        selected = [
            next(item for item in self.scan_result["years"] if item["year"] == year)
            for year in years
        ]
        if lookup is None:
            lookup = {
                "pano-2022": make_panorama("pano-2022", 2022),
                "pano-2015": make_panorama("pano-2015", 2015, 6),
            }

        class Session:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        def find_by_id(pano_id, download_depth, session):
            if callable(lookup):
                return lookup(pano_id, download_depth, session)
            return lookup[pano_id]

        def fake_download(pano, path, zoom, quality):
            self.assertEqual((zoom, quality), (
                min(zoom_config, len(pano.image_sizes) - 1), 95
            ))
            with open(path, "wb") as image_file:
                image_file.write(pano.id.encode("ascii"))
            return "done"

        with patch.object(server, "TOURS_DIR", self.tours_dir), \
                patch.object(server, "TimeoutSession", Session), \
                patch.object(server.streetview, "find_panorama_by_id", side_effect=find_by_id), \
                patch.object(server, "download_one", side_effect=fake_download), \
                patch.object(server, "make_view_copy", return_value=False), \
                patch.dict(server.CONFIG, {"default_zoom_level": zoom_config}):
            server.history_download_worker(
                self.status,
                types.SimpleNamespace(is_set=lambda: False),
                self.scan_result,
                "Place",
                selected,
                folders,
                conflict_mode,
                "start-link",
                "end-link",
                "route note",
            )
        return folders

    def test_selected_years_write_separate_year_tagged_tours(self):
        lookup = {
            "pano-2022": make_panorama("pano-2022", 2022),
            "pano-2015": make_panorama("pano-2015", 2015, 6),
        }
        lookup["pano-2015"].date = None
        folders = self.run_worker([2022, 2015], lookup=lookup)

        for year in (2022, 2015):
            folder = folders[str(year)]
            with open(os.path.join(folder, "tour_data.json"), encoding="utf-8") as file:
                tour_data = json.load(file)
            self.assertEqual(len(tour_data), 1)
            self.assertEqual(tour_data[0]["capture_year"], year)
            self.assertEqual(tour_data[0]["route_index"], 0)
            self.assertEqual(tour_data[0]["file"], "pano_001.jpg")
            expected_date = "2022-03-01" if year == 2022 else "2015-06"
            self.assertEqual(tour_data[0]["capture_date"], expected_date)
            self.assertEqual(
                tour_data[0]["capture_date_precision"], "day" if year == 2022 else "month"
            )
            with open(os.path.join(folder, "tour_info.json"), encoding="utf-8") as file:
                tour_info = json.load(file)
            self.assertEqual(tour_info["state"], "complete")
            self.assertEqual(tour_info["plan"][0]["status"], "done")
            self.assertEqual(tour_info["plan"][0]["capture_year"], year)
            self.assertEqual(tour_info["note"], "route note")
            self.assertTrue(os.path.isfile(os.path.join(folder, "meta", "pano_001.json")))

        with open(os.path.join(folders["2022"], "pano_001.jpg"), "rb") as file:
            self.assertEqual(file.read(), b"pano-2022")
        with open(os.path.join(folders["2015"], "pano_001.jpg"), "rb") as file:
            self.assertEqual(file.read(), b"pano-2015")
        self.assertEqual(self.status["result"]["years"]["2022"]["done"], 1)
        self.assertEqual(self.status["result"]["years"]["2015"]["done"], 1)
        self.assertEqual(set(self.status["finished_tours"]), {"Place__2022", "Place__2015"})

    def test_depth_error_retries_without_depth(self):
        full = make_panorama("pano-2022", 2022)
        calls = []

        def find_by_id(pano_id, download_depth, session):
            calls.append(download_depth)
            if download_depth:
                raise ValueError("depth decoding failed")
            return full

        self.run_worker([2022], lookup=find_by_id)
        self.assertEqual(calls, [True, False])

    def test_historical_download_uses_configured_zoom(self):
        panorama = make_panorama("pano-2022", 2022)
        panorama.image_sizes = [
            types.SimpleNamespace(x=(index + 1) * 16, y=(index + 1) * 8)
            for index in range(6)
        ]
        folders = self.run_worker(
            [2022],
            lookup={"pano-2022": panorama},
            zoom_config=3
        )
        with open(os.path.join(folders["2022"], "tour_data.json"), encoding="utf-8") as file:
            tour_data = json.load(file)
        self.assertEqual((tour_data[0]["width"], tour_data[0]["height"]), (64, 32))

    def test_mismatched_year_is_skipped_without_saving_image(self):
        lookup = {
            "pano-2022": make_panorama("pano-2022", 2018),
            "pano-2015": make_panorama("pano-2015", 2015, 6),
        }
        folders = self.run_worker([2022], lookup=lookup)
        folder = folders["2022"]

        self.assertFalse(os.path.exists(os.path.join(folder, "tour_data.json")))
        self.assertFalse(os.path.exists(os.path.join(folder, "pano_001.jpg")))
        with open(os.path.join(folder, "tour_info.json"), encoding="utf-8") as file:
            info = json.load(file)
        self.assertEqual(info["state"], "incomplete")
        self.assertEqual(info["plan"][0]["status"], "year_mismatch")
        self.assertEqual(self.status["result"]["years"]["2022"]["skipped"], 1)

    def test_redo_moves_existing_folder_to_a_backup(self):
        old_folder = os.path.join(self.tours_dir, "Place__2022")
        os.makedirs(old_folder)
        with open(os.path.join(old_folder, "keep.txt"), "w", encoding="utf-8") as file:
            file.write("preserve")

        folders = self.run_worker([2022], conflict_mode="redo_backup")

        backups = [
            os.path.join(self.tours_dir, name)
            for name in os.listdir(self.tours_dir)
            if name.startswith("Place__2022__old_")
        ]
        self.assertEqual(len(backups), 1)
        with open(os.path.join(backups[0], "keep.txt"), encoding="utf-8") as file:
            self.assertEqual(file.read(), "preserve")
        self.assertTrue(os.path.isfile(os.path.join(folders["2022"], "tour_data.json")))

    def test_incomplete_plan_can_resume_and_complete(self):
        folders = self.run_worker([2022], lookup={"pano-2022": None})
        self.assertTrue(os.path.isdir(folders["2022"]))
        with open(os.path.join(folders["2022"], "tour_info.json"), encoding="utf-8") as file:
            self.assertEqual(json.load(file)["plan"][0]["status"], "unavailable")
        self.status = {
            "counts": {"done": 0, "unavailable": 0, "failed": 0, "skipped": 0},
            "finished_tours": [],
            "result": None,
        }

        self.run_worker([2022], conflict_mode="resume")

        with open(os.path.join(folders["2022"], "tour_info.json"), encoding="utf-8") as file:
            info = json.load(file)
        with open(os.path.join(folders["2022"], "tour_data.json"), encoding="utf-8") as file:
            tour_data = json.load(file)
        self.assertEqual(info["state"], "complete")
        self.assertEqual(info["plan"][0]["status"], "done")
        self.assertEqual(len(tour_data), 1)

    def test_resume_endpoint_uses_saved_plan_and_repairs_skipped_image_metadata(self):
        folders = self.run_worker([2022], lookup={"pano-2022": None})
        folder = folders["2022"]
        info_path = os.path.join(folder, "tour_info.json")
        with open(info_path, encoding="utf-8") as file:
            info = json.load(file)
        info["state"] = "cancelled"
        info["plan"][0]["status"] = "done"
        with open(info_path, "w", encoding="utf-8") as file:
            json.dump(info, file)
        image_path = os.path.join(folder, "pano_001.jpg")
        Image.new("RGB", (16, 8), "green").save(image_path, "JPEG")

        body = json.dumps({"name": "Place__2022"}).encode("utf-8")
        responses = []
        handler = types.SimpleNamespace(
            path="/api/history/resume",
            headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
            request_allowed=lambda: True,
            rfile=io.BytesIO(body),
            send_json=lambda payload, code=200: responses.append((payload, code)),
        )
        started = []

        class Session:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        def start_job(kind, name, work):
            started.append((kind, name, work))
            return True

        status = {
            "counts": {"done": 0, "unavailable": 0, "failed": 0, "skipped": 0},
            "finished_tours": [],
            "result": None,
        }
        full = make_panorama("pano-2022", 2022)
        full.image_sizes = [
            types.SimpleNamespace(x=(index + 1) * 16, y=(index + 1) * 8)
            for index in range(6)
        ]
        full.depth = object()

        def skipped_download(_pano, _path, zoom, quality):
            self.assertEqual(zoom, 0)
            self.assertEqual(quality, 95)
            return "skipped"

        def write_depth(_depth, path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as file:
                file.write(b"depth")

        def write_view_copy(_master_path, view_path):
            os.makedirs(os.path.dirname(view_path), exist_ok=True)
            with open(view_path, "wb") as file:
                file.write(b"view copy")
            return True

        with patch.object(server, "TOURS_DIR", self.tours_dir), \
                patch.object(server.jobs, "start_job", side_effect=start_job), \
                patch.object(server, "get_history_scan_result", side_effect=AssertionError), \
                patch.object(server, "TimeoutSession", Session), \
                patch.object(server.streetview, "find_panorama_by_id", return_value=full), \
                patch.object(server, "download_one", side_effect=skipped_download) as download, \
                patch.object(server, "save_depth", side_effect=write_depth), \
                patch.object(server, "make_view_copy", side_effect=write_view_copy), \
                patch.dict(server.CONFIG, {"default_zoom_level": 5}):
            server.StudioHandler.do_POST(handler)
            self.assertEqual(responses, [({"ok": True}, 200)])
            self.assertEqual(started[0][:2], ("history_resume", "Place__2022"))
            started[0][2](status, types.SimpleNamespace(is_set=lambda: False))

        download.assert_called_once()
        with open(os.path.join(folder, "tour_data.json"), encoding="utf-8") as file:
            tour_data = json.load(file)
        with open(info_path, encoding="utf-8") as file:
            updated_info = json.load(file)
        self.assertEqual(tour_data[0]["capture_year"], 2022)
        self.assertEqual(tour_data[0]["route_index"], 0)
        self.assertEqual(tour_data[0]["view_file"], "view/pano_001.jpg")
        self.assertTrue(os.path.isfile(os.path.join(folder, "meta", "pano_001.json")))
        self.assertTrue(os.path.isfile(os.path.join(folder, "depth", "pano_001.npz")))
        self.assertTrue(os.path.isfile(os.path.join(folder, "view", "pano_001.jpg")))
        self.assertEqual(updated_info["state"], "complete")
        self.assertEqual(updated_info["plan"][0]["status"], "done")
        self.assertEqual(status["finished_tours"], ["Place__2022"])

    def test_temporary_lookup_error_is_failed_not_unavailable(self):
        def failed_lookup(_pano_id, _download_depth, _session):
            raise ConnectionError("temporary network failure")

        folders = self.run_worker([2022], lookup=failed_lookup)
        with open(os.path.join(folders["2022"], "tour_info.json"), encoding="utf-8") as file:
            info = json.load(file)
        self.assertEqual(info["plan"][0]["status"], "failed")
        self.assertEqual(self.status["counts"]["failed"], 1)
        self.assertEqual(self.status["counts"]["unavailable"], 0)

    def test_resume_replaces_a_corrupt_done_image(self):
        folders = self.run_worker([2022], lookup={"pano-2022": None})
        folder = folders["2022"]
        info_path = os.path.join(folder, "tour_info.json")
        with open(info_path, encoding="utf-8") as file:
            info = json.load(file)
        info["plan"][0]["status"] = "done"
        with open(info_path, "w", encoding="utf-8") as file:
            json.dump(info, file)
        image_path = os.path.join(folder, "pano_001.jpg")
        with open(image_path, "wb") as file:
            file.write(b"truncated")

        class Session:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        def write_valid_image(_pano, path, zoom, pil_args):
            self.assertEqual((zoom, pil_args), (0, {"quality": 95}))
            Image.new("RGB", (16, 8), "blue").save(path, "JPEG")

        status = {
            "counts": {"done": 0, "unavailable": 0, "failed": 0, "skipped": 0},
            "finished_tours": [],
            "result": None,
        }
        with patch.object(server, "TOURS_DIR", self.tours_dir), \
                patch.object(server, "TimeoutSession", Session), \
                patch.object(server.streetview, "find_panorama_by_id",
                             return_value=make_panorama("pano-2022", 2022)), \
                patch.object(server.streetview, "download_panorama", side_effect=write_valid_image), \
                patch.object(server, "make_view_copy", return_value=False):
            server.history_resume_worker(
                status, types.SimpleNamespace(is_set=lambda: False), "Place__2022", folder
            )

        with Image.open(image_path) as image:
            self.assertEqual(image.size, (16, 8))
        with open(os.path.join(folder, "tour_data.json"), encoding="utf-8") as file:
            self.assertEqual(json.load(file)[0]["id"], "pano-2022")

    def test_resume_does_not_fetch_trimmed_plan_items(self):
        folders = self.run_worker([2022], lookup={"pano-2022": None})
        folder = folders["2022"]
        info_path = os.path.join(folder, "tour_info.json")
        with open(info_path, encoding="utf-8") as file:
            info = json.load(file)
        info["plan"][0]["status"] = "trimmed"
        info["trimmed"] = True
        with open(info_path, "w", encoding="utf-8") as file:
            json.dump(info, file)

        class Session:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        status = {
            "counts": {"done": 0, "unavailable": 0, "failed": 0, "skipped": 0},
            "finished_tours": [],
            "result": None,
        }
        with patch.object(server, "TOURS_DIR", self.tours_dir), \
                patch.object(server, "TimeoutSession", Session), \
                patch.object(server.streetview, "find_panorama_by_id", side_effect=AssertionError), \
                patch.object(server, "make_view_copy", return_value=False):
            server.history_resume_worker(
                status, types.SimpleNamespace(is_set=lambda: False), "Place__2022", folder
            )

        with open(info_path, encoding="utf-8") as file:
            updated_info = json.load(file)
        self.assertEqual(updated_info["plan"][0]["status"], "trimmed")
        self.assertEqual(updated_info["state"], "incomplete")
        self.assertEqual(status["counts"]["skipped"], 1)

    def test_existing_folder_requires_conflict_mode(self):
        folder = os.path.join(self.tours_dir, "Place__2022")
        os.makedirs(folder)
        body = json.dumps({
            "scan_id": "scan-123",
            "years": [2022],
            "name": "Place",
        }).encode("utf-8")
        responses = []
        handler = types.SimpleNamespace(
            path="/api/history/download",
            headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
            request_allowed=lambda: True,
            rfile=io.BytesIO(body),
            send_json=lambda payload, code=200: responses.append((payload, code)),
        )

        with patch.object(server, "TOURS_DIR", self.tours_dir), \
                patch.object(server, "get_history_scan_result", return_value=self.scan_result), \
                patch.object(server.jobs, "start_job") as start_job:
            server.StudioHandler.do_POST(handler)

        self.assertEqual(responses[0][1], 409)
        self.assertEqual(responses[0][0]["existing"], ["Place__2022"])
        start_job.assert_not_called()

    def test_existing_tour_with_wrong_year_data_cannot_resume(self):
        folders = self.run_worker([2022])
        folder = folders["2022"]
        data_path = os.path.join(folder, "tour_data.json")
        with open(data_path, encoding="utf-8") as file:
            tour_data = json.load(file)
        tour_data[0]["capture_year"] = 2018
        with open(data_path, "w", encoding="utf-8") as file:
            json.dump(tour_data, file)
        info_path = os.path.join(folder, "tour_info.json")
        with open(info_path, encoding="utf-8") as file:
            tour_info = json.load(file)
        tour_info["state"] = "incomplete"
        with open(info_path, "w", encoding="utf-8") as file:
            json.dump(tour_info, file)

        body = json.dumps({
            "scan_id": "scan-123",
            "years": [2022],
            "name": "Place",
        }).encode("utf-8")
        responses = []
        handler = types.SimpleNamespace(
            path="/api/history/download",
            headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
            request_allowed=lambda: True,
            rfile=io.BytesIO(body),
            send_json=lambda payload, code=200: responses.append((payload, code)),
        )

        with patch.object(server, "TOURS_DIR", self.tours_dir), \
                patch.object(server, "get_history_scan_result", return_value=self.scan_result), \
                patch.object(server.jobs, "start_job") as start_job:
            server.StudioHandler.do_POST(handler)

        self.assertEqual(responses[0][1], 409)
        self.assertFalse(responses[0][0]["details"][0]["can_resume"])
        start_job.assert_not_called()

    def test_expired_scan_is_not_downloadable(self):
        body = json.dumps({
            "scan_id": "expired",
            "years": [2022],
            "name": "Place",
        }).encode("utf-8")
        responses = []
        handler = types.SimpleNamespace(
            path="/api/history/download",
            headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
            request_allowed=lambda: True,
            rfile=io.BytesIO(body),
            send_json=lambda payload, code=200: responses.append((payload, code)),
        )

        with patch.object(server, "get_history_scan_result", return_value=None), \
                patch.object(server.jobs, "start_job") as start_job:
            server.StudioHandler.do_POST(handler)

        self.assertEqual(responses[0][1], 404)
        start_job.assert_not_called()


if __name__ == "__main__":
    unittest.main()
