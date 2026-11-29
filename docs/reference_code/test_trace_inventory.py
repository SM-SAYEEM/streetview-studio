import math, threading, types, unittest

from streetlevel.dataclasses import Size
from streetlevel.streetview.panorama import CaptureDate

import helpers
import inventory
import trace_report
from match_core import meters

# same three helpers as server.py
trace_report.haversine_meters = meters
trace_report.angle_diff = lambda a, b: min(abs(a - b) % 360, 360 - abs(a - b) % 360)


def bearing(lat1, lon1, lat2, lon2):
    d = math.radians(lon2 - lon1)
    y = math.sin(d) * math.cos(math.radians(lat2))
    x = (math.cos(math.radians(lat1)) * math.sin(math.radians(lat2))
         - math.sin(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.cos(d))
    return (math.degrees(math.atan2(y, x)) + 360) % 360


trace_report.get_bearing = bearing
STEP = 0.00009          # about 10 m


def pano(pid, north, east=0.0, date=None, historical=()):
    return types.SimpleNamespace(id=pid, lat=23.0 + north * STEP, lon=90.0 + east * STEP, links=[],
                                 historical=list(historical), image_sizes=[Size(416, 208), Size(832, 416)],
                                 date=date, is_third_party=False)


def link(a, b):
    a.links.append(types.SimpleNamespace(pano=b, direction=math.radians(bearing(a.lat, a.lon, b.lat, b.lon))))


def road(count):
    panos = [pano(f"p{i}", i) for i in range(count)]
    for a, b in zip(panos, panos[1:]):
        link(a, b)
        link(b, a)
    return panos


def run(panos, end=None, **kwargs):
    by_id = {p.id: p for p in panos}

    def find_panorama(lat, lon, session=None):
        near = min(panos, key=lambda p: meters(p.lat, p.lon, lat, lon))
        return near if meters(near.lat, near.lon, lat, lon) <= 50 else None

    trace_report.streetview = types.SimpleNamespace(
        find_panorama=find_panorama,
        find_panorama_by_id=kwargs.pop("by_id", lambda i, session=None: by_id.get(i)))
    report = {}
    end = end or (panos[-1].lat, panos[-1].lon)
    result = trace_report.trace_road_panos(panos[0].lat, panos[0].lon, *end, report=report, **kwargs)
    return [p.id for p in result], report


class Trace(unittest.TestCase):
    def test_reached(self):
        ids, report = run(road(6))
        self.assertEqual((ids[-1], len(ids), report["stop"]), ("p5", 6, "reached"))

    def test_limit(self):
        ids, report = run(road(10), max_limit=4)
        self.assertEqual((len(ids), report["stop"]), (4, "limit"))

    def test_dead_end(self):
        panos = road(5)
        ids, report = run(panos, end=(23.0 + 40 * STEP, 90.0))
        self.assertEqual((report["stop"], report["end_pano_found"]), ("dead_end", False))

    def test_no_start_and_lookup_failure(self):
        panos = road(5)

        def broken(i, session=None):
            if i == "p3":
                raise IOError("timeout")
            return panos[int(i[1:])]

        ids, report = run(panos, by_id=broken)
        self.assertEqual((ids, report["stop"]), (["p0", "p1", "p2"], "lookup_failed"))
        report = {}
        self.assertEqual(trace_report.trace_road_panos(0.0, 0.0, report=report), [])
        self.assertEqual(report["stop"], "no_start_pano")

    def test_loop(self):
        # square block: the last pano links back to the first one
        points = [(0, 0), (1, 0), (2, 0), (2, 1), (2, 2), (1, 2), (0, 2), (0, 1)]
        panos = [pano(f"p{i}", n, e) for i, (n, e) in enumerate(points)]
        for a, b in zip(panos, panos[1:] + panos[:1]):
            link(a, b)
            link(b, a)
        ids, report = run(panos, end=(23.0 + 40 * STEP, 90.0), initial_bearing=0)
        self.assertIn(report["stop"], ("loop", "no_forward_link"))
        self.assertEqual(len(ids), len(set(ids)))

    def test_cancel(self):
        event = threading.Event()
        event.set()
        ids, report = run(road(5), cancel=event)
        self.assertEqual((ids, report["stop"]), ([], "cancelled"))


class Inventory(unittest.TestCase):
    def setUp(self):
        self.route = road(6)
        old = {i: pano(f"o{i}", i, 0.3, CaptureDate(2022, 3)) for i in (0, 1, 2, 4, 5)}
        old[3] = pano("gone", 3, 0.3, CaptureDate(2022, 3))
        undated = pano("u0", 0, 0.1)
        for i, p in enumerate(self.route):
            p.date = CaptureDate(2025, 1)
            p.historical = [old[i]]
        self.route[0].historical.append(undated)
        self.full = {p.id: p for p in list(old.values()) + [undated] if p.id != "gone"}

    def build(self, stop="reached", fetch=None):
        pool, third = inventory.collect_candidates(self.route)
        failures = inventory.verify_candidates(pool, fetch or self.full.get)
        points = [{"lat": p.lat, "lon": p.lon} for p in self.route]
        years, undated = inventory.build_years(points, pool, 5, stop)
        return pool, {y["year"]: y for y in years}, undated, failures

    def test_years_are_isolated_and_gaps_reported(self):
        pool, years, undated, failures = self.build()
        self.assertEqual(sorted(years), [2022, 2025])
        self.assertEqual([s["id"] for s in years[2025]["sequence"]], [f"p{i}" for i in range(6)])
        self.assertEqual(years[2022]["missing_route_indices"], [3])
        self.assertEqual((years[2022]["status"], years[2022]["percent_by_count"]), ("partial", 83))
        self.assertEqual((years[2025]["status"], years[2025]["percent_by_distance"]), ("complete", 100))
        self.assertEqual((undated, failures, pool["gone"]["state"]), (["u0"], [], "unavailable"))
        self.assertEqual(years[2022]["precision"], ["month"])

    def test_one_failure_does_not_abort(self):
        def fetch(i):
            if i == "o1":
                raise IOError("network")
            return self.full.get(i)

        pool, years, _, failures = self.build(fetch=fetch)
        self.assertEqual([(f["id"], f["route_indices"]) for f in failures], [("o1", [1])])
        self.assertEqual(years[2022]["positions_covered"], 4)

    def test_incomplete_scan_is_never_complete(self):
        self.assertEqual(self.build(stop="limit")[1][2025]["status"], "scan_incomplete")


class Dates(unittest.TestCase):
    def test_precision_strings_missing_and_invalid(self):
        def read(value):
            f = helpers.date_fields(types.SimpleNamespace(date=value))
            return f["capture_date"], f["capture_date_precision"]

        self.assertEqual(read(CaptureDate(2022, 3)), ("2022-03", "month"))
        self.assertEqual(read(CaptureDate(2022, 3, 9)), ("2022-03-09", "day"))
        self.assertEqual(read("2022-03"), ("2022-03", "month"))
        for bad in (None, "", "March 2022", "2022-13", CaptureDate(2022, 0), CaptureDate(2022, 2, 30), CaptureDate(1, 1)):
            self.assertEqual(read(bad), (None, "unknown"), bad)


class Coordinates(unittest.TestCase):
    def test_zero_range_and_urls(self):
        self.assertTrue(helpers.valid_point(0.0, 0.0))
        for bad in ((None, 90.0), (91.0, 0.0), (0.0, -181.0)):
            self.assertFalse(helpers.valid_point(*bad))
        self.assertEqual(helpers.extract_coords("https://www.google.com/maps/@23,90,3a,75y"), (23.0, 90.0))
        self.assertEqual(helpers.extract_coords("23.1234, 90.5"), (23.1234, 90.5))
        self.assertEqual(helpers.extract_coords("https://maps.app.goo.gl/abc"), (None, None))


if __name__ == "__main__":
    unittest.main()
