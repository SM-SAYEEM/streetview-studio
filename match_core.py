import math
from collections import Counter

MATCH_TOLERANCE_M = 12.0   # capture farther than this from every route position is ignored
MAX_GAP_M = 30.0           # larger spacing between two kept captures counts as a gap

def meters(a_lat, a_lon, b_lat, b_lon):
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    h = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b_lon - a_lon) / 2) ** 2)
    return 2 * 6371000 * math.asin(math.sqrt(h))

def along_route(route, lat, lon):
    """Distance in metres from the route start to the point on the route nearest (lat, lon)."""
    kx = 111320.0 * math.cos(math.radians(route[0]["lat"]))
    xy = [((p["lon"] - route[0]["lon"]) * kx, (p["lat"] - route[0]["lat"]) * 111320.0) for p in route]
    x, y = (lon - route[0]["lon"]) * kx, (lat - route[0]["lat"]) * 111320.0
    if len(xy) == 1:
        return 0.0
    best, walked = None, 0.0
    for n, ((ax, ay), (bx, by)) in enumerate(zip(xy, xy[1:])):
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        t = ((x - ax) * dx + (y - ay) * dy) / (length * length) if length else 0.0
        low = -math.inf if n == 0 else 0.0                  # allow points just before the start
        high = math.inf if n == len(xy) - 2 else 1.0        # and just past the end
        t = max(low, min(high, t))
        off = math.hypot(x - ax - t * dx, y - ay - t * dy)
        if best is None or off < best[0]:
            best = (off, walked + t * length)
        walked += length
    return best[1]

def match_year(route, captures, tolerance=MATCH_TOLERANCE_M, max_gap=MAX_GAP_M):
    """route: [{"lat","lon"}] in travel order. captures: [{"id","lat","lon","month"}] of ONE year.

    Order-preserving matching: first cover as many route positions as possible, then
    minimise distance, with a penalty for months other than the busiest one."""
    usable = {c["id"]: c for c in captures if c["lat"] is not None and c["lon"] is not None}
    dist = {(i, cid): meters(p["lat"], p["lon"], c["lat"], c["lon"])
            for i, p in enumerate(route) for cid, c in usable.items()}
    near = {cid for (i, cid), d in dist.items() if d <= tolerance}
    ordered = sorted(near, key=lambda cid: (along_route(route, usable[cid]["lat"], usable[cid]["lon"]), cid))
    months = Counter(usable[cid]["month"] for cid in ordered)
    main_month = max(months, key=lambda m: (months[m], str(m))) if months else None

    n, m = len(route), len(ordered)
    best = [[(0, 0.0)] * (m + 1) for _ in range(n + 1)]     # (matched count, -cost)
    step = [[None] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            value, how = best[i - 1][j], "skip_position"
            if best[i][j - 1] > value:
                value, how = best[i][j - 1], "skip_capture"
            cid = ordered[j - 1]
            d = dist[(i - 1, cid)]
            if d <= tolerance:
                cost = d + (tolerance if usable[cid]["month"] != main_month else 0.0)
                count, score = best[i - 1][j - 1]
                if (count + 1, score - cost) > value:
                    value, how = (count + 1, score - cost), "match"
            best[i][j], step[i][j] = value, how

    chosen, i, j = {}, n, m
    while i and j:
        if step[i][j] == "match":
            chosen[i - 1] = ordered[j - 1]
            i, j = i - 1, j - 1
        elif step[i][j] == "skip_position":
            i -= 1
        else:
            j -= 1

    sequence = [dict(usable[chosen[i]], route_index=i, match_distance_m=round(dist[(i, chosen[i])], 2))
                for i in sorted(chosen)]
    missing = [i for i in range(n) if i not in chosen]
    jumps = []
    for a, b in zip(sequence, sequence[1:]):
        d = meters(a["lat"], a["lon"], b["lat"], b["lon"])
        if d > max_gap:
            jumps.append({"after_route_index": a["route_index"],
                          "before_route_index": b["route_index"], "meters": round(d, 1)})
    if not sequence:
        status = "not_found"
    elif missing or jumps:
        status = "partial"
    else:
        status = "complete"
    return {"sequence": sequence, "alternates": sorted(near - set(chosen.values())),
            "unmatched": sorted(set(usable) - near), "missing_route_indices": missing,
            "large_gaps": jumps, "positions_covered": len(sequence),
            "positions_total": n, "status": status}
