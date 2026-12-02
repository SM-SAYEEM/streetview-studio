"""Cards Y2/Y4. Helpers for 'Update / Check New Years'. Standard library only."""
import math
import re
import unicodedata


def place_key(name, info):
    """One definition of 'same place' for the whole app (server computes it, JS only reads it)."""
    label = info.get("place_name") if isinstance(info, dict) else None
    if not isinstance(label, str) or not label.strip():
        label = re.sub(r"__\d{4}$", "", str(name)).replace("_", " ")
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", label)).strip().casefold()


def synthesize_link(lat, lon):
    """A link that extract_coords() accepts, for tours that never stored one."""
    return f"{float(lat):.7f}, {float(lon):.7f}"


def _meters(a_lat, a_lon, b_lat, b_lon):
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b_lon - a_lon) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


def route_similarity(old_points, new_points, tolerance_m=12.0):
    """How much of the SAVED route is still covered by the NEWLY scanned route.
    Points are [{'lat','lon'}]. Returns None when either side is empty."""
    if not old_points or not new_points:
        return None
    nearest = [min(_meters(o["lat"], o["lon"], n["lat"], n["lon"]) for n in new_points) for o in old_points]
    within = sum(1 for d in nearest if d <= tolerance_m)
    share = within / len(old_points)
    return {"share_within_tolerance": round(share, 3), "max_deviation_m": round(max(nearest), 1),
            "old_points": len(old_points), "new_points": len(new_points),
            "status": "same" if share >= 0.9 else "changed"}


def existing_years(on_disk, offloaded):
    """on_disk / offloaded: lists of {'year','folder','state'}. Returns {year: info} for the UI.
    A year that exists anywhere (even only in the catalog) is NOT new."""
    result = {}
    for kind, items in (("offloaded", offloaded), ("on_disk", on_disk)):      # on_disk overrides
        for item in items:
            if isinstance(item.get("year"), int):
                result[item["year"]] = {"folder": item.get("folder"), "where": kind, "state": item.get("state")}
    return result
