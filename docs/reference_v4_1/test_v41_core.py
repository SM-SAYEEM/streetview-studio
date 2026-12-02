import http.server, io, json, os, shutil, stat, sys, tempfile, threading, unittest

import catalog_core as cc
import instance_probe
import place_update as pu
import request_utils as ru
import tour_removal as tr
import ui_bridge
import version_info as vi


def tmp():
    d = tempfile.mkdtemp()
    return d


def make_tour(root, name, files=("tour_data.json",)):
    path = os.path.join(root, name)
    os.makedirs(path)
    for f in files:
        open(os.path.join(path, f), "w").write("[]" if f.endswith("data.json") else "{}")
    open(os.path.join(path, "pano_001.jpg"), "wb").write(b"x" * 10)
    return path


def entry(key, **kw):
    base = {"key": key, "place_name": "Village Road", "capture_year": 2022, "kind": "year", "image_count": 3}
    base.update(kw)
    return cc.clean_entry(base)


class Versions(unittest.TestCase):
    def test_created_version_is_never_overwritten(self):
        info = {"created_with_version": "4.0.0", "schema_version": 1}
        vi.stamp_info(info, creating=True)
        self.assertEqual((info["created_with_version"], info["last_modified_with_version"]), ("4.0.0", vi.APP_VERSION))

    def test_new_tour_gets_created_version_only(self):
        info = vi.stamp_info({}, modifying=False, creating=True)
        self.assertEqual(sorted(info), ["created_with_version", "schema_version"])
        self.assertEqual(info["created_with_version"], vi.APP_VERSION)

    def test_old_or_legacy_tour_never_gets_a_made_up_created_version(self):
        for start in ({}, {"schema_version": 1, "capture_year": 2019}):
            info = vi.stamp_info(dict(start))                       # a modification, not a creation
            self.assertNotIn("created_with_version", info)
            self.assertEqual(info["last_modified_with_version"], vi.APP_VERSION)

    def test_legacy_stamp_has_no_state_or_year(self):
        info = vi.stamp_info({})
        self.assertEqual(sorted(info), ["last_modified_with_version", "schema_version"])
        self.assertNotIn("capture_year", info); self.assertNotIn("state", info)

    def test_newer_schema_is_not_downgraded(self):
        self.assertEqual(vi.stamp_info({"schema_version": 7})["schema_version"], 7)

    def test_bool_schema_is_replaced(self):
        self.assertEqual(vi.stamp_info({"schema_version": True})["schema_version"], 1)

    def test_streetlevel_version_falls_back(self):
        self.assertTrue(vi.streetlevel_version())


class Body(unittest.TestCase):
    def parse(self, raw, length=None, limit=100):
        h = {"Content-Length": str(len(raw) if length is None else length)}
        return ru.read_json_body(h, io.BytesIO(raw), limit)

    def test_cases(self):
        self.assertEqual(self.parse(b'{"a":1}')[0], {"a": 1})
        for raw, code in ((b"{bad", 400), (b"[1]", 400), (b"\xff\xfe", 400), (b'{"a":"' + b"x" * 200 + b'"}', 413)):
            self.assertEqual(self.parse(raw)[1][1], code, raw)
        self.assertEqual(ru.read_json_body({"Content-Length": "abc"}, io.BytesIO(b""))[1][1], 400)
        self.assertEqual(ru.read_json_body({}, io.BytesIO(b""))[0], {})

    def test_text_field(self):
        self.assertEqual(ru.text_field({"n": " a "}, "n")[0], "a")
        self.assertIsNotNone(ru.text_field({"n": 5}, "n")[1])
        self.assertIsNotNone(ru.text_field({"n": "  "}, "n")[1])
        self.assertEqual(ru.text_field({}, "n", required=False), ("", None))


class Catalog(unittest.TestCase):
    def setUp(self):
        self.dir = tmp()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_missing_then_roundtrip_with_backup(self):
        cat, status = cc.load_catalog(self.dir)
        self.assertEqual((status, cat["entries"]), ("missing", []))
        cat["entries"].append(entry("A__2022"))
        cc.save_catalog(self.dir, cat)
        cat["entries"].append(entry("B__2024"))
        cc.save_catalog(self.dir, cat)
        loaded, status = cc.load_catalog(self.dir)
        self.assertEqual((status, [e["key"] for e in loaded["entries"]]), ("ok", ["A__2022", "B__2024"]))
        backup = json.load(open(cc.catalog_path(self.dir) + ".bak"))
        self.assertEqual([e["key"] for e in backup["entries"]], ["A__2022"])

    def test_damaged_file_is_detected_and_never_overwritten_by_load(self):
        path = cc.catalog_path(self.dir)
        open(path, "w").write("{not json")
        cat, status = cc.load_catalog(self.dir)
        self.assertEqual(status, "damaged")
        self.assertEqual(open(path).read(), "{not json")           # untouched
        name = cc.move_damaged_aside(self.dir)
        self.assertTrue(os.path.exists(os.path.join(self.dir, name)) and not os.path.exists(path))

    def test_damaged_file_does_not_become_the_backup(self):
        cat = cc.empty_catalog(); cat["entries"].append(entry("A__2022")); cc.save_catalog(self.dir, cat)
        cc.save_catalog(self.dir, cat)                               # .bak = good copy
        open(cc.catalog_path(self.dir), "w").write("{broken")
        cc.save_catalog(self.dir, cat)
        self.assertEqual(len(json.load(open(cc.catalog_path(self.dir) + ".bak"))["entries"]), 1)

    def test_keys_and_hostile_fields(self):
        for bad in ("", ".", "..", "../x", "a/b", "a\\b", ".deleting-1", "x" * 201, None, 5, "a\x00b", "a:b"):
            self.assertIsNone(cc.clean_entry({"key": bad}), repr(bad))
        e = cc.clean_entry({"key": "ok", "capture_year": "2022", "image_count": -3, "start": {"lat": 99, "lon": 0},
                            "links": {"start": "x" * 5000, "via": "no"}, "note": "<img onerror=1>", "unknown": 1})
        self.assertIsNone(e["capture_year"]); self.assertIsNone(e["image_count"]); self.assertIsNone(e["start"])
        self.assertEqual(len(e["links"]["start"]), 2000); self.assertEqual(e["links"]["via"], [])
        self.assertNotIn("unknown", e); self.assertEqual(e["note"], "<img onerror=1>")   # text kept; UI must use textContent

    def test_proto_key_is_just_text(self):
        doc = {"catalog_version": 1, "entries": [{"key": "__proto__"}, {"key": "constructor"}]}
        cat, rep = cc.clean_document(doc)
        self.assertEqual(rep["accepted"], 2)

    def test_document_rules(self):
        for doc in ([], {"entries": []}, {"catalog_version": 2, "entries": []}, {"catalog_version": 1, "entries": "x"},
                    {"catalog_version": 1, "entries": [{"key": "a"}] * (cc.MAX_ENTRIES + 1)}):
            with self.assertRaises(ValueError):
                cc.clean_document(doc)
        cat, rep = cc.clean_document({"catalog_version": 1, "entries": [{"key": "A"}, {"key": "a"}, {"key": ""}]})
        self.assertEqual(rep["accepted"], 2 if os.name == "posix" else 1)   # 'A' and 'a' differ only on POSIX

    def test_import_size_and_bad_json(self):
        with self.assertRaises(ValueError):
            cc.parse_import_bytes(b"x" * (cc.MAX_IMPORT_BYTES + 1))
        with self.assertRaises(ValueError):
            cc.parse_import_bytes(b"\xff")

    def test_unicode_keys(self):
        import unicodedata
        nfd = unicodedata.normalize("NFD", "ভাঙ্গা_রোড__2022"); nfc = unicodedata.normalize("NFC", nfd)
        self.assertEqual(cc.catalog_key(nfd), cc.catalog_key(nfc))
        self.assertTrue(cc.valid_key(nfc))

    def test_merge_local_wins_and_adds_missing(self):
        local = cc.empty_catalog(); local["entries"] = [entry("A__2022", backup_note="mine")]
        imp = cc.empty_catalog(); imp["entries"] = [entry("A__2022", backup_note="theirs"), entry("B__2024")]
        merged, rep = cc.merge_import(local, imp)
        self.assertEqual(rep, {"added": 1, "kept_local": 1})
        self.assertEqual(cc.find_entry(merged, "A__2022")["backup_note"], "mine")
        self.assertEqual(len(local["entries"]), 1)                    # input not mutated

    def test_sync_keeps_user_fields_and_restore_clears_offload(self):
        cat = cc.empty_catalog()
        first = entry("A__2022", created_with_version="4.0.0", first_cataloged_at="t0", last_seen_on_disk_at="t0")
        self.assertTrue(cc.upsert_seen_on_disk(cat, first))
        cc.mark_offloaded(cat, "A__2022", "Google Drive/Archive", now="t1")
        fresh = entry("A__2022", image_count=5, created_with_version="9.9", first_cataloged_at="t5", last_seen_on_disk_at="t5")
        self.assertTrue(cc.upsert_seen_on_disk(cat, fresh))
        e = cc.find_entry(cat, "A__2022")
        self.assertEqual((e["backup_note"], e["created_with_version"], e["first_cataloged_at"], e["image_count"]),
                         ("Google Drive/Archive", "4.0.0", "t0", 5))
        self.assertEqual((e["offloaded_at"], e["restored_at"]), (None, "t5"))
        again = entry("A__2022", image_count=5, last_seen_on_disk_at="t9")
        self.assertFalse(cc.upsert_seen_on_disk(cat, again))          # only the timestamp moved: no rewrite needed

    def test_split_library_remove_rename(self):
        cat = cc.empty_catalog(); cat["entries"] = [entry("A__2022"), entry("B__2024")]
        self.assertEqual([e["key"] for e in cc.split_library(cat, ["A__2022"])], ["B__2024"])
        self.assertTrue(cc.rename_entry(cat, "A__2022", "C__2022"))
        self.assertFalse(cc.rename_entry(cat, "B__2024", "C__2022"))  # target exists
        self.assertTrue(cc.remove_entry(cat, "B__2024")); self.assertFalse(cc.remove_entry(cat, "B__2024"))

    def test_entry_from_tour_and_route_sample(self):
        route = [{"route_index": i, "lat": 23 + i * 1e-4, "lon": 90.0} for i in range(100)]
        info = {"place_name": "Village Road", "capture_year": 2022, "note": "n", "route": route, "state": "complete",
                "start": {"lat": 23, "lon": 90, "link": "S"}, "end": {"lat": 23.01, "lon": 90, "link": "E"},
                "via": [{"lat": 23.005, "lon": 90, "link": "V"}]}
        data = [{"id": f"p{i}"} for i in range(100)]
        e = cc.entry_from_tour("Village_Road__2022", info, data, 1234, 2022, "Village Road", now="t")
        self.assertEqual((e["kind"], e["image_count"], len(e["route_sample"]), e["links"]),
                         ("year", 100, 24, {"start": "S", "end": "E", "via": ["V"]}))
        self.assertEqual((e["route_sample"][0]["lat"], e["route_sample"][-1]["lat"]), (route[0]["lat"], route[-1]["lat"]))
        legacy = cc.entry_from_tour("Old", {}, [{"id": "a", "lat": 1.0, "lon": 2.0}, {"id": "b", "lat": 1.1, "lon": 2.0}], 5, None, "Old", now="t")
        self.assertEqual((legacy["kind"], legacy["links"], legacy["start"], legacy["end"]), ("current", None, {"lat": 1.0, "lon": 2.0}, {"lat": 1.1, "lon": 2.0}))
        self.assertLess(len(json.dumps(e)), 3000)                     # 'lightweight'


class Removal(unittest.TestCase):
    def setUp(self):
        self.dir = tmp(); self.addCleanup(shutil.rmtree, self.dir, True)

    def test_confirm(self):
        self.assertTrue(tr.confirm_ok("DELETE TOUR")); self.assertTrue(tr.confirm_ok("  DELETE TOUR "))
        for bad in ("delete tour", "DELETE  TOUR", "DELETE", "", None, 1, ["DELETE TOUR"], "DELETE TOUR!"):
            self.assertFalse(tr.confirm_ok(bad), repr(bad))

    def test_only_recognized_tours(self):
        tour = make_tour(self.dir, "T"); other = os.path.join(self.dir, "Photos"); os.makedirs(other)
        info_only = make_tour(self.dir, "I", files=("tour_info.json",))
        self.assertTrue(tr.is_recognized_tour_folder(tour) and tr.is_recognized_tour_folder(info_only))
        self.assertFalse(tr.is_recognized_tour_folder(other))
        self.assertFalse(tr.is_recognized_tour_folder(os.path.join(self.dir, "missing")))

    def test_remove_ok(self):
        tour = make_tour(self.dir, "T")
        os.makedirs(os.path.join(tour, "view")); open(os.path.join(tour, "view", "a.jpg"), "wb").write(b"1")
        result = tr.two_phase_remove(tour)
        self.assertEqual((result["ok"], result["stage"]), (True, "done"))
        self.assertEqual(os.listdir(self.dir), [])

    def test_rename_failure_changes_nothing(self):
        tour = make_tour(self.dir, "T")
        real = os.rename
        os.rename = lambda *a: (_ for _ in ()).throw(PermissionError("in use"))
        try:
            result = tr.two_phase_remove(tour)
        finally:
            os.rename = real
        self.assertEqual((result["ok"], result["stage"]), (False, "rename"))
        self.assertTrue(os.path.exists(os.path.join(tour, "pano_001.jpg")))

    def test_partial_failure_leaves_hidden_leftover_and_sweep_finishes(self):
        tour = make_tour(self.dir, "T")
        real = tr._rmtree
        tr._rmtree = lambda path: None                              # simulate: nothing could be deleted
        try:
            result = tr.two_phase_remove(tour)
        finally:
            tr._rmtree = real
        self.assertEqual((result["ok"], result["stage"]), (True, "partial"))
        self.assertTrue(result["leftover"].startswith(".deleting-"))
        self.assertFalse(os.path.exists(tour))                       # gone from the library at once
        self.assertEqual(tr.sweep_deleting(self.dir), [])
        self.assertEqual(os.listdir(self.dir), [])

    def test_symlink_target_survives_and_symlinked_tour_is_unrecognized(self):
        outside = tmp(); self.addCleanup(shutil.rmtree, outside, True)
        open(os.path.join(outside, "keep.txt"), "w").write("keep")
        tour = make_tour(self.dir, "T")
        try:
            os.symlink(outside, os.path.join(tour, "link"))
            os.symlink(outside, os.path.join(self.dir, "Linked"))
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        self.assertFalse(tr.is_recognized_tour_folder(os.path.join(self.dir, "Linked")))
        tr.two_phase_remove(tour)
        self.assertTrue(os.path.exists(os.path.join(outside, "keep.txt")))

    @unittest.skipIf(os.name != "posix" or hasattr(os, "geteuid") and os.geteuid() == 0, "needs a non-root POSIX user")
    def test_read_only_files_are_removed(self):
        tour = make_tour(self.dir, "T")
        sub = os.path.join(tour, "view"); os.makedirs(sub)
        f = os.path.join(sub, "a.jpg"); open(f, "wb").write(b"1"); os.chmod(f, stat.S_IREAD); os.chmod(sub, stat.S_IREAD | stat.S_IEXEC)
        self.assertEqual(tr.two_phase_remove(tour)["stage"], "done")


class Place(unittest.TestCase):
    def test_place_key(self):
        self.assertEqual(pu.place_key("Village_Road__2022", {}), pu.place_key("Village_Road__2024", {"place_name": "Village  Road "}))
        self.assertEqual(pu.place_key("x", {"place_name": "ভাঙ্গা রোড"}), pu.place_key("ভাঙ্গা_রোড__2022", {}))

    def test_link_is_parseable(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "..", "v4"))
        import re
        link = pu.synthesize_link(23, 90)
        self.assertEqual(link, "23.0000000, 90.0000000")
        self.assertTrue(re.search(r"(-?\d+\.\d+)\s*,\s*(-?\d+\.\d+)", link))      # same regex family as helpers.extract_coords

    def test_route_similarity(self):
        old = [{"lat": 23 + i * 9e-5, "lon": 90.0} for i in range(50)]
        same = [{"lat": p["lat"] + 2e-5, "lon": p["lon"]} for p in old]            # ~2 m off
        self.assertEqual(pu.route_similarity(old, same)["status"], "same")
        shifted = [{"lat": p["lat"], "lon": p["lon"] + 0.001} for p in old]        # ~100 m off
        r = pu.route_similarity(old, shifted)
        self.assertEqual((r["status"], r["share_within_tolerance"]), ("changed", 0.0))
        self.assertGreater(r["max_deviation_m"], 90)
        half = old[:25] + [{"lat": p["lat"], "lon": p["lon"] + 0.001} for p in old[25:]]
        self.assertEqual(pu.route_similarity(old, half)["status"], "changed")
        self.assertIsNone(pu.route_similarity([], old))

    def test_existing_years(self):
        got = pu.existing_years([{"year": 2024, "folder": "A__2024", "state": "complete"}],
                                [{"year": 2022, "folder": "A__2022"}, {"year": 2024, "folder": "A__2024"}])
        self.assertEqual({y: v["where"] for y, v in got.items()}, {2022: "offloaded", 2024: "on_disk"})


class Probe(unittest.TestCase):
    def test_finds_studio_and_ignores_others(self):
        class Studio(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = json.dumps(instance_probe.ping_payload("4.1.0")).encode() if self.path == "/api/ping" else b"no"
                self.send_response(200); self.end_headers(); self.wfile.write(body)
            def log_message(self, *a): pass
        class Other(Studio):
            def do_GET(self):
                self.send_response(200); self.end_headers(); self.wfile.write(b"<html>some other app</html>")
        servers = []
        for handler in (Other, Studio):
            s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler); servers.append(s)
            threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(lambda: [s.shutdown() for s in servers])
        ports = [s.server_address[1] for s in servers]
        self.assertEqual(instance_probe.find_running_instance(ports), ports[1])
        self.assertIsNone(instance_probe.find_running_instance([ports[0], 1]))


class Bridge(unittest.TestCase):
    def test_runs_on_pump_thread_and_propagates_errors(self):
        scheduled = []
        bridge = ui_bridge.UiBridge(lambda ms, fn: scheduled.append(fn))
        ui_thread = threading.get_ident()
        seen = {}
        def request():
            seen["value"] = bridge.call(lambda: threading.get_ident())
            try:
                bridge.call(lambda: 1 / 0)
            except ZeroDivisionError:
                seen["raised"] = True
        t = threading.Thread(target=request); t.start()
        import time
        deadline = time.time() + 5
        while t.is_alive() and time.time() < deadline:
            bridge.pump(); time.sleep(0.01)
        t.join(1)
        self.assertEqual(seen["value"], ui_thread); self.assertTrue(seen["raised"])

    def test_close_releases_waiters(self):
        bridge = ui_bridge.UiBridge(lambda ms, fn: None); out = {}
        def request():
            try: bridge.call(lambda: 1, timeout=5)
            except RuntimeError as e: out["e"] = str(e)
        t = threading.Thread(target=request); t.start()
        import time; time.sleep(0.2); bridge.close(); t.join(2)
        self.assertIn("closed", out["e"])
        with self.assertRaises(RuntimeError): bridge.call(lambda: 1)


if __name__ == "__main__":
    unittest.main()


class ControlCoreTests(unittest.TestCase):
    def setUp(self):
        import control_core
        self.c = control_core

    def test_modes(self):
        p = self.c.pick_run_mode
        self.assertEqual(p(False, [], {}), "headless")                       # python server.py
        self.assertEqual(p(True, [], {}), "window")                          # frozen exe
        self.assertEqual(p(True, ["--headless"], {}), "headless")            # --headless wins
        self.assertEqual(p(True, [], {"STUDIO_HEADLESS": "1"}), "headless")
        self.assertEqual(p(False, ["--window"], {}), "window")               # explicit desktop window
        self.assertEqual(p(False, ["--window", "--headless"], {}), "headless")
        self.assertEqual(p(False, None, None), "headless")

    def test_texts(self):
        self.assertEqual(self.c.server_url("8081"), "http://localhost:8081")
        text = self.c.status_text(8080, True, True, "D:/Tours")
        self.assertIn("Running", text); self.assertIn("http://localhost:8080", text); self.assertIn("job", text)
        self.assertIsNone(self.c.quit_warning(False))
        self.assertIn("resumed", self.c.quit_warning(True))

    def test_stop_server_from_other_thread(self):
        import threading
        from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
        server = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.assertTrue(self.c.stop_server(server, timeout=5))
        thread.join(2)
        self.assertFalse(thread.is_alive())
