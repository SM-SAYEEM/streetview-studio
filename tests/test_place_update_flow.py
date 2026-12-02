import io
import json
import os
import shutil
import tempfile
import types
import unittest
from unittest.mock import patch

import catalog_core
import place_update
import server


def route_points(count):
    return [
        {"route_index": index, "lat": 23.0 + index / 100, "lon": 90.0 + index / 100}
        for index in range(count)
    ]


def scan_result(year=2022, reference=None):
    result = {
        "scan_id": "scan-place-update",
        "route": route_points(3),
        "years": [{
            "year": year,
            "sequence": [{"id": f"pano-{year}", "route_index": 0, "month": 3}],
            "est_mb": 0.1
        }]
    }
    if reference is not None:
        result["reference"] = reference
    return result


def get_handler(path, allowed=True):
    responses = []
    handler = types.SimpleNamespace(
        path=path,
        request_allowed=lambda: allowed,
        send_json=lambda payload, code=200: responses.append((payload, code)),
        send_error=lambda code: responses.append(({"error": "forbidden"}, code))
    )
    return handler, responses


def post_handler(path, payload):
    body = json.dumps(payload).encode("utf-8")
    responses = []
    handler = types.SimpleNamespace(
        path=path,
        headers={
            "Content-Length": str(len(body)),
            "Content-Type": "application/json"
        },
        request_allowed=lambda: True,
        rfile=io.BytesIO(body),
        send_json=lambda response, code=200: responses.append((response, code))
    )
    return handler, responses


class PlaceRouteEndpoint(unittest.TestCase):
    def setUp(self):
        self.tours_dir = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.tours_dir, ignore_errors=True))

    def write_tour(self, name, info, data=None):
        folder = os.path.join(self.tours_dir, name)
        os.makedirs(folder)
        with open(os.path.join(folder, "tour_info.json"), "w", encoding="utf-8") as file:
            json.dump(info, file)
        if data is not None:
            with open(os.path.join(folder, "tour_data.json"), "w", encoding="utf-8") as file:
                json.dump(data, file)
        return folder

    def test_place_route_prefers_saved_via_and_reports_disk_and_offloaded_years(self):
        saved_route = route_points(4)
        self.write_tour("Town__2022", {
            "place_name": "Town",
            "capture_year": 2022,
            "note": "route note",
            "route": saved_route,
            "via": [{"lat": 23.015, "lon": 90.015, "link": "23.015,90.015"}],
            "start": {"lat": 23.0, "lon": 90.0, "link": "23,90"},
            "end": {"lat": 23.03, "lon": 90.03, "link": "23.03,90.03"}
        })
        self.write_tour("Town__2023", {
            "place_name": "Town",
            "capture_year": 2023,
            "route": route_points(12)
        })
        catalog, _ = catalog_core.clean_document({
            "catalog_version": 1,
            "entries": [{
                "key": "Town__2020",
                "place_name": "Town",
                "capture_year": 2020,
                "kind": "year",
                "state": "complete",
                "start": {"lat": 23.0, "lon": 90.0},
                "end": {"lat": 23.1, "lon": 90.1}
            }]
        })
        catalog_core.save_catalog(self.tours_dir, catalog)

        handler, responses = get_handler("/api/place-route?name=Town__2023")
        with patch.object(server, "TOURS_DIR", self.tours_dir):
            server.StudioHandler.do_GET(handler)

        payload, status = responses[0]
        self.assertEqual(status, 200)
        self.assertEqual(payload["source"], "saved_via")
        self.assertEqual(payload["place_name"], "Town")
        self.assertEqual(payload["note"], "route note")
        self.assertEqual(payload["via"], [{
            "lat": 23.015, "lon": 90.015, "link": "23.015,90.015"
        }])
        self.assertEqual(payload["years_on_disk"].keys(), {2022, 2023})
        self.assertEqual(payload["years_offloaded"].keys(), {2020})
        self.assertNotIn(self.tours_dir, json.dumps(payload))

    def test_place_route_samples_legacy_route_and_synthesizes_missing_links(self):
        self.write_tour("Legacy__2021", {
            "place_name": "Legacy",
            "capture_year": 2021,
            "start": {"lat": 23.0, "lon": 90.0},
            "end": {"lat": 23.09, "lon": 90.09}
        }, data=route_points(10))
        handler, responses = get_handler("/api/place-route?name=Legacy__2021")
        with patch.object(server, "TOURS_DIR", self.tours_dir):
            server.StudioHandler.do_GET(handler)

        payload, status = responses[0]
        self.assertEqual(status, 200)
        self.assertEqual(payload["source"], "sampled_route")
        self.assertEqual(len(payload["via"]), 8)
        self.assertEqual(payload["start"]["link"], "23.0000000, 90.0000000")
        self.assertEqual(payload["end"]["link"], "23.0900000, 90.0900000")

    def test_place_route_resolves_offloaded_catalog_key(self):
        catalog, _ = catalog_core.clean_document({
            "catalog_version": 1,
            "entries": [{
                "key": "Town__2020",
                "place_name": "Town",
                "capture_year": 2020,
                "kind": "year",
                "start": {"lat": 23.0, "lon": 90.0},
                "end": {"lat": 23.02, "lon": 90.02},
                "route_sample": route_points(3)
            }]
        })
        catalog_core.save_catalog(self.tours_dir, catalog)
        handler, responses = get_handler("/api/place-route?name=Town__2020")
        with patch.object(server, "TOURS_DIR", self.tours_dir):
            server.StudioHandler.do_GET(handler)
        self.assertEqual(responses[0][1], 200)
        self.assertEqual(responses[0][0]["source"], "sampled_route")

    def test_place_route_requires_allowed_request_and_known_tour(self):
        handler, responses = get_handler("/api/place-route?name=missing", allowed=False)
        server.StudioHandler.do_GET(handler)
        self.assertEqual(responses[0][1], 403)

        handler, responses = get_handler("/api/place-route?name=missing")
        with patch.object(server, "TOURS_DIR", self.tours_dir):
            server.StudioHandler.do_GET(handler)
        self.assertEqual(responses[0][1], 404)


class PlaceUpdateDownload(unittest.TestCase):
    def setUp(self):
        self.tours_dir = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.tours_dir, ignore_errors=True))
        self.reference = {"place_key": place_update.place_key("Town", {})}
        self.payload = {
            "mode": "add_new_years",
            "scan_id": "scan-place-update",
            "years": [2022],
            "name": "Town",
            "start_link": "23.0,90.0",
            "end_link": "23.02,90.02",
            "via_links": ["23.01,90.01"]
        }

    def call_download(self, payload, result=None, catalog=None):
        handler, responses = post_handler("/api/history/download", payload)
        patches = [
            patch.object(server, "TOURS_DIR", self.tours_dir),
            patch.object(server, "get_history_scan_result", return_value=result or scan_result(reference=self.reference)),
            patch.object(server, "catalog_status", return_value=catalog or (catalog_core.empty_catalog(), "missing"))
        ]
        for patcher in patches:
            patcher.start()
        self.addCleanup(lambda: [patcher.stop() for patcher in reversed(patches)])
        return handler, responses

    def test_build_history_tour_info_persists_nonempty_via_only(self):
        args = (
            scan_result(), scan_result()["years"][0], 2022, "Town",
            "Town__2022", "23,90", "23.02,90.02", "note", []
        )
        without_via = server.build_history_tour_info(*args, via=[])
        with_via = server.build_history_tour_info(*args, via=[
            {"lat": 23.01, "lon": 90.01, "link": "23.01,90.01"}
        ])
        self.assertNotIn("via", without_via)
        self.assertEqual(len(with_via["via"]), 1)

    def test_add_new_years_download_passes_validated_via_to_worker(self):
        handler, responses = self.call_download(self.payload)
        started = []
        with patch.object(server.jobs, "start_job", side_effect=lambda kind, name, work: started.append(work) or True), \
                patch.object(server, "history_download_worker") as worker:
            server.StudioHandler.do_POST(handler)
            started[0](types.SimpleNamespace(), types.SimpleNamespace())

        self.assertEqual(responses[0][1], 200)
        self.assertEqual(worker.call_args.kwargs["via"], [{
            "lat": 23.01, "lon": 90.01, "link": "23.01,90.01"
        }])
        self.assertIsNone(worker.call_args.args[6])

    def test_scan_endpoint_passes_optional_reference_place_key(self):
        handler, responses = post_handler("/api/history/scan", {
            "name": "Town",
            "start_link": "23.0,90.0",
            "end_link": "23.02,90.02",
            "reference_place_key": self.reference["place_key"]
        })
        started = []
        with patch.object(server.jobs, "start_job", side_effect=lambda kind, name, work: started.append(work) or True), \
                patch.object(server, "history_scan_worker") as worker:
            server.StudioHandler.do_POST(handler)
            started[0](types.SimpleNamespace(), types.SimpleNamespace())
        self.assertEqual(responses[0][1], 200)
        self.assertEqual(worker.call_args.args[-1], self.reference["place_key"])

    def test_add_new_years_rejects_bad_modes_and_place_mismatch(self):
        for extra in (
            {"mode": "unknown"},
            {"conflict_mode": "resume"},
        ):
            payload = dict(self.payload)
            payload.update(extra)
            handler, responses = self.call_download(payload)
            server.StudioHandler.do_POST(handler)
            self.assertEqual(responses[0][1], 400)
            self.assertEqual(responses[0][0]["code"], "bad_mode")

        mismatch = scan_result(reference={"place_key": "different"})
        handler, responses = self.call_download(self.payload, result=mismatch)
        server.StudioHandler.do_POST(handler)
        self.assertEqual(responses[0][1], 400)
        self.assertEqual(responses[0][0]["code"], "place_mismatch")

    def test_add_new_years_rejects_existing_folder_and_offloaded_year(self):
        os.makedirs(os.path.join(self.tours_dir, "Town__2022"))
        handler, responses = self.call_download(self.payload)
        server.StudioHandler.do_POST(handler)
        self.assertEqual(responses[0][1], 409)
        self.assertEqual(responses[0][0]["code"], "year_exists")
        self.assertEqual(responses[0][0]["details"][0]["year"], 2022)

        os.rmdir(os.path.join(self.tours_dir, "Town__2022"))
        catalog, _ = catalog_core.clean_document({
            "catalog_version": 1,
            "entries": [{
                "key": "Town__2022",
                "place_name": "Town",
                "capture_year": 2022,
                "kind": "year"
            }]
        })
        handler, responses = self.call_download(self.payload, catalog=(catalog, "ok"))
        server.StudioHandler.do_POST(handler)
        self.assertEqual(responses[0][1], 409)
        self.assertEqual(responses[0][0]["code"], "year_offloaded")
        self.assertEqual(responses[0][0]["details"][0]["year"], 2022)

    def test_download_validates_via_count_and_link_length(self):
        for via_links in (["23,90"] * 21, ["x" * 2001]):
            payload = dict(self.payload)
            payload["mode"] = None
            payload.pop("reference_place_key", None)
            payload["via_links"] = via_links
            handler, responses = self.call_download(payload, result=scan_result())
            server.StudioHandler.do_POST(handler)
            self.assertEqual(responses[0][1], 400)


if __name__ == "__main__":
    unittest.main()
