"""Card H1/H2. Turn a traced route into a per-year availability report. Downloads no images."""
from collections import defaultdict

from helpers import date_fields
from match_core import match_year, meters

BYTES_PER_PIXEL = 0.30   # PLACEHOLDER for JPEG quality 95 - replace with the value measured in card P0


def collect_candidates(route_panos):
    """route_panos: full panoramas along the route (from the tracer). Dedupes by ID."""
    pool, third_party, pool_positions = {}, set(), []
    for pano in route_panos:
        index = len(pool_positions)
        pool_positions.append(pano.id)
        for p in [pano] + list(pano.historical or []):
            if getattr(p, "is_third_party", False):
                third_party.add(p.id)
                continue
            c = pool.setdefault(p.id, {"id": p.id, "full": None, "lat": p.lat, "lon": p.lon,
                                      "seen_at": [], **date_fields(p)})
            c["seen_at"].append(index)
            if p is pano:
                c["full"] = pano
            if c["capture_year"] is None and p.date is not None:
                c.update(date_fields(p))
            if c["lat"] is None:
                c["lat"], c["lon"] = p.lat, p.lon
    return pool, len(third_party)


def verify_candidates(pool, fetch, cancel=None, progress=None):
    """fetch(pano_id) -> full panorama or None. One failure never stops the others."""
    failures = []
    for number, c in enumerate(pool.values(), 1):
        if cancel is not None and cancel.is_set():
            break
        if progress:
            progress(number, len(pool))
        full = c.pop("full", None)
        try:
            full = full or fetch(c["id"])
        except Exception as e:
            c["state"] = "lookup_failed"
            failures.append({"id": c["id"], "route_indices": c["seen_at"], "error": str(e)})
            continue
        if full is None:
            c["state"] = "unavailable"
        elif not full.image_sizes or full.lat is None:
            c["state"] = "no_metadata"
        else:
            c.update(state="ok", lat=full.lat, lon=full.lon,
                     sizes=[(s.x, s.y) for s in full.image_sizes])
            if full.date is not None:
                c.update(date_fields(full))
    return failures


def build_years(route, pool, zoom, stop_reason, bytes_per_pixel=BYTES_PER_PIXEL):
    """route: [{"lat","lon"}]. Returns (years, undated_ids)."""
    by_year, undated = defaultdict(list), []
    for c in pool.values():
        if c.get("state") != "ok":
            continue
        if c["capture_year"] is None:
            undated.append(c["id"])
            continue
        by_year[c["capture_year"]].append(
            {"id": c["id"], "lat": c["lat"], "lon": c["lon"], "month": c["capture_month"]})

    segments = [meters(a["lat"], a["lon"], b["lat"], b["lon"]) for a, b in zip(route, route[1:])]
    length = sum(segments)
    years = []
    for year in sorted(by_year):
        r = match_year(route, by_year[year])
        covered = {s["route_index"] for s in r["sequence"]}
        pixels = 0
        for s in r["sequence"]:
            sizes = pool[s["id"]]["sizes"]
            w, h = sizes[max(0, min(zoom, len(sizes) - 1))]
            pixels += w * h
        covered_m = sum(d for i, d in enumerate(segments) if i in covered and i + 1 in covered)
        years.append(dict(
            r, year=year,
            months=sorted({s["month"] for s in r["sequence"] if s["month"]}),
            precision=sorted({pool[s["id"]]["capture_date_precision"] for s in r["sequence"]}),
            percent_by_count=len(covered) * 100 // len(route),          # floor: never rounds up to 100
            percent_by_distance=int(covered_m * 100 // length) if length else None,
            largest_gap_m=max((g["meters"] for g in r["large_gaps"]), default=0),
            est_mb=round(pixels * bytes_per_pixel / 1e6, 1),
            status=r["status"] if stop_reason == "reached" else "scan_incomplete"))
    return years, undated
