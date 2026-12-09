"""Cards A1/A2/A5. The offline archive catalog: <TOURS_DIR>/catalog.json. Standard library only.

Rules this module enforces (do not weaken):
  * It only READS tour folders. It never changes or deletes them.
  * A catalog file that exists but cannot be read is "damaged": nothing is written over it.
  * Entries are removed only by explicit calls (remove_entry), never by sync.
  * Imported documents are untrusted: every field is checked, trimmed and type-limited.
"""
import copy
import hashlib
import json
import math
import os
import shutil
import threading
import time
import unicodedata

CATALOG_FILENAME = "catalog.json"
CATALOG_VERSION = 1
MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_ENTRIES = 5000
MAX_SAMPLE_POINTS = 24
CATALOG_LOCK = threading.RLock()     # lock order: jobs.JOB_LOCK first, then CATALOG_LOCK; never the reverse


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def catalog_key(name):
    """Identity of a tour folder. Case-folded on Windows (case-insensitive disks), NFC-normalised."""
    return unicodedata.normalize("NFC", os.path.normcase(str(name)))


def catalog_path(tours_dir):
    return os.path.join(tours_dir, CATALOG_FILENAME)


def empty_catalog():
    return {"catalog_version": CATALOG_VERSION, "app": "streetview-studio", "updated_at": None, "entries": []}


# ---------- reading / writing ----------

def load_catalog(tours_dir):
    """Return (catalog, status). status: "ok", "missing" (nothing written yet) or "damaged"."""
    path = catalog_path(tours_dir)
    if not os.path.exists(path):
        return empty_catalog(), "missing"
    try:
        with open(path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
        catalog, _ = clean_document(raw)
    except (OSError, UnicodeError, ValueError):
        return empty_catalog(), "damaged"
    return catalog, "ok"


def save_catalog(tours_dir, catalog):
    """Atomic write; keeps the previous good file as catalog.json.bak. Raises OSError on failure."""
    path = catalog_path(tours_dir)
    catalog["updated_at"] = now_iso()
    catalog["entries"].sort(key=lambda e: catalog_key(e["key"]))
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                json.load(handle)
            shutil.copy2(path, path + ".bak")        # only a readable file becomes the backup
        except (OSError, ValueError):
            pass
    part = path + ".part"
    with open(part, "w", encoding="utf-8") as handle:
        json.dump(catalog, handle, indent=2, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(part, path)


def move_damaged_aside(tours_dir):
    """The only way out of the damaged state besides repairing the file by hand. Never deletes."""
    path = catalog_path(tours_dir)
    target = f"{path}.damaged-{time.strftime('%Y%m%d-%H%M%S')}"
    os.replace(path, target)
    return os.path.basename(target)


# ---------- validation of untrusted data ----------

def _text(value, limit):
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value[:limit] if value else None


def _number(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and low <= value <= high else None


def _point(raw):
    if not isinstance(raw, dict):
        return None
    lat, lon = _number(raw.get("lat"), -90, 90), _number(raw.get("lon"), -180, 180)
    return {"lat": lat, "lon": lon} if lat is not None and lon is not None else None


def valid_key(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        return False
    if value in (".", "..") or value.startswith("."):
        return False
    return not any(ch in value for ch in '/\\\x00:*?"<>|') and all(ord(ch) >= 32 for ch in value)


def clean_entry(raw):
    """Whitelist every field. Returns a clean entry or None when the key is unusable."""
    if not isinstance(raw, dict) or not valid_key(raw.get("key")):
        return None
    year = raw.get("capture_year")
    year = year if isinstance(year, int) and not isinstance(year, bool) and 1990 <= year <= 2100 else None
    links = raw.get("links") if isinstance(raw.get("links"), dict) else None
    clean_links = None
    if links:
        via = [v for v in (_text(x, 2000) for x in (links.get("via") if isinstance(links.get("via"), list) else [])[:50]) if v]
        clean_links = {"start": _text(links.get("start"), 2000), "via": via, "end": _text(links.get("end"), 2000)}
    sample = [p for p in (_point(x) for x in (raw.get("route_sample") if isinstance(raw.get("route_sample"), list) else [])[:MAX_SAMPLE_POINTS]) if p]
    quality = raw.get("quality") if isinstance(raw.get("quality"), dict) else {}
    count = raw.get("image_count")
    size = raw.get("size_bytes")
    return {
        "key": raw["key"].strip(),
        "place_name": _text(raw.get("place_name"), 200),
        "capture_year": year,
        "kind": "year" if raw.get("kind") == "year" else "current",
        "note": _text(raw.get("note"), 1000) or "",
        "image_count": count if isinstance(count, int) and not isinstance(count, bool) and 0 <= count <= 10_000_000 else None,
        "size_bytes": size if isinstance(size, int) and not isinstance(size, bool) and 0 <= size <= 10 ** 15 else None,
        "start": _point(raw.get("start")), "end": _point(raw.get("end")),
        "links": clean_links, "route_sample": sample,
        "scan_id": _text(raw.get("scan_id"), 100),
        "positions_total": raw["positions_total"] if isinstance(raw.get("positions_total"), int) and not isinstance(raw.get("positions_total"), bool) and raw["positions_total"] >= 0 else None,
        "positions_covered": raw["positions_covered"] if isinstance(raw.get("positions_covered"), int) and not isinstance(raw.get("positions_covered"), bool) and raw["positions_covered"] >= 0 else None,
        "state": raw.get("state") if raw.get("state") in ("complete", "incomplete", "downloading", "cancelled") else None,
        "quality": {"zoom": quality.get("zoom") if isinstance(quality.get("zoom"), int) and not isinstance(quality.get("zoom"), bool) else None,
                    "jpeg_quality": quality.get("jpeg_quality") if isinstance(quality.get("jpeg_quality"), int) and not isinstance(quality.get("jpeg_quality"), bool) else None},
        "created_with_version": _text(raw.get("created_with_version"), 40),
        "first_cataloged_at": _text(raw.get("first_cataloged_at"), 40),
        "last_seen_on_disk_at": _text(raw.get("last_seen_on_disk_at"), 40),
        "offloaded_at": _text(raw.get("offloaded_at"), 40),
        "restored_at": _text(raw.get("restored_at"), 40),
        "backup_note": _text(raw.get("backup_note"), 1000) or "",
        "fingerprint": _text(raw.get("fingerprint"), 80),
    }


def clean_document(raw):
    """Validate a whole catalog document. Returns (catalog, report). Raises ValueError if unusable."""
    if not isinstance(raw, dict):
        raise ValueError("The catalog must be a JSON object.")
    version = raw.get("catalog_version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValueError("The catalog has no valid catalog_version.")
    if version > CATALOG_VERSION:
        raise ValueError(f"This catalog was written by a newer version (catalog_version {version}).")
    entries = raw.get("entries")
    if not isinstance(entries, list):
        raise ValueError("The catalog has no entries list.")
    if len(entries) > MAX_ENTRIES:
        raise ValueError(f"The catalog has more than {MAX_ENTRIES} entries.")
    seen, cleaned, rejected = set(), [], 0
    for item in entries:
        entry = clean_entry(item)
        if entry is None or catalog_key(entry["key"]) in seen:
            rejected += 1
            continue
        seen.add(catalog_key(entry["key"]))
        cleaned.append(entry)
    catalog = empty_catalog()
    catalog["entries"] = cleaned
    catalog["updated_at"] = _text(raw.get("updated_at"), 40)
    return catalog, {"accepted": len(cleaned), "rejected": rejected}


# ---------- building entries from a tour folder (the caller reads the files) ----------

def route_sample(points, limit=MAX_SAMPLE_POINTS):
    """Evenly spaced sample of [{'lat','lon'}], always keeping the first and last point."""
    points = [p for p in points if _point(p)]
    if len(points) <= limit:
        return [{"lat": p["lat"], "lon": p["lon"]} for p in points]
    step = (len(points) - 1) / (limit - 1)
    return [{"lat": points[round(i * step)]["lat"], "lon": points[round(i * step)]["lon"]} for i in range(limit)]


def fingerprint(tour_data):
    ids = [e.get("id") for e in tour_data if isinstance(e, dict) and isinstance(e.get("id"), str)]
    return "sha256:" + hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest()[:32] if ids else None


def entry_from_tour(name, info, data, size_bytes, capture_year, place_name, now=None):
    """info = tour_info dict ({} if none), data = tour_data list ([] if unreadable)."""
    now = now or now_iso()
    route = info.get("route") if isinstance(info.get("route"), list) else []
    points = route or [e for e in data if isinstance(e, dict)]
    start = info.get("start") if isinstance(info.get("start"), dict) else None
    end = info.get("end") if isinstance(info.get("end"), dict) else None
    via = info.get("via") if isinstance(info.get("via"), list) else []
    links = None
    if start or end or via:
        links = {"start": (start or {}).get("link"), "end": (end or {}).get("link"),
                 "via": [v.get("link") for v in via if isinstance(v, dict) and v.get("link")]}
    first, last = (points[0], points[-1]) if points else (None, None)
    return clean_entry({
        "key": name, "place_name": place_name, "capture_year": capture_year,
        "kind": "year" if capture_year is not None and info.get("capture_year") is not None else "current",
        "note": info.get("note"), "image_count": len(data), "size_bytes": size_bytes,
        "start": first, "end": last, "links": links, "route_sample": route_sample(points),
        "scan_id": info.get("scan_id"), "positions_total": info.get("positions_total"),
        "positions_covered": info.get("positions_covered"), "state": info.get("state"),
        "quality": info.get("quality"), "created_with_version": info.get("created_with_version"),
        "first_cataloged_at": now, "last_seen_on_disk_at": now, "fingerprint": fingerprint(data),
    })


def find_entry(catalog, key):
    wanted = catalog_key(key)
    return next((e for e in catalog["entries"] if catalog_key(e["key"]) == wanted), None)


def upsert_seen_on_disk(catalog, new_entry):
    """Add or refresh an entry for a tour that exists on disk. Keeps the user's own fields.
    Returns True when the catalog changed."""
    old = find_entry(catalog, new_entry["key"])
    if old is None:
        catalog["entries"].append(new_entry)
        return True
    before = copy.deepcopy(old)
    keep = {k: old.get(k) for k in ("first_cataloged_at", "backup_note", "created_with_version")}
    was_offloaded = old.get("offloaded_at")
    old.update({k: v for k, v in new_entry.items() if v not in (None, "", [], {}) or k in ("note",)})
    for field, value in keep.items():
        if value:
            old[field] = value                       # immutable / user-owned
    if was_offloaded:
        old["offloaded_at"], old["restored_at"] = None, new_entry["last_seen_on_disk_at"]
    comparable = lambda e: {k: v for k, v in e.items() if k != "last_seen_on_disk_at"}
    return comparable(before) != comparable(old)


def mark_offloaded(catalog, key, backup_note="", now=None):
    entry = find_entry(catalog, key)
    if entry is None:
        raise KeyError(key)
    entry["offloaded_at"] = now or now_iso()
    if _text(backup_note, 1000):
        entry["backup_note"] = _text(backup_note, 1000)
    return entry


def remove_entry(catalog, key):
    entry = find_entry(catalog, key)
    if entry is None:
        return False
    catalog["entries"].remove(entry)
    return True


def rename_entry(catalog, old_key, new_key, place_name=None):
    entry = find_entry(catalog, old_key)
    if entry is None or (find_entry(catalog, new_key) not in (None, entry)):
        return False
    entry["key"] = new_key
    if isinstance(place_name, str) and place_name.strip():
        entry["place_name"] = place_name.strip()
    return True


def split_library(catalog, on_disk_names):
    """Entries for tours that are NOT on disk (shown as 'Offloaded / Not on Disk')."""
    present = {catalog_key(n) for n in on_disk_names}
    return [e for e in catalog["entries"] if catalog_key(e["key"]) not in present]


def merge_import(local, imported):
    """Add entries whose key is missing locally. Local entries always win. Returns (new_catalog, report)."""
    merged = copy.deepcopy(local)
    added = kept_local = 0
    for entry in imported["entries"]:
        if find_entry(merged, entry["key"]) is None:
            merged["entries"].append(entry)
            added += 1
        else:
            kept_local += 1
    return merged, {"added": added, "kept_local": kept_local}


def parse_import_bytes(raw_bytes):
    """Untrusted upload -> (catalog, report). Raises ValueError with a user-readable message."""
    if len(raw_bytes) > MAX_IMPORT_BYTES:
        raise ValueError("The catalog file is larger than 5 MB.")
    try:
        raw = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("The file is not valid JSON.")
    return clean_document(raw)
