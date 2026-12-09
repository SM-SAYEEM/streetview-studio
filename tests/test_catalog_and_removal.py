import http.server
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import catalog_core as cc
import place_update as pu
import server
import tour_removal as tr


def tmp():
    return tempfile.mkdtemp()


def make_tour(root, name, files=("tour_data.json",)):
    path = os.path.join(root, name)
    os.makedirs(path)
    for filename in files:
        content = "[]" if filename.endswith("data.json") else "{}"
        with open(os.path.join(path, filename), "w", encoding="utf-8") as file:
            file.write(content)
    with open(os.path.join(path, "pano_001.jpg"), "wb") as file:
        file.write(b"x" * 10)
    return path


def entry(key, **updates):
    base = {
        "key": key,
        "place_name": "Village Road",
        "capture_year": 2022,
        "kind": "year",
        "image_count": 3
    }
    base.update(updates)
    return cc.clean_entry(base)


def add_disk_tour(root, name, data=None, info=None):
    path = os.path.join(root, name)
    os.makedirs(path)
    entries = data if data is not None else [{
        "id": "p1",
        "file": "pano_001.jpg",
        "lat": 23.1,
        "lon": 90.2,
        "heading": 0.0
    }]
    with open(os.path.join(path, "tour_data.json"), "w", encoding="utf-8") as file:
        json.dump(entries, file)
    if info is not None:
        with open(os.path.join(path, "tour_info.json"), "w", encoding="utf-8") as file:
            json.dump(info, file)
    files = {item.get("file") for item in entries if isinstance(item, dict)}
    for filename in files:
        if filename:
            with open(os.path.join(path, filename), "wb") as file:
                file.write(b"master-image")
    return path


class Catalog(unittest.TestCase):
    def setUp(self):
        self.dir = tmp()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_missing_then_roundtrip_with_backup(self):
        catalog, status = cc.load_catalog(self.dir)
        self.assertEqual((status, catalog["entries"]), ("missing", []))
        catalog["entries"].append(entry("A__2022"))
        cc.save_catalog(self.dir, catalog)
        catalog["entries"].append(entry("B__2024"))
        cc.save_catalog(self.dir, catalog)
        loaded, status = cc.load_catalog(self.dir)
        self.assertEqual(
            (status, [item["key"] for item in loaded["entries"]]),
            ("ok", ["A__2022", "B__2024"])
        )
        with open(cc.catalog_path(self.dir) + ".bak", encoding="utf-8") as file:
            backup = json.load(file)
        self.assertEqual([item["key"] for item in backup["entries"]], ["A__2022"])

    def test_damaged_file_is_detected_and_never_overwritten_by_load(self):
        path = cc.catalog_path(self.dir)
        with open(path, "w", encoding="utf-8") as file:
            file.write("{not json")
        catalog, status = cc.load_catalog(self.dir)
        self.assertEqual(status, "damaged")
        with open(path, encoding="utf-8") as file:
            self.assertEqual(file.read(), "{not json")
        name = cc.move_damaged_aside(self.dir)
        self.assertTrue(os.path.exists(os.path.join(self.dir, name)))
        self.assertFalse(os.path.exists(path))

    def test_damaged_file_does_not_become_the_backup(self):
        catalog = cc.empty_catalog()
        catalog["entries"].append(entry("A__2022"))
        cc.save_catalog(self.dir, catalog)
        cc.save_catalog(self.dir, catalog)
        with open(cc.catalog_path(self.dir), "w", encoding="utf-8") as file:
            file.write("{broken")
        cc.save_catalog(self.dir, catalog)
        with open(cc.catalog_path(self.dir) + ".bak", encoding="utf-8") as file:
            self.assertEqual(len(json.load(file)["entries"]), 1)

    def test_keys_and_hostile_fields(self):
        for bad in (
            "", ".", "..", "../x", "a/b", "a\\b", ".deleting-1", "x" * 201,
            None, 5, "a\x00b", "a:b"
        ):
            self.assertIsNone(cc.clean_entry({"key": bad}), repr(bad))
        clean = cc.clean_entry({
            "key": "ok",
            "capture_year": "2022",
            "image_count": -3,
            "start": {"lat": 99, "lon": 0},
            "links": {"start": "x" * 5000, "via": "no"},
            "note": "<img onerror=1>",
            "unknown": 1
        })
        self.assertIsNone(clean["capture_year"])
        self.assertIsNone(clean["image_count"])
        self.assertIsNone(clean["start"])
        self.assertEqual(len(clean["links"]["start"]), 2000)
        self.assertEqual(clean["links"]["via"], [])
        self.assertNotIn("unknown", clean)
        self.assertEqual(clean["note"], "<img onerror=1>")

    def test_proto_key_is_just_text(self):
        document = {
            "catalog_version": 1,
            "entries": [{"key": "__proto__"}, {"key": "constructor"}]
        }
        catalog, report = cc.clean_document(document)
        self.assertEqual(report["accepted"], 2)

    def test_document_rules(self):
        for document in (
            [],
            {"entries": []},
            {"catalog_version": 2, "entries": []},
            {"catalog_version": 1, "entries": "x"},
            {"catalog_version": 1, "entries": [{"key": "a"}] * (cc.MAX_ENTRIES + 1)}
        ):
            with self.assertRaises(ValueError):
                cc.clean_document(document)
        catalog, report = cc.clean_document({
            "catalog_version": 1,
            "entries": [{"key": "A"}, {"key": "a"}, {"key": ""}]
        })
        self.assertEqual(report["accepted"], 2 if os.name == "posix" else 1)

    def test_import_size_and_bad_json(self):
        with self.assertRaises(ValueError):
            cc.parse_import_bytes(b"x" * (cc.MAX_IMPORT_BYTES + 1))
        with self.assertRaises(ValueError):
            cc.parse_import_bytes(b"\xff")

    def test_unicode_keys(self):
        import unicodedata
        nfd = unicodedata.normalize("NFD", "ভাঙ্গা_রোড__2022")
        nfc = unicodedata.normalize("NFC", nfd)
        self.assertEqual(cc.catalog_key(nfd), cc.catalog_key(nfc))
        self.assertTrue(cc.valid_key(nfc))

    def test_merge_local_wins_and_adds_missing(self):
        local = cc.empty_catalog()
        local["entries"] = [entry("A__2022", backup_note="mine")]
        imported = cc.empty_catalog()
        imported["entries"] = [
            entry("A__2022", backup_note="theirs"),
            entry("B__2024")
        ]
        merged, report = cc.merge_import(local, imported)
        self.assertEqual(report, {"added": 1, "kept_local": 1})
        self.assertEqual(cc.find_entry(merged, "A__2022")["backup_note"], "mine")
        self.assertEqual(len(local["entries"]), 1)

    def test_sync_keeps_user_fields_and_restore_clears_offload(self):
        catalog = cc.empty_catalog()
        first = entry(
            "A__2022",
            created_with_version="4.0.0",
            first_cataloged_at="t0",
            last_seen_on_disk_at="t0"
        )
        self.assertTrue(cc.upsert_seen_on_disk(catalog, first))
        cc.mark_offloaded(catalog, "A__2022", "Google Drive/Archive", now="t1")
        fresh = entry(
            "A__2022",
            image_count=5,
            created_with_version="9.9",
            first_cataloged_at="t5",
            last_seen_on_disk_at="t5"
        )
        self.assertTrue(cc.upsert_seen_on_disk(catalog, fresh))
        item = cc.find_entry(catalog, "A__2022")
        self.assertEqual(
            (item["backup_note"], item["created_with_version"], item["first_cataloged_at"], item["image_count"]),
            ("Google Drive/Archive", "4.0.0", "t0", 5)
        )
        self.assertEqual((item["offloaded_at"], item["restored_at"]), (None, "t5"))
        again = entry("A__2022", image_count=5, last_seen_on_disk_at="t9")
        self.assertFalse(cc.upsert_seen_on_disk(catalog, again))

    def test_split_library_remove_rename(self):
        catalog = cc.empty_catalog()
        catalog["entries"] = [entry("A__2022"), entry("B__2024")]
        self.assertEqual(
            [item["key"] for item in cc.split_library(catalog, ["A__2022"])],
            ["B__2024"]
        )
        self.assertTrue(cc.rename_entry(catalog, "A__2022", "C__2022"))
        self.assertFalse(cc.rename_entry(catalog, "B__2024", "C__2022"))
        self.assertTrue(cc.remove_entry(catalog, "B__2024"))
        self.assertFalse(cc.remove_entry(catalog, "B__2024"))

    def test_entry_from_tour_and_route_sample(self):
        route = [
            {"route_index": index, "lat": 23 + index * 1e-4, "lon": 90.0}
            for index in range(100)
        ]
        info = {
            "place_name": "Village Road",
            "capture_year": 2022,
            "note": "n",
            "route": route,
            "state": "complete",
            "start": {"lat": 23, "lon": 90, "link": "S"},
            "end": {"lat": 23.01, "lon": 90, "link": "E"},
            "via": [{"lat": 23.005, "lon": 90, "link": "V"}]
        }
        data = [{"id": f"p{index}"} for index in range(100)]
        clean = cc.entry_from_tour(
            "Village_Road__2022", info, data, 1234, 2022, "Village Road", now="t"
        )
        self.assertEqual(
            (clean["kind"], clean["image_count"], len(clean["route_sample"]), clean["links"]),
            ("year", 100, 24, {"start": "S", "end": "E", "via": ["V"]})
        )
        self.assertEqual(
            (clean["route_sample"][0]["lat"], clean["route_sample"][-1]["lat"]),
            (route[0]["lat"], route[-1]["lat"])
        )
        legacy = cc.entry_from_tour(
            "Old", {},
            [{"id": "a", "lat": 1.0, "lon": 2.0}, {"id": "b", "lat": 1.1, "lon": 2.0}],
            5, None, "Old", now="t"
        )
        self.assertEqual(
            (legacy["kind"], legacy["links"], legacy["start"], legacy["end"]),
            ("current", None, {"lat": 1.0, "lon": 2.0}, {"lat": 1.1, "lon": 2.0})
        )
        self.assertLess(len(json.dumps(clean)), 3000)


class Removal(unittest.TestCase):
    def setUp(self):
        self.dir = tmp()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_confirm(self):
        self.assertTrue(tr.confirm_ok("DELETE TOUR"))
        self.assertTrue(tr.confirm_ok("  DELETE TOUR "))
        for bad in (
            "delete tour", "DELETE  TOUR", "DELETE", "", None, 1,
            ["DELETE TOUR"], "DELETE TOUR!"
        ):
            self.assertFalse(tr.confirm_ok(bad), repr(bad))

    def test_only_recognized_tours(self):
        tour = make_tour(self.dir, "T")
        other = os.path.join(self.dir, "Photos")
        os.makedirs(other)
        info_only = make_tour(self.dir, "I", files=("tour_info.json",))
        self.assertTrue(tr.is_recognized_tour_folder(tour))
        self.assertTrue(tr.is_recognized_tour_folder(info_only))
        self.assertFalse(tr.is_recognized_tour_folder(other))
        self.assertFalse(
            tr.is_recognized_tour_folder(os.path.join(self.dir, "missing"))
        )

    def test_remove_ok(self):
        tour = make_tour(self.dir, "T")
        view_dir = os.path.join(tour, "view")
        os.makedirs(view_dir)
        with open(os.path.join(view_dir, "a.jpg"), "wb") as file:
            file.write(b"1")
        result = tr.two_phase_remove(tour)
        self.assertEqual((result["ok"], result["stage"]), (True, "done"))
        self.assertEqual(os.listdir(self.dir), [])

    def test_rename_failure_changes_nothing(self):
        tour = make_tour(self.dir, "T")
        real_rename = os.rename
        os.rename = lambda *args: (_ for _ in ()).throw(PermissionError("in use"))
        try:
            result = tr.two_phase_remove(tour)
        finally:
            os.rename = real_rename
        self.assertEqual((result["ok"], result["stage"]), (False, "rename"))
        self.assertTrue(os.path.exists(os.path.join(tour, "pano_001.jpg")))

    def test_partial_failure_leaves_hidden_leftover_and_sweep_finishes(self):
        tour = make_tour(self.dir, "T")
        real_rmtree = tr._rmtree
        tr._rmtree = lambda path: None
        try:
            result = tr.two_phase_remove(tour)
        finally:
            tr._rmtree = real_rmtree
        self.assertEqual((result["ok"], result["stage"]), (True, "partial"))
        self.assertTrue(result["leftover"].startswith(".deleting-"))
        self.assertFalse(os.path.exists(tour))
        self.assertEqual(tr.sweep_deleting(self.dir), [])
        self.assertEqual(os.listdir(self.dir), [])

    def test_symlink_target_survives_and_symlinked_tour_is_unrecognized(self):
        outside = tmp()
        self.addCleanup(shutil.rmtree, outside, True)
        with open(os.path.join(outside, "keep.txt"), "w", encoding="utf-8") as file:
            file.write("keep")
        tour = make_tour(self.dir, "T")
        try:
            os.symlink(outside, os.path.join(tour, "link"))
            os.symlink(outside, os.path.join(self.dir, "Linked"))
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        self.assertFalse(
            tr.is_recognized_tour_folder(os.path.join(self.dir, "Linked"))
        )
        tr.two_phase_remove(tour)
        self.assertTrue(os.path.exists(os.path.join(outside, "keep.txt")))

    @unittest.skipIf(
        os.name != "posix" or hasattr(os, "geteuid") and os.geteuid() == 0,
        "needs a non-root POSIX user"
    )
    def test_read_only_files_are_removed(self):
        tour = make_tour(self.dir, "T")
        sub = os.path.join(tour, "view")
        os.makedirs(sub)
        filename = os.path.join(sub, "a.jpg")
        with open(filename, "wb") as file:
            file.write(b"1")
        os.chmod(filename, stat.S_IREAD)
        os.chmod(sub, stat.S_IREAD | stat.S_IEXEC)
        self.assertEqual(tr.two_phase_remove(tour)["stage"], "done")


class Place(unittest.TestCase):
    def test_place_key(self):
        self.assertEqual(
            pu.place_key("Village_Road__2022", {}),
            pu.place_key("Village_Road__2024", {"place_name": "Village  Road "})
        )
        self.assertEqual(
            pu.place_key("x", {"place_name": "ভাঙ্গা রোড"}),
            pu.place_key("ভাঙ্গা_রোড__2022", {})
        )

    def test_link_is_parseable(self):
        import re
        link = pu.synthesize_link(23, 90)
        self.assertEqual(link, "23.0000000, 90.0000000")
        self.assertTrue(re.search(r"(-?\d+\.\d+)\s*,\s*(-?\d+\.\d+)", link))

    def test_route_similarity(self):
        old = [{"lat": 23 + index * 9e-5, "lon": 90.0} for index in range(50)]
        same = [{"lat": point["lat"] + 2e-5, "lon": point["lon"]} for point in old]
        self.assertEqual(pu.route_similarity(old, same)["status"], "same")
        shifted = [
            {"lat": point["lat"], "lon": point["lon"] + 0.001}
            for point in old
        ]
        result = pu.route_similarity(old, shifted)
        self.assertEqual(
            (result["status"], result["share_within_tolerance"]),
            ("changed", 0.0)
        )
        self.assertGreater(result["max_deviation_m"], 90)
        half = old[:25] + [
            {"lat": point["lat"], "lon": point["lon"] + 0.001}
            for point in old[25:]
        ]
        self.assertEqual(pu.route_similarity(old, half)["status"], "changed")
        self.assertIsNone(pu.route_similarity([], old))

    def test_existing_years(self):
        result = pu.existing_years(
            [{"year": 2024, "folder": "A__2024", "state": "complete"}],
            [{"year": 2022, "folder": "A__2022"}, {"year": 2024, "folder": "A__2024"}]
        )
        self.assertEqual(
            {year: item["where"] for year, item in result.items()},
            {2022: "offloaded", 2024: "on_disk"}
        )


class EndpointTests(unittest.TestCase):
    def setUp(self):
        self.dir = tmp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.tours_patch = patch.object(server, "TOURS_DIR", self.dir)
        self.tours_patch.start()
        self.addCleanup(self.tours_patch.stop)
        self.job_patch = patch.dict(server.jobs.job_status, {"active": False})
        self.job_patch.start()
        self.addCleanup(self.job_patch.stop)

    def request(self, path, payload=None, method="POST", raw_body=None):
        body = raw_body
        if body is None:
            body = json.dumps({} if payload is None else payload).encode("utf-8")
        handler = object.__new__(server.StudioHandler)
        handler.path = path
        handler.headers = {
            "Host": "localhost:8080",
            "Content-Type": "application/json",
            "Content-Length": str(len(body))
        }
        handler.rfile = io.BytesIO(body)
        handler.wfile = io.BytesIO()
        handler.server = type(
            "LocalServer", (), {"server_address": ("127.0.0.1", 8080)}
        )()
        handler.response = None
        handler.response_headers = {}
        handler.send_json = lambda document, code=200: setattr(
            handler, "response", (document, code)
        )
        handler.send_response = lambda code: setattr(handler, "response_code", code)
        handler.send_header = lambda key, value: handler.response_headers.__setitem__(key, value)
        handler.end_headers = lambda: None
        if method == "GET":
            server.StudioHandler.do_GET(handler)
        else:
            server.StudioHandler.do_POST(handler)
        return handler

    def test_listing_repair_does_not_touch_damaged_catalog_or_catalog_files(self):
        add_disk_tour(self.dir, "Village__2022", info={"capture_year": 2022})
        hidden = ".deleting-stale"
        make_tour(self.dir, ".deleting-stale")
        for filename in ("catalog.json.bak", "catalog.json.part"):
            with open(os.path.join(self.dir, filename), "w", encoding="utf-8") as file:
                file.write("{}")
        catalog_path = cc.catalog_path(self.dir)
        with open(catalog_path, "wb") as file:
            file.write(b"{")
        with open(catalog_path, "rb") as file:
            before = file.read()

        listing = self.request("/api/tours", method="GET")
        self.assertEqual(listing.response[1], 200)
        self.assertEqual([item["name"] for item in listing.response[0]["tours"]], ["Village__2022"])
        self.assertEqual(listing.response[0]["catalog"]["state"], "damaged")
        with open(catalog_path, "rb") as file:
            self.assertEqual(file.read(), before)
        self.assertNotIn(hidden, [item["name"] for item in listing.response[0]["tours"]])

        repaired = self.request("/api/catalog/repair", {"action": "move_aside"})
        self.assertEqual(repaired.response[1], 200)
        self.assertTrue(repaired.response[0]["moved_to"].startswith("catalog.json.damaged-"))
        self.assertFalse(os.path.exists(catalog_path))
        with open(os.path.join(self.dir, repaired.response[0]["moved_to"]), "rb") as file:
            self.assertEqual(file.read(), before)

    def test_repair_requires_damaged_catalog_and_no_active_job(self):
        response = self.request("/api/catalog/repair", {"action": "move_aside"})
        self.assertEqual((response.response[1], response.response[0]["code"]), (409, "not_damaged"))
        with open(cc.catalog_path(self.dir), "w", encoding="utf-8") as file:
            file.write("{")
        with patch.dict(server.jobs.job_status, {"active": True}):
            response = self.request("/api/catalog/repair", {"action": "move_aside"})
        self.assertEqual((response.response[1], response.response[0]["code"]), (409, "job_active"))
        self.assertTrue(os.path.isfile(cc.catalog_path(self.dir)))

    def test_tour_listing_includes_sidecar_note_catalog_fallback_and_empty_default(self):
        add_disk_tour(
            self.dir, "SidecarNote",
            info={"place_name": "Sidecar", "note": "from tour_info"}
        )
        add_disk_tour(
            self.dir, "CatalogFallback",
            info={"place_name": "Catalog Fallback"}
        )
        add_disk_tour(self.dir, "NoNote")
        catalog = cc.empty_catalog()
        catalog["entries"] = [
            entry("SidecarNote", note="stale catalog note", backup_note="Google Drive"),
            entry("CatalogFallback", note="from catalog")
        ]
        cc.save_catalog(self.dir, catalog)

        listing = self.request("/api/tours", method="GET")
        self.assertEqual(listing.response[1], 200)
        tours = {tour["name"]: tour for tour in listing.response[0]["tours"]}
        self.assertEqual(set(tours), {"SidecarNote", "CatalogFallback", "NoNote"})
        self.assertEqual(tours["SidecarNote"]["note"], "from tour_info")
        self.assertEqual(tours["CatalogFallback"]["note"], "from catalog")
        self.assertEqual(tours["NoNote"]["note"], "")
        self.assertEqual(tours["SidecarNote"]["backup_note"], "Google Drive")
        self.assertEqual(tours["CatalogFallback"]["backup_note"], "")
        self.assertEqual(tours["NoNote"]["backup_note"], "")
        self.assertTrue(all("note" in tour for tour in tours.values()))
        self.assertTrue(all("backup_note" in tour for tour in tours.values()))

    def test_new_current_download_preserves_display_name_and_saves_note(self):
        tour_name = "Bhanga_Bazar_to_Bari"
        place_name = "Bhanga Bazar to Bari"
        tour_path = os.path.join(self.dir, tour_name)

        def finish_download(status, cancel, name, path, panos, **kwargs):
            self.assertEqual(kwargs["current_plan_info"]["note"], "new route note")
            os.makedirs(path)
            server.write_json_atomic(
                os.path.join(path, "tour_data.json"),
                [{"id": "p1", "file": "pano_001.jpg", "lat": 23.1, "lon": 90.2}]
            )
            server.write_json_atomic(
                os.path.join(path, "tour_info.json"),
                kwargs["current_plan_info"]
            )

        with patch.object(server, "TOURS_DIR", self.dir), \
                patch.object(
                    server, "background_download_worker", side_effect=finish_download
                ):
            server.download_worker(
                {"counts": {"done": 0, "unavailable": 0, "failed": 0, "skipped": 0},
                 "finished_tours": []},
                threading.Event(),
                tour_name,
                tour_path,
                [],
                "",
                "",
                (23.1, 90.2),
                (23.2, 90.3),
                "new route note",
                place_name=place_name
            )

        with open(os.path.join(tour_path, "tour_info.json"), encoding="utf-8") as file:
            info = json.load(file)
        self.assertEqual(info["place_name"], place_name)
        self.assertEqual(info["note"], "new route note")
        catalog, status = cc.load_catalog(self.dir)
        self.assertEqual(status, "ok")
        catalog_entry = cc.find_entry(catalog, tour_name)
        self.assertEqual(catalog_entry["place_name"], place_name)
        self.assertEqual(catalog_entry["note"], "new route note")

    def test_sync_listing_dirty_offloaded_restore_and_note_preservation(self):
        add_disk_tour(
            self.dir, "Village_Road__2022",
            info={"capture_year": 2022, "place_name": "Village Road", "note": "route"}
        )
        legacy = add_disk_tour(self.dir, "Legacy")
        add_disk_tour(
            self.dir, "InfoOnly",
            info={"place_name": "Info Only", "state": "complete"}
        )
        with open(os.path.join(self.dir, "catalog.json"), "w", encoding="utf-8") as file:
            file.write("not a tour")
        info_path = os.path.join(self.dir, "Village_Road__2022", "tour_info.json")
        with open(info_path, "rb") as file:
            info_bytes = file.read()

        listing = self.request("/api/tours", method="GET").response[0]
        self.assertEqual(len(listing["tours"]), 3)
        self.assertEqual(listing["catalog"], {"state": "damaged", "count": 0, "dirty": True})
        with open(info_path, "rb") as file:
            self.assertEqual(file.read(), info_bytes)

        os.remove(cc.catalog_path(self.dir))
        first = self.request("/api/catalog/sync", {}).response[0]
        self.assertEqual((first["changed"], first["count"]), (3, 3))
        catalog_path = cc.catalog_path(self.dir)
        first_mtime = os.stat(catalog_path).st_mtime_ns
        catalog, status = cc.load_catalog(self.dir)
        self.assertEqual(status, "ok")
        self.assertIsNone(cc.find_entry(catalog, "Legacy")["created_with_version"])
        self.assertEqual(cc.find_entry(catalog, "Village_Road__2022")["place_name"], "Village Road")

        second = self.request("/api/catalog/sync", {}).response[0]
        self.assertEqual((second["changed"], second["count"]), (0, 3))
        self.assertEqual(os.stat(catalog_path).st_mtime_ns, first_mtime)

        noted = self.request(
            "/api/catalog/note",
            {"key": "Village_Road__2022", "backup_note": "Cloud archive"}
        )
        self.assertEqual(noted.response, ({"ok": True}, 200))
        catalog, _ = cc.load_catalog(self.dir)
        self.assertEqual(cc.find_entry(catalog, "Village_Road__2022")["backup_note"], "Cloud archive")
        note_mtime = os.stat(catalog_path).st_mtime_ns

        shutil.rmtree(legacy)
        listing = self.request("/api/tours", method="GET").response[0]
        self.assertEqual(
            [item["key"] for item in listing["offloaded"]],
            ["Legacy"]
        )
        self.assertIn("place_key", listing["offloaded"][0])
        self.assertEqual(os.stat(catalog_path).st_mtime_ns, note_mtime)
        add_disk_tour(self.dir, "Legacy")
        offloaded = self.request(
            "/api/tour/remove",
            {"name": "Legacy", "action": "offload", "confirm": "DELETE TOUR"}
        )
        self.assertEqual(offloaded.response[1], 200)
        self.assertFalse(os.path.exists(legacy))
        add_disk_tour(self.dir, "Legacy")
        restored = self.request("/api/catalog/sync", {}).response[0]
        self.assertEqual(restored["changed"], 1)
        catalog, _ = cc.load_catalog(self.dir)
        legacy_entry = cc.find_entry(catalog, "Legacy")
        self.assertIsNone(legacy_entry["offloaded_at"])
        self.assertIsNotNone(legacy_entry["restored_at"])
        self.assertEqual(cc.find_entry(catalog, "Village_Road__2022")["backup_note"], "Cloud archive")

    def test_updating_on_disk_route_note_updates_catalog_and_tour_info_only(self):
        tour_name = "Village_Road__2022"
        tour_path = add_disk_tour(
            self.dir,
            tour_name,
            data=[{"id": "p1", "file": "pano_001.jpg", "lat": 23.1, "lon": 90.2}],
            info={"capture_year": 2022, "place_name": "Village Road", "note": "Old note"}
        )
        self.request("/api/catalog/sync", {})
        data_path = os.path.join(tour_path, "tour_data.json")
        with open(data_path, "rb") as file:
            original_tour_data = file.read()

        updated = self.request(
            "/api/catalog/note",
            {"key": tour_name, "note": "New route note"}
        )
        self.assertEqual(updated.response, ({"ok": True}, 200))

        catalog, status = cc.load_catalog(self.dir)
        self.assertEqual(status, "ok")
        self.assertEqual(cc.find_entry(catalog, tour_name)["note"], "New route note")
        with open(os.path.join(tour_path, "tour_info.json"), encoding="utf-8") as file:
            self.assertEqual(json.load(file)["note"], "New route note")
        with open(data_path, "rb") as file:
            self.assertEqual(file.read(), original_tour_data)

    def test_damaged_sync_returns_409_without_changing_bytes(self):
        path = cc.catalog_path(self.dir)
        with open(path, "wb") as file:
            file.write(b"{")
        response = self.request("/api/catalog/sync", {})
        self.assertEqual((response.response[1], response.response[0]["code"]), (409, "catalog_damaged"))
        with open(path, "rb") as file:
            self.assertEqual(file.read(), b"{")

    def test_rename_refuses_damaged_catalog_without_moving_folder(self):
        tour = add_disk_tour(self.dir, "Before")
        with open(cc.catalog_path(self.dir), "wb") as file:
            file.write(b"{")
        response = self.request(
            "/api/rename", {"old_name": "Before", "new_name": "After"}
        )
        self.assertEqual(
            (response.response[1], response.response[0]["code"]),
            (409, "catalog_damaged")
        )
        self.assertTrue(os.path.isdir(tour))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "After")))

    def test_catalog_export_import_roundtrip_and_local_note_wins(self):
        add_disk_tour(self.dir, "Village__2022", info={"place_name": "Village"})
        self.request("/api/catalog/sync", {})
        exported = self.request("/api/catalog/export", method="GET")
        self.assertEqual(exported.response_code, 200)
        self.assertEqual(exported.response_headers["Content-Type"], "application/json; charset=utf-8")
        self.assertIn(
            f'streetview-catalog-{server.time.strftime("%Y%m%d")}.json',
            exported.response_headers["Content-Disposition"]
        )
        document = json.loads(exported.wfile.getvalue().decode("utf-8"))

        destination = tmp()
        self.addCleanup(shutil.rmtree, destination, True)
        with patch.object(server, "TOURS_DIR", destination):
            first = self.request("/api/catalog/import", {"document": document})
            self.assertEqual((first.response[0]["added"], first.response[0]["skipped"]), (1, 0))
            second = self.request("/api/catalog/import", {"document": document})
            self.assertEqual((second.response[0]["added"], second.response[0]["kept_local"]), (0, 1))
            self.request(
                "/api/catalog/note",
                {"key": "Village__2022", "backup_note": "local"}
            )
            edited = json.loads(json.dumps(document))
            edited["entries"][0]["backup_note"] = "imported"
            merged = self.request("/api/catalog/import", {"document": edited})
            self.assertEqual(merged.response[0]["kept_local"], 1)
            catalog, _ = cc.load_catalog(destination)
            self.assertEqual(cc.find_entry(catalog, "Village__2022")["backup_note"], "local")

    def test_import_rejects_large_body_and_over_limit_document(self):
        large_body = b'{"document":' + b" " * (cc.MAX_IMPORT_BYTES + 5000) + b"{} }"
        response = self.request("/api/catalog/import", raw_body=large_body)
        self.assertEqual(response.response[1], 413)

        document = {
            "catalog_version": 1,
            "entries": [{"key": f"key-{index}"} for index in range(cc.MAX_ENTRIES + 1)]
        }
        response = self.request("/api/catalog/import", {"document": document})
        self.assertEqual((response.response[1], response.response[0]["code"]), (400, "invalid_catalog"))

    def test_import_skips_invalid_entry_keys(self):
        document = {
            "catalog_version": 1,
            "entries": [
                {"key": "../x"},
                {"key": os.path.abspath("absolute")},
                {"key": "k" * 300}
            ]
        }
        response = self.request("/api/catalog/import", {"document": document})
        self.assertEqual((response.response[1], response.response[0]["skipped"]), (200, 3))

    def test_note_validation_missing_key_and_catalog_guards(self):
        response = self.request(
            "/api/catalog/note",
            {"key": "bad/key", "backup_note": "text"}
        )
        self.assertEqual((response.response[1], response.response[0]["code"]), (400, "invalid_key"))
        response = self.request(
            "/api/catalog/note",
            {"key": "missing", "backup_note": "text"}
        )
        self.assertEqual((response.response[1], response.response[0]["code"]), (404, "not_in_catalog"))

        catalog = cc.empty_catalog()
        catalog["entries"].append(entry("Offloaded"))
        cc.save_catalog(self.dir, catalog)
        with patch.dict(server.jobs.job_status, {"active": True}):
            response = self.request(
                "/api/catalog/note",
                {"key": "Offloaded", "backup_note": "text"}
            )
        self.assertEqual((response.response[1], response.response[0]["code"]), (409, "job_active"))

    def test_route_note_can_be_edited_for_offloaded_tour(self):
        catalog = cc.empty_catalog()
        catalog["entries"].append(
            entry("Offloaded", note="old route note", backup_note="backup location")
        )
        cc.save_catalog(self.dir, catalog)

        response = self.request(
            "/api/catalog/note",
            {"key": "Offloaded", "note": "new route note"}
        )

        self.assertEqual(response.response, ({"ok": True}, 200))
        catalog, status = cc.load_catalog(self.dir)
        self.assertEqual(status, "ok")
        saved = cc.find_entry(catalog, "Offloaded")
        self.assertEqual(saved["note"], "new route note")
        self.assertEqual(saved["backup_note"], "backup location")
        self.assertFalse(os.path.exists(os.path.join(self.dir, "Offloaded")))

    def test_tour_removal_validation_and_symlink_guard(self):
        tour = add_disk_tour(self.dir, "Safe")
        other = os.path.join(self.dir, "Photos")
        os.makedirs(other)
        for confirm in ("", "delete tour", "DELETE  TOUR"):
            response = self.request(
                "/api/tour/remove",
                {"name": "Safe", "action": "delete", "confirm": confirm}
            )
            self.assertEqual((response.response[1], response.response[0]["code"]), (400, "confirm_required"))
            self.assertTrue(os.path.isdir(tour))
        response = self.request(
            "/api/tour/remove",
            {"name": "Photos", "action": "delete", "confirm": "DELETE TOUR"}
        )
        self.assertEqual((response.response[1], response.response[0]["code"]), (409, "not_a_tour"))
        self.assertTrue(os.path.isdir(other))

        for name in ("", "..", "a/b", os.path.abspath("outside")):
            response = self.request(
                "/api/tour/remove",
                {"name": name, "action": "delete", "confirm": "DELETE TOUR"}
            )
            self.assertEqual(response.response[1], 400, name)
        self.assertTrue(os.path.isdir(tour))

        link = os.path.join(self.dir, "Linked")
        try:
            os.symlink(tour, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("directory symlinks unavailable")
        response = self.request(
            "/api/tour/remove",
            {"name": "Linked", "action": "delete", "confirm": "DELETE TOUR"}
        )
        self.assertEqual((response.response[1], response.response[0]["code"]), (409, "not_a_tour"))
        self.assertTrue(os.path.isdir(tour))

    def test_offload_requires_catalog_save_and_verification(self):
        tour = add_disk_tour(self.dir, "Offload")
        with patch.object(cc, "save_catalog", side_effect=OSError("read-only")):
            response = self.request(
                "/api/tour/remove",
                {"name": "Offload", "action": "offload", "confirm": "DELETE TOUR"}
            )
        self.assertEqual((response.response[1], response.response[0]["code"]), (500, "offload_failed"))
        self.assertTrue(os.path.isdir(tour))
        self.assertFalse(os.path.exists(cc.catalog_path(self.dir)))

    def test_offload_success_is_cataloged_as_offloaded(self):
        tour = add_disk_tour(self.dir, "Offload", info={"place_name": "Offloaded place"})
        response = self.request(
            "/api/tour/remove",
            {
                "name": "Offload",
                "action": "offload",
                "confirm": "DELETE TOUR",
                "backup_note": "external disk"
            }
        )
        self.assertEqual(
            (response.response[1], response.response[0]["action"], response.response[0]["stage"]),
            (200, "offload", "done")
        )
        self.assertFalse(os.path.exists(tour))
        catalog, _ = cc.load_catalog(self.dir)
        saved = cc.find_entry(catalog, "Offload")
        self.assertIsNotNone(saved["offloaded_at"])
        self.assertEqual(saved["backup_note"], "external disk")
        listing = self.request("/api/tours", method="GET").response[0]
        self.assertEqual(listing["offloaded"][0]["key"], "Offload")
        removed = self.request(
            "/api/catalog/remove",
            {"key": "Offload", "confirm": "DELETE TOUR"}
        )
        self.assertEqual(removed.response, ({"ok": True}, 200))

    def test_delete_uses_catalog_first_and_respects_job_lock(self):
        tour = add_disk_tour(self.dir, "Delete")
        response = self.request(
            "/api/tour/remove",
            {"name": "Delete", "action": "delete", "confirm": "DELETE TOUR"}
        )
        self.assertEqual(
            (response.response[1], response.response[0]["stage"]),
            (200, "done")
        )
        self.assertFalse(os.path.exists(tour))
        catalog, _ = cc.load_catalog(self.dir)
        self.assertIsNone(cc.find_entry(catalog, "Delete"))

        active_tour = add_disk_tour(self.dir, "Active")
        with patch.dict(server.jobs.job_status, {"active": True}):
            active = self.request(
                "/api/tour/remove",
                {"name": "Active", "action": "delete", "confirm": "DELETE TOUR"}
            )
        self.assertEqual((active.response[1], active.response[0]["code"]), (409, "job_active"))
        self.assertTrue(os.path.isdir(active_tour))

        retired = self.request("/api/delete", {"name": "Active"})
        self.assertEqual(
            retired.response,
            ({"ok": False, "error": "Use /api/tour/remove.", "code": "gone"}, 410)
        )

    def test_catalog_remove_requires_offloaded_entry_and_confirm(self):
        catalog = cc.empty_catalog()
        catalog["entries"].append(entry("OnDisk"))
        catalog["entries"].append(entry("Offloaded"))
        cc.save_catalog(self.dir, catalog)
        add_disk_tour(self.dir, "OnDisk")
        response = self.request(
            "/api/catalog/remove",
            {"key": "OnDisk", "confirm": "DELETE TOUR"}
        )
        self.assertEqual((response.response[1], response.response[0]["code"]), (409, "on_disk"))
        missing = self.request(
            "/api/catalog/remove",
            {"key": "Missing", "confirm": "DELETE TOUR"}
        )
        self.assertEqual((missing.response[1], missing.response[0]["code"]), (404, "not_in_catalog"))
        incorrect = self.request(
            "/api/catalog/remove",
            {"key": "Offloaded", "confirm": "delete tour"}
        )
        self.assertEqual((incorrect.response[1], incorrect.response[0]["code"]), (400, "confirm_required"))
        correct = self.request(
            "/api/catalog/remove",
            {"key": "Offloaded", "confirm": "DELETE TOUR"}
        )
        self.assertEqual(correct.response, ({"ok": True}, 200))

    def test_startup_sweep_removes_deleting_leftovers(self):
        leftover = make_tour(self.dir, ".deleting-abc")
        with patch.object(server, "TOURS_DIR", self.dir):
            server.sweep_deleting_startup()
        self.assertFalse(os.path.exists(leftover))

    def test_rename_refresh_keeps_catalog_user_fields(self):
        add_disk_tour(self.dir, "Before", info={"place_name": "Before"})
        self.assertTrue(server.catalog_refresh("Before"))
        catalog, _ = cc.load_catalog(self.dir)
        before = cc.find_entry(catalog, "Before")
        first_cataloged = before["first_cataloged_at"]
        self.request(
            "/api/catalog/note",
            {"key": "Before", "backup_note": "keep me"}
        )
        renamed = self.request(
            "/api/rename",
            {"old_name": "Before", "new_name": "After"}
        )
        self.assertEqual(renamed.response, ({"ok": True}, 200))
        catalog, _ = cc.load_catalog(self.dir)
        after = cc.find_entry(catalog, "After")
        self.assertIsNone(cc.find_entry(catalog, "Before"))
        self.assertEqual(after["backup_note"], "keep me")
        self.assertEqual(after["first_cataloged_at"], first_cataloged)

    def test_rename_historical_tour_synchronizes_folder_sidecar_and_catalog(self):
        old_name = "Old_Route__2022"
        new_name = "Bhanga_Bazar_to_Bari__2022"
        old_path = add_disk_tour(
            self.dir, old_name,
            info={"capture_year": 2022, "place_name": "Old Route"}
        )
        self.assertTrue(server.catalog_refresh(old_name))
        data_path = os.path.join(old_path, "tour_data.json")
        with open(data_path, "rb") as file:
            original_data = file.read()

        renamed = self.request(
            "/api/rename",
            {"old_name": old_name, "new_name": "Bhanga Bazar to Bari — 2022"}
        )

        self.assertEqual(renamed.response, ({"ok": True}, 200))
        new_path = os.path.join(self.dir, new_name)
        self.assertTrue(os.path.isdir(new_path))
        self.assertFalse(os.path.exists(old_path))
        with open(os.path.join(new_path, "tour_info.json"), encoding="utf-8") as file:
            self.assertEqual(json.load(file)["place_name"], "Bhanga Bazar to Bari")
        with open(os.path.join(new_path, "tour_data.json"), "rb") as file:
            self.assertEqual(file.read(), original_data)
        catalog, status = cc.load_catalog(self.dir)
        self.assertEqual(status, "ok")
        self.assertIsNone(cc.find_entry(catalog, old_name))
        self.assertEqual(
            cc.find_entry(catalog, new_name)["place_name"], "Bhanga Bazar to Bari"
        )

    def test_rename_current_tour_synchronizes_folder_sidecar_and_catalog(self):
        old_name = "Old_Current"
        new_name = "Bhanga_Bazar_to_Bari"
        old_path = add_disk_tour(
            self.dir, old_name,
            info={"capture_year": None, "place_name": "Old Current"}
        )
        self.assertTrue(server.catalog_refresh(old_name))
        data_path = os.path.join(old_path, "tour_data.json")
        with open(data_path, "rb") as file:
            original_data = file.read()

        renamed = self.request(
            "/api/rename",
            {"old_name": old_name, "new_name": "Bhanga Bazar to Bari"}
        )

        self.assertEqual(renamed.response, ({"ok": True}, 200))
        new_path = os.path.join(self.dir, new_name)
        self.assertTrue(os.path.isdir(new_path))
        self.assertFalse(os.path.exists(old_path))
        with open(os.path.join(new_path, "tour_info.json"), encoding="utf-8") as file:
            self.assertEqual(json.load(file)["place_name"], "Bhanga Bazar to Bari")
        with open(os.path.join(new_path, "tour_data.json"), "rb") as file:
            self.assertEqual(file.read(), original_data)
        catalog, status = cc.load_catalog(self.dir)
        self.assertEqual(status, "ok")
        self.assertIsNone(cc.find_entry(catalog, old_name))
        self.assertEqual(
            cc.find_entry(catalog, new_name)["place_name"], "Bhanga Bazar to Bari"
        )

    def test_trim_and_extend_refresh_image_count_and_size(self):
        first_entry = {
            "id": "p1",
            "file": "pano_001.jpg",
            "lat": 23.1,
            "lon": 90.2,
            "heading": 0.0
        }
        second_entry = {
            "id": "p2",
            "file": "pano_002.jpg",
            "lat": 23.2,
            "lon": 90.2,
            "heading": 0.0
        }
        tour = add_disk_tour(self.dir, "Current", [first_entry, second_entry])
        self.assertTrue(server.catalog_refresh("Current"))
        trimmed = self.request(
            "/api/trim",
            {"name": "Current", "side": "first"}
        )
        self.assertEqual(trimmed.response[1], 200)
        catalog, _ = cc.load_catalog(self.dir)
        current = cc.find_entry(catalog, "Current")
        self.assertEqual(current["image_count"], 1)
        self.assertEqual(current["size_bytes"], server.tour_folder_size_bytes(tour))

        with open(os.path.join(tour, "tour_data.json"), encoding="utf-8") as file:
            current_data = json.load(file)
        current_data[0]["lat"] = 23.3
        with open(os.path.join(tour, "tour_data.json"), "w", encoding="utf-8") as file:
            json.dump(current_data, file)
        with open(os.path.join(tour, "pano_003.jpg"), "wb") as file:
            file.write(b"extended image")

        def fake_trace(*args, **kwargs):
            kwargs["report"].update(stop="limit", end_pano_found=True)
            return [type("Panorama", (), {"id": "p3"})()]

        def fake_start_job(kind, name, work):
            work(server.jobs.idle_status(), threading.Event())
            return True

        def fake_background(status, cancel, name, path, panos, existing_data=None, prepend=False):
            new_data = list(existing_data)
            new_data.append({
                "id": "p3",
                "file": "pano_003.jpg",
                "lat": 23.3,
                "lon": 90.2,
                "heading": 0.0
            })
            with open(os.path.join(path, "tour_data.json"), "w", encoding="utf-8") as file:
                json.dump(new_data, file)

        with patch.object(server, "trace_road_panos", side_effect=fake_trace), \
                patch.object(server, "trace_failure_message", return_value=None), \
                patch.object(server.jobs, "start_job", side_effect=fake_start_job), \
                patch.object(server, "background_download_worker", side_effect=fake_background):
            extended = self.request("/api/extend", {"name": "Current", "extra": 1})
        self.assertEqual(extended.response, ({"ok": True}, 200))
        catalog, _ = cc.load_catalog(self.dir)
        current = cc.find_entry(catalog, "Current")
        self.assertEqual(current["image_count"], 2)
        self.assertEqual(current["size_bytes"], server.tour_folder_size_bytes(tour))

    def test_catalog_save_failure_rolls_back_rename(self):
        tour = add_disk_tour(self.dir, "ReadOnlyCatalog")
        with patch.object(server.jobs, "job_status", server.jobs.idle_status()), \
                patch.object(cc, "save_catalog", side_effect=OSError("read-only")):
            response = self.request(
                "/api/rename",
                {"old_name": "ReadOnlyCatalog", "new_name": "Renamed"}
            )
        self.assertEqual(response.response[1], 500)
        self.assertTrue(os.path.isdir(tour))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "Renamed")))

    def test_typed_removal_uses_safe_endpoints(self):
        with open(
            os.path.join(server.BASE_DIR, "studio", "studio.js"),
            encoding="utf-8"
        ) as file:
            source = file.read()
        self.assertIn("async function requestRemoval(t)", source)
        self.assertIn("askTypedConfirm({", source)
        self.assertIn("phrase: 'DELETE TOUR'", source)
        self.assertIn("fetch(endpoint", source)
        self.assertIn("const endpoint = isOffloaded ? '/api/catalog/remove' : '/api/tour/remove';", source)
        self.assertNotIn("async function deleteTour(", source)
        self.assertNotIn("fetch('/api/delete'", source)
