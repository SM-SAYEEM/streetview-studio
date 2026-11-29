"""Card S5. Drop-in replacement for trace_road_panos() in server.py.
Old call sites keep working. Pass report={} to learn WHY the trace stopped."""
import math

from streetlevel import streetview


def trace_road_panos(start_lat, start_lon, end_lat=None, end_lon=None, initial_bearing=None,
                     max_limit=150, skip_ids=None, report=None, session=None, cancel=None):
    # haversine_meters, get_bearing and angle_diff are the existing functions in server.py
    visited = set(skip_ids or ())
    results = []

    def finish(stop, error=None):
        if report is not None:
            report["stop"] = stop
            if error:
                report["lookup_error"] = error
        return results

    def lookup(call, *args):
        try:
            return call(*args, session=session), None
        except Exception as e:
            if report is None:          # old callers keep the old behaviour
                raise
            return None, str(e)

    has_end = end_lat is not None and end_lon is not None
    current, error = lookup(streetview.find_panorama, start_lat, start_lon)
    if error:
        return finish("lookup_failed", error)
    if not current:
        return finish("no_start_pano")
    end_pano = None
    if has_end:
        end_pano, error = lookup(streetview.find_panorama, end_lat, end_lon)
        if error:
            return finish("lookup_failed", error)
    if report is not None:
        report["end_pano_found"] = end_pano is not None

    target_bearing = initial_bearing if initial_bearing is not None else (
        get_bearing(start_lat, start_lon, end_lat, end_lon) if has_end else 0)

    for _ in range(max_limit):
        if cancel is not None and cancel.is_set():
            return finish("cancelled")
        if current.id in visited:
            return finish("loop")
        visited.add(current.id)
        detail, error = lookup(streetview.find_panorama_by_id, current.id)
        if detail is None:
            return finish("lookup_failed", error or "panorama not found")
        results.append(detail)

        if end_pano and detail.id == end_pano.id:
            return finish("reached")
        if has_end and haversine_meters(detail.lat, detail.lon, end_lat, end_lon) < 15:
            if end_pano and end_pano.id not in visited:
                visited.add(end_pano.id)
                end_detail, error = lookup(streetview.find_panorama_by_id, end_pano.id)
                if error:
                    return finish("lookup_failed", error)
                if end_detail:
                    results.append(end_detail)
            return finish("reached")

        desired = get_bearing(detail.lat, detail.lon, end_lat, end_lon) if has_end else target_bearing
        best_link, best_score = None, 999
        for link in detail.links:
            if link.pano.id in visited:
                continue
            link_deg = math.degrees(link.direction) % 360
            momentum = angle_diff(target_bearing, link_deg)
            score = angle_diff(desired, link_deg) * 0.6 + momentum * 0.4
            if momentum < 95 and score < best_score:
                best_link, best_score = link, score

        if best_link is None:
            if any(l.pano.id not in visited for l in detail.links):
                return finish("no_forward_link")          # only sharp turns remain
            older = {p.id for p in results[:-3]}          # heuristic: joined our own path
            return finish("loop" if any(l.pano.id in older for l in detail.links) else "dead_end")
        target_bearing = math.degrees(best_link.direction) % 360
        current = best_link.pano

    return finish("limit")
