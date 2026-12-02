import os, tempfile, threading, time, unittest
from PIL import Image
from streetlevel.dataclasses import Size
from streetlevel.streetview import StreetViewPanorama as P
import jobs, download_one as d

def wait_idle():
    for _ in range(200):
        if not jobs.job_status["active"]:
            return
        time.sleep(0.01)
    raise AssertionError("job did not finish")

class Jobs(unittest.TestCase):
    def test_only_one_job_and_cancel(self):
        go = threading.Event()
        def work(status, cancel):
            go.wait(2)
        self.assertTrue(jobs.start_job("a", "T", work))
        self.assertFalse(jobs.start_job("b", "T", work))
        jobs.CANCEL.set(); go.set(); wait_idle()
        self.assertIn("Cancelled", jobs.job_status["message"])

    def test_error_is_kept_for_the_ui(self):
        def work(status, cancel):
            raise RuntimeError("boom")
        jobs.start_job("a", "T", work); wait_idle()
        self.assertEqual((jobs.job_status["error"], jobs.job_status["active"]), ("boom", False))

class Download(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "pano_001.jpg")
        self.pano = P("a", 1.0, 2.0, image_sizes=[Size(64, 32), Size(128, 64)])
        self.real = d.streetview.download_panorama
        self.calls = 0
    def tearDown(self):
        d.streetview.download_panorama = self.real
    def fake(self, behaviour):
        def f(pano, path, zoom, pil_args):
            self.calls += 1
            behaviour(path)
        d.streetview.download_panorama = f
    def good(self, path):
        Image.new("RGB", (128, 64)).save(path)

    def test_done_then_skipped(self):
        self.fake(self.good)
        self.assertEqual(d.download_one(self.pano, self.path, 5, wait=0), "done")
        self.assertEqual(d.download_one(self.pano, self.path, 5, wait=0), "skipped")
        self.assertEqual((self.calls, os.listdir(self.dir)), (1, ["pano_001.jpg"]))

    def test_truncated_existing_file_is_replaced(self):
        self.good(self.path)
        raw = open(self.path, "rb").read()
        open(self.path, "wb").write(raw[: len(raw) // 2])
        self.fake(self.good)
        self.assertEqual(d.download_one(self.pano, self.path, 5, wait=0), "done")

    def test_failure_leaves_nothing(self):
        def broken(path):
            open(path, "wb").write(b"half")
        self.fake(broken)
        with self.assertRaises(IOError):
            d.download_one(self.pano, self.path, 5, wait=0)
        self.assertEqual((self.calls, os.listdir(self.dir)), (3, []))

if __name__ == "__main__":
    unittest.main()
