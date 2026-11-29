import json, os, pathlib, tempfile, types, unittest
from urllib.parse import quote

import numpy as np
import pyexiv2
from PIL import Image
from streetlevel import streetview
from streetlevel.dataclasses import Link, Size
from streetlevel.exif import OutputMetadata, save_with_metadata
from streetlevel.streetview import StreetViewPanorama as P
from streetlevel.streetview.panorama import CaptureDate

import helpers as h
from view_copy import make_view_copy


class Helpers(unittest.TestCase):
    def test_tour_path_guard(self):
        root = tempfile.mkdtemp()
        for good in ("Road__2022", "My Road", "ভাঙ্গা_রোড"):
            self.assertEqual(os.path.dirname(h.safe_tour_path(root, good)), os.path.realpath(root))
        for bad in ("", ".", "..", "a/b", "/etc"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                h.safe_tour_path(root, bad)

    def test_request_check(self):
        self.assertTrue(h.request_allowed({"Host": "localhost:8080"}, 8080))
        for headers in ({"Host": "localhost:8080", "Origin": "https://example.com"},
                        {"Host": "example.com:8080"}):
            self.assertFalse(h.request_allowed(headers, 8080))

    def test_url_paths(self):
        tours, studio = tempfile.mkdtemp(), tempfile.mkdtemp()
        name = "ভাঙ্গা রোড__2022"
        got = h.resolve_request_path(f"/tours/{quote(name, safe='')}/tour_data.json", tours, studio)
        self.assertEqual(got, os.path.join(os.path.realpath(tours), name, "tour_data.json"))
        for bad in ("/tours/../x", "/tours/%2e%2e/%2e%2e/etc/passwd", "/%2e%2e/server.py"):
            self.assertTrue(h.resolve_request_path(bad, tours, studio).endswith("__not_found__"), bad)
        self.assertTrue(h.resolve_request_path("/", tours, studio).endswith("index.html"))

    def test_timeout_session(self):
        seen = {}
        class Probe(h.TimeoutSession):
            def send(self, request, **kwargs):
                seen[request.method] = kwargs["timeout"]
                raise RuntimeError("stop")
        for call in (lambda s: streetview.find_panorama_by_id("A" * 22, session=s),
                     lambda s: streetview.find_panorama(1.0, 2.0, session=s)):
            with self.assertRaises(RuntimeError):
                call(Probe())
        self.assertEqual(set(seen.values()), {20})

    def test_records(self):
        self.assertIsNone(h.date_fields(P("x", 1.0, 2.0))["capture_year"])
        self.assertEqual(h.date_fields(P("x", 1.0, 2.0, date=CaptureDate(2022, 3)))["capture_date"], "2022-03")
        p = P("a", 23.0, 90.0, heading=1.0, pitch=0.01, roll=0.02, date=CaptureDate(2022, 3),
              image_sizes=[Size(512, 256), Size(1024, 512)], links=[Link(P("b", 23.0, 90.0), 0.5)],
              historical=[P("c", 23.0, 90.0)])
        record = h.pano_record(p, 5)
        self.assertEqual((record["width"], record["zoom_used"]), (1024, 1))
        d = tempfile.mkdtemp()
        h.write_json_atomic(os.path.join(d, "a.json"), record)
        self.assertEqual(json.loads(pathlib.Path(d, "a.json").read_text(encoding="utf-8"))["id"], "a")
        h.save_depth(types.SimpleNamespace(data=np.ones((256, 512))), os.path.join(d, "a.depth.npz"))
        with np.load(os.path.join(d, "a.depth.npz")) as z:
            self.assertEqual(z["depth"].shape, (256, 512))
        self.assertEqual(sorted(os.listdir(d)), ["a.depth.npz", "a.json"])

    def test_view_copy_keeps_tilt_metadata(self):
        d = tempfile.mkdtemp()
        master, view = os.path.join(d, "pano_001.jpg"), os.path.join(d, "view", "pano_001.jpg")
        meta = OutputMetadata(width=1024, height=512, panoid="a", lat=23.0, lon=90.0, creator="x",
                              is_equirectangular=True, date="2022-03", pitch=0.03, roll=0.02)
        save_with_metadata(Image.new("RGB", (1024, 512)), master, {}, meta)
        self.assertTrue(make_view_copy(master, view, width=512))
        self.assertEqual(Image.open(view).size, (512, 256))
        with pyexiv2.ImageData(pathlib.Path(view).read_bytes()) as x:
            xmp = x.read_xmp()
        self.assertIn("Xmp.GPano.PosePitchDegrees", xmp)
        self.assertEqual(xmp["Xmp.GPano.FullPanoWidthPixels"], "512")
        self.assertFalse(make_view_copy(master, view, width=2048))


if __name__ == "__main__":
    unittest.main()
