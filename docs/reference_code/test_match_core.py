import random, unittest
from match_core import match_year

M = 1 / 111320.0                      # about one metre of latitude
route = [{"lat": 23 + i * 10 * M, "lon": 90.0} for i in range(6)]
cap = lambda cid, metres, month=1: {"id": cid, "lat": 23 + metres * M, "lon": 90.0, "month": month}

class MatchTests(unittest.TestCase):
    def test_complete_and_ordered_even_if_shuffled(self):
        caps = [cap(f"c{i}", i * 10 + 2) for i in range(6)]
        random.Random(1).shuffle(caps)
        r = match_year(route, caps)
        self.assertEqual([c["id"] for c in r["sequence"]], [f"c{i}" for i in range(6)])
        self.assertEqual(r["status"], "complete")

    def test_gap_is_reported_not_filled(self):
        r = match_year(route, [cap("a", 0), cap("b", 50)])
        self.assertEqual(r["missing_route_indices"], [1, 2, 3, 4])
        self.assertEqual(r["status"], "partial")
        self.assertEqual(len(r["large_gaps"]), 1)

    def test_duplicates_do_not_inflate_count(self):
        r = match_year(route[:1], [cap("a", 0), cap("b", 1), cap("c", 2)])
        self.assertEqual((r["positions_covered"], r["alternates"]), (1, ["b", "c"]))

    def test_offset_captures_do_not_create_false_gaps(self):
        r = match_year(route, [cap(f"c{i}", i * 10 + 6) for i in range(6)])
        self.assertEqual(r["positions_covered"], 6)

    def test_one_capture_used_once(self):
        r = match_year(route, [cap("a", 5)])
        self.assertEqual(r["positions_covered"], 1)

    def test_prefers_the_main_month(self):
        caps = [cap(f"main{i}", i * 10 + 3, 2) for i in range(6)] + [cap("stray", 20, 11)]
        r = match_year(route, caps)
        self.assertNotIn("stray", [c["id"] for c in r["sequence"]])

    def test_far_missing_coords_and_empty(self):
        far = {"id": "far", "lat": 23.5, "lon": 90.0, "month": 1}
        none = {"id": "none", "lat": None, "lon": None, "month": 1}
        r = match_year(route, [far, none])
        self.assertEqual((r["status"], r["unmatched"]), ("not_found", ["far"]))

if __name__ == "__main__":
    unittest.main()
