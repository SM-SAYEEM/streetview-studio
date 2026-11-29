import os
import re
import json
import math
import errno
import shutil
import sys
import threading
import time
import tkinter as tk
import uuid
import webbrowser
from tkinter import filedialog
from email import policy
from email.parser import BytesParser
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from PIL import Image
from urllib.parse import urlparse, parse_qs, quote, unquote
from streetlevel import streetview
import jobs
from download_one import download_one
import inventory
from helpers import (
    TimeoutSession,
    extract_coords,
    pano_record,
    save_depth,
    valid_point,
    write_json_atomic,
)
from match_core import meters
from view_copy import make_view_copy

PORT = 8080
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
    else:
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

os.makedirs(STUDIO_DIR, exist_ok=True)
os.makedirs(TOURS_DIR, exist_ok=True)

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

def load_tour_info(tour_path):
    info_path = os.path.join(tour_path, "tour_info.json")
    if not os.path.isfile(info_path):
        return {}
    with open(info_path, "r", encoding="utf-8") as info_file:
        info = json.load(info_file)
    if not isinstance(info, dict):
        raise ValueError("Tour info must be a JSON object.")
    return info

def is_year_tour(tour_info, tour_data):
    return tour_info.get("capture_year") is not None or any(
        isinstance(entry, dict) and entry.get("capture_year") is not None
        for entry in tour_data
    )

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


def history_scan_worker(status, cancel, name, note, points):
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

    store_history_scan_result(result)
    update_job_status(
        status,
        result={"scan_id": scan_id},
        message=no_history_message or "Historical inventory scan complete."
    )


def background_download_worker(status, cancel, tour_name, tour_path, pano_list,
                               existing_data=None, prepend=False):
    if cancel.is_set():
        return
    estimated_bytes = sum(estimate_panorama_bytes(pano) for pano in pano_list)
    required_bytes = math.ceil(estimated_bytes * DISK_SPACE_SAFETY_FACTOR)
    free_bytes = shutil.disk_usage(TOURS_DIR).free
    if free_bytes < required_bytes:
        free_mb = free_bytes / MEBIBYTE
        required_mb = required_bytes / MEBIBYTE
        raise RuntimeError(
            f"Not enough disk space: {free_mb:.1f} MB free; "
            f"{required_mb:.1f} MB required (including 10% safety margin)."
        )

    os.makedirs(tour_path, exist_ok=True)
    tour_data = list(existing_data) if existing_data is not None else []
    tour_info = load_tour_info(tour_path)
    year_tour = is_year_tour(tour_info, tour_data)
    planned_items = {
        item["id"]: item
        for item in tour_info.get("plan", [])
        if isinstance(item, dict)
        and isinstance(item.get("id"), str)
    }
    start_idx = len(tour_data)
    downloaded_data = []
    size_samples = []
    update_job_status(
        status, total=len(pano_list), current=0,
        message=f"Estimated image data: {estimated_bytes / MEBIBYTE:.1f} MB; disk space is available."
    )

    for i, detail in enumerate(pano_list):
        if cancel.is_set():
            break
        if detail is None:
            increment_job_count(status, "unavailable", i + 1)
            continue

        planned_item = planned_items.get(detail.id) if year_tour else None
        if planned_item:
            filename = planned_item.get("file")
            if (not isinstance(filename, str) or os.path.basename(filename) != filename
                    or os.path.splitext(filename)[1].lower() != ".jpg"):
                raise ValueError(f"Year-tour plan has an invalid image filename for {detail.id}.")
        else:
            idx_num = start_idx + i + 1
            used = {entry["file"] for entry in tour_data + downloaded_data}
            while f"pano_{idx_num:03d}.jpg" in used or os.path.exists(os.path.join(tour_path, f"pano_{idx_num:03d}.jpg")):
                idx_num += 1
            filename = f"pano_{idx_num:03d}.jpg"
        filepath = os.path.join(tour_path, filename)

        update_job_status(status, message=f"Downloading {filename} ({i+1}/{len(pano_list)})...")
        try:
            with TimeoutSession() as session:
                try:
                    detail = streetview.find_panorama_by_id(
                        detail.id, download_depth=True, session=session
                    )
                except Exception:
                    detail = streetview.find_panorama_by_id(
                        detail.id, download_depth=False, session=session
                    )
            if detail is None:
                increment_job_count(status, "unavailable", i + 1)
                continue

            if not detail.image_sizes:
                raise ValueError(f"Panorama {detail.id} has no image sizes.")
            zoom_level = len(detail.image_sizes) - 1
            download_result = download_one(
                detail, filepath, zoom_level, quality=95
            )
        except Exception:
            increment_job_count(status, "failed", i + 1)
            if year_tour:
                continue
            raise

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
            "links": [{"id": link.pano.id, "direction": math.degrees(link.direction)}
                      for link in detail.links]
        }
        for field in (
            "capture_year", "capture_month", "capture_date", "capture_date_precision",
            "pitch", "roll", "width", "height"
        ):
            entry[field] = record[field]
        route_index = planned_item.get("route_index") if planned_item else None
        if (isinstance(route_index, int) and not isinstance(route_index, bool)):
            entry["route_index"] = route_index
        if view_copy_created:
            entry["view_file"] = os.path.join("view", view_filename).replace(os.sep, "/")
        downloaded_data.append(entry)

        # প্রতি ছবি নামার সাথে সাথে JSON সেভ রাখা যাতে মাঝপথে থামলেও ডেটা নষ্ট না হয়
        ordered_data = list(reversed(downloaded_data)) + tour_data if prepend else tour_data + downloaded_data
        try:
            write_json_atomic(os.path.join(tour_path, "tour_data.json"), ordered_data)
        except Exception:
            increment_job_count(status, "failed", i + 1)
            raise

        increment_job_count(status, download_result, i + 1)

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
            increment_job_count(status, "done", index + 1)
        else:
            increment_job_count(status, "skipped", index + 1)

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

        removed_entry = tour_data[0] if side == "first" else tour_data[-1]
        filename = removed_entry.get("file") if isinstance(removed_entry, dict) else None
        if not filename or os.path.basename(filename) != filename:
            return self.send_json({"ok": False, "error": "The selected panorama has an invalid file reference."}, 500)

        filepath = os.path.join(t_path, filename)
        if not os.path.isfile(filepath):
            return self.send_json({"ok": False, "error": f"Selected panorama file not found: {filename}"}, 404)

        reduced_data = tour_data[1:] if side == "first" else tour_data[:-1]
        try:
            write_json_atomic(json_file, reduced_data)
        except OSError as e:
            if os.path.exists(json_file + ".part"):
                os.remove(json_file + ".part")
            return self.send_json({"ok": False, "error": f"Could not update tour data: {str(e)}"}, 500)

        try:
            os.remove(filepath)
        except OSError as e:
            try:
                write_json_atomic(json_file, tour_data)
            except OSError:
                pass
            return self.send_json({"ok": False, "error": f"Could not delete the selected panorama: {str(e)}"}, 500)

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

        self.send_json({"ok": True, "removed": filename, "side": side, "count": len(reduced_data)})

    def do_GET(self):
        if not self.request_allowed():
            return self.send_error(403)
        parsed = urlparse(self.path)
        if parsed.path == "/api/browse-folder":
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
                if selected:
                    self.send_json({"ok": True, "path": selected})
                else:
                    self.send_json({"ok": False, "cancelled": True})
            except Exception as e:
                self.send_json({"ok": False, "error": f"Folder picker unavailable: {str(e)}"}, 500)
        elif parsed.path == "/api/config":
            with jobs.JOB_LOCK:
                config = dict(CONFIG)
            self.send_json({"ok": True, "config": config})
        elif parsed.path == "/api/history/result":
            scan_id = parse_qs(parsed.query).get("scan_id", [""])[0]
            if not scan_id:
                return self.send_json({"ok": False, "error": "A scan_id is required."}, 400)
            result = get_history_scan_result(scan_id)
            if result is None:
                return self.send_json({"ok": False, "error": "Scan result not found or expired."}, 404)
            self.send_json(result)
        elif parsed.path == "/api/tours":
            tours = []
            for name in sorted(os.listdir(TOURS_DIR)):
                t_path = os.path.join(TOURS_DIR, name)
                json_file = os.path.join(t_path, "tour_data.json")
                if os.path.isdir(t_path) and os.path.exists(json_file):
                    try:
                        with open(json_file, "r", encoding="utf-8") as f:
                            data = json.load(f)
                        has_view_copies, needs_view_copies = tour_view_copy_flags(t_path, data)
                        size_bytes = sum(
                            os.path.getsize(os.path.join(root, filename))
                            for root, _, filenames in os.walk(t_path)
                            for filename in filenames
                        )
                        tours.append({
                            "name": name,
                            "count": len(data),
                            "size_mb": round(size_bytes / (1024 * 1024), 1),
                            "start_lat": data[0]["lat"] if data else None,
                            "start_lon": data[0]["lon"] if data else None,
                            "end_lat": data[-1]["lat"] if data else None,
                            "end_lon": data[-1]["lon"] if data else None,
                            "has_view_copies": has_view_copies,
                            "needs_view_copies": needs_view_copies
                        })
                    except Exception:
                        pass
            self.send_json({"tours": tours})
        elif parsed.path == "/api/status":
            with jobs.JOB_LOCK:
                status = dict(jobs.job_status)
                status["counts"] = dict(jobs.job_status["counts"])
                status["finished_tours"] = list(jobs.job_status["finished_tours"])
                status["free_bytes"] = shutil.disk_usage(TOURS_DIR).free
            self.send_json(status)
        elif parsed.path == "/api/backgrounds":
            bg_dir = os.path.join(STUDIO_DIR, "backgrounds")
            os.makedirs(bg_dir, exist_ok=True)
            exts = (".jpg", ".jpeg", ".png", ".webp")
            files = [f"/backgrounds/{fn}" for fn in sorted(os.listdir(bg_dir)) if fn.lower().endswith(exts)]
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
        length = int(self.headers.get("Content-Length", 0))
        if not self.request_allowed():
            return self.send_error(403)
        if parsed.path != "/api/upload-audio" and not self.headers.get("Content-Type", "").startswith("application/json"):
            return self.send_json({"ok": False, "error": "JSON requests only."}, 415)
        if parsed.path == "/api/upload-audio":
            self.upload_audio(length)
            return
        payload = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}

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
                self.send_json({"ok": True})

        elif parsed.path == "/api/history/scan":
            name = payload.get("name", "")
            if not isinstance(name, str) or not name.strip():
                return self.send_json({"ok": False, "error": "A place name is required."}, 400)
            name = name.strip()
            (start_lat, start_lon), error = parse_point_link(payload.get("start_link", ""), "Start")
            if error:
                return self.send_json({"ok": False, "error": error}, 400)
            (end_lat, end_lon), error = parse_point_link(payload.get("end_link", ""), "End")
            if error:
                return self.send_json({"ok": False, "error": error}, 400)

            via_links = payload.get("via_links", [])
            if via_links is None:
                via_links = []
            if not isinstance(via_links, list):
                return self.send_json({"ok": False, "error": "Via points must be a list of full Maps links."}, 400)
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
                history_scan_worker(status, cancel, name, note, points)

            if not jobs.start_job("history_scan", name, work):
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
            tour_name = sanitize_folder_name(payload.get("name", ""))
            (s_lat, s_lon), error = parse_point_link(payload.get("start_link", ""), "Start")
            if error:
                return self.send_json({"ok": False, "error": error}, 400)
            (e_lat, e_lon), error = parse_point_link(payload.get("end_link", ""), "End")
            if error:
                return self.send_json({"ok": False, "error": error}, 400)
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
                background_download_worker(status, cancel, tour_name, tour_path, panos)

            if not jobs.start_job("download", tour_name, work):
                return self.send_json({"ok": False, "error": "A background job is already running."}, 409)
            self.send_json({"ok": True})

        elif parsed.path == "/api/extend":
            tour_name = payload.get("name", "")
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
                if not isinstance(existing_data, list) or not existing_data:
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

            if not jobs.start_job("extend", tour_name, work):
                return self.send_json({"ok": False, "error": "A background job is already running."}, 409)
            self.send_json({"ok": True})

        elif parsed.path == "/api/prepend":
            tour_name = payload.get("name", "")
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
                if not isinstance(existing_data, list) or not existing_data:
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

            if not jobs.start_job("prepend", tour_name, work):
                return self.send_json({"ok": False, "error": "A background job is already running."}, 409)
            self.send_json({"ok": True})

        elif parsed.path in ("/api/trim", "/api/trim-last"):
            side = payload.get("side", "last") if parsed.path == "/api/trim" else "last"
            self.trim_tour(payload, side)

        elif parsed.path == "/api/rename":
            old_name = payload.get("old_name", "")
            new_name = sanitize_folder_name(payload.get("new_name", ""))
            with jobs.JOB_LOCK:
                if jobs.job_status["active"]:
                    return self.send_json({"ok": False, "error": "Wait for the running job to finish."}, 409)
                try:
                    old_path, new_path = safe_tour_path(old_name), safe_tour_path(new_name)
                except ValueError:
                    return self.send_json({"ok": False, "error": "Invalid tour name."}, 400)
                if not os.path.exists(old_path) or os.path.exists(new_path):
                    return self.send_json({"ok": False, "error": "Invalid name or destination already exists."}, 400)
                os.rename(old_path, new_path)
                self.send_json({"ok": True})

        elif parsed.path == "/api/delete":
            name = payload.get("name", "")
            with jobs.JOB_LOCK:
                if jobs.job_status["active"]:
                    return self.send_json({"ok": False, "error": "Wait for the running job to finish."}, 409)
                try:
                    t_path = safe_tour_path(name)
                except ValueError:
                    return self.send_json({"ok": False, "error": "Invalid tour name."}, 400)
                if os.path.exists(t_path) and os.path.isdir(t_path):
                    shutil.rmtree(t_path)
                    return self.send_json({"ok": True})
                self.send_json({"ok": False, "error": "Tour folder not found."}, 404)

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

if __name__ == "__main__":
    server = create_http_server()
    port = server.server_address[1]
    if port != PORT:
        print(f"Port {PORT} is already in use; using port {port}.")
    print(f"StreetView Studio v3.0.0 running at http://localhost:{port}")
    print("Keep this window open while using the Studio. Press Ctrl+C to stop.")
    if getattr(sys, "frozen", False) or os.environ.get("STUDIO_OPEN_BROWSER") == "1":
        threading.Thread(
            target=webbrowser.open,
            args=(f"http://localhost:{port}",),
            daemon=True
        ).start()
    server.serve_forever()

            