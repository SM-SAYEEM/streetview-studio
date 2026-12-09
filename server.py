import os
import re
import json
import copy
import math
import errno
import importlib.util
import logging
import shutil
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from types import SimpleNamespace
from email import policy
from email.parser import BytesParser
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote, unquote
import jobs
import inventory
import catalog_core
import control_core
import place_update
import tour_removal
from helpers import (
    TimeoutSession,
    date_fields,
    extract_coords,
    pano_record,
    save_depth,
    valid_point,
    write_json_atomic,
)
from match_core import meters
import instance_probe
import request_utils
import version_info

READ_ONLY = ("--viewer-only" in sys.argv) or (os.environ.get("STUDIO_VIEWER_ONLY") == "1")

try:
    from PIL import Image
    from streetlevel import streetview
    from download_one import download_one, is_good_image
    from view_copy import make_view_copy
    DOWNLOADER_IMPORT_ERROR = None
except ImportError as _import_error:
    Image = streetview = download_one = is_good_image = make_view_copy = None
    DOWNLOADER_IMPORT_ERROR = str(_import_error)

NEEDS_DOWNLOADER = frozenset((
    "/api/scan", "/api/download", "/api/extend", "/api/prepend",
    "/api/history/scan", "/api/history/download", "/api/history/resume",
    "/api/verify", "/api/view-copies", "/api/delete-view-copies",
))

PORT = 8080
LOGGER = logging.getLogger(__name__)
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
    STUDIO_DIR = os.path.join(getattr(sys, "_MEIPASS"), "studio")
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    STUDIO_DIR = os.path.join(BASE_DIR, "studio")
CONFIG_FILE = os.path.join(BASE_DIR, "config.json")
AUDIO_DIR = os.path.join(STUDIO_DIR, "audio")
AUDIO_SELECTION_FILE = os.path.join(AUDIO_DIR, ".selected-audio")
AUDIO_EXTENSIONS = (".mp3", ".ogg", ".wav")
MAX_AUDIO_UPLOAD_BYTES = 100 * 1024 * 1024
BYTES_PER_PIXEL = 0.2085
DISK_SPACE_SAFETY_FACTOR = 1.1
MEBIBYTE = 1024 * 1024
FOLDER_PICKER_LOCK = threading.Lock()
FOLDER_PICKER = None
HISTORY_SCAN_TTL_SECONDS = 24 * 60 * 60
HISTORY_SCAN_RESULTS = {}
HISTORY_SCAN_LOCK = threading.Lock()

DEFAULT_CONFIG = {
    "tours_directory": "./tours",
    "bg_slide_interval_ms": 8000,
    "zen_mode_timeout_ms": 5000,
    "default_zoom_level": 5
}

def resolve_tours_directory(path_value):
    path_value = str(path_value).strip() or DEFAULT_CONFIG["tours_directory"]
    return path_value if os.path.isabs(path_value) else os.path.abspath(os.path.join(BASE_DIR, path_value))

def set_folder_picker(fn):
    global FOLDER_PICKER
    FOLDER_PICKER = fn

def job_is_active():
    with jobs.JOB_LOCK:
        return jobs.job_status["active"]

def setup_log_file():
    if READ_ONLY:
        return
    if sys.stdout is None or sys.stderr is None or getattr(sys, "frozen", False):
        log_path = os.path.join(BASE_DIR, "studio.log")
        if os.path.exists(log_path) and os.path.getsize(log_path) > 1024 * 1024:
            os.replace(log_path, f"{log_path}.1")
        log_file = open(log_path, "a", encoding="utf-8", buffering=1)
        sys.stdout = log_file
        sys.stderr = log_file

def load_config():
    config = dict(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                stored = json.load(f)
            if isinstance(stored, dict):
                for key in DEFAULT_CONFIG:
                    if key in stored:
                        config[key] = stored[key]
        except (json.JSONDecodeError, OSError):
            pass
    elif not READ_ONLY:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)

    try:
        config["bg_slide_interval_ms"] = max(1000, int(config["bg_slide_interval_ms"]))
    except (TypeError, ValueError):
        config["bg_slide_interval_ms"] = DEFAULT_CONFIG["bg_slide_interval_ms"]
    try:
        config["zen_mode_timeout_ms"] = max(500, int(config["zen_mode_timeout_ms"]))
    except (TypeError, ValueError):
        config["zen_mode_timeout_ms"] = DEFAULT_CONFIG["zen_mode_timeout_ms"]
    try:
        config["default_zoom_level"] = min(5, max(3, int(config["default_zoom_level"])))
    except (TypeError, ValueError):
        config["default_zoom_level"] = DEFAULT_CONFIG["default_zoom_level"]
    config["tours_directory"] = str(config["tours_directory"]).strip() or DEFAULT_CONFIG["tours_directory"]
    return config

CONFIG = load_config()
TOURS_DIR = resolve_tours_directory(CONFIG["tours_directory"])

if not READ_ONLY:
    os.makedirs(STUDIO_DIR, exist_ok=True)
    os.makedirs(TOURS_DIR, exist_ok=True)

def catalog_status():
    with catalog_core.CATALOG_LOCK:
        return catalog_core.load_catalog(TOURS_DIR)

def haversine_meters(lat1, lon1, lat2, lon2):
    R = 6371000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2)**2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2)**2
    return 2 * R * math.atan2(math.sqrt(a), math.sqrt(1 - a))

def get_bearing(lat1, lon1, lat2, lon2):
    y = math.sin(math.radians(lon2 - lon1)) * math.cos(math.radians(lat2))
    x = (math.cos(math.radians(lat1)) * math.sin(math.radians(lat2)) -
         math.sin(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.cos(math.radians(lon2 - lon1)))
    return (math.degrees(math.atan2(y, x)) + 360) % 360

def angle_diff(a, b):
    diff = abs(a - b) % 360
    return 360 - diff if diff > 180 else diff

def sanitize_folder_name(name):
    clean = re.sub(r'[\\/*?:"<>|]', "", name).strip(". ")
    return clean.replace(" ", "_") if clean else "Untitled_Tour"

def clean_place_name(name):
    return re.sub(r"(?:__|\s+—\s*)\d{4}$", "", name.strip()).strip()

def safe_tour_path(name):
    """A tour folder must be a direct child of TOURS_DIR."""
    root = os.path.realpath(TOURS_DIR)
    path = os.path.realpath(os.path.join(root, str(name)))
    if os.path.dirname(path) != root:
        raise ValueError("Invalid tour name.")
    return path

def list_audio_files():
    os.makedirs(AUDIO_DIR, exist_ok=True)
    return sorted(
        (name for name in os.listdir(AUDIO_DIR)
         if name.lower().endswith(AUDIO_EXTENSIONS)
         and os.path.isfile(os.path.join(AUDIO_DIR, name))),
        key=str.casefold
    )

def get_selected_audio(files=None):
    files = list_audio_files() if files is None else files
    try:
        with open(AUDIO_SELECTION_FILE, "r", encoding="utf-8") as selection_file:
            selected = selection_file.read().strip()
    except OSError:
        selected = ""
    return selected if selected in files else (files[0] if files else None)

def save_selected_audio(filename):
    os.makedirs(AUDIO_DIR, exist_ok=True)
    with open(AUDIO_SELECTION_FILE, "w", encoding="utf-8") as selection_file:
        selection_file.write(filename or "")

def update_job_status(status, **updates):
    with jobs.JOB_LOCK:
        status.update(updates)

def increment_job_count(status, name, current=None):
    with jobs.JOB_LOCK:
        status["counts"][name] += 1
        if current is not None:
            status["current"] = current

def tour_file_exists(tour_path, relative_path):
    if not isinstance(relative_path, str) or not relative_path:
        return False
    root = os.path.realpath(tour_path)
    full_path = os.path.realpath(os.path.join(root, relative_path))
    try:
        inside = os.path.commonpath([root, full_path]) == root
    except ValueError:
        inside = False
    return inside and os.path.isfile(full_path)

def tour_view_copy_flags(tour_path, tour_data):
    has_view_copies = False
    has_large_master = False
    for entry in tour_data:
        if not isinstance(entry, dict):
            continue
        if tour_file_exists(tour_path, entry.get("view_file")):
            has_view_copies = True
        master_file = entry.get("file")
        if not tour_file_exists(tour_path, master_file):
            continue
        if Image is None:
            continue
        master_path = os.path.realpath(os.path.join(tour_path, master_file))
        try:
            with Image.open(master_path) as image:
                if image.width > 8192:
                    has_large_master = True
        except OSError:
            continue
    return has_view_copies, has_large_master and not has_view_copies

def estimate_panorama_bytes(pano, zoom=None):
    if pano is None:
        return 0
    if not pano.image_sizes:
        raise ValueError(f"Cannot estimate disk space: panorama {pano.id} has no image sizes.")
    size_index = len(pano.image_sizes) - 1 if zoom is None else max(0, min(zoom, len(pano.image_sizes) - 1))
    size = pano.image_sizes[size_index]
    return size.x * size.y * BYTES_PER_PIXEL

def configured_panorama_zoom(pano):
    if not pano.image_sizes:
        raise ValueError(f"Panorama {pano.id} has no image sizes.")
    return max(0, min(int(CONFIG["default_zoom_level"]), len(pano.image_sizes) - 1))


def historical_panorama_zoom(pano, filepath, tour_info):
    if not pano.image_sizes:
        raise ValueError(f"Panorama {pano.id} has no image sizes.")
    if os.path.isfile(filepath):
        for index, size in enumerate(pano.image_sizes):
            if is_good_image(filepath, (size.x, size.y)):
                return index
    quality = tour_info.get("quality")
    saved_zoom = quality.get("zoom") if isinstance(quality, dict) else None
    if not isinstance(saved_zoom, int) or isinstance(saved_zoom, bool):
        saved_zoom = CONFIG["default_zoom_level"]
    return max(0, min(saved_zoom, len(pano.image_sizes) - 1))


def load_tour_info(tour_path):
    info_path = os.path.join(tour_path, "tour_info.json")
    if not os.path.isfile(info_path):
        return {}
    with open(info_path, "r", encoding="utf-8") as info_file:
        info = json.load(info_file)
    if not isinstance(info, dict):
        raise ValueError("Tour info must be a JSON object.")
    return info

def read_tour_data(tour_path):
    data_path = os.path.join(tour_path, "tour_data.json")
    if not os.path.isfile(data_path):
        return []
    with open(data_path, "r", encoding="utf-8") as data_file:
        data = json.load(data_file)
    if not isinstance(data, list):
        raise ValueError("Tour data must be a JSON list.")
    return data

def stamp_tour_folder(tour_path):
    try:
        info = load_tour_info(tour_path)
        version_info.stamp_info(info)
        write_json_atomic(os.path.join(tour_path, "tour_info.json"), info)
    except (OSError, UnicodeError, ValueError):
        return False
    return True

def tour_base_name(tour_name):
    return re.sub(r"__\d{4}$", "", tour_name)

def tour_capture_year(tour_name, tour_info, tour_data=None):
    year = tour_info.get("capture_year")
    if isinstance(year, int) and not isinstance(year, bool):
        return year
    folder_year = re.search(r"__(\d{4})$", tour_name)
    if folder_year:
        return int(folder_year.group(1))
    years = {
        entry.get("capture_year")
        for entry in (tour_data or [])
        if isinstance(entry, dict)
        and isinstance(entry.get("capture_year"), int)
        and not isinstance(entry.get("capture_year"), bool)
        and isinstance(entry.get("route_index"), int)
        and not isinstance(entry.get("route_index"), bool)
        and entry["route_index"] >= 0
    }
    return next(iter(years)) if len(years) == 1 else None


def history_plan_is_incomplete(plan, saved_count):
    if not isinstance(plan, list):
        return False
    planned_count = sum(
        1 for item in plan
        if not isinstance(item, dict) or item.get("status") != "trimmed"
    )
    return saved_count < planned_count


def tour_info_plan_is_incomplete(tour_info, saved_count):
    plan = tour_info.get("plan")
    if not isinstance(plan, list):
        plan = tour_info.get("items")
    return history_plan_is_incomplete(plan, saved_count)


def _route_points(points):
    if not isinstance(points, list):
        return []
    result = []
    for point in points:
        if not isinstance(point, dict):
            continue
        lat, lon = point.get("lat"), point.get("lon")
        if valid_tour_point(lat, lon):
            result.append({"lat": float(lat), "lon": float(lon)})
    return result


def _saved_via_points(info, catalog_entry):
    saved_via = info.get("via")
    if isinstance(saved_via, list) and saved_via:
        result = []
        for item in saved_via:
            if not isinstance(item, dict) or not valid_tour_point(item.get("lat"), item.get("lon")):
                continue
            link = item.get("link")
            if not isinstance(link, str) or not link.strip():
                link = place_update.synthesize_link(item["lat"], item["lon"])
            result.append({"lat": float(item["lat"]), "lon": float(item["lon"]), "link": link})
        if result:
            return result

    links = catalog_entry.get("links") if isinstance(catalog_entry, dict) else None
    raw_links = links.get("via") if isinstance(links, dict) else None
    if not isinstance(raw_links, list):
        return []
    result = []
    for link in raw_links:
        if not isinstance(link, str):
            continue
        (lat, lon), error = parse_point_link(link, "Saved via point")
        if not error:
            result.append({"lat": lat, "lon": lon, "link": link})
    return result


def _place_route_candidates(target_place_key):
    disk_candidates = []
    disk_names = set()
    disk_years = []
    for name in sorted(os.listdir(TOURS_DIR), key=str.casefold):
        if name.startswith(tour_removal.DELETING_PREFIX):
            continue
        try:
            tour_path = safe_tour_path(name)
            if not tour_removal.is_recognized_tour_folder(tour_path):
                continue
        except (OSError, ValueError):
            continue
        disk_names.add(catalog_core.catalog_key(name))
        try:
            info = load_tour_info(tour_path)
        except (OSError, UnicodeError, ValueError):
            info = {}
        data = []
        data_path = os.path.join(tour_path, "tour_data.json")
        if os.path.isfile(data_path):
            try:
                with open(data_path, "r", encoding="utf-8") as data_file:
                    loaded_data = json.load(data_file)
                data = loaded_data if isinstance(loaded_data, list) else []
            except (OSError, UnicodeError, ValueError):
                data = []
        place_key = place_update.place_key(name, info)
        if place_key != target_place_key:
            continue
        route = _route_points(info.get("route"))
        if not route:
            route = _route_points(data)
        year = tour_capture_year(name, info, data)
        if year is not None:
            disk_years.append({"year": year, "folder": name, "state": info.get("state")})
        disk_candidates.append({
            "name": name,
            "info": info,
            "data": data,
            "entry": {},
            "route": route,
            "via": _saved_via_points(info, {}),
            "disk": True,
            "year": year
        })

    catalog, catalog_state = catalog_status()
    offloaded_years = []
    catalog_candidates = []
    if catalog_state == "ok":
        for entry in catalog.get("entries", []):
            name = entry.get("key")
            if not isinstance(name, str):
                continue
            entry_place_key = place_update.place_key(
                name, {"place_name": entry.get("place_name")}
            )
            if entry_place_key != target_place_key:
                continue
            is_on_disk = catalog_core.catalog_key(name) in disk_names
            year = entry.get("capture_year")
            if not is_on_disk and isinstance(year, int) and not isinstance(year, bool):
                offloaded_years.append({
                    "year": year, "folder": name, "state": entry.get("state")
                })
            if is_on_disk:
                continue
            route = _route_points(entry.get("route_sample"))
            catalog_candidates.append({
                "name": name,
                "info": {},
                "data": [],
                "entry": entry,
                "route": route,
                "via": _saved_via_points({}, entry),
                "disk": False,
                "year": year
            })

    years = place_update.existing_years(disk_years, offloaded_years)
    years_on_disk = {
        year: item for year, item in years.items() if item.get("where") == "on_disk"
    }
    years_offloaded = {
        year: item for year, item in years.items() if item.get("where") == "offloaded"
    }
    candidates = disk_candidates + catalog_candidates
    candidates.sort(key=lambda item: (
        bool(item["via"]), len(item["route"]), item["disk"]
    ), reverse=True)
    return candidates, years_on_disk, years_offloaded, catalog, catalog_state


def _resolve_place_route(name):
    """Resolve saved route metadata without changing any tour or catalog files."""
    try:
        disk_path = safe_tour_path(name)
    except ValueError:
        disk_path = None
    requested_disk = bool(
        disk_path and os.path.isdir(disk_path)
        and tour_removal.is_recognized_tour_folder(disk_path)
    )
    requested_info = {}
    requested_entry = None
    if requested_disk:
        try:
            requested_info = load_tour_info(disk_path)
        except (OSError, UnicodeError, ValueError):
            requested_info = {}
        requested_place_key = place_update.place_key(name, requested_info)
    else:
        requested_place_key = None
        catalog, catalog_state = catalog_status()
        if catalog_state == "ok" and catalog_core.valid_key(name):
            requested_entry = catalog_core.find_entry(catalog, name)
            if requested_entry is not None:
                requested_place_key = place_update.place_key(
                    requested_entry["key"],
                    {"place_name": requested_entry.get("place_name")}
                )
    if requested_place_key is None:
        return None

    candidates, years_on_disk, years_offloaded, catalog, catalog_state = (
        _place_route_candidates(requested_place_key)
    )
    selected = candidates[0] if candidates else None
    if selected is None:
        return None

    info = selected.get("info", {})
    entry = selected.get("entry", {})
    route = selected.get("route", [])
    via = selected.get("via", [])
    saved_links = entry.get("links") if isinstance(entry.get("links"), dict) else {}
    start = info.get("start") if isinstance(info.get("start"), dict) else None
    end = info.get("end") if isinstance(info.get("end"), dict) else None
    if not start or not valid_tour_point(start.get("lat"), start.get("lon")):
        start = entry.get("start") if isinstance(entry.get("start"), dict) else None
    if not end or not valid_tour_point(end.get("lat"), end.get("lon")):
        end = entry.get("end") if isinstance(entry.get("end"), dict) else None
    if route:
        start = start or route[0]
        end = end or route[-1]
    for point_name, point in (("start", start), ("end", end)):
        if not isinstance(point, dict) or not valid_tour_point(point.get("lat"), point.get("lon")):
            point = route[0] if point_name == "start" and route else (
                route[-1] if point_name == "end" and route else None
            )
        if point is None:
            if point_name == "start":
                start = None
            else:
                end = None
            continue
        link = point.get("link")
        if not isinstance(link, str) or not link.strip():
            saved_link = saved_links.get(point_name)
            link = saved_link if isinstance(saved_link, str) else None
        if not isinstance(link, str) or not link.strip():
            link = place_update.synthesize_link(point["lat"], point["lon"])
        normalized = {"lat": float(point["lat"]), "lon": float(point["lon"]), "link": link}
        if point_name == "start":
            start = normalized
        else:
            end = normalized

    if via:
        source = "saved_via"
    elif len(route) >= 3:
        count = min(8, len(route) - 2)
        via = []
        for index in range(1, count + 1):
            route_index = round(index * (len(route) - 1) / (count + 1))
            point = route[route_index]
            via.append({
                "lat": point["lat"],
                "lon": point["lon"],
                "link": place_update.synthesize_link(point["lat"], point["lon"])
            })
        source = "sampled_route"
    else:
        via = []
        source = "endpoints_only"

    place_name = info.get("place_name") or entry.get("place_name")
    if not isinstance(place_name, str) or not place_name.strip():
        place_name = selected.get("name", name)
        place_name = tour_base_name(place_name).replace("_", " ").strip()
    note = info.get("note")
    if not isinstance(note, str):
        note = entry.get("note", "")
    if not isinstance(note, str):
        note = ""
    return {
        "ok": True,
        "place_key": requested_place_key,
        "place_name": place_name,
        "note": note,
        "start": start,
        "via": via,
        "end": end,
        "source": source,
        "years_on_disk": years_on_disk,
        "years_offloaded": years_offloaded,
        "_route": route
    }


def _resolve_place_route_by_key(place_key):
    candidates, _, _, _, _ = _place_route_candidates(place_key)
    return next((candidate for candidate in candidates if candidate.get("route")), None)


def tour_folder_size_bytes(tour_path):
    size_bytes = 0
    for root, _, filenames in os.walk(tour_path):
        for filename in filenames:
            try:
                size_bytes += os.path.getsize(os.path.join(root, filename))
            except OSError:
                continue
    return size_bytes

def catalog_entry_from_files(name, tour_info, data, size_bytes):
    capture_year = tour_capture_year(name, tour_info, data)
    place_name = tour_info.get("place_name")
    if not isinstance(place_name, str) or not place_name.strip():
        place_name = tour_base_name(name).replace("_", " ").strip()
    return catalog_core.entry_from_tour(
        name, tour_info, data, size_bytes, capture_year, place_name
    )

def read_catalog_entry(name, tour_path):
    data_path = os.path.join(tour_path, "tour_data.json")
    if os.path.isfile(data_path):
        try:
            with open(data_path, "r", encoding="utf-8") as data_file:
                data = json.load(data_file)
        except (OSError, UnicodeError, ValueError):
            data = []
    else:
        data = []
    if not isinstance(data, list):
        data = []
    try:
        tour_info = load_tour_info(tour_path)
    except (OSError, UnicodeError, ValueError):
        tour_info = {}
    return catalog_entry_from_files(
        name, tour_info, data, tour_folder_size_bytes(tour_path)
    )

def catalog_refresh(name):
    try:
        tour_path = safe_tour_path(name)
        if not tour_removal.is_recognized_tour_folder(tour_path):
            LOGGER.warning("Catalog refresh skipped for unrecognized tour %s", name)
            return False
        entry = read_catalog_entry(name, tour_path)
        with catalog_core.CATALOG_LOCK:
            catalog, status = catalog_core.load_catalog(TOURS_DIR)
            if status == "damaged":
                LOGGER.warning("Catalog refresh skipped because catalog.json is damaged")
                return False
            changed = catalog_core.upsert_seen_on_disk(catalog, entry)
            if changed:
                catalog_core.save_catalog(TOURS_DIR, catalog)
        return True
    except (OSError, UnicodeError, ValueError, TypeError, KeyError) as error:
        LOGGER.warning("Catalog refresh failed for %s: %s", name, error)
        return False

def tours_share_place(first_name, first_info, second_name, second_info):
    first_place = first_info.get("place_name")
    second_place = second_info.get("place_name")
    if isinstance(first_place, str) and first_place.strip() and \
            isinstance(second_place, str) and second_place.strip():
        if first_place.strip().casefold() == second_place.strip().casefold():
            return True
    return tour_base_name(first_name).casefold() == tour_base_name(second_name).casefold()

def verify_tour_worker(status, cancel, tour_name, tour_path):
    issues = []

    def report(filename, message):
        issues.append({"file": filename, "message": message})

    data_path = os.path.join(tour_path, "tour_data.json")
    tour_data = None
    if not os.path.isfile(data_path):
        report("tour_data.json", "File is missing.")
    else:
        try:
            with open(data_path, "r", encoding="utf-8") as data_file:
                tour_data = json.load(data_file)
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            report("tour_data.json", f"Could not parse JSON: {error}")
        else:
            if not isinstance(tour_data, list):
                report("tour_data.json", "Expected a JSON list.")
                tour_data = None

    info_path = os.path.join(tour_path, "tour_info.json")
    tour_info = {}
    if os.path.isfile(info_path):
        try:
            tour_info = load_tour_info(tour_path)
        except (OSError, UnicodeError, ValueError) as error:
            report("tour_info.json", f"Could not read tour metadata: {error}")

    expected_years = []
    folder_year = re.search(r"__(\d{4})$", os.path.basename(tour_path))
    if folder_year:
        expected_years.append(("folder name", int(folder_year.group(1))))
    if "capture_year" in tour_info:
        info_year = tour_info["capture_year"]
        if isinstance(info_year, int) and not isinstance(info_year, bool):
            expected_years.append(("tour_info.json", info_year))
        else:
            report("tour_info.json", "capture_year must be an integer.")
    if len({year for _, year in expected_years}) > 1:
        report("tour_info.json", "Folder name and tour_info.json specify different capture years.")

    image_count = len(tour_data) if tour_data is not None else 0
    checked_images = 0
    processed_entries = 0
    if tour_data is not None:
        update_job_status(
            status, total=image_count, current=0,
            message=f"Checking {image_count} tour entries..."
        )
        has_route_indices = any(
            isinstance(entry, dict) and "route_index" in entry for entry in tour_data
        )
        seen_files = {}
        seen_ids = {}
        previous_route_index = None
        for index, entry in enumerate(tour_data):
            if cancel.is_set():
                break
            processed_entries = index + 1
            label = f"entry {index + 1}"
            if not isinstance(entry, dict):
                report(label, "Entry must be a JSON object.")
                update_job_status(status, current=index + 1)
                continue

            filename = entry.get("file")
            if isinstance(filename, str) and filename:
                label = filename
            for field in ("id", "file", "lat", "lon", "heading", "links"):
                if field not in entry:
                    report(label, f"Missing required legacy field '{field}'.")

            if isinstance(filename, str) and filename:
                file_key = filename.replace("\\", "/").casefold()
                if file_key in seen_files:
                    report(filename, f"Duplicate file name also used by entry {seen_files[file_key]}.")
                else:
                    seen_files[file_key] = index + 1

            pano_id = entry.get("id")
            if "id" in entry:
                try:
                    id_key = json.dumps(pano_id, sort_keys=True, ensure_ascii=False)
                except (TypeError, ValueError):
                    id_key = repr(pano_id)
                if id_key in seen_ids:
                    report(label, f"Duplicate panorama ID also used by entry {seen_ids[id_key]}.")
                else:
                    seen_ids[id_key] = index + 1

            if has_route_indices:
                route_index = entry.get("route_index")
                if (not isinstance(route_index, int) or isinstance(route_index, bool)):
                    report(label, "route_index must be an integer when used in this tour.")
                elif previous_route_index is not None and route_index <= previous_route_index:
                    report(label, "route_index must be strictly increasing.")
                else:
                    previous_route_index = route_index

            for source, expected_year in expected_years:
                entry_year = entry.get("capture_year")
                if (not isinstance(entry_year, int) or isinstance(entry_year, bool)
                        or entry_year != expected_year):
                    report(
                        label,
                        f"capture_year does not match {source} ({expected_year})."
                    )

            if isinstance(filename, str) and filename:
                if not tour_file_exists(tour_path, filename):
                    report(filename, "Image file is missing or its path escapes the tour folder.")
                else:
                    image_path = os.path.join(tour_path, filename)
                    try:
                        with Image.open(image_path) as image:
                            image.load()
                            actual_size = image.size
                        checked_images += 1
                        for dimension, actual in (
                            ("width", actual_size[0]), ("height", actual_size[1])
                        ):
                            if dimension in entry and entry[dimension] != actual:
                                report(
                                    filename,
                                    f"Stored {dimension} {entry[dimension]} does not match image {dimension} {actual}."
                                )
                    except Exception as error:
                        report(filename, f"Image cannot be fully decoded: {error}")

            if "view_file" in entry:
                view_file = entry.get("view_file")
                if not tour_file_exists(tour_path, view_file):
                    report(
                        filename if isinstance(filename, str) and filename else label,
                        f"view_file {view_file!r} is missing or its path escapes the tour folder."
                    )

            update_job_status(
                status, current=index + 1,
                message=f"Checking {label} ({index + 1}/{image_count})..."
            )

    if tour_info.get("state") == "complete":
        plan = tour_info.get("plan")
        if not isinstance(plan, list):
            report("tour_info.json", "state is complete but the saved plan is missing or invalid.")
        else:
            data_entries = tour_data if isinstance(tour_data, list) else []
            if len(plan) != len(data_entries):
                report(
                    "tour_info.json",
                    f"Complete plan has {len(plan)} items but tour_data.json has {len(data_entries)} entries."
                )
            unfinished = [
                item for item in plan
                if not isinstance(item, dict) or item.get("status") != "done"
            ]
            for item in unfinished:
                plan_file = item.get("file") if isinstance(item, dict) else None
                report(
                    plan_file if isinstance(plan_file, str) else "tour_info.json",
                    "Complete tour plan contains an item whose status is not 'done'."
                )

            for item in plan:
                if not isinstance(item, dict):
                    continue
                plan_file = item.get("file")
                if not tour_file_exists(tour_path, plan_file):
                    report(
                        plan_file if isinstance(plan_file, str) else "tour_info.json",
                        "Complete tour plan references a missing image file."
                    )
                elif not any(
                    isinstance(entry, dict) and entry.get("id") == item.get("id")
                    and entry.get("file") == plan_file
                    for entry in data_entries
                ):
                    report(
                        plan_file,
                        "Complete plan item has no matching tour_data.json entry."
                    )

            try:
                actual_image_count = sum(
                    1 for name in os.listdir(tour_path)
                    if name.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))
                    and os.path.isfile(os.path.join(tour_path, name))
                )
            except OSError as error:
                report("tour_info.json", f"Could not count tour image files: {error}")
            else:
                if actual_image_count != len(plan):
                    report(
                        "tour_info.json",
                        f"Complete plan has {len(plan)} items but the tour folder contains "
                        f"{actual_image_count} image files."
                    )

    resumable = False
    if tour_info.get("state") != "complete":
        try:
            load_history_resume_context(tour_name, tour_path)
            resumable = True
        except (OSError, ValueError, UnicodeError, json.JSONDecodeError):
            pass

    cancelled = cancel.is_set()
    result = {
        "healthy": not issues and not cancelled,
        "image_count": image_count,
        "checked_images": checked_images,
        "checked_entries": processed_entries,
        "issues": issues,
        "resumable": resumable,
        "cancelled": cancelled
    }
    if cancelled:
        message = f"Verification cancelled after {processed_entries} of {image_count} entries."
    elif issues:
        message = f"Verification found {len(issues)} issue(s)."
    else:
        message = f"Verified: All {image_count} images and metadata are healthy."
    update_job_status(status, result=result, message=message)

def is_year_tour(tour_info, tour_data, tour_name=None):
    return (
        tour_info.get("capture_year") is not None
        or (
            isinstance(tour_name, str)
            and re.search(r"__\d{4}$", tour_name) is not None
        )
        or isinstance(tour_info.get("plan"), list)
        or any(
            isinstance(entry, dict)
            and entry.get("capture_year") is not None
            and isinstance(entry.get("route_index"), int)
            and not isinstance(entry.get("route_index"), bool)
            and entry["route_index"] >= 0
            for entry in tour_data
        )
    )

def is_year_tour_folder(tour_path):
    tour_info = load_tour_info(tour_path)
    json_file = os.path.join(tour_path, "tour_data.json")
    if os.path.isfile(json_file):
        with open(json_file, "r", encoding="utf-8") as data_file:
            tour_data = json.load(data_file)
        if not isinstance(tour_data, list):
            raise ValueError("Tour data must be a JSON list.")
    else:
        tour_data = []
    return is_year_tour(tour_info, tour_data, os.path.basename(tour_path))

def trace_road_panos(start_lat, start_lon, end_lat=None, end_lon=None, initial_bearing=None,
                     max_limit=150, skip_ids=None, report=None, session=None, cancel=None):
    """Trace linked panoramas and optionally report why traversal stopped."""
    if session is None:
        with TimeoutSession() as trace_session:
            return trace_road_panos(
                start_lat, start_lon, end_lat, end_lon, initial_bearing,
                max_limit, skip_ids, report, trace_session, cancel
            )

    visited = set(skip_ids or ())
    results = []

    def finish(stop, error=None):
        if report is not None:
            report["stop"] = stop
            report.setdefault("end_pano_found", False)
            report["destination_reached"] = stop == "reached"
            if error:
                report["lookup_error"] = error
        return results

    def lookup(call, *args):
        try:
            return call(*args, session=session), None
        except Exception as error:
            if report is None:
                raise
            return None, str(error)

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
        get_bearing(start_lat, start_lon, end_lat, end_lon) if has_end else 0
    )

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
            if any(link.pano.id not in visited for link in detail.links):
                return finish("no_forward_link")
            older = {pano.id for pano in results[:-3]}
            return finish("loop" if any(link.pano.id in older for link in detail.links) else "dead_end")
        target_bearing = math.degrees(best_link.direction) % 360
        current = best_link.pano

    return finish("limit")


def parse_point_link(link, label, optional=False):
    if not isinstance(link, str):
        link = ""
    link = link.strip()
    if optional and not link:
        return (None, None), None
    lat, lon = extract_coords(link)
    if lat is None or lon is None:
        if "maps.app.goo.gl" in link.lower():
            return (None, None), (
                f"{label} uses a short maps.app.goo.gl link. Open it in a browser, "
                "then copy the full Google Maps URL containing @latitude,longitude."
            )
        return (None, None), (
            f"Could not find coordinates for {label}. Copy a full Google Maps URL "
            "containing @latitude,longitude."
        )
    if not valid_point(lat, lon):
        return (None, None), f"{label} coordinates are out of range (latitude -90 to 90, longitude -180 to 180)."
    return (lat, lon), None


def valid_tour_point(lat, lon):
    if isinstance(lat, bool) or isinstance(lon, bool):
        return False
    try:
        return valid_point(lat, lon)
    except TypeError:
        return False


def trace_failure_message(report, has_destination=True, start_label="Start point", end_label="End point"):
    stop = report.get("stop")
    if stop == "no_start_pano":
        return f"No Street View panorama found at the {start_label}."
    if stop == "lookup_failed":
        error = report.get("lookup_error")
        return f"Street View lookup failed{': ' + error if error else '.'}"
    if stop == "cancelled":
        return "The route trace was cancelled before the destination was reached."
    if not has_destination:
        return None
    if has_destination and report.get("end_pano_found") is False:
        return f"No Street View panorama found at the {end_label}."
    if stop == "loop":
        return "A loop was detected before reaching the destination."
    if stop == "no_forward_link":
        return "No forward Street View link leads toward the destination."
    if stop == "dead_end":
        return "A dead end was reached before the destination."
    if stop == "limit":
        return "The destination was not reached before the image limit."
    if stop != "reached":
        return f"The destination was not reached (trace stopped: {stop or 'unknown'})."
    return None


def trace_history_route(points, status, cancel):
    route_panos = []
    seen_ids = set()
    report = {}
    for index, (start, end) in enumerate(zip(points, points[1:])):
        update_job_status(
            status,
            message=f"Tracing reference route segment {index + 1}/{len(points) - 1}..."
        )
        segment_report = {}
        segment = trace_road_panos(
            start[0], start[1], end[0], end[1],
            max_limit=250, report=segment_report, cancel=cancel
        )
        for pano in segment:
            if pano.id not in seen_ids:
                route_panos.append(pano)
                seen_ids.add(pano.id)
        report = segment_report
        if segment_report["stop"] != "reached":
            if index < len(points) - 2:
                report["end_pano_found"] = False
            break
    return route_panos, report


def store_history_scan_result(result):
    now = time.time()
    with HISTORY_SCAN_LOCK:
        expired = [
            scan_id for scan_id, (expires_at, _) in HISTORY_SCAN_RESULTS.items()
            if expires_at <= now
        ]
        for scan_id in expired:
            del HISTORY_SCAN_RESULTS[scan_id]
        HISTORY_SCAN_RESULTS[result["scan_id"]] = (now + HISTORY_SCAN_TTL_SECONDS, result)


def get_history_scan_result(scan_id):
    now = time.time()
    with HISTORY_SCAN_LOCK:
        cached = HISTORY_SCAN_RESULTS.get(scan_id)
        if cached is None:
            return None
        expires_at, result = cached
        if expires_at <= now:
            del HISTORY_SCAN_RESULTS[scan_id]
            return None
        return result


def history_scan_worker(status, cancel, name, note, points, reference_place_key=None):
    route_panos, report = trace_history_route(points, status, cancel)
    if cancel.is_set():
        return

    route = [
        {"route_index": index, "lat": pano.lat, "lon": pano.lon}
        for index, pano in enumerate(route_panos)
    ]
    pool, third_party_skipped = inventory.collect_candidates(route_panos)
    historical_ids = {
        candidate.id
        for pano in route_panos
        for candidate in (getattr(pano, "historical", None) or [])
        if not getattr(candidate, "is_third_party", False)
    }

    def progress(current, total):
        update_job_status(
            status,
            current=current,
            total=total,
            message=f"Verifying historical panoramas ({current}/{total})..."
        )

    update_job_status(
        status,
        current=0,
        total=len(pool),
        message=f"Verifying {len(pool)} current and historical panorama candidates..."
    )
    with TimeoutSession() as session:
        failures = inventory.verify_candidates(
            pool,
            lambda pano_id: streetview.find_panorama_by_id(pano_id, session=session),
            cancel=cancel,
            progress=progress
        )
    if cancel.is_set():
        return

    years, undated = inventory.build_years(
        route, pool, CONFIG["default_zoom_level"], report["stop"]
    )
    route_length_m = sum(
        meters(first["lat"], first["lon"], second["lat"], second["lon"])
        for first, second in zip(route, route[1:])
    )
    scan_id = str(uuid.uuid4())
    no_history_message = "No historical captures were found along this route." if not historical_ids else None
    result = {
        "scan_id": scan_id,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "name": name,
        "note": note,
        "stop_reason": report["stop"],
        "destination_reached": report["stop"] == "reached",
        "end_pano_found": report["end_pano_found"],
        "positions_total": len(route),
        "route_length_m": round(route_length_m, 1),
        "route": route,
        "years": years,
        "undated": undated,
        "third_party_skipped": third_party_skipped,
        "lookup_failures": failures,
    }
    if report.get("lookup_error"):
        result["trace_error"] = report["lookup_error"]
    if no_history_message:
        result["message"] = no_history_message

    if reference_place_key:
        try:
            reference = _resolve_place_route_by_key(reference_place_key)
            if reference and reference.get("route"):
                similarity = place_update.route_similarity(
                    reference["route"], route
                )
                if similarity is not None:
                    result["reference"] = {
                        "place_key": reference_place_key,
                        "similarity": similarity
                    }
        except Exception as error:
            LOGGER.warning("Could not compare scanned route to saved route: %s", error)

    store_history_scan_result(result)
    update_job_status(
        status,
        result={"scan_id": scan_id},
        message=no_history_message or "Historical inventory scan complete."
    )


def build_history_tour_info(scan_result, year_data, capture_year, place_name, folder,
                            start_link, end_link, note, plan, via=None):
    route = scan_result["route"]
    info = {
        "schema_version": 1,
        "streetlevel_version": version_info.streetlevel_version(),
        "scan_id": scan_result["scan_id"],
        "place_name": place_name,
        "note": note,
        "capture_year": capture_year,
        "start": {
            "lat": route[0]["lat"],
            "lon": route[0]["lon"],
            "link": start_link
        },
        "end": {
            "lat": route[-1]["lat"],
            "lon": route[-1]["lon"],
            "link": end_link
        },
        "scanned_at": scan_result.get("created_at"),
        "scan_stop_reason": scan_result.get("stop_reason"),
        "destination_reached": scan_result.get("destination_reached") is True,
        "route": route,
        "positions_total": year_data.get("positions_total", scan_result.get("positions_total", len(route))),
        "positions_covered": year_data.get("positions_covered", len(plan)),
        "est_mb": year_data.get("est_mb"),
        "missing_route_indices": year_data.get("missing_route_indices", []),
        "large_gaps": year_data.get("large_gaps", []),
        "alternates": year_data.get("alternates", []),
        "quality": {"zoom": CONFIG["default_zoom_level"], "jpeg_quality": 95},
        "plan": plan,
        "state": "downloading",
        "folder": folder
    }
    if via:
        info["via"] = copy.deepcopy(via)
    return version_info.stamp_info(info, modifying=False, creating=True)


def history_year_plan(year_data, positions_total=None):
    sequence = year_data.get("sequence")
    if not isinstance(sequence, list) or not sequence:
        raise ValueError(f"No downloadable captures were found for {year_data.get('year')}.")
    plan = []
    seen_indices = set()
    seen_ids = set()
    for capture in sequence:
        if not isinstance(capture, dict):
            raise ValueError("The scan contains an invalid historical capture.")
        pano_id = capture.get("id")
        route_index = capture.get("route_index")
        if not isinstance(pano_id, str) or not pano_id:
            raise ValueError("The scan contains a capture with an invalid panorama ID.")
        if (not isinstance(route_index, int) or isinstance(route_index, bool)
                or route_index < 0):
            raise ValueError(f"The scan contains an invalid route index for {pano_id}.")
        if positions_total is not None and route_index >= positions_total:
            raise ValueError(f"The scan contains an out-of-route index for {pano_id}.")
        if route_index in seen_indices or pano_id in seen_ids:
            raise ValueError("The scan contains duplicate historical captures.")
        seen_indices.add(route_index)
        seen_ids.add(pano_id)
        plan.append({
            "route_index": route_index,
            "id": pano_id,
            "capture_year": year_data.get("year"),
            "file": f"pano_{route_index + 1:03d}.jpg",
            "month": capture.get("month"),
            "status": "pending",
            "error": None
        })
    return sorted(plan, key=lambda item: item["route_index"])


def stored_capture_year(date_value):
    if date_value is None:
        return None
    if isinstance(date_value, str):
        match = re.match(r"\s*(\d{4})(?:-\d{1,2})?(?:-\d{1,2})?\s*$", date_value)
        if not match:
            return None
        try:
            return int(match.group(1))
        except ValueError:
            return None
    year = getattr(date_value, "year", None)
    return year if isinstance(year, int) and not isinstance(year, bool) else None


def validate_resumable_history_plan(plan, capture_year=None, positions_total=None):
    seen_indices = set()
    seen_ids = set()
    allowed_states = {"pending", "done", "unavailable", "failed", "year_mismatch", "trimmed"}
    if capture_year is not None and (
        not isinstance(capture_year, int) or isinstance(capture_year, bool)
    ):
        raise ValueError("Saved historical plan has an invalid capture year.")
    for item in plan:
        if not isinstance(item, dict):
            raise ValueError("Saved historical plan contains an invalid entry.")
        pano_id = item.get("id")
        route_index = item.get("route_index")
        item_year = item.get("capture_year", capture_year)
        if (not isinstance(pano_id, str) or not pano_id
                or not isinstance(route_index, int) or isinstance(route_index, bool)
                or route_index < 0
                or not isinstance(item_year, int) or isinstance(item_year, bool)):
            raise ValueError("Saved historical plan has invalid or duplicate capture details.")
        if capture_year is not None and item_year != capture_year:
            raise ValueError("Saved historical plan mixes capture years.")
        if positions_total is not None and route_index >= positions_total:
            raise ValueError("Saved historical plan has an out-of-route index.")
        expected_file = f"pano_{route_index + 1:03d}.jpg"
        if (route_index in seen_indices or pano_id in seen_ids
                or item.get("file") != expected_file):
            raise ValueError("Saved historical plan has invalid or duplicate capture details.")
        item["capture_year"] = item_year
        if item.get("status") not in allowed_states:
            item["status"] = "pending"
        seen_indices.add(route_index)
        seen_ids.add(pano_id)


def validate_resumable_history_data(tour_data, plan, capture_year):
    planned = {
        (item["id"], item["capture_year"], item["route_index"]): item
        for item in plan
    }
    seen_items = set()
    for entry in tour_data:
        if not isinstance(entry, dict):
            raise ValueError("Existing tour data contains an invalid entry.")
        pano_id = entry.get("id")
        entry_year = entry.get("capture_year")
        if entry_year is None:
            entry_year = capture_year
        route_index = entry.get("route_index")
        if (not isinstance(pano_id, str) or not pano_id
                or not isinstance(entry_year, int) or isinstance(entry_year, bool)
                or not isinstance(route_index, int) or isinstance(route_index, bool)
                or route_index < 0):
            raise ValueError("Existing tour data contains invalid capture identity details.")
        identity = (pano_id, entry_year, route_index)
        planned_item = planned.get(identity)
        if planned_item is None or identity in seen_items:
            raise ValueError("Existing tour data does not match the saved year plan.")
        if entry.get("file") != planned_item["file"]:
            raise ValueError("Existing tour data conflicts with the saved capture year.")
        seen_items.add(identity)


def backup_history_folder(folder_path):
    timestamp = time.strftime("%Y%m%d_%H%M%S", time.localtime())
    base = folder_path + "__old_" + timestamp
    backup_path = base
    suffix = 1
    while os.path.lexists(backup_path):
        backup_path = f"{base}_{suffix}"
        suffix += 1
    os.rename(folder_path, backup_path)
    return os.path.basename(backup_path)


def update_history_download_progress(status, year, year_progress, current, message,
                                     count_name=None):
    with jobs.JOB_LOCK:
        status["current"] = current
        status["message"] = message
        if count_name:
            status["counts"][count_name] += 1
        status["result"]["years"][str(year)] = dict(year_progress)


def history_download_worker(status, cancel, scan_result, place_name, selected_years,
                            folders, conflict_mode, start_link, end_link, note, via=None):
    year_specs = []
    estimated_mb = 0.0
    for year_data in selected_years:
        year = year_data["year"]
        folder = folders[str(year)]
        if conflict_mode == "resume" and os.path.isdir(folder):
            info = load_tour_info(folder)
            plan = info.get("plan")
            if not isinstance(plan, list):
                raise ValueError(f"Cannot resume {os.path.basename(folder)}: its plan is missing.")
            if info.get("capture_year") != year:
                raise ValueError(f"Cannot resume {os.path.basename(folder)}.")
            plan = copy.deepcopy(plan)
            validate_resumable_history_plan(plan, year, len(scan_result["route"]))
            year_info = info
        else:
            plan = history_year_plan(year_data)
            year_info = build_history_tour_info(
                scan_result, year_data, year, place_name, os.path.basename(folder),
                start_link, end_link, note, plan, via=via
            )
        total = len(plan)
        year_progress = {
            "total": total,
            "done": 0,
            "unavailable": 0,
            "failed": 0,
            "skipped": 0,
            "folder": os.path.basename(folder),
            "start": dict(scan_result["route"][0]),
            "end": dict(scan_result["route"][-1]),
            "state": "queued"
        }
        year_specs.append((year_data, year, folder, year_info, plan, year_progress))
        estimated_mb += max(0.0, float(year_data.get("est_mb") or 0))

    required_bytes = math.ceil(estimated_mb * MEBIBYTE * DISK_SPACE_SAFETY_FACTOR)
    free_bytes = shutil.disk_usage(TOURS_DIR).free
    if free_bytes < required_bytes:
        raise RuntimeError(
            f"Not enough disk space: {free_bytes / MEBIBYTE:.1f} MB free; "
            f"{required_bytes / MEBIBYTE:.1f} MB required (including 10% safety margin)."
        )

    if conflict_mode == "redo_backup":
        for _, _, folder, _, _, _ in year_specs:
            if os.path.lexists(folder):
                backup_name = backup_history_folder(folder)
                update_job_status(
                    status,
                    message=f"Backed up existing archive as {backup_name}."
                )

    total_items = sum(spec[5]["total"] for spec in year_specs)
    result_years = {
        str(year): dict(progress)
        for _, year, _, _, _, progress in year_specs
    }
    update_job_status(
        status,
        total=total_items,
        current=0,
        result={"scan_id": scan_result["scan_id"], "years": result_years},
        message="Preparing historical year downloads..."
    )
    completed_items = 0

    for year_data, year, folder, year_info, plan, year_progress in year_specs:
        if cancel.is_set():
            year_progress["state"] = "cancelled"
            update_history_download_progress(
                status, year, year_progress, completed_items,
                f"Cancelled before starting {year}."
            )
            continue

        if conflict_mode != "resume" or not os.path.isdir(folder):
            os.makedirs(folder, exist_ok=False)
            tour_data = []
            year_info["plan"] = plan
            year_info["state"] = "downloading"
            write_json_atomic(os.path.join(folder, "tour_info.json"), year_info)
        else:
            data_path = os.path.join(folder, "tour_data.json")
            if os.path.isfile(data_path):
                with open(data_path, "r", encoding="utf-8") as data_file:
                    tour_data = json.load(data_file)
                if not isinstance(tour_data, list):
                    raise ValueError(f"Cannot resume {os.path.basename(folder)}: tour_data.json is not a list.")
                validate_resumable_history_data(tour_data, plan, year)
            else:
                tour_data = []
            if (year_info.get("state") == "complete"
                    and not history_plan_is_incomplete(plan, len(tour_data))):
                raise ValueError(f"Cannot resume {os.path.basename(folder)}.")
            year_info["state"] = "downloading"
            year_info["plan"] = plan
            version_info.stamp_info(year_info)
            write_json_atomic(os.path.join(folder, "tour_info.json"), year_info)

        for plan_item in plan:
            if cancel.is_set():
                break
            if plan_item.get("status") == "trimmed":
                year_progress["skipped"] += 1
                completed_items += 1
                update_history_download_progress(
                    status, year, year_progress, completed_items,
                    f"{year}: keeping trimmed {plan_item['file']}.",
                    "skipped"
                )
                continue

            pano_id = plan_item["id"]
            capture_year = plan_item["capture_year"]
            filename = plan_item["file"]
            filepath = os.path.join(folder, filename)
            outcome = "failed"
            error_message = None
            try:
                with TimeoutSession() as session:
                    try:
                        full = streetview.find_panorama_by_id(
                            pano_id, download_depth=True, session=session
                        )
                    except Exception:
                        full = streetview.find_panorama_by_id(
                            pano_id, download_depth=False, session=session
                        )
                if full is None:
                    outcome = "unavailable"
                    error_message = "Panorama is unavailable."
                else:
                    if full.id != pano_id:
                        raise ValueError(f"Panorama lookup returned a different ID for {pano_id}.")
                    observed_year = stored_capture_year(full.date)
                    capture_date = date_fields(full)
                    if full.date is not None and observed_year is not None and observed_year != capture_year:
                        outcome = "skipped"
                        plan_item["status"] = "year_mismatch"
                        error_message = (
                            f"Expected capture year {capture_year}, found {observed_year}."
                        )
                    else:
                        zoom_level = historical_panorama_zoom(full, filepath, year_info)
                        download_result = download_one(full, filepath, zoom_level, quality=95)
                        if download_result not in ("done", "skipped"):
                            raise RuntimeError(f"Unexpected download result: {download_result}")

                        if full.date is None:
                            month = plan_item.get("month")
                            valid_month = (
                                isinstance(month, int) and not isinstance(month, bool)
                                and 1 <= month <= 12
                            )
                            capture_date = {
                                "capture_year": capture_year,
                                "capture_month": month if valid_month else None,
                                "capture_date": f"{capture_year}-{month:02d}" if valid_month else None,
                                "capture_date_precision": "month" if valid_month else "unknown"
                            }
                        elif capture_date.get("capture_year") is None:
                            capture_date = {
                                "capture_year": capture_year,
                                "capture_month": None,
                                "capture_date": None,
                                "capture_date_precision": "unknown"
                            }
                        record = pano_record(full, zoom_level)
                        record.update(capture_date)
                        record["route_index"] = plan_item["route_index"]

                        stem = os.path.splitext(filename)[0]
                        metadata_dir = os.path.join(folder, "meta")
                        os.makedirs(metadata_dir, exist_ok=True)
                        write_json_atomic(
                            os.path.join(metadata_dir, stem + ".json"), record
                        )

                        depth = getattr(full, "depth", None)
                        if depth is not None:
                            depth_dir = os.path.join(folder, "depth")
                            os.makedirs(depth_dir, exist_ok=True)
                            save_depth(depth, os.path.join(depth_dir, stem + ".npz"))

                        view_filename = stem + ".jpg"
                        view_path = os.path.join(folder, "view", view_filename)
                        view_copy_created = make_view_copy(filepath, view_path)
                        entry = {
                            "id": full.id,
                            "file": filename,
                            "lat": full.lat,
                            "lon": full.lon,
                            "heading": full.heading if full.heading is not None else 0.0,
                            "links": [
                                {"id": link.pano.id, "direction": math.degrees(link.direction)}
                                for link in getattr(full, "links", [])
                            ]
                        }
                        for field in (
                            "capture_year", "capture_month", "capture_date",
                            "capture_date_precision", "pitch", "roll", "width", "height"
                        ):
                            entry[field] = record[field]
                        entry["route_index"] = plan_item["route_index"]
                        if view_copy_created:
                            entry["view_file"] = os.path.join(
                                "view", view_filename
                            ).replace(os.sep, "/")

                        tour_data = [
                            saved for saved in tour_data
                            if not isinstance(saved, dict) or (
                                saved.get("id"),
                                saved.get("capture_year", capture_year),
                                saved.get("route_index")
                            ) != (full.id, capture_year, plan_item["route_index"])
                        ]
                        tour_data.append(entry)
                        tour_data.sort(
                            key=lambda saved: saved.get("route_index", 0)
                            if isinstance(saved, dict) else 0
                        )
                        write_json_atomic(os.path.join(folder, "tour_data.json"), tour_data)
                        outcome = "done"
                        error_message = None
            except Exception as error:
                error_message = str(error)

            plan_item["status"] = (
                "done" if outcome == "done"
                else "unavailable" if outcome == "unavailable"
                else "year_mismatch" if plan_item.get("status") == "year_mismatch"
                else "failed"
            )
            plan_item["error"] = error_message
            year_info["plan"] = plan
            version_info.stamp_info(year_info)
            write_json_atomic(os.path.join(folder, "tour_info.json"), year_info)
            year_progress[outcome] += 1
            completed_items += 1
            update_history_download_progress(
                status, year, year_progress, completed_items,
                f"{year}: {outcome} {filename} ({completed_items}/{total_items}).",
                "done" if outcome == "done" else (
                    "unavailable" if outcome == "unavailable" else (
                        "skipped" if outcome == "skipped" else "failed"
                    )
                )
            )

        if cancel.is_set():
            year_info["state"] = "cancelled"
            year_progress["state"] = "cancelled"
        else:
            all_done = all(item.get("status") == "done" for item in plan)
            year_info["state"] = "complete" if all_done else "incomplete"
            year_progress["state"] = year_info["state"]
        version_info.stamp_info(year_info)
        write_json_atomic(os.path.join(folder, "tour_info.json"), year_info)
        catalog_refresh(os.path.basename(folder))
        with jobs.JOB_LOCK:
            status["finished_tours"].append(os.path.basename(folder))
        update_history_download_progress(
            status, year, year_progress, completed_items,
            f"{year} finished: {year_progress['done']} saved, "
            f"{year_progress['unavailable']} unavailable, "
            f"{year_progress['failed']} failed, {year_progress['skipped']} skipped."
        )

    if cancel.is_set():
        message = "Historical download cancelled. Completed images were kept."
    else:
        message = "Historical year downloads finished."
    update_job_status(status, message=message)


def load_history_resume_context(tour_name, tour_path):
    info = load_tour_info(tour_path)
    year = info.get("capture_year")
    if not isinstance(year, int) or isinstance(year, bool):
        raise ValueError("This tour does not have a valid historical capture year.")

    route = info.get("route")
    if not isinstance(route, list) or not route:
        raise ValueError("The saved historical route is missing.")
    for index, point in enumerate(route):
        if not isinstance(point, dict):
            raise ValueError("The saved historical route is invalid.")
        lat, lon = point.get("lat"), point.get("lon")
        route_index = point.get("route_index")
        if (not isinstance(lat, (int, float)) or isinstance(lat, bool)
                or not isinstance(lon, (int, float)) or isinstance(lon, bool)
                or not valid_point(lat, lon)
                or not isinstance(route_index, int) or isinstance(route_index, bool)
                or route_index != index):
            raise ValueError("The saved historical route is invalid.")

    plan = info.get("plan")
    if not isinstance(plan, list) or not plan:
        raise ValueError("The saved historical plan is missing or empty.")
    plan = copy.deepcopy(plan)
    validate_resumable_history_plan(plan, year, len(route))

    data_path = os.path.join(tour_path, "tour_data.json")
    if os.path.isfile(data_path):
        with open(data_path, "r", encoding="utf-8") as data_file:
            tour_data = json.load(data_file)
        if not isinstance(tour_data, list):
            raise ValueError("Existing tour data is not a list.")
    else:
        tour_data = []
    validate_resumable_history_data(tour_data, plan, year)
    if (info.get("state") == "complete"
            and not history_plan_is_incomplete(plan, len(tour_data))):
        raise ValueError("This historical tour is already complete.")

    estimate_mb = info.get("est_mb", 0)
    if (not isinstance(estimate_mb, (int, float)) or isinstance(estimate_mb, bool)
            or estimate_mb < 0):
        raise ValueError("The saved historical size estimate is invalid.")
    try:
        estimate_mb = float(estimate_mb)
    except (OverflowError, ValueError) as error:
        raise ValueError("The saved historical size estimate is invalid.") from error
    if not math.isfinite(estimate_mb):
        raise ValueError("The saved historical size estimate is invalid.")
    start = info.get("start") if isinstance(info.get("start"), dict) else {}
    end = info.get("end") if isinstance(info.get("end"), dict) else {}
    start_link = start.get("link", "")
    end_link = end.get("link", "")
    note = info.get("note", "")
    place_name = info.get("place_name", tour_name)
    if not isinstance(place_name, str) or not place_name:
        place_name = tour_name
    if not isinstance(start_link, str) or not isinstance(end_link, str) or not isinstance(note, str):
        raise ValueError("Saved historical route details are invalid.")

    scan_result = {
        "scan_id": info.get("scan_id"),
        "route": route,
        "positions_total": info.get("positions_total", len(route)),
    }
    year_data = {"year": year, "est_mb": estimate_mb}
    return info, scan_result, place_name, year_data, start_link, end_link, note


def load_current_resume_context(tour_name, tour_path):
    info = load_tour_info(tour_path)
    if "capture_year" not in info or info.get("capture_year") is not None:
        raise ValueError("This is not a current-imagery tour plan.")

    route = info.get("route")
    items = info.get("items")
    planned_count = info.get("planned_count")
    if (not isinstance(route, list) or not route
            or not isinstance(items, list) or not items
            or not isinstance(planned_count, int) or isinstance(planned_count, bool)
            or planned_count != sum(
                1 for item in items
                if isinstance(item, dict) and item.get("status") != "trimmed"
            )):
        raise ValueError("The saved current-imagery plan is missing or invalid.")

    route_ids = {}
    for index, point in enumerate(route):
        if not isinstance(point, dict):
            raise ValueError("The saved current-imagery route is invalid.")
        lat, lon = point.get("lat"), point.get("lon")
        route_index = point.get("route_index")
        pano_id = point.get("pano_id")
        if (not isinstance(lat, (int, float)) or isinstance(lat, bool)
                or not isinstance(lon, (int, float)) or isinstance(lon, bool)
                or not valid_point(lat, lon)
                or not isinstance(route_index, int) or isinstance(route_index, bool)
                or route_index != index
                or not isinstance(pano_id, str) or not pano_id):
            raise ValueError("The saved current-imagery route is invalid.")
        route_ids[route_index] = pano_id

    seen_indices = set()
    seen_ids = set()
    seen_files = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("The saved current-imagery plan is invalid.")
        route_index = item.get("route_index")
        pano_id = item.get("pano_id")
        filename = item.get("file")
        estimated_bytes = item.get("estimated_bytes")
        try:
            estimated_bytes_value = float(estimated_bytes)
        except (OverflowError, TypeError, ValueError):
            estimated_bytes_value = math.nan
        if (not isinstance(route_index, int) or isinstance(route_index, bool)
                or route_index not in route_ids
                or route_ids[route_index] != pano_id
                or not isinstance(pano_id, str) or not pano_id
                or not isinstance(filename, str) or not filename
                or os.path.basename(filename) != filename
                or os.path.splitext(filename)[1].lower() != ".jpg"
                or not isinstance(estimated_bytes, (int, float))
                or isinstance(estimated_bytes, bool)
                or not math.isfinite(estimated_bytes_value)
                or estimated_bytes_value < 0):
            raise ValueError("The saved current-imagery plan is invalid.")
        if (route_index in seen_indices or pano_id in seen_ids
                or filename in seen_files):
            raise ValueError("The saved current-imagery plan contains duplicate items.")
        seen_indices.add(route_index)
        seen_ids.add(pano_id)
        seen_files.add(filename)

    data_path = os.path.join(tour_path, "tour_data.json")
    if os.path.isfile(data_path):
        with open(data_path, "r", encoding="utf-8") as data_file:
            tour_data = json.load(data_file)
        if not isinstance(tour_data, list):
            raise ValueError("Existing tour data is not a list.")
    else:
        tour_data = []

    saved_by_id = {
        entry.get("id"): entry
        for entry in tour_data
        if isinstance(entry, dict) and isinstance(entry.get("id"), str)
    }
    for item in items:
        saved = saved_by_id.get(item["pano_id"])
        is_saved = (
            isinstance(saved, dict)
            and saved.get("file") == item["file"]
            and os.path.isfile(os.path.join(tour_path, item["file"]))
        )
        if is_saved:
            width, height = saved.get("width"), saved.get("height")
            if (isinstance(width, int) and not isinstance(width, bool)
                    and isinstance(height, int) and not isinstance(height, bool)
                    and is_good_image(
                        os.path.join(tour_path, item["file"]), (width, height)
                    ) is False):
                is_saved = False
        item["status"] = "done" if is_saved else "pending"
        item.pop("error", None)

    saved_item_count = sum(
        1 for item in items if item.get("status") in ("done", "skipped")
    )
    if (info.get("state") == "complete"
            and not history_plan_is_incomplete(items, saved_item_count)):
        raise ValueError("This current-imagery tour is already complete.")

    place_name = info.get("place_name", tour_name)
    if not isinstance(place_name, str) or not place_name:
        info["place_name"] = tour_name
    return info, tour_data


def current_resume_worker(status, cancel, tour_name, tour_path):
    info, tour_data = load_current_resume_context(tour_name, tour_path)
    info["state"] = "downloading"
    version_info.stamp_info(info)
    write_json_atomic(os.path.join(tour_path, "tour_info.json"), info)
    pending_items = [
        item for item in info["items"]
        if item.get("status") != "done" and item.get("status") != "skipped"
    ]
    panos = [
        SimpleNamespace(id=item["pano_id"], image_sizes=[])
        for item in pending_items
    ]
    try:
        background_download_worker(
            status, cancel, tour_name, tour_path, panos,
            existing_data=tour_data, current_plan_info=info
        )
    except Exception:
        info["state"] = "incomplete"
        version_info.stamp_info(info)
        write_json_atomic(os.path.join(tour_path, "tour_info.json"), info)
        raise
    catalog_refresh(tour_name)


def history_resume_worker(status, cancel, tour_name, tour_path):
    info = load_tour_info(tour_path)
    if info.get("capture_year") is None and isinstance(info.get("items"), list):
        current_resume_worker(status, cancel, tour_name, tour_path)
        return
    _, scan_result, place_name, year_data, start_link, end_link, note = (
        load_history_resume_context(tour_name, tour_path)
    )
    history_download_worker(
        status, cancel, scan_result, place_name, [year_data],
        {str(year_data["year"]): tour_path}, "resume",
        start_link, end_link, note
    )
    catalog_refresh(tour_name)


def download_worker(status, cancel, tour_name, tour_path, pano_list,
                    start_link, end_link, start_point, end_point, note="",
                    place_name=None):
    items = []
    route = []
    for route_index, pano in enumerate(pano_list):
        estimated_bytes = math.ceil(
            estimate_panorama_bytes(pano, CONFIG["default_zoom_level"])
        )
        filename = f"pano_{route_index + 1:03d}.jpg"
        route.append({
            "route_index": route_index,
            "pano_id": pano.id,
            "lat": pano.lat,
            "lon": pano.lon,
        })
        items.append({
            "route_index": route_index,
            "pano_id": pano.id,
            "file": filename,
            "estimated_bytes": estimated_bytes,
            "status": "pending",
        })

    tour_info = {
        "capture_year": None,
        "place_name": clean_place_name(
            place_name if isinstance(place_name, str) else tour_name.replace("_", " ")
        ),
        "note": note,
        "state": "downloading",
        "start": {
            "lat": start_point[0], "lon": start_point[1], "link": start_link
        },
        "end": {
            "lat": end_point[0], "lon": end_point[1], "link": end_link
        },
        "route": route,
        "planned_count": len(items),
        "items": items,
    }
    version_info.stamp_info(tour_info)
    try:
        background_download_worker(
            status, cancel, tour_name, tour_path, pano_list,
            current_plan_info=tour_info
        )
    finally:
        catalog_refresh(tour_name)


def background_download_worker(status, cancel, tour_name, tour_path, pano_list,
                               existing_data=None, prepend=False,
                               current_plan_info=None):
    if cancel.is_set():
        if current_plan_info is not None:
            current_plan_info["state"] = "incomplete"
            os.makedirs(
                tour_path,
                exist_ok=(current_plan_info is None or existing_data is not None),
            )
            version_info.stamp_info(current_plan_info)
            write_json_atomic(
                os.path.join(tour_path, "tour_info.json"), current_plan_info
            )
        return

    tour_data = list(existing_data) if existing_data is not None else []
    tour_info = current_plan_info or load_tour_info(tour_path)
    year_tour = is_year_tour(tour_info, tour_data, os.path.basename(tour_path))
    if year_tour:
        plan_items = tour_info.get("plan", [])
        planned_items = {
            item["id"]: item
            for item in plan_items
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }
    elif current_plan_info is not None:
        planned_items = {
            item["pano_id"]: item
            for item in current_plan_info.get("items", [])
            if isinstance(item, dict) and isinstance(item.get("pano_id"), str)
        }
    else:
        planned_items = {}

    estimated_bytes = 0
    for pano in pano_list:
        planned_item = planned_items.get(pano.id)
        saved_estimate = (
            planned_item.get("estimated_bytes")
            if isinstance(planned_item, dict) else None
        )
        if (isinstance(saved_estimate, (int, float))
                and not isinstance(saved_estimate, bool)
                and math.isfinite(saved_estimate) and saved_estimate >= 0):
            estimated_bytes += saved_estimate
        else:
            estimated_bytes += estimate_panorama_bytes(
                pano, CONFIG["default_zoom_level"]
            )
    required_bytes = math.ceil(estimated_bytes * DISK_SPACE_SAFETY_FACTOR)
    free_bytes = shutil.disk_usage(TOURS_DIR).free
    if free_bytes < required_bytes:
        free_mb = free_bytes / MEBIBYTE
        required_mb = required_bytes / MEBIBYTE
        raise RuntimeError(
            f"Not enough disk space: {free_mb:.1f} MB free; "
            f"{required_mb:.1f} MB required (including 10% safety margin)."
        )

    os.makedirs(
        tour_path,
        exist_ok=(current_plan_info is None or existing_data is not None),
    )
    if current_plan_info is not None and existing_data is None:
        version_info.stamp_info(current_plan_info)
        write_json_atomic(
            os.path.join(tour_path, "tour_info.json"), current_plan_info
        )

    start_idx = len(tour_data)
    downloaded_data = []
    size_samples = []
    update_job_status(
        status, total=len(pano_list), current=0,
        message=f"Estimated image data: {estimated_bytes / MEBIBYTE:.1f} MB; disk space is available."
    )

    try:
        for i, candidate in enumerate(pano_list):
            if cancel.is_set():
                break

            planned_item = planned_items.get(candidate.id)
            if planned_item:
                filename = planned_item.get("file")
                if (not isinstance(filename, str)
                        or os.path.basename(filename) != filename
                        or os.path.splitext(filename)[1].lower() != ".jpg"):
                    raise ValueError(
                        f"Tour plan has an invalid image filename for {candidate.id}."
                    )
                if current_plan_info is not None:
                    planned_item["status"] = "downloading"
                    planned_item.pop("error", None)
                    current_plan_info["state"] = "downloading"
                    version_info.stamp_info(current_plan_info)
                    write_json_atomic(
                        os.path.join(tour_path, "tour_info.json"), current_plan_info
                    )
            else:
                idx_num = start_idx + i + 1
                used = {
                    entry["file"] for entry in tour_data + downloaded_data
                    if isinstance(entry, dict) and isinstance(entry.get("file"), str)
                }
                while (f"pano_{idx_num:03d}.jpg" in used
                       or os.path.exists(os.path.join(tour_path, f"pano_{idx_num:03d}.jpg"))):
                    idx_num += 1
                filename = f"pano_{idx_num:03d}.jpg"
            filepath = os.path.join(tour_path, filename)

            update_job_status(
                status, message=f"Downloading {filename} ({i + 1}/{len(pano_list)})..."
            )
            try:
                with TimeoutSession() as session:
                    try:
                        detail = streetview.find_panorama_by_id(
                            candidate.id, download_depth=True, session=session
                        )
                    except Exception:
                        detail = streetview.find_panorama_by_id(
                            candidate.id, download_depth=False, session=session
                        )
                if detail is None:
                    if current_plan_info is not None and planned_item:
                        planned_item["status"] = "unavailable"
                        planned_item["error"] = "Panorama is unavailable."
                        version_info.stamp_info(current_plan_info)
                        write_json_atomic(
                            os.path.join(tour_path, "tour_info.json"), current_plan_info
                        )
                    increment_job_count(status, "unavailable", i + 1)
                    continue
                zoom_level = configured_panorama_zoom(detail)
                download_result = download_one(
                    detail, filepath, zoom_level, quality=95
                )
            except Exception as error:
                if current_plan_info is not None and planned_item:
                    planned_item["status"] = "failed"
                    planned_item["error"] = str(error)
                    version_info.stamp_info(current_plan_info)
                    write_json_atomic(
                        os.path.join(tour_path, "tour_info.json"), current_plan_info
                    )
                increment_job_count(status, "failed", i + 1)
                if year_tour:
                    continue
                raise

            try:
                view_filename = os.path.splitext(filename)[0] + ".jpg"
                view_path = os.path.join(tour_path, "view", view_filename)
                view_copy_created = make_view_copy(filepath, view_path)

                image_size_bytes = os.path.getsize(filepath)
                if len(size_samples) < 2:
                    size_samples.append(image_size_bytes)
                if size_samples:
                    average_image_bytes = sum(size_samples) / len(size_samples)
                    remaining_images = len(pano_list) - i - 1
                    remaining_bytes = average_image_bytes * remaining_images
                    update_job_status(
                        status,
                        current=i + 1,
                        message=(
                            f"Saved {filename}; average image size: "
                            f"{average_image_bytes / MEBIBYTE:.1f} MB; estimated remaining: "
                            f"{remaining_bytes / MEBIBYTE:.1f} MB."
                        )
                    )

                if detail.depth is not None:
                    depth_dir = os.path.join(tour_path, "depth")
                    os.makedirs(depth_dir, exist_ok=True)
                    depth_filename = os.path.splitext(filename)[0] + ".npz"
                    save_depth(detail.depth, os.path.join(depth_dir, depth_filename))

                record = pano_record(detail, zoom_level)
                metadata_dir = os.path.join(tour_path, "meta")
                os.makedirs(metadata_dir, exist_ok=True)
                metadata_filename = os.path.splitext(filename)[0] + ".json"
                write_json_atomic(os.path.join(metadata_dir, metadata_filename), record)

                entry = {
                    "id": detail.id,
                    "file": filename,
                    "lat": detail.lat,
                    "lon": detail.lon,
                    "heading": detail.heading,
                    "links": [
                        {"id": link.pano.id, "direction": math.degrees(link.direction)}
                        for link in detail.links
                    ]
                }
                for field in (
                    "capture_year", "capture_month", "capture_date",
                    "capture_date_precision", "pitch", "roll", "width", "height"
                ):
                    if field != "capture_year" or year_tour:
                        entry[field] = record[field]
                route_index = planned_item.get("route_index") if planned_item else None
                if isinstance(route_index, int) and not isinstance(route_index, bool):
                    entry["route_index"] = route_index
                if view_copy_created:
                    entry["view_file"] = os.path.join(
                        "view", view_filename
                    ).replace(os.sep, "/")

                if current_plan_info is not None and planned_item:
                    tour_data = [
                        saved for saved in tour_data + downloaded_data
                        if not isinstance(saved, dict) or (
                            saved.get("id") != detail.id
                            and saved.get("file") != filename
                        )
                    ]
                    tour_data.append(entry)
                    tour_data.sort(
                        key=lambda saved: saved.get("route_index", 0)
                        if isinstance(saved, dict) else 0
                    )
                    downloaded_data = []
                    write_json_atomic(
                        os.path.join(tour_path, "tour_data.json"), tour_data
                    )
                else:
                    downloaded_data.append(entry)
                    ordered_data = (
                        list(reversed(downloaded_data)) + tour_data
                        if prepend else tour_data + downloaded_data
                    )
                    write_json_atomic(
                        os.path.join(tour_path, "tour_data.json"), ordered_data
                    )

                if existing_data is not None:
                    stamp_tour_folder(tour_path)
                if current_plan_info is not None and planned_item:
                    planned_item["status"] = (
                        "skipped" if download_result == "skipped" else "done"
                    )
                    planned_item.pop("error", None)
                    version_info.stamp_info(current_plan_info)
                    write_json_atomic(
                        os.path.join(tour_path, "tour_info.json"), current_plan_info
                    )
                increment_job_count(status, download_result, i + 1)
            except Exception as error:
                if current_plan_info is not None and planned_item:
                    planned_item["status"] = "failed"
                    planned_item["error"] = str(error)
                    version_info.stamp_info(current_plan_info)
                    write_json_atomic(
                        os.path.join(tour_path, "tour_info.json"), current_plan_info
                    )
                increment_job_count(status, "failed", i + 1)
                raise
    finally:
        if current_plan_info is not None:
            complete = all(
                item.get("status") in ("done", "skipped")
                for item in current_plan_info.get("items", [])
                if isinstance(item, dict)
            )
            current_plan_info["state"] = "complete" if complete else "incomplete"
            version_info.stamp_info(current_plan_info)
            write_json_atomic(
                os.path.join(tour_path, "tour_info.json"), current_plan_info
            )

    if cancel.is_set():
        update_job_status(status, message="Cancellation requested. Completed images were kept.")
    else:
        with jobs.JOB_LOCK:
            status["message"] = f"Completed! {status['counts']['done']} panoramas saved."
            status["finished_tours"].append(tour_name)

def make_view_copies_worker(status, cancel, tour_name, tour_path):
    json_file = os.path.join(tour_path, "tour_data.json")
    if not os.path.isdir(tour_path) or not os.path.isfile(json_file):
        raise FileNotFoundError("Tour not found.")
    with open(json_file, "r", encoding="utf-8") as file:
        tour_data = json.load(file)
    if not isinstance(tour_data, list):
        raise ValueError("Tour data must be a JSON list.")

    update_job_status(
        status, total=len(tour_data), current=0,
        message=f"Creating viewing copies for {tour_name}..."
    )
    view_dir = os.path.join(tour_path, "view")
    if os.path.islink(view_dir):
        raise ValueError("The tour's view directory must not be a symbolic link.")

    changed = False
    for index, entry in enumerate(tour_data):
        if cancel.is_set():
            break
        if not isinstance(entry, dict):
            raise ValueError(f"Tour entry {index + 1} is invalid.")
        filename = entry.get("file")
        if not isinstance(filename, str) or not filename or os.path.basename(filename) != filename:
            raise ValueError(f"Tour entry {index + 1} has an invalid image filename.")

        master_path = os.path.join(tour_path, filename)
        if not os.path.isfile(master_path):
            raise FileNotFoundError(f"Master image not found: {filename}")
        view_filename = os.path.splitext(filename)[0] + ".jpg"
        view_file = os.path.join("view", view_filename).replace(os.sep, "/")
        view_path = os.path.join(view_dir, view_filename)

        if entry.get("view_file") == view_file and os.path.isfile(view_path):
            increment_job_count(status, "skipped", index + 1)
            continue

        if make_view_copy(master_path, view_path):
            entry["view_file"] = view_file
            write_json_atomic(json_file, tour_data)
            changed = True
            increment_job_count(status, "done", index + 1)
        else:
            increment_job_count(status, "skipped", index + 1)

    if changed:
        stamp_tour_folder(tour_path)
        catalog_refresh(tour_name)

    if cancel.is_set():
        update_job_status(status, message="Cancellation requested. Completed viewing copies were kept.")
    else:
        with jobs.JOB_LOCK:
            status["message"] = (
                f"Completed! {status['counts']['done']} viewing copies created; "
                f"{status['counts']['skipped']} skipped."
            )
            status["finished_tours"].append(tour_name)

class StudioHandler(SimpleHTTPRequestHandler):
    def request_allowed(self):
        port = self.server.server_address[1]
        hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
        if self.headers.get("Host") not in hosts:
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin in {f"http://{h}" for h in hosts}

    def translate_path(self, path):
        # /tours/... রিকোয়েস্ট গেলে tours ফোল্ডার থেকে সার্ভ করবে, নাহলে studio ফোল্ডার থেকে
        parsed = unquote(urlparse(path).path)
        if parsed.startswith("/tours/"):
            root, rel = TOURS_DIR, parsed[len("/tours/"):]
        else:
            root, rel = STUDIO_DIR, parsed.lstrip("/") or "index.html"
        root = os.path.realpath(root)
        full = os.path.realpath(os.path.join(root, *rel.split("/")))
        try:
            inside = os.path.commonpath([root, full]) == root
        except ValueError:
            inside = False
        if inside and not os.path.exists(full) and os.path.basename(os.path.dirname(full)) == "view":
            full = os.path.join(os.path.dirname(os.path.dirname(full)), os.path.basename(full))
        return full if inside else os.path.join(root, "__not_found__")

    def send_json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def reject_year_tour_extension(self, tour_name):
        try:
            tour_path = safe_tour_path(tour_name)
        except ValueError:
            self.send_json({"ok": False, "error": "Invalid tour name."}, 400)
            return True
        try:
            year_tour = is_year_tour_folder(tour_path)
        except (OSError, ValueError) as error:
            self.send_json({
                "ok": False,
                "error": f"Could not inspect tour: {str(error)}"
            }, 500)
            return True
        if year_tour:
            self.send_json({
                "ok": False,
                "error": "Cannot extend or prepend a year-specific historical tour because it would mix capture years."
            }, 400)
            return True
        return False

    def log_message(self, format, *args):
        pass

    def trim_tour(self, payload, side):
        with jobs.JOB_LOCK:
            if jobs.job_status["active"]:
                return self.send_json({"ok": False, "error": "A download or processing operation is currently running."}, 409)
            return self._trim_tour_locked(payload, side)

    def _trim_tour_locked(self, payload, side):
        if side not in ("first", "last"):
            return self.send_json({"ok": False, "error": 'Side must be "first" or "last".'}, 400)

        tour_name = payload.get("name", "")
        try:
            t_path = safe_tour_path(tour_name)
        except ValueError:
            return self.send_json({"ok": False, "error": "Invalid tour name."}, 400)

        json_file = os.path.join(t_path, "tour_data.json")
        if not os.path.isdir(t_path) or not os.path.isfile(json_file):
            return self.send_json({"ok": False, "error": "Tour not found."}, 404)

        try:
            with open(json_file, "r", encoding="utf-8") as f:
                tour_data = json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            return self.send_json({"ok": False, "error": f"Could not read tour data: {str(e)}"}, 500)

        if not isinstance(tour_data, list) or len(tour_data) <= 1:
            return self.send_json({"ok": False, "error": "Cannot trim an image. Tours must keep at least one image."}, 400)

        try:
            tour_info = load_tour_info(t_path)
        except (json.JSONDecodeError, OSError, ValueError) as e:
            return self.send_json({"ok": False, "error": f"Could not read tour info: {str(e)}"}, 500)
        year_tour = is_year_tour(tour_info, tour_data, os.path.basename(t_path))

        removed_entry = tour_data[0] if side == "first" else tour_data[-1]
        filename = removed_entry.get("file") if isinstance(removed_entry, dict) else None
        if not filename or os.path.basename(filename) != filename:
            return self.send_json({"ok": False, "error": "The selected panorama has an invalid file reference."}, 500)

        filepath = os.path.join(t_path, filename)
        if not os.path.isfile(filepath):
            return self.send_json({"ok": False, "error": f"Selected panorama file not found: {filename}"}, 404)

        reduced_data = tour_data[1:] if side == "first" else tour_data[:-1]
        updated_tour_info = None
        if year_tour:
            updated_tour_info = copy.deepcopy(tour_info)
            route_index = removed_entry.get("route_index") if isinstance(removed_entry, dict) else None
            pano_id = removed_entry.get("id") if isinstance(removed_entry, dict) else None
            if isinstance(updated_tour_info.get("plan"), list):
                for item in updated_tour_info["plan"]:
                    if not isinstance(item, dict):
                        continue
                    if ((pano_id is not None and item.get("id") == pano_id)
                            or (isinstance(route_index, int) and not isinstance(route_index, bool)
                                and item.get("route_index") == route_index)):
                        item["status"] = "trimmed"
                        item["error"] = "Removed by Trim."

            missing_indices = updated_tour_info.get("missing_route_indices")
            if not isinstance(missing_indices, list):
                missing_indices = []
            missing_indices = {
                index for index in missing_indices
                if isinstance(index, int) and not isinstance(index, bool)
            }
            if isinstance(route_index, int) and not isinstance(route_index, bool):
                missing_indices.add(route_index)
            updated_tour_info["missing_route_indices"] = sorted(missing_indices)

            covered_indices = {
                entry.get("route_index") for entry in reduced_data
                if isinstance(entry, dict)
                and isinstance(entry.get("route_index"), int)
                and not isinstance(entry.get("route_index"), bool)
            }
            all_entries_indexed = all(
                isinstance(entry, dict)
                and isinstance(entry.get("route_index"), int)
                and not isinstance(entry.get("route_index"), bool)
                for entry in reduced_data
            )
            updated_tour_info["positions_covered"] = (
                len(covered_indices) if all_entries_indexed else len(reduced_data)
            )
            updated_tour_info["trimmed"] = True
            updated_tour_info["state"] = "incomplete"

        try:
            write_json_atomic(json_file, reduced_data)
            if updated_tour_info is not None:
                version_info.stamp_info(updated_tour_info)
                write_json_atomic(
                    os.path.join(t_path, "tour_info.json"), updated_tour_info
                )
        except OSError as e:
            rollback_errors = []
            try:
                write_json_atomic(json_file, tour_data)
            except OSError as restore_error:
                rollback_errors.append(f"tour data rollback failed: {str(restore_error)}")
            if updated_tour_info is not None:
                try:
                    write_json_atomic(os.path.join(t_path, "tour_info.json"), tour_info)
                except OSError as restore_error:
                    rollback_errors.append(f"tour info rollback failed: {str(restore_error)}")
            if os.path.exists(json_file + ".part"):
                try:
                    os.remove(json_file + ".part")
                except OSError as cleanup_error:
                    rollback_errors.append(f"temporary-file cleanup failed: {str(cleanup_error)}")
            error = f"Could not update tour data or info: {str(e)}"
            if rollback_errors:
                error += "; " + "; ".join(rollback_errors)
            return self.send_json({"ok": False, "error": error}, 500)

        try:
            os.remove(filepath)
        except OSError as e:
            restore_errors = []
            try:
                write_json_atomic(json_file, tour_data)
            except OSError as restore_error:
                restore_errors.append(f"tour data rollback failed: {str(restore_error)}")
            if updated_tour_info is not None:
                try:
                    write_json_atomic(os.path.join(t_path, "tour_info.json"), tour_info)
                except OSError as restore_error:
                    restore_errors.append(f"tour info rollback failed: {str(restore_error)}")
            error = f"Could not delete the selected panorama: {str(e)}"
            if restore_errors:
                error += "; " + "; ".join(restore_errors)
            return self.send_json({"ok": False, "error": error}, 500)

        if updated_tour_info is None:
            stamp_tour_folder(t_path)

        sidecar_errors = []
        sidecars = (
            ("meta", ".json", "metadata"),
            ("depth", ".npz", "depth map"),
            ("view", ".jpg", "viewing copy"),
        )
        for directory, extension, label in sidecars:
            sidecar_dir = os.path.join(t_path, directory)
            sidecar_path = os.path.join(
                sidecar_dir, os.path.splitext(filename)[0] + extension
            )
            if not os.path.islink(sidecar_dir) and os.path.isfile(sidecar_path):
                try:
                    os.remove(sidecar_path)
                except OSError as e:
                    sidecar_errors.append(
                        f"Panorama was trimmed, but its {label} could not be removed: {str(e)}"
                    )
        if sidecar_errors:
            return self.send_json({"ok": False, "error": "; ".join(sidecar_errors)}, 500)

        catalog_refresh(tour_name)
        self.send_json({"ok": True, "removed": filename, "side": side, "count": len(reduced_data)})

    def catalog_error(self, message, code, status):
        return self.send_json(
            {"ok": False, "error": message, "code": code},
            status
        )

    def catalog_repair(self, payload):
        if payload.get("action") != "move_aside":
            return self.catalog_error("Action must be move_aside.", "invalid_action", 400)
        with jobs.JOB_LOCK:
            if jobs.job_status["active"]:
                return self.catalog_error("A background job is running.", "job_active", 409)
            with catalog_core.CATALOG_LOCK:
                _, status = catalog_core.load_catalog(TOURS_DIR)
                if status != "damaged":
                    return self.catalog_error("The catalog is not damaged.", "not_damaged", 409)
                try:
                    moved_to = catalog_core.move_damaged_aside(TOURS_DIR)
                except OSError as error:
                    return self.catalog_error(
                        f"Could not move the damaged catalog aside: {error}",
                        "repair_failed",
                        500
                    )
        return self.send_json({"ok": True, "moved_to": moved_to})

    def catalog_sync(self):
        with jobs.JOB_LOCK:
            if jobs.job_status["active"]:
                return self.catalog_error("A background job is running.", "job_active", 409)
            with catalog_core.CATALOG_LOCK:
                catalog, status = catalog_core.load_catalog(TOURS_DIR)
                if status == "damaged":
                    return self.catalog_error("The catalog is damaged.", "catalog_damaged", 409)
                changed = 0
                try:
                    names = sorted(os.listdir(TOURS_DIR))
                except OSError as error:
                    return self.catalog_error(f"Could not list tours: {error}", "sync_failed", 500)
                for name in names:
                    if name.startswith(tour_removal.DELETING_PREFIX):
                        continue
                    tour_path = os.path.join(TOURS_DIR, name)
                    if not tour_removal.is_recognized_tour_folder(tour_path):
                        continue
                    try:
                        entry = read_catalog_entry(name, tour_path)
                    except (OSError, UnicodeError, ValueError, TypeError, KeyError) as error:
                        LOGGER.warning("Could not catalog tour %s: %s", name, error)
                        continue
                    if catalog_core.upsert_seen_on_disk(catalog, entry):
                        changed += 1
                if changed:
                    try:
                        catalog_core.save_catalog(TOURS_DIR, catalog)
                    except OSError as error:
                        return self.catalog_error(
                            f"Could not save catalog: {error}",
                            "sync_failed",
                            500
                        )
                return self.send_json({
                    "ok": True,
                    "changed": changed,
                    "count": len(catalog["entries"])
                })

    def catalog_import(self, payload):
        try:
            imported, report = catalog_core.clean_document(payload.get("document"))
        except ValueError as error:
            return self.catalog_error(str(error), "invalid_catalog", 400)
        with jobs.JOB_LOCK:
            if jobs.job_status["active"]:
                return self.catalog_error("A background job is running.", "job_active", 409)
            with catalog_core.CATALOG_LOCK:
                local, status = catalog_core.load_catalog(TOURS_DIR)
                if status == "damaged":
                    return self.catalog_error("The catalog is damaged.", "catalog_damaged", 409)
                merged, merge_report = catalog_core.merge_import(local, imported)
                try:
                    catalog_core.save_catalog(TOURS_DIR, merged)
                except OSError as error:
                    return self.catalog_error(
                        f"Could not save catalog: {error}",
                        "import_failed",
                        500
                    )
        return self.send_json({
            "ok": True,
            "added": merge_report["added"],
            "kept_local": merge_report["kept_local"],
            "skipped": report["rejected"]
        })

    def catalog_note(self, payload):
        key, error = request_utils.text_field(payload, "key", max_len=200)
        if error or not catalog_core.valid_key(key):
            return self.catalog_error(error or "Invalid catalog key.", "invalid_key", 400)
        is_route_note = "note" in payload
        if is_route_note == ("backup_note" in payload):
            return self.catalog_error(
                "Provide either 'note' or 'backup_note'.", "invalid_note", 400
            )
        note_field = "note" if is_route_note else "backup_note"
        note, error = request_utils.text_field(
            payload, note_field, max_len=1000, required=False
        )
        if error:
            return self.catalog_error(error, "invalid_note", 400)
        with jobs.JOB_LOCK:
            if jobs.job_status["active"]:
                return self.catalog_error("A background job is running.", "job_active", 409)
            with catalog_core.CATALOG_LOCK:
                catalog, status = catalog_core.load_catalog(TOURS_DIR)
                if status == "damaged":
                    return self.catalog_error("The catalog is damaged.", "catalog_damaged", 409)
                entry = catalog_core.find_entry(catalog, key)
                if entry is None:
                    return self.catalog_error("Catalog entry not found.", "not_in_catalog", 404)
                if is_route_note:
                    try:
                        tour_path = safe_tour_path(key)
                    except ValueError as path_error:
                        return self.catalog_error(str(path_error), "invalid_key", 400)
                    original_info = None
                    info_changed = False
                    info_path = os.path.join(tour_path, "tour_info.json")
                    if os.path.isdir(tour_path) and os.path.isfile(info_path):
                        try:
                            original_info = load_tour_info(tour_path)
                        except (OSError, UnicodeError, ValueError) as info_error:
                            return self.catalog_error(
                                f"Could not read tour metadata: {info_error}",
                                "note_failed",
                                500
                            )
                        if original_info.get("note", "") != note:
                            updated_info = copy.deepcopy(original_info)
                            updated_info["note"] = note
                            try:
                                write_json_atomic(info_path, updated_info)
                                info_changed = True
                            except OSError as save_error:
                                return self.catalog_error(
                                    f"Could not save tour metadata: {save_error}",
                                    "note_failed",
                                    500
                                )
                    catalog_changed = entry.get("note", "") != note
                    if catalog_changed:
                        entry["note"] = note
                    if info_changed or catalog_changed:
                        try:
                            catalog_core.save_catalog(TOURS_DIR, catalog)
                        except OSError as save_error:
                            rollback_error = None
                            if info_changed:
                                try:
                                    write_json_atomic(info_path, original_info)
                                except OSError as error:
                                    rollback_error = error
                            message = f"Could not save catalog: {save_error}"
                            if rollback_error:
                                message += f" Tour metadata rollback also failed: {rollback_error}"
                            return self.catalog_error(message, "note_failed", 500)
                elif entry.get("backup_note") != note:
                    entry["backup_note"] = note
                    try:
                        catalog_core.save_catalog(TOURS_DIR, catalog)
                    except OSError as save_error:
                        return self.catalog_error(
                            f"Could not save catalog: {save_error}",
                            "note_failed",
                            500
                        )
        return self.send_json({"ok": True})

    def catalog_remove(self, payload):
        if not tour_removal.confirm_ok(payload.get("confirm")):
            return self.catalog_error(
                "Type DELETE TOUR to confirm.", "confirm_required", 400
            )
        key, error = request_utils.text_field(payload, "key", max_len=200)
        if error or not catalog_core.valid_key(key):
            return self.catalog_error(error or "Invalid catalog key.", "invalid_key", 400)
        with jobs.JOB_LOCK:
            with catalog_core.CATALOG_LOCK:
                catalog, status = catalog_core.load_catalog(TOURS_DIR)
                if status == "damaged":
                    return self.catalog_error("The catalog is damaged.", "catalog_damaged", 409)
                if catalog_core.find_entry(catalog, key) is None:
                    return self.catalog_error("Catalog entry not found.", "not_in_catalog", 404)
                if os.path.lexists(os.path.join(TOURS_DIR, key)):
                    return self.catalog_error(
                        "The tour is still on disk.", "on_disk", 409
                    )
                if jobs.job_status["active"]:
                    return self.catalog_error("A background job is running.", "job_active", 409)
                catalog_core.remove_entry(catalog, key)
                try:
                    catalog_core.save_catalog(TOURS_DIR, catalog)
                except OSError as error:
                    return self.catalog_error(
                        f"Could not save catalog: {error}",
                        "remove_failed",
                        500
                    )
        return self.send_json({"ok": True})

    def remove_tour(self, payload):
        action = payload.get("action")
        if action not in ("offload", "delete"):
            return self.catalog_error(
                "Action must be offload or delete.", "invalid_action", 400
            )
        if not tour_removal.confirm_ok(payload.get("confirm")):
            return self.catalog_error(
                "Type DELETE TOUR to confirm.", "confirm_required", 400
            )
        name, error = request_utils.text_field(payload, "name")
        if error:
            return self.catalog_error(error, "invalid_name", 400)
        backup_note, error = request_utils.text_field(
            payload, "backup_note", max_len=1000, required=False
        )
        if error:
            return self.catalog_error(error, "invalid_note", 400)
        try:
            root = os.path.realpath(TOURS_DIR)
            candidate_path = os.path.abspath(os.path.join(root, name))
            if os.path.dirname(candidate_path) == root and os.path.islink(candidate_path):
                return self.catalog_error(
                    "Folder is not a recognized tour.", "not_a_tour", 409
                )
            tour_path = safe_tour_path(name)
        except ValueError as error:
            return self.catalog_error(str(error), "invalid_name", 400)
        if not os.path.exists(tour_path) or not os.path.isdir(tour_path):
            return self.catalog_error("Tour folder is not on disk.", "not_on_disk", 404)
        if not tour_removal.is_recognized_tour_folder(tour_path):
            return self.catalog_error("Folder is not a recognized tour.", "not_a_tour", 409)

        with jobs.JOB_LOCK:
            if jobs.job_status["active"]:
                return self.catalog_error("A background job is running.", "job_active", 409)
            with catalog_core.CATALOG_LOCK:
                catalog, status = catalog_core.load_catalog(TOURS_DIR)
                if status == "damaged":
                    return self.catalog_error("The catalog is damaged.", "catalog_damaged", 409)
                if os.path.islink(candidate_path):
                    return self.catalog_error(
                        "Folder is not a recognized tour.", "not_a_tour", 409
                    )
                if not os.path.exists(tour_path) or not os.path.isdir(tour_path):
                    return self.catalog_error("Tour folder is not on disk.", "not_on_disk", 404)
                if not tour_removal.is_recognized_tour_folder(tour_path):
                    return self.catalog_error(
                        "Folder is not a recognized tour.", "not_a_tour", 409
                    )

                if action == "offload":
                    try:
                        entry = read_catalog_entry(name, tour_path)
                        catalog_core.upsert_seen_on_disk(catalog, entry)
                        catalog_core.mark_offloaded(catalog, name, backup_note)
                        catalog_core.save_catalog(TOURS_DIR, catalog)
                    except (OSError, UnicodeError, ValueError, TypeError, KeyError) as error:
                        return self.catalog_error(
                            f"Could not save offload record: {error}",
                            "offload_failed",
                            500
                        )
                    verified, verified_status = catalog_core.load_catalog(TOURS_DIR)
                    saved_entry = catalog_core.find_entry(verified, name)
                    if (verified_status != "ok" or saved_entry is None
                            or not saved_entry.get("offloaded_at")):
                        return self.catalog_error(
                            "The offload record could not be verified; the tour was not removed.",
                            "offload_unverified",
                            500
                        )
                    result = tour_removal.two_phase_remove(tour_path)
                    if result["stage"] == "rename":
                        saved_entry["offloaded_at"] = None
                        try:
                            catalog_core.save_catalog(TOURS_DIR, verified)
                        except OSError as rollback_error:
                            LOGGER.error("Could not revert offload record for %s: %s", name, rollback_error)
                        return self.catalog_error(
                            result.get("error") or "Could not remove the tour folder.",
                            "remove_failed",
                            500
                        )
                else:
                    catalog_core.remove_entry(catalog, name)
                    try:
                        catalog_core.save_catalog(TOURS_DIR, catalog)
                    except OSError as error:
                        return self.catalog_error(
                            f"Could not save catalog before deletion: {error}",
                            "remove_failed",
                            500
                        )
                    result = tour_removal.two_phase_remove(tour_path)
                    if result["stage"] == "rename":
                        return self.catalog_error(
                            result.get("error") or "Could not remove the tour folder.",
                            "remove_failed",
                            500
                        )
                return self.send_json({
                    "ok": True,
                    "action": action,
                    "stage": result["stage"],
                    "leftover": result.get("leftover")
                })

    def do_GET(self):
        if not self.request_allowed():
            return self.send_error(403)
        parsed = urlparse(self.path)
        if parsed.path == "/api/ping":
            self.send_json(instance_probe.ping_payload(version_info.APP_VERSION))
        elif parsed.path == "/api/browse-folder":
            if READ_ONLY:
                return self.send_json({
                    "ok": False,
                    "error": "Viewer-only mode: changes are disabled.",
                    "code": "read_only"
                }, 403)
            if FOLDER_PICKER is not None:
                try:
                    with FOLDER_PICKER_LOCK:
                        selected = FOLDER_PICKER(TOURS_DIR)
                except (TimeoutError, RuntimeError) as error:
                    return self.send_json({"ok": False, "error": f"Folder picker unavailable: {str(error)}"}, 500)
            else:
                try:
                    import tkinter as tk
                    from tkinter import filedialog
                except ImportError:
                    return self.send_json({
                        "ok": False,
                        "error": "A folder dialog is not available here. Type the path instead.",
                        "code": "picker_unavailable"
                    }, 501)
                try:
                    with FOLDER_PICKER_LOCK:
                        root = tk.Tk()
                        try:
                            root.withdraw()
                            root.attributes("-topmost", True)
                            selected = filedialog.askdirectory(
                                parent=root,
                                title="Select Tours Directory",
                                initialdir=TOURS_DIR
                            )
                        finally:
                            root.destroy()
                except Exception as error:
                    return self.send_json({"ok": False, "error": f"Folder picker unavailable: {str(error)}"}, 500)
            if selected:
                self.send_json({"ok": True, "path": selected})
            else:
                self.send_json({"ok": False, "cancelled": True})
        elif parsed.path == "/api/config":
            with jobs.JOB_LOCK:
                config = dict(CONFIG)
            self.send_json({
                "ok": True,
                "config": config,
                "capabilities": {
                    "read_only": bool(READ_ONLY),
                    "folder_picker": bool(
                        FOLDER_PICKER or importlib.util.find_spec("tkinter") is not None
                    )
                }
            })
        elif parsed.path == "/api/history/result":
            scan_id = parse_qs(parsed.query).get("scan_id", [""])[0]
            if not scan_id:
                return self.send_json({"ok": False, "error": "A scan_id is required."}, 400)
            result = get_history_scan_result(scan_id)
            if result is None:
                return self.send_json({"ok": False, "error": "Scan result not found or expired."}, 404)
            self.send_json(result)
        elif parsed.path == "/api/place-route":
            name = parse_qs(parsed.query).get("name", [""])[0].strip()
            if not name:
                return self.send_json({"ok": False, "error": "A tour name or catalog key is required."}, 400)
            try:
                route = _resolve_place_route(name)
            except OSError as error:
                LOGGER.warning("Could not read saved place route for %s: %s", name, error)
                return self.send_json({"ok": False, "error": "Could not read the saved route."}, 500)
            if route is None:
                return self.send_json({"ok": False, "error": "Tour or catalog entry not found."}, 404)
            route.pop("_route", None)
            self.send_json(route)
        elif parsed.path == "/api/tour-siblings":
            tour_name = parse_qs(parsed.query).get("name", [""])[0].strip()
            if not tour_name:
                return self.send_json({"ok": False, "error": "A tour name is required."}, 400)
            try:
                tour_path = safe_tour_path(tour_name)
            except ValueError as error:
                return self.send_json({"ok": False, "error": str(error)}, 400)
            if not os.path.isdir(tour_path):
                return self.send_json({"ok": False, "error": "Tour folder not found."}, 404)

            def read_tour_data(folder):
                data_path = os.path.join(folder, "tour_data.json")
                if not tour_file_exists(folder, "tour_data.json"):
                    return []
                try:
                    with open(data_path, "r", encoding="utf-8") as data_file:
                        data = json.load(data_file)
                except (OSError, UnicodeError, json.JSONDecodeError):
                    return []
                return data if isinstance(data, list) else []

            try:
                current_info = (
                    load_tour_info(tour_path)
                    if tour_file_exists(tour_path, "tour_info.json") else {}
                )
            except (OSError, ValueError):
                current_info = {}
            current_data = read_tour_data(tour_path)
            current_year = tour_capture_year(tour_name, current_info, current_data)
            siblings = []
            if current_year is not None:
                for sibling_name in sorted(os.listdir(TOURS_DIR)):
                    if sibling_name == tour_name:
                        continue
                    try:
                        sibling_path = safe_tour_path(sibling_name)
                    except ValueError:
                        continue
                    if not os.path.isdir(sibling_path):
                        continue
                    sibling_data_path = os.path.join(sibling_path, "tour_data.json")
                    sibling_info_path = os.path.join(sibling_path, "tour_info.json")
                    if not os.path.isfile(sibling_data_path) and not os.path.isfile(sibling_info_path):
                        continue
                    try:
                        sibling_info = (
                            load_tour_info(sibling_path)
                            if tour_file_exists(sibling_path, "tour_info.json") else {}
                        )
                    except (OSError, ValueError):
                        sibling_info = {}
                    sibling_data = read_tour_data(sibling_path)
                    sibling_year = tour_capture_year(
                        sibling_name, sibling_info, sibling_data
                    )
                    if (sibling_year is None or sibling_year == current_year
                            or not tours_share_place(
                                tour_name, current_info, sibling_name, sibling_info
                            )):
                        continue
                    scan_id = sibling_info.get("scan_id")
                    siblings.append({
                        "folder_name": sibling_name,
                        "capture_year": sibling_year,
                        "count": len(sibling_data),
                        "scan_id": scan_id if isinstance(scan_id, str) else None
                    })
            siblings.sort(key=lambda item: (item["capture_year"], item["folder_name"].casefold()))
            current_scan_id = current_info.get("scan_id")
            current_place_name = current_info.get("place_name")
            self.send_json({
                "current": {
                    "folder_name": tour_name,
                    "capture_year": current_year,
                    "place_name": current_place_name if isinstance(current_place_name, str) else None,
                    "scan_id": current_scan_id if isinstance(current_scan_id, str) else None
                },
                "siblings": siblings
            })
        elif parsed.path == "/api/catalog/export":
            catalog, status = catalog_status()
            if status == "damaged":
                return self.catalog_error(
                    "The catalog is damaged.", "catalog_damaged", 409
                )
            body = json.dumps(
                catalog, ensure_ascii=False, indent=2, sort_keys=True
            ).encode("utf-8")
            filename = f"streetview-catalog-{time.strftime('%Y%m%d')}.json"
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header(
                "Content-Disposition",
                f'attachment; filename="{filename}"'
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path == "/api/tours":
            tours = []
            catalog, catalog_state = catalog_status()
            catalog_probe = copy.deepcopy(catalog)
            catalog_dirty = False
            on_disk_names = []
            for name in sorted(os.listdir(TOURS_DIR)):
                if name.startswith(tour_removal.DELETING_PREFIX):
                    continue
                t_path = os.path.join(TOURS_DIR, name)
                json_file = os.path.join(t_path, "tour_data.json")
                info_file = os.path.join(t_path, "tour_info.json")
                if not tour_removal.is_recognized_tour_folder(t_path):
                    continue

                on_disk_names.append(name)
                data_read_error = False
                if os.path.isfile(json_file):
                    try:
                        with open(json_file, "r", encoding="utf-8") as data_file:
                            data = json.load(data_file)
                    except (OSError, UnicodeError, ValueError):
                        data = []
                        data_read_error = True
                    else:
                        if not isinstance(data, list):
                            data = []
                            data_read_error = True
                else:
                    data = []
                try:
                    tour_info = load_tour_info(t_path)
                except (OSError, UnicodeError, ValueError):
                    tour_info = {}
                if not data and not tour_info and not data_read_error:
                    continue

                try:
                    has_view_copies, needs_view_copies = tour_view_copy_flags(t_path, data)
                except (OSError, TypeError, ValueError):
                    has_view_copies, needs_view_copies = False, False
                size_bytes = tour_folder_size_bytes(t_path)
                route = tour_info.get("route", [])
                quality = tour_info.get("quality")
                zoom_level = quality.get("zoom") if isinstance(quality, dict) else None
                if not isinstance(zoom_level, int) or isinstance(zoom_level, bool):
                    first_entry = data[0] if data else None
                    width = first_entry.get("width") if isinstance(first_entry, dict) else None
                    if isinstance(width, (int, float)) and not isinstance(width, bool) and width > 0:
                        zoom_level = 5 if width >= 12000 else 4 if width >= 6000 else 3
                    else:
                        zoom_level = None
                start = data[0] if data else (
                    route[0] if isinstance(route, list) and route
                    else tour_info.get("start", {})
                )
                end = data[-1] if data else (
                    route[-1] if isinstance(route, list) and route
                    else tour_info.get("end", {})
                )
                tour = {
                    "name": name,
                    "count": len(data),
                    "size_mb": round(size_bytes / (1024 * 1024), 1),
                    "start_lat": start.get("lat") if isinstance(start, dict) else None,
                    "start_lon": start.get("lon") if isinstance(start, dict) else None,
                    "end_lat": end.get("lat") if isinstance(end, dict) else None,
                    "end_lon": end.get("lon") if isinstance(end, dict) else None,
                    "has_view_copies": has_view_copies,
                    "needs_view_copies": needs_view_copies,
                    "zoom_level": zoom_level
                }
                catalog_entry = catalog_core.find_entry(catalog, name)
                backup_note = catalog_entry.get("backup_note", "") if catalog_entry else ""
                tour["backup_note"] = backup_note if isinstance(backup_note, str) else ""
                for field in ("capture_year", "place_name", "state"):
                    if field in tour_info:
                        tour[field] = tour_info[field]
                plan = tour_info.get("plan")
                has_plan = isinstance(plan, list)
                if not has_plan:
                    plan = tour_info.get("items")
                    has_plan = isinstance(plan, list)
                tour["incomplete"] = (
                    ("state" in tour_info and tour_info["state"] != "complete")
                    or (has_plan and tour_info.get("state") != "complete")
                    or tour_info_plan_is_incomplete(tour_info, len(data))
                )
                capture_year = tour_capture_year(name, tour_info, data)
                if capture_year is not None:
                    tour["capture_year"] = capture_year
                    if not isinstance(tour.get("place_name"), str) or not tour["place_name"].strip():
                        tour["place_name"] = tour_base_name(name).replace("_", " ").strip()

                note = tour_info.get("note")
                if not isinstance(note, str) or not note.strip():
                    note = catalog_entry.get("note", "") if catalog_entry else ""
                tour["note"] = note[:500] if isinstance(note, str) else ""
                tour["offloaded"] = False
                try:
                    tour["place_key"] = place_update.place_key(name, tour_info)
                    entry = catalog_entry_from_files(name, tour_info, data, size_bytes)
                    if catalog_core.upsert_seen_on_disk(catalog_probe, entry):
                        catalog_dirty = True
                except (OSError, ValueError, TypeError, KeyError) as error:
                    tour["place_key"] = ""
                    LOGGER.warning("Could not build catalog entry for %s: %s", name, error)
                tours.append(tour)

            offloaded = []
            for entry in catalog_core.split_library(catalog, on_disk_names):
                offloaded_entry = dict(entry)
                offloaded_entry["place_key"] = place_update.place_key(
                    entry["key"], {"place_name": entry.get("place_name")}
                )
                offloaded.append(offloaded_entry)
            self.send_json({
                "tours": tours,
                "catalog": {
                    "state": catalog_state,
                    "count": len(catalog["entries"]),
                    "dirty": catalog_dirty
                },
                "offloaded": offloaded
            })
        elif parsed.path == "/api/status":
            with jobs.JOB_LOCK:
                status = dict(jobs.job_status)
                status["counts"] = dict(jobs.job_status["counts"])
                status["finished_tours"] = list(jobs.job_status["finished_tours"])
                status["result"] = copy.deepcopy(jobs.job_status["result"])
                status["free_bytes"] = shutil.disk_usage(TOURS_DIR).free
            self.send_json(status)
        elif parsed.path == "/api/backgrounds":
            bg_dir = os.path.join(STUDIO_DIR, "backgrounds")
            exts = (".jpg", ".jpeg", ".png", ".webp")
            files = (
                [f"/backgrounds/{fn}" for fn in sorted(os.listdir(bg_dir)) if fn.lower().endswith(exts)]
                if os.path.isdir(bg_dir) else []
            )
            self.send_json({"images": files})
        elif parsed.path == "/api/audio":
            audio_files = list_audio_files()
            selected = get_selected_audio(audio_files)
            audio_url = f"/audio/{quote(selected)}" if selected else None
            self.send_json({
                "available": audio_url is not None,
                "url": audio_url,
                "files": audio_files,
                "selected": selected
            })
        else:
            super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if not self.request_allowed():
            return self.send_error(403)
        if READ_ONLY:
            return self.send_json({
                "ok": False,
                "error": "Viewer-only mode: changes are disabled.",
                "code": "read_only"
            }, 403)
        if parsed.path != "/api/upload-audio" and not self.headers.get("Content-Type", "").startswith("application/json"):
            return self.send_json({"ok": False, "error": "JSON requests only."}, 415)
        if parsed.path == "/api/upload-audio":
            length = int(self.headers.get("Content-Length", 0))
            self.upload_audio(length)
            return
        max_body_bytes = (
            catalog_core.MAX_IMPORT_BYTES + 4096
            if parsed.path == "/api/catalog/import"
            else request_utils.DEFAULT_MAX_BODY
        )
        payload, body_error = request_utils.read_json_body(
            self.headers, self.rfile, max_bytes=max_body_bytes
        )
        if body_error:
            message, code = body_error
            return self.send_json({
                "ok": False,
                "error": message,
                "code": "bad_request"
            }, code)
        if DOWNLOADER_IMPORT_ERROR and parsed.path in NEEDS_DOWNLOADER:
            return self.send_json({
                "ok": False,
                "error": "This install is viewer-only (missing: "
                + DOWNLOADER_IMPORT_ERROR + ")."
            }, 501)

        if parsed.path == "/api/catalog/repair":
            return self.catalog_repair(payload)
        if parsed.path == "/api/catalog/sync":
            return self.catalog_sync()
        if parsed.path == "/api/catalog/import":
            return self.catalog_import(payload)
        if parsed.path == "/api/catalog/note":
            return self.catalog_note(payload)
        if parsed.path == "/api/catalog/remove":
            return self.catalog_remove(payload)
        if parsed.path == "/api/tour/remove":
            return self.remove_tour(payload)
        if parsed.path == "/api/delete":
            return self.catalog_error(
                "Use /api/tour/remove.", "gone", 410
            )

        if parsed.path == "/api/cancel":
            with jobs.JOB_LOCK:
                if not jobs.job_status["active"]:
                    return self.send_json({"ok": False, "error": "No background job is running."}, 409)
                jobs.CANCEL.set()
                jobs.job_status["cancel_requested"] = True
            self.send_json({"ok": True, "message": "Cancellation requested."})

        elif parsed.path == "/api/select-audio":
            filename = payload.get("filename", "")
            files = list_audio_files()
            if not isinstance(filename, str) or filename not in files:
                return self.send_json({"ok": False, "error": "Select an available audio file."}, 400)
            try:
                save_selected_audio(filename)
            except OSError as e:
                return self.send_json({"ok": False, "error": f"Could not save audio selection: {str(e)}"}, 500)
            self.send_json({"ok": True, "selected": filename})

        elif parsed.path == "/api/delete-audio":
            filename = payload.get("filename", "")
            files = list_audio_files()
            if not isinstance(filename, str) or filename not in files:
                return self.send_json({"ok": False, "error": "Select an available audio file."}, 400)
            try:
                os.remove(os.path.join(AUDIO_DIR, filename))
                remaining_files = list_audio_files()
                selected = get_selected_audio(remaining_files)
                save_selected_audio(selected or "")
            except OSError as e:
                return self.send_json({"ok": False, "error": f"Could not remove audio file: {str(e)}"}, 500)
            self.send_json({"ok": True, "files": remaining_files, "selected": selected})

        elif parsed.path == "/api/config":
            with jobs.JOB_LOCK:
                if jobs.job_status["active"]:
                    return self.send_json({"ok": False, "error": "A background job is running. Settings can be changed after it finishes."}, 409)

                tours_directory = str(payload.get("tours_directory", CONFIG["tours_directory"])).strip()
                if not tours_directory:
                    return self.send_json({"ok": False, "error": "Tours directory cannot be empty."}, 400)
                try:
                    bg_interval = max(1000, int(payload.get("bg_slide_interval_ms", CONFIG["bg_slide_interval_ms"])))
                    zen_timeout = max(500, int(payload.get("zen_mode_timeout_ms", CONFIG["zen_mode_timeout_ms"])))
                    zoom_level = int(payload.get("default_zoom_level", CONFIG["default_zoom_level"]))
                except (TypeError, ValueError):
                    return self.send_json({"ok": False, "error": "Numeric settings contain invalid values."}, 400)
                if zoom_level not in (3, 4, 5):
                    return self.send_json({"ok": False, "error": "Default zoom level must be 3, 4, or 5."}, 400)

                next_config = {
                    "tours_directory": tours_directory,
                    "bg_slide_interval_ms": bg_interval,
                    "zen_mode_timeout_ms": zen_timeout,
                    "default_zoom_level": zoom_level
                }
                try:
                    temp_config = CONFIG_FILE + ".tmp"
                    with open(temp_config, "w", encoding="utf-8") as f:
                        json.dump(next_config, f, indent=2)
                        f.flush()
                        os.fsync(f.fileno())
                    os.replace(temp_config, CONFIG_FILE)
                except OSError as e:
                    if os.path.exists(CONFIG_FILE + ".tmp"):
                        os.remove(CONFIG_FILE + ".tmp")
                    return self.send_json({"ok": False, "error": f"Could not save config.json: {str(e)}"}, 500)

                CONFIG.clear()
                CONFIG.update(next_config)
                globals()["TOURS_DIR"] = resolve_tours_directory(CONFIG["tours_directory"])
                os.makedirs(TOURS_DIR, exist_ok=True)
                self.send_json({"ok": True, "config": CONFIG})

        elif parsed.path == "/api/view-copies":
            tour_name = payload.get("name", "")
            if not isinstance(tour_name, str) or not tour_name:
                return self.send_json({"ok": False, "error": "Select a tour."}, 400)
            try:
                tour_path = safe_tour_path(tour_name)
            except ValueError:
                return self.send_json({"ok": False, "error": "Invalid tour name."}, 400)
            if not os.path.isdir(tour_path) or not os.path.isfile(os.path.join(tour_path, "tour_data.json")):
                return self.send_json({"ok": False, "error": "Tour not found."}, 404)

            def work(status, cancel):
                make_view_copies_worker(status, cancel, tour_name, tour_path)

            if not jobs.start_job("view-copies", tour_name, work):
                return self.send_json({"ok": False, "error": "A background job is already running."}, 409)
            self.send_json({"ok": True})

        elif parsed.path == "/api/delete-view-copies":
            tour_name = payload.get("name", "")
            if not isinstance(tour_name, str) or not tour_name:
                return self.send_json({"ok": False, "error": "Select a tour."}, 400)
            with jobs.JOB_LOCK:
                if jobs.job_status["active"]:
                    return self.send_json({"ok": False, "error": "Wait for the running job to finish."}, 409)
                try:
                    tour_path = safe_tour_path(tour_name)
                except ValueError:
                    return self.send_json({"ok": False, "error": "Invalid tour name."}, 400)
                json_file = os.path.join(tour_path, "tour_data.json")
                if not os.path.isdir(tour_path) or not os.path.isfile(json_file):
                    return self.send_json({"ok": False, "error": "Tour not found."}, 404)
                try:
                    with open(json_file, "r", encoding="utf-8") as file:
                        tour_data = json.load(file)
                except (json.JSONDecodeError, OSError) as error:
                    return self.send_json({"ok": False, "error": f"Could not read tour data: {error}"}, 500)
                if not isinstance(tour_data, list):
                    return self.send_json({"ok": False, "error": "Tour data must be a JSON list."}, 500)

                changed = False
                for entry in tour_data:
                    if isinstance(entry, dict) and "view_file" in entry:
                        del entry["view_file"]
                        changed = True
                if changed:
                    try:
                        write_json_atomic(json_file, tour_data)
                        stamp_tour_folder(tour_path)
                    except OSError as error:
                        return self.send_json({"ok": False, "error": f"Could not update tour data: {error}"}, 500)

                view_dir = os.path.join(tour_path, "view")
                try:
                    if os.path.islink(view_dir):
                        os.remove(view_dir)
                    elif os.path.isdir(view_dir):
                        shutil.rmtree(view_dir)
                    elif os.path.exists(view_dir):
                        return self.send_json({"ok": False, "error": "The tour's view path is not a directory."}, 500)
                except OSError as error:
                    return self.send_json({"ok": False, "error": f"Could not delete viewing copies: {error}"}, 500)
                if not changed:
                    stamp_tour_folder(tour_path)
                catalog_refresh(tour_name)
                self.send_json({"ok": True})

        elif parsed.path == "/api/history/scan":
            name = payload.get("name", "")
            if not isinstance(name, str) or not name.strip():
                return self.send_json({"ok": False, "error": "A place name is required."}, 400)
            name = name.strip()
            reference_place_key = payload.get("reference_place_key")
            if reference_place_key is not None and (
                not isinstance(reference_place_key, str) or len(reference_place_key) > 200
            ):
                return self.send_json({
                    "ok": False,
                    "error": "Reference place key must be text of at most 200 characters."
                }, 400)
            if isinstance(reference_place_key, str):
                reference_place_key = reference_place_key.strip() or None
            (start_lat, start_lon), error = parse_point_link(payload.get("start_link", ""), "Start")
            if error:
                return self.send_json({"ok": False, "error": error}, 400)

            via_links = payload.get("via_links", [])
            if via_links is None:
                via_links = []
            if not isinstance(via_links, list):
                return self.send_json({"ok": False, "error": "Via points must be a list of full Maps links."}, 400)
            if any(not isinstance(link, str) for link in via_links):
                return self.send_json({"ok": False, "error": "Via points must be full Maps links."}, 400)
            via_links = [link.strip() for link in via_links if link.strip()]
            end_link = payload.get("end_link", "")
            if (not isinstance(end_link, str) or not end_link.strip()) and via_links:
                end_link = via_links.pop()
            (end_lat, end_lon), error = parse_point_link(end_link, "End")
            if error:
                return self.send_json({"ok": False, "error": error}, 400)

            points = [(start_lat, start_lon)]
            for index, link in enumerate(via_links, 1):
                (via_lat, via_lon), error = parse_point_link(link, f"Via point {index}")
                if error:
                    return self.send_json({"ok": False, "error": error}, 400)
                points.append((via_lat, via_lon))
            points.append((end_lat, end_lon))

            note = payload.get("note", "")
            if note is None:
                note = ""
            if not isinstance(note, str):
                return self.send_json({"ok": False, "error": "Note must be text."}, 400)

            def work(status, cancel):
                history_scan_worker(
                    status, cancel, name, note, points, reference_place_key
                )

            if not jobs.start_job("history_scan", name, work):
                return self.send_json({"ok": False, "error": "A background job is already running."}, 409)
            self.send_json({"ok": True})

        elif parsed.path == "/api/history/download":
            mode = payload.get("mode")
            if mode not in (None, "", "add_new_years"):
                return self.send_json({
                    "ok": False,
                    "error": "Unknown historical download mode.",
                    "code": "bad_mode"
                }, 400)
            add_new_years = mode == "add_new_years"
            requested_conflict_mode = payload.get("conflict_mode")
            if add_new_years and requested_conflict_mode not in (None, ""):
                return self.send_json({
                    "ok": False,
                    "error": "Conflict modes are not allowed when adding new years.",
                    "code": "bad_mode"
                }, 400)

            scan_id = payload.get("scan_id")
            if not isinstance(scan_id, str) or not scan_id.strip():
                return self.send_json({"ok": False, "error": "A scan_id is required."}, 400)
            scan_result = get_history_scan_result(scan_id.strip())
            if scan_result is None:
                return self.send_json({"ok": False, "error": "Scan result not found or expired."}, 404)

            name = payload.get("name")
            if not isinstance(name, str) or not name.strip():
                return self.send_json({"ok": False, "error": "A place name is required."}, 400)
            place_name = name.strip()
            base_name = sanitize_folder_name(place_name)
            if add_new_years:
                expected_place_key = place_update.place_key(place_name, {})
                reference = scan_result.get("reference")
                if (
                    not isinstance(reference, dict)
                    or reference.get("place_key") != expected_place_key
                ):
                    return self.send_json({
                        "ok": False,
                        "error": "The scan does not reference this saved place.",
                        "code": "place_mismatch"
                    }, 400)

            requested_years = payload.get("years")
            if not isinstance(requested_years, list) or not requested_years:
                return self.send_json({"ok": False, "error": "Select at least one capture year."}, 400)
            if any(not isinstance(year, int) or isinstance(year, bool) for year in requested_years):
                return self.send_json({"ok": False, "error": "Capture years must be integers."}, 400)
            if len(set(requested_years)) != len(requested_years):
                return self.send_json({"ok": False, "error": "Capture years must not be duplicated."}, 400)

            available_years = {
                year.get("year"): year for year in scan_result.get("years", [])
                if isinstance(year, dict) and isinstance(year.get("year"), int)
                and not isinstance(year.get("year"), bool)
            }
            if any(year not in available_years for year in requested_years):
                return self.send_json({"ok": False, "error": "One or more selected years are not in this scan."}, 400)
            if not isinstance(scan_result.get("route"), list) or not scan_result["route"]:
                return self.send_json({"ok": False, "error": "The scan has no route to download."}, 400)

            try:
                selected_years = []
                folders = {}
                for year in requested_years:
                    year_data = available_years[year]
                    history_year_plan(year_data, len(scan_result["route"]))
                    folder_name = f"{base_name}__{year}"
                    folder_path = safe_tour_path(folder_name)
                    selected_years.append(year_data)
                    folders[str(year)] = folder_path
            except ValueError as error:
                return self.send_json({"ok": False, "error": str(error)}, 400)

            conflict_mode = requested_conflict_mode
            if conflict_mode not in (None, "", "redo_backup", "resume"):
                return self.send_json({
                    "ok": False,
                    "error": "Conflict mode must be redo_backup or resume.",
                    "code": "bad_mode"
                }, 400)
            if conflict_mode == "":
                conflict_mode = None

            if add_new_years:
                existing_folders = [
                    {
                        "folder": os.path.basename(folders[str(year_data["year"])]),
                        "year": year_data["year"]
                    }
                    for year_data in selected_years
                    if os.path.lexists(folders[str(year_data["year"])])
                ]
                if existing_folders:
                    return self.send_json({
                        "ok": False,
                        "error": "One or more selected year folders already exist.",
                        "code": "year_exists",
                        "details": existing_folders
                    }, 409)

                catalog, catalog_state = catalog_status()
                place_key = place_update.place_key(place_name, {})
                if catalog_state == "ok":
                    selected_year_set = {
                        year_data["year"] for year_data in selected_years
                    }
                    offloaded = [
                        {"key": entry["key"], "year": entry.get("capture_year")}
                        for entry in catalog.get("entries", [])
                        if entry.get("capture_year") in selected_year_set
                        and place_update.place_key(
                            entry["key"], {"place_name": entry.get("place_name")}
                        ) == place_key
                    ]
                    if offloaded:
                        return self.send_json({
                            "ok": False,
                            "error": "One or more selected years are already offloaded.",
                            "code": "year_offloaded",
                            "details": offloaded
                        }, 409)

            existing = []
            existing_details = []
            for year_data in selected_years:
                year = year_data["year"]
                folder_name = os.path.basename(folders[str(year)])
                if not os.path.lexists(folders[str(year)]):
                    continue
                try:
                    info = load_tour_info(folders[str(year)])
                except (OSError, ValueError, json.JSONDecodeError):
                    info = {}
                plan = info.get("plan")
                can_resume = (
                    info.get("capture_year") == year
                    and isinstance(plan, list) and bool(plan)
                )
                if can_resume:
                    try:
                        validated_plan = copy.deepcopy(plan)
                        validate_resumable_history_plan(
                            validated_plan, year, len(scan_result["route"])
                        )
                        data_path = os.path.join(folders[str(year)], "tour_data.json")
                        if os.path.isfile(data_path):
                            with open(data_path, "r", encoding="utf-8") as data_file:
                                existing_data = json.load(data_file)
                            if not isinstance(existing_data, list):
                                raise ValueError("Existing tour data is not a list.")
                        else:
                            existing_data = []
                        validate_resumable_history_data(existing_data, validated_plan, year)
                        if (info.get("state") == "complete"
                                and not history_plan_is_incomplete(
                                    validated_plan, len(existing_data)
                                )):
                            can_resume = False
                    except (OSError, ValueError, json.JSONDecodeError):
                        can_resume = False
                existing.append(folder_name)
                existing_details.append({
                    "folder": folder_name,
                    "year": year,
                    "state": info.get("state", "unknown"),
                    "can_resume": can_resume
                })

            if existing and conflict_mode is None:
                return self.send_json({
                    "ok": False,
                    "existing": existing,
                    "details": existing_details,
                    "error": "One or more historical year folders already exist."
                }, 409)
            if conflict_mode == "resume" and any(
                not item["can_resume"] for item in existing_details
            ):
                return self.send_json({
                    "ok": False,
                    "existing": existing,
                    "details": existing_details,
                    "error": "Only incomplete historical year folders with a saved plan can be resumed."
                }, 409)

            start_link = payload.get("start_link", "")
            end_link = payload.get("end_link", "")
            note = payload.get("note", scan_result.get("note", ""))
            if not isinstance(start_link, str) or not isinstance(end_link, str) or not isinstance(note, str):
                return self.send_json({"ok": False, "error": "Route links and note must be text."}, 400)

            via_links = payload.get("via_links", [])
            if via_links is None:
                via_links = []
            if not isinstance(via_links, list) or len(via_links) > 20:
                return self.send_json({
                    "ok": False,
                    "error": "Via points must be a list of at most 20 full Maps links."
                }, 400)
            via = []
            for index, link in enumerate(via_links, 1):
                if not isinstance(link, str) or len(link) > 2000:
                    return self.send_json({
                        "ok": False,
                        "error": "Each via point must be text of at most 2000 characters."
                    }, 400)
                (via_lat, via_lon), error = parse_point_link(
                    link, f"Via point {index}"
                )
                if error:
                    return self.send_json({"ok": False, "error": error}, 400)
                via.append({
                    "lat": via_lat,
                    "lon": via_lon,
                    "link": link.strip()
                })

            def work(status, cancel):
                history_download_worker(
                    status, cancel, scan_result, place_name, selected_years,
                    folders, conflict_mode, start_link, end_link, note, via=via
                )

            if not jobs.start_job("history_download", place_name, work):
                return self.send_json({"ok": False, "error": "A background job is already running."}, 409)
            self.send_json({"ok": True})

        elif parsed.path == "/api/history/resume":
            name = payload.get("name")
            if not isinstance(name, str) or not name.strip():
                return self.send_json({"ok": False, "error": "A tour name is required."}, 400)
            name = name.strip()
            try:
                tour_path = safe_tour_path(name)
            except ValueError as error:
                return self.send_json({"ok": False, "error": str(error)}, 400)
            if not os.path.isdir(tour_path):
                return self.send_json({"ok": False, "error": "Tour not found."}, 404)
            try:
                info = load_tour_info(tour_path)
                if info.get("capture_year") is None and isinstance(info.get("items"), list):
                    load_current_resume_context(name, tour_path)
                else:
                    load_history_resume_context(name, tour_path)
            except (OSError, ValueError, json.JSONDecodeError) as error:
                return self.send_json({"ok": False, "error": str(error)}, 409)

            def work(status, cancel):
                history_resume_worker(status, cancel, name, tour_path)

            if not jobs.start_job("history_resume", name, work):
                return self.send_json({"ok": False, "error": "A background job is already running."}, 409)
            self.send_json({"ok": True})

        elif parsed.path == "/api/verify":
            tour_name = payload.get("name")
            if not isinstance(tour_name, str) or not tour_name.strip():
                return self.send_json({"ok": False, "error": "A tour name is required."}, 400)
            tour_name = tour_name.strip()
            try:
                tour_path = safe_tour_path(tour_name)
            except ValueError as error:
                return self.send_json({"ok": False, "error": str(error)}, 400)
            if not os.path.isdir(tour_path):
                return self.send_json({"ok": False, "error": "Tour folder not found."}, 404)

            def work(status, cancel):
                verify_tour_worker(status, cancel, tour_name, tour_path)

            if not jobs.start_job("verify", tour_name, work):
                return self.send_json({"ok": False, "error": "A background job is already running."}, 409)
            self.send_json({"ok": True})

        elif parsed.path == "/api/scan":
            (s_lat, s_lon), error = parse_point_link(payload.get("start_link", ""), "Start")
            if error:
                return self.send_json({"ok": False, "error": error}, 400)
            (e_lat, e_lon), error = parse_point_link(payload.get("end_link", ""), "End")
            if error:
                return self.send_json({"ok": False, "error": error}, 400)
            report = {}
            panos = trace_road_panos(s_lat, s_lon, e_lat, e_lon, max_limit=250, report=report)
            error = trace_failure_message(report)
            if error:
                missing_pano = (
                    report.get("stop") == "no_start_pano"
                    or (report.get("stop") != "lookup_failed" and report.get("end_pano_found") is False)
                )
                code = 404 if missing_pano else 422
                return self.send_json({"ok": False, "error": error, "report": report}, code)
            zoom = CONFIG["default_zoom_level"]
            est_mb = round(
                sum(estimate_panorama_bytes(pano, zoom) for pano in panos) / MEBIBYTE,
                1
            )
            self.send_json({
                "ok": True,
                "count": len(panos),
                "est_mb": est_mb,
                "report": report,
                "destination_reached": report["stop"] == "reached"
            })

        elif parsed.path == "/api/download":
            requested_name = payload.get("name", "")
            if not isinstance(requested_name, str) or not requested_name.strip():
                return self.send_json({"ok": False, "error": "A place name is required."}, 400)
            place_name = clean_place_name(requested_name)
            if not place_name:
                return self.send_json({"ok": False, "error": "A place name is required."}, 400)
            tour_name = sanitize_folder_name(place_name)
            (s_lat, s_lon), error = parse_point_link(payload.get("start_link", ""), "Start")
            if error:
                return self.send_json({"ok": False, "error": error}, 400)
            (e_lat, e_lon), error = parse_point_link(payload.get("end_link", ""), "End")
            if error:
                return self.send_json({"ok": False, "error": error}, 400)
            note = payload.get("note", "")
            if note is None:
                note = ""
            if not isinstance(note, str) or len(note) > 1000:
                return self.send_json({
                    "ok": False,
                    "error": "Route note must be text of at most 1000 characters."
                }, 400)
            try:
                limit = int(payload.get("limit", 50))
            except (TypeError, ValueError):
                return self.send_json({"ok": False, "error": "Image count must be a positive number."}, 400)
            if limit < 1:
                return self.send_json({"ok": False, "error": "Image count must be a positive number."}, 400)

            def work(status, cancel):
                tour_path = safe_tour_path(tour_name)
                if os.path.exists(tour_path):
                    raise FileExistsError("A tour with this name already exists. Choose another name.")
                update_job_status(status, message="Tracing road...")
                report = {}
                panos = trace_road_panos(
                    s_lat, s_lon, e_lat, e_lon, max_limit=limit,
                    report=report, cancel=cancel
                )
                if report["stop"] == "cancelled":
                    return
                error = trace_failure_message(report)
                if error:
                    raise RuntimeError(error)
                download_worker(
                    status, cancel, tour_name, tour_path, panos,
                    payload.get("start_link", ""), payload.get("end_link", ""),
                    (s_lat, s_lon), (e_lat, e_lon), note,
                    place_name=place_name
                )

            if not jobs.start_job("download", tour_name, work):
                return self.send_json({"ok": False, "error": "A background job is already running."}, 409)
            self.send_json({"ok": True})

        elif parsed.path == "/api/extend":
            tour_name = payload.get("name", "")
            if self.reject_year_tour_extension(tour_name):
                return
            try:
                extra_count = int(payload.get("extra", 20))
            except (TypeError, ValueError):
                return self.send_json({"ok": False, "error": "Image count must be a positive number."}, 400)
            if extra_count < 1:
                return self.send_json({"ok": False, "error": "Image count must be a positive number."}, 400)
            end_link = payload.get("end_link", "")
            (e_lat, e_lon), error = parse_point_link(end_link, "End", optional=True)
            if error:
                return self.send_json({"ok": False, "error": error}, 400)
            has_destination = e_lat is not None and e_lon is not None

            def work(status, cancel):
                tour_path = safe_tour_path(tour_name)
                json_file = os.path.join(tour_path, "tour_data.json")
                if not os.path.isfile(json_file):
                    raise FileNotFoundError("Tour not found.")
                with open(json_file, "r", encoding="utf-8") as f:
                    existing_data = json.load(f)
                if not isinstance(existing_data, list):
                    raise ValueError("Tour data must be a JSON list.")
                if is_year_tour(load_tour_info(tour_path), existing_data, tour_name):
                    raise ValueError(
                        "Cannot extend or prepend a year-specific historical tour because it would mix capture years."
                    )
                if not existing_data:
                    raise ValueError("Tour has no ending panorama to extend from.")

                last = existing_data[-1]
                if not isinstance(last, dict) or not valid_tour_point(last.get("lat"), last.get("lon")):
                    raise ValueError("Tour's ending panorama has missing or out-of-range coordinates.")
                prev = existing_data[-2] if len(existing_data) >= 2 else last
                if not isinstance(prev, dict) or not valid_tour_point(prev.get("lat"), prev.get("lon")):
                    raise ValueError("Tour's previous panorama has missing or out-of-range coordinates.")
                last_bearing = get_bearing(prev["lat"], prev["lon"], last["lat"], last["lon"]) if len(existing_data) >= 2 else math.degrees(last["heading"])
                skip_ids = {item["id"] for item in existing_data}
                update_job_status(status, message="Tracing route ahead...")
                report = {}
                panos = trace_road_panos(
                    last["lat"], last["lon"],
                    end_lat=e_lat, end_lon=e_lon,
                    initial_bearing=last_bearing,
                    max_limit=extra_count + 1,
                    skip_ids=set(), report=report, cancel=cancel
                )
                if report["stop"] == "cancelled":
                    return
                error = trace_failure_message(
                    report, has_destination,
                    start_label="tour's ending panorama"
                )
                if error:
                    raise RuntimeError(error)
                new_panos = [p for p in panos if p.id not in skip_ids][:extra_count]
                if not new_panos:
                    raise RuntimeError("No further panoramas found ahead.")
                background_download_worker(status, cancel, tour_name, tour_path, new_panos, existing_data)
                catalog_refresh(tour_name)

            if not jobs.start_job("extend", tour_name, work):
                return self.send_json({"ok": False, "error": "A background job is already running."}, 409)
            self.send_json({"ok": True})

        elif parsed.path == "/api/prepend":
            tour_name = payload.get("name", "")
            if self.reject_year_tour_extension(tour_name):
                return
            try:
                extra_count = int(payload.get("extra", 20))
            except (TypeError, ValueError):
                return self.send_json({"ok": False, "error": "Image count must be a positive number."}, 400)
            if extra_count < 1:
                return self.send_json({"ok": False, "error": "Image count must be a positive number."}, 400)
            end_link = payload.get("end_link", "")
            (e_lat, e_lon), error = parse_point_link(end_link, "End", optional=True)
            if error:
                return self.send_json({"ok": False, "error": error}, 400)
            has_destination = e_lat is not None and e_lon is not None

            def work(status, cancel):
                tour_path = safe_tour_path(tour_name)
                json_file = os.path.join(tour_path, "tour_data.json")
                if not os.path.isdir(tour_path) or not os.path.isfile(json_file):
                    raise FileNotFoundError("Tour not found.")
                with open(json_file, "r", encoding="utf-8") as f:
                    existing_data = json.load(f)
                if not isinstance(existing_data, list):
                    raise ValueError("Tour data must be a JSON list.")
                if is_year_tour(load_tour_info(tour_path), existing_data, tour_name):
                    raise ValueError(
                        "Cannot extend or prepend a year-specific historical tour because it would mix capture years."
                    )
                if not existing_data:
                    raise ValueError("Tour has no starting panorama to prepend from.")

                first = existing_data[0]
                if not isinstance(first, dict) or not valid_tour_point(first.get("lat"), first.get("lon")):
                    raise ValueError("Tour's starting panorama has missing or out-of-range coordinates.")
                if len(existing_data) >= 2:
                    second = existing_data[1]
                    if not isinstance(second, dict) or not valid_tour_point(second.get("lat"), second.get("lon")):
                        raise ValueError("Tour's next panorama has missing or out-of-range coordinates.")
                    forward_bearing = get_bearing(first["lat"], first["lon"], existing_data[1]["lat"], existing_data[1]["lon"])
                else:
                    forward_bearing = math.degrees(first.get("heading", 0))
                backward_bearing = (forward_bearing + 180) % 360
                existing_ids = {item.get("id") for item in existing_data if isinstance(item, dict)}
                update_job_status(status, message="Tracing route behind...")
                report = {}
                panos = trace_road_panos(
                    first["lat"], first["lon"],
                    end_lat=e_lat, end_lon=e_lon,
                    initial_bearing=backward_bearing,
                    max_limit=extra_count + 1, report=report, cancel=cancel
                )
                if report["stop"] == "cancelled":
                    return
                error = trace_failure_message(
                    report, has_destination,
                    start_label="tour's starting panorama"
                )
                if error:
                    raise RuntimeError(error)
                new_panos = [p for p in panos if p.id not in existing_ids][:extra_count]
                if not new_panos:
                    raise RuntimeError("No further panoramas found behind the tour start.")
                background_download_worker(status, cancel, tour_name, tour_path, new_panos, existing_data, True)
                catalog_refresh(tour_name)

            if not jobs.start_job("prepend", tour_name, work):
                return self.send_json({"ok": False, "error": "A background job is already running."}, 409)
            self.send_json({"ok": True})

        elif parsed.path in ("/api/trim", "/api/trim-last"):
            side = payload.get("side", "last") if parsed.path == "/api/trim" else "last"
            self.trim_tour(payload, side)

        elif parsed.path == "/api/rename":
            old_name, error = request_utils.text_field(payload, "old_name")
            if error:
                return self.send_json({"ok": False, "error": error}, 400)
            requested_name, error = request_utils.text_field(payload, "new_name")
            if error:
                return self.send_json({"ok": False, "error": error}, 400)
            place_name = clean_place_name(requested_name)
            if not place_name:
                return self.send_json({"ok": False, "error": "A place name is required."}, 400)
            with jobs.JOB_LOCK:
                if jobs.job_status["active"]:
                    return self.send_json({"ok": False, "error": "Wait for the running job to finish."}, 409)
                try:
                    old_path = safe_tour_path(old_name)
                except ValueError:
                    return self.send_json({"ok": False, "error": "Invalid tour name."}, 400)
                if not os.path.isdir(old_path):
                    return self.send_json({"ok": False, "error": "Tour folder not found."}, 404)

                info_path = os.path.join(old_path, "tour_info.json")
                had_info = os.path.isfile(info_path)
                try:
                    info = load_tour_info(old_path)
                    capture_year = tour_capture_year(
                        old_name, info, read_tour_data(old_path)
                    )
                except (OSError, UnicodeError, ValueError) as error:
                    return self.send_json({"ok": False, "error": str(error)}, 409)
                folder_name = sanitize_folder_name(place_name)
                if capture_year is not None:
                    folder_name += f"__{capture_year}"
                try:
                    new_path = safe_tour_path(folder_name)
                except ValueError:
                    return self.send_json({"ok": False, "error": "Invalid tour name."}, 400)

                same_folder = os.path.normcase(os.path.realpath(old_path)) == \
                    os.path.normcase(os.path.realpath(new_path))
                if not same_folder and os.path.exists(new_path):
                    return self.send_json(
                        {"ok": False, "error": "Invalid name or destination already exists."},
                        400
                    )

                try:
                    with catalog_core.CATALOG_LOCK:
                        catalog, catalog_state = catalog_core.load_catalog(TOURS_DIR)
                        if catalog_state == "damaged":
                            return self.catalog_error(
                                "The catalog is damaged.", "catalog_damaged", 409
                            )
                        old_entry = catalog_core.find_entry(catalog, old_name)
                        destination_entry = catalog_core.find_entry(catalog, folder_name)
                        if destination_entry is not None and destination_entry is not old_entry:
                            return self.send_json({
                                "ok": False,
                                "error": "A catalog entry already uses that tour name."
                            }, 409)

                        original_info = copy.deepcopy(info)
                        moved = False
                        try:
                            if not same_folder:
                                os.rename(old_path, new_path)
                                moved = True
                            if had_info:
                                info["place_name"] = place_name
                                write_json_atomic(
                                    os.path.join(new_path, "tour_info.json"), info
                                )
                            catalog_core.rename_entry(
                                catalog, old_name, folder_name, place_name
                            )
                            refreshed = read_catalog_entry(folder_name, new_path)
                            refreshed["place_name"] = place_name
                            catalog_core.upsert_seen_on_disk(catalog, refreshed)
                            catalog_core.save_catalog(TOURS_DIR, catalog)
                        except (OSError, UnicodeError, ValueError, TypeError, KeyError) as error:
                            rollback_errors = []
                            if had_info and os.path.isdir(new_path):
                                try:
                                    write_json_atomic(
                                        os.path.join(new_path, "tour_info.json"),
                                        original_info
                                    )
                                except (OSError, UnicodeError, TypeError, ValueError) as rollback_error:
                                    rollback_errors.append(str(rollback_error))
                            if moved:
                                try:
                                    os.rename(new_path, old_path)
                                except OSError as rollback_error:
                                    rollback_errors.append(str(rollback_error))
                            detail = str(error)
                            if rollback_errors:
                                detail += " Rollback also failed: " + "; ".join(rollback_errors)
                            LOGGER.error("Tour rename failed for %s: %s", old_name, detail)
                            return self.send_json({
                                "ok": False,
                                "error": f"Could not synchronize tour rename: {detail}"
                            }, 500)
                except (OSError, UnicodeError, ValueError, TypeError, KeyError) as error:
                    LOGGER.warning("Tour rename failed for %s: %s", old_name, error)
                    return self.send_json({
                        "ok": False, "error": f"Could not rename tour: {error}"
                    }, 500)
                self.send_json({"ok": True})

        elif parsed.path == "/api/open-folder":
            tour_name, error = request_utils.text_field(payload, "name")
            if error:
                return self.send_json({"ok": False, "error": error}, 400)
            try:
                tour_path = safe_tour_path(tour_name)
            except ValueError:
                return self.send_json({"ok": False, "error": "Invalid tour name."}, 400)
            if not os.path.isdir(tour_path):
                return self.send_json({"ok": False, "error": "Tour folder not found."}, 404)
            try:
                if os.name == "nt":
                    os.startfile(tour_path)
                elif sys.platform == "darwin":
                    subprocess.Popen(["open", tour_path])
                else:
                    subprocess.Popen(["xdg-open", tour_path])
            except (OSError, ValueError) as error:
                return self.send_json(
                    {"ok": False, "error": f"Could not open tour folder: {error}"},
                    500
                )
            return self.send_json({"ok": True})

    def upload_audio(self, content_length):
        if content_length <= 0 or content_length > MAX_AUDIO_UPLOAD_BYTES + 1024 * 1024:
            return self.send_json({"ok": False, "error": "Audio upload must be no larger than 100 MB."}, 413)

        content_type = self.headers.get("Content-Type", "")
        if not content_type.lower().startswith("multipart/form-data;"):
            return self.send_json({"ok": False, "error": "Upload an audio file using multipart form data."}, 400)
        try:
            message = BytesParser(policy=policy.default).parsebytes(
                f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("ascii") +
                self.rfile.read(content_length)
            )
        except (UnicodeEncodeError, ValueError):
            return self.send_json({"ok": False, "error": "Invalid audio upload request."}, 400)
        if not message.is_multipart():
            return self.send_json({"ok": False, "error": "Upload an audio file using multipart form data."}, 400)

        upload = next((
            part for part in message.iter_parts()
            if part.get_content_disposition() == "form-data" and
            part.get_param("name", header="content-disposition") == "file"
        ), None)
        if upload is None:
            return self.send_json({"ok": False, "error": "Choose an audio file to upload."}, 400)

        filename = upload.get_filename()
        if not filename:
            return self.send_json({"ok": False, "error": "The uploaded file has no filename."}, 400)
        filename = os.path.basename(filename.replace("\\", "/"))
        if any(char in '<>:"/\\|?*' or ord(char) < 32 for char in filename):
            return self.send_json({"ok": False, "error": "The uploaded filename contains unsupported characters."}, 400)
        if not filename.lower().endswith(AUDIO_EXTENSIONS):
            return self.send_json({"ok": False, "error": "Audio files must use .mp3, .ogg, or .wav."}, 400)

        contents = upload.get_payload(decode=True) or b""
        if not contents:
            return self.send_json({"ok": False, "error": "The selected audio file is empty."}, 400)
        if len(contents) > MAX_AUDIO_UPLOAD_BYTES:
            return self.send_json({"ok": False, "error": "Audio upload must be no larger than 100 MB."}, 413)

        os.makedirs(AUDIO_DIR, exist_ok=True)
        destination = os.path.join(AUDIO_DIR, filename)
        if os.path.exists(destination):
            return self.send_json({"ok": False, "error": "An audio file with this name already exists."}, 409)

        try:
            with open(destination, "xb") as audio_file:
                audio_file.write(contents)
            save_selected_audio(filename)
        except OSError as e:
            if os.path.isfile(destination):
                os.remove(destination)
            return self.send_json({"ok": False, "error": f"Could not save audio file: {str(e)}"}, 500)

        self.send_json({"ok": True, "filename": filename, "files": list_audio_files()})

def create_http_server():
    for port in range(PORT, 65536):
        try:
            return ThreadingHTTPServer(("127.0.0.1", port), StudioHandler)
        except OSError as error:
            if error.errno != errno.EADDRINUSE and getattr(error, "winerror", None) not in (10048, 10013):
                raise
    raise OSError(f"No available localhost port from {PORT} through 65535.")

def sweep_deleting_startup():
    if READ_ONLY:
        return []
    leftovers = tour_removal.sweep_deleting(TOURS_DIR)
    if leftovers:
        LOGGER.warning(
            "Tour deletion cleanup left these folders for a later startup: %s",
            ", ".join(leftovers)
        )
    return leftovers

def main(argv):
    headless_requested = (
        "--headless" in (argv or [])
        or os.environ.get("STUDIO_HEADLESS") == "1"
    )
    mode = control_core.pick_run_mode(getattr(sys, "frozen", False), argv, os.environ)
    setup_log_file()
    if READ_ONLY:
        print("Viewer-only mode active")

    port = instance_probe.find_running_instance(range(PORT, PORT + 10))
    if port:
        if not headless_requested:
            webbrowser.open(f"http://localhost:{port}")
        return

    if not READ_ONLY:
        sweep_deleting_startup()
    server = create_http_server()
    port = server.server_address[1]
    print(f"StreetView Studio v{version_info.APP_VERSION} running at http://localhost:{port}")

    if mode == "window":
        try:
            import control_window
        except ImportError:
            mode = "headless"
        else:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                control_window.run_control_window(
                    server, port, TOURS_DIR, job_is_active, jobs.CANCEL.set,
                    on_ready=set_folder_picker
                )
            except Exception:
                import traceback
                traceback.print_exc()
                while True:
                    time.sleep(3600)
            return

    if not headless_requested and (
        getattr(sys, "frozen", False)
        or os.environ.get("STUDIO_OPEN_BROWSER") == "1"
    ):
        threading.Thread(
            target=webbrowser.open,
            args=(f"http://localhost:{port}",),
            daemon=True
        ).start()
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()

if __name__ == "__main__":
    main(sys.argv[1:])

            