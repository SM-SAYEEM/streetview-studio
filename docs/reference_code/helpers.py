"""Small tested helpers referenced by BUILD_SPEC.md. Copy into server.py (or a module it imports)."""
import datetime
import json
import os
import re
from urllib.parse import unquote, urlparse

import numpy as np
import requests


def safe_tour_path(tours_dir, name):                                      # card S1
    root = os.path.realpath(tours_dir)
    path = os.path.realpath(os.path.join(root, name))
    if os.path.dirname(path) != root:
        raise ValueError("Invalid tour name.")
    return path


def request_allowed(headers, port):                                       # card S1
    hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
    if headers.get("Host") not in hosts:
        return False
    origin = headers.get("Origin")
    return origin is None or origin in {f"http://{h}" for h in hosts}


def resolve_request_path(url_path, tours_dir, studio_dir):                # card S2
    parsed = unquote(urlparse(url_path).path)
    if parsed.startswith("/tours/"):
        root, rel = tours_dir, parsed[len("/tours/"):]
    else:
        root, rel = studio_dir, parsed.lstrip("/") or "index.html"
    root = os.path.realpath(root)
    full = os.path.realpath(os.path.join(root, *rel.split("/")))
    try:
        inside = os.path.commonpath([root, full]) == root
    except ValueError:
        inside = False
    return full if inside else os.path.join(root, "__not_found__")


def valid_point(lat, lon):                                                # card S6
    return lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180


def extract_coords(url_or_text):                                          # card S6
    number = r"(-?\d+(?:\.\d+)?)"
    match = (re.search(rf"@{number},{number}", url_or_text)
             or re.search(r"(-?\d+\.\d+)\s*,\s*(-?\d+\.\d+)", url_or_text))
    return (float(match.group(1)), float(match.group(2))) if match else (None, None)


class TimeoutSession(requests.Session):                                   # card D1
    def request(self, *args, **kwargs):
        kwargs.setdefault("timeout", 20)
        return super().request(*args, **kwargs)


def date_fields(pano):                                                    # card D2
    """Never guesses: anything missing or impossible becomes "unknown"; no day is invented."""
    d = pano.date
    if isinstance(d, str):
        m = re.fullmatch(r"(\d{4})-(\d{1,2})(?:-(\d{1,2}))?", d.strip())
        year, month, day = (int(x) if x else None for x in m.groups()) if m else (None, None, None)
    else:
        year, month, day = (getattr(d, k, None) for k in ("year", "month", "day"))
    unknown = {"capture_year": None, "capture_month": None,
               "capture_date": None, "capture_date_precision": "unknown"}
    try:
        datetime.date(year, month, 1 if day is None else day)
    except (TypeError, ValueError):
        return unknown
    if not 2000 <= year <= 2100:
        return unknown
    text = f"{year}-{month:02d}" + (f"-{day:02d}" if day else "")
    return {"capture_year": year, "capture_month": month,
            "capture_date": text, "capture_date_precision": "day" if day else "month"}


def pano_record(p, zoom):                                                 # card D2
    """Everything worth keeping about one panorama. p must come from find_panorama_by_id."""
    z = max(0, min(zoom, len(p.image_sizes) - 1))
    return {
        "id": p.id, "lat": p.lat, "lon": p.lon, "elevation": p.elevation,
        "heading": p.heading, "pitch": p.pitch, "roll": p.roll,
        **date_fields(p),
        "width": p.image_sizes[z].x, "height": p.image_sizes[z].y,
        "max_width": p.image_sizes[-1].x, "zoom_used": z,
        "source": p.source, "uploader": p.uploader, "copyright": p.copyright_message,
        "country_code": p.country_code,
        "links": [{"id": l.pano.id, "direction_rad": l.direction} for l in p.links],
        "historical": [{"id": h.id, "lat": h.lat, "lon": h.lon,
                        "date": date_fields(h)["capture_date"]} for h in p.historical],
    }


def save_depth(depth, path):                                              # card D3
    part = path + ".part"
    with open(part, "wb") as f:
        np.savez_compressed(f, depth=np.asarray(depth.data, dtype="float32"))
    os.replace(part, path)


def write_json_atomic(path, value):                                       # card D1
    part = path + ".part"
    with open(part, "w", encoding="utf-8") as f:
        json.dump(value, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(part, path)
