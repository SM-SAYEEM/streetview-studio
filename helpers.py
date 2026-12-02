"""Small helpers shared by the archive pipeline."""
import datetime
import json
import os
import re
from urllib.parse import unquote, urlparse

try:
    import requests
except ImportError:
    requests = None


def safe_tour_path(tours_dir, name):
    root = os.path.realpath(tours_dir)
    path = os.path.realpath(os.path.join(root, name))
    if os.path.dirname(path) != root:
        raise ValueError("Invalid tour name.")
    return path


def request_allowed(headers, port):
    hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
    if headers.get("Host") not in hosts:
        return False
    origin = headers.get("Origin")
    return origin is None or origin in {f"http://{host}" for host in hosts}


def resolve_request_path(url_path, tours_dir, studio_dir):
    parsed = unquote(urlparse(url_path).path)
    if parsed.startswith("/tours/"):
        root, relative_path = tours_dir, parsed[len("/tours/"):]
    else:
        root, relative_path = studio_dir, parsed.lstrip("/") or "index.html"
    root = os.path.realpath(root)
    full_path = os.path.realpath(os.path.join(root, *relative_path.split("/")))
    try:
        inside = os.path.commonpath([root, full_path]) == root
    except ValueError:
        inside = False
    return full_path if inside else os.path.join(root, "__not_found__")


def valid_point(lat, lon):
    return lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180


def extract_coords(url_or_text):
    number = r"(-?\d+(?:\.\d+)?)"
    match = (re.search(rf"@{number},{number}", url_or_text)
             or re.search(r"(-?\d+\.\d+)\s*,\s*(-?\d+\.\d+)", url_or_text))
    return (float(match.group(1)), float(match.group(2))) if match else (None, None)


_SessionBase = requests.Session if requests is not None else object


class TimeoutSession(_SessionBase):
    def __init__(self, *args, **kwargs):
        if requests is None:
            raise RuntimeError("The 'requests' package is not installed (viewer-only install).")
        super().__init__(*args, **kwargs)

    def request(self, *args, **kwargs):
        kwargs.setdefault("timeout", 20)
        return super().request(*args, **kwargs)


def date_fields(pano):
    """Return parsed capture date fields without inventing missing date parts."""
    date_value = pano.date
    if isinstance(date_value, str):
        match = re.fullmatch(r"(\d{4})-(\d{1,2})(?:-(\d{1,2}))?", date_value.strip())
        year, month, day = (
            (int(value) if value else None for value in match.groups())
            if match else (None, None, None)
        )
    else:
        year, month, day = (getattr(date_value, key, None) for key in ("year", "month", "day"))
    unknown = {
        "capture_year": None,
        "capture_month": None,
        "capture_date": None,
        "capture_date_precision": "unknown"
    }
    try:
        datetime.date(year, month, 1 if day is None else day)
    except (TypeError, ValueError):
        return unknown
    if not 2000 <= year <= 2100:
        return unknown
    text = f"{year}-{month:02d}" + (f"-{day:02d}" if day else "")
    return {
        "capture_year": year,
        "capture_month": month,
        "capture_date": text,
        "capture_date_precision": "day" if day else "month"
    }


def pano_record(pano, zoom):
    """Serialize panorama metadata for archival use."""
    zoom_index = max(0, min(zoom, len(pano.image_sizes) - 1))
    record = {
        "id": pano.id,
        "lat": pano.lat,
        "lon": pano.lon,
        "elevation": pano.elevation,
        "heading": pano.heading,
        "pitch": pano.pitch,
        "roll": pano.roll,
        **date_fields(pano),
        "width": pano.image_sizes[zoom_index].x,
        "height": pano.image_sizes[zoom_index].y,
        "max_width": pano.image_sizes[-1].x,
        "zoom_used": zoom_index,
        "source": pano.source,
        "uploader": pano.uploader,
        "copyright": pano.copyright_message,
        "country_code": pano.country_code,
        "links": [
            {"id": link.pano.id, "direction_rad": link.direction}
            for link in pano.links
        ],
        "historical": [
            {
                "id": history.id,
                "lat": history.lat,
                "lon": history.lon,
                "date": date_fields(history)["capture_date"]
            }
            for history in pano.historical
        ]
    }
    address = getattr(pano, "address", None)
    if address is not None:
        try:
            json.dumps(address, allow_nan=False)
        except (TypeError, ValueError, OverflowError):
            pass
        else:
            record["address"] = address
    return record


def save_depth(depth, path):
    import numpy as np
    part = path + ".part"
    with open(part, "wb") as file:
        np.savez_compressed(file, depth=np.asarray(depth.data, dtype="float32"))
    os.replace(part, path)


def write_json_atomic(path, value):
    part = path + ".part"
    with open(part, "w", encoding="utf-8") as file:
        json.dump(value, file, indent=2, ensure_ascii=False)
        file.flush()
        os.fsync(file.fileno())
    os.replace(part, path)
