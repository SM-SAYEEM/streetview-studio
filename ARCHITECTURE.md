# StreetView Studio Technical Architecture

## 1. System Overview

StreetView Studio is an offline-first desktop web application for scanning road routes, archiving historical Google Street View panoramas, managing local tour archives, and viewing saved routes. The backend is a Python local HTTP server built on `ThreadingHTTPServer`; the dashboard and viewer are browser-based and served from `studio/`. Panorama metadata and image retrieval use [`streetlevel==0.13.0`](https://github.com/sk-zk/streetlevel). The viewer uses the vendored [`Pannellum 2.5.6`](https://pannellum.org) engine. Metadata sidecar handling also uses [`pyexiv2`](https://github.com/LeoHsiao1/pyexiv2) when available.

The application binds to loopback, normally on port 8080, and selects the next available port when necessary. Tour images, catalogs, configuration, and settings are stored locally. The viewer can run without an internet connection once its tour files are available.

## 2. Directory Structure

```text
StreetView_Studio/
├── .gitignore
├── ARCHITECTURE.md
├── LICENSE
├── Launch_Studio.bat
├── README.md
├── StreetViewStudio.spec
├── USER_GUIDE.md
├── build_exe.bat
├── catalog_core.py
├── config.json
├── control_core.py
├── control_window.py
├── download_one.py
├── helpers.py
├── instance_probe.py
├── inventory.py
├── jobs.py
├── match_core.py
├── place_update.py
├── request_utils.py
├── requirements.txt
├── server.py
├── termux_start.sh
├── tour_removal.py
├── ui_bridge.py
├── version_info.py
├── view_copy.py
├── docs/
│   ├── TERMUX.md
│   ├── index.html
│   ├── logo.png
│   └── screenshots/
├── studio/
│   ├── audio/
│   ├── backgrounds/
│   ├── index.html
│   ├── viewer.html
│   └── frontend JavaScript, CSS, and vendored Pannellum assets
├── tests/
└── tours/                         # Local runtime data; excluded from Git
    ├── catalog.json
    └── <Tour_Name>/
        ├── tour_data.json
        ├── tour_info.json         # Optional archive plan and capture metadata
        ├── pano_001.jpg
        ├── meta/                  # Optional panorama metadata
        ├── depth/                 # Optional depth maps
        └── view/                  # Optional reduced-width viewing copies
```

`tours/` is the default runtime archive directory. Users may configure a different location. `studio/audio/` and `studio/backgrounds/` contain optional local media.

## 3. Data Schemas

### Configuration (`config.json`)

The configuration object contains:

| Field | Type | Purpose |
| --- | --- | --- |
| `tours_directory` | string | Directory used for tour archives and the offline catalog |
| `bg_slide_interval_ms` | integer | Dashboard background rotation interval |
| `zen_mode_timeout_ms` | integer | Viewer inactivity timeout |
| `default_zoom_level` | integer | Preferred panorama quality tier, clamped to 3–5 |

Missing configuration is initialized with defaults. Writes use an atomic replacement.

### Tour data (`<tour>/tour_data.json`)

The file is an ordered JSON array. Array order defines playback order; filenames do not define sequence. Each panorama entry preserves the legacy fields:

| Field | Type | Purpose |
| --- | --- | --- |
| `id` | string | Panorama identifier |
| `file` | string | Master image filename relative to the tour directory |
| `lat`, `lon` | number | Panorama coordinates |
| `heading` | number | Panorama heading |
| `links` | array | Panorama links and their direction data |

Entries may also contain `capture_date`, `capture_year`, `pitch`, `roll`, `width`, `height`, `route_index`, and `view_file`. These fields are optional so legacy tours remain readable. Historical-tour route indices are non-negative and strictly increasing.

### Tour metadata and plans (`<tour>/tour_info.json`)

This optional JSON object stores archive-level metadata such as `place_name`, `capture_year`, `scan_id`, `state`, route-position coverage, missing route indices, and a resumable `plan`. A plan contains panorama identifiers, route indices, capture years, image filenames, and per-item status. Plan updates and corresponding tour-data updates are written atomically.

### Offline catalog (`<tours_directory>/catalog.json`)

The catalog has `catalog_version`, `app`, `updated_at`, and an `entries` array. Entries record a tour key, place and capture-year metadata, archive state, size/count and coverage information, backup notes, timestamps, and a fingerprint of panorama identifiers. On-disk/offloaded state is derived by comparing catalog keys with the tour directories; it is not authoritative catalog state. A prior valid catalog is retained as `catalog.json.bak`.

### Sidecar files

- `meta/pano_NNN.json` stores panorama metadata, including capture date, dimensions, angles, links, source fields, and address data when available.
- `depth/pano_NNN.npz` stores an available panorama depth map.
- `view/<filename>` stores an optional reduced-width JPEG copy; master images remain unchanged.

## 4. Storage & Concurrency Invariants

- All tour operations resolve a tour name to a direct child of the configured tours directory. Static-file requests are containment-checked after URL decoding.
- API requests validate local `Host` and `Origin` headers. JSON is required for POST requests except multipart audio uploads. Viewer-only mode rejects POST operations with HTTP 403.
- Image, metadata, plan, configuration, and catalog updates use temporary files and atomic replacement where applicable. Panorama records are not committed until the image is saved and validated.
- Image downloads are validated by decoding the JPEG and checking expected dimensions. Interrupted downloads use temporary `.part.jpg` files; incomplete files are not treated as completed archive entries.
- Route order is stored by array position in `tour_data.json`. Historical archives preserve route indices and capture-year metadata; current-imagery operations cannot be mixed into year-specific archives.
- A background job is exclusive with other jobs and filesystem-mutating operations. `jobs.JOB_LOCK` serializes starts and mutations such as trim, rename, removal, and tours-directory changes.
- When both locks are required, lock order is `jobs.JOB_LOCK` then `catalog_core.CATALOG_LOCK`. Catalog-only reads may acquire `CATALOG_LOCK` independently; reverse lock ordering is prohibited.
- Catalog synchronization updates metadata and does not delete tours or catalog entries. A damaged catalog is preserved until an explicit repair action.
- Disk-space checks include a 10% safety margin before archive creation or download. Cancellation is checked between panorama items; completed images remain available.

## 5. REST API Contracts

The API is served by `server.py` on loopback. JSON responses use explicit status and error information. POST requests require JSON except `POST /api/upload-audio`, which accepts multipart form data. In viewer-only mode all POST routes return HTTP 403.

### Read operations

| Route | Contract |
| --- | --- |
| `GET /api/ping` | Returns application identity and version for local-instance detection. |
| `GET /api/config` | Returns effective configuration. |
| `GET /api/tours` | Returns on-disk tours (including their catalog `backup_note`), derived offloaded catalog entries, file sizes, metadata, and catalog status. |
| `GET /api/status` | Returns the active/completed job snapshot, progress and result counts, and available bytes. |
| `GET /api/backgrounds` | Lists valid dashboard background images. |
| `GET /api/audio` | Lists audio tracks and the selected track. |
| `GET /api/history/result?scan_id=...` | Returns a cached historical scan result for up to 24 hours. |
| `GET /api/place-route?name=...` | Resolves route metadata for a saved place. |
| `GET /api/tour-siblings?name=...` | Lists matching capture-year tours for viewer comparison. |
| `GET /api/catalog/export` | Downloads the current catalog JSON. |
| `GET /api/browse-folder` | Opens the native folder picker where supported; returns a cancellation or availability result otherwise. |

### Mutations and background jobs

| Route | Contract |
| --- | --- |
| `POST /api/config` | Validates and atomically saves settings. |
| `POST /api/scan` | Validates Start/End coordinates, traces the route, and returns completion diagnostics and an estimate. |
| `POST /api/download` | Validates and traces a current-imagery route, then schedules a resumable download job. |
| `POST /api/extend` | Schedules a forward extension of a current-imagery tour; accepts an optional target end link. |
| `POST /api/prepend` | Schedules a backward extension of a current-imagery tour. |
| `POST /api/history/scan` | Schedules historical capture discovery for a route and returns job status. |
| `POST /api/history/download` | Starts a historical archive job from a cached scan result. |
| `POST /api/history/resume` | Resumes an incomplete archive from its persisted plan. |
| `POST /api/verify` | Starts a read-only tour integrity check. |
| `POST /api/cancel` | Requests cancellation of the active background job. |
| `POST /api/trim` | Removes the first or last panorama and associated sidecars; refuses to trim a one-image tour. |
| `POST /api/trim-last` | Backward-compatible alias for trimming the last panorama. |
| `POST /api/rename` | Renames a tour directory and updates its catalog key when possible. |
| `POST /api/open-folder` | Opens a validated tour directory in the platform file manager. |
| `POST /api/tour/remove` | Offloads or permanently deletes a tour after exact `DELETE TOUR` confirmation. |
| `POST /api/catalog/remove` | Removes an offloaded catalog entry without deleting files. |
| `POST /api/catalog/sync` | Synchronizes catalog metadata with on-disk tours. |
| `POST /api/catalog/repair` | Moves a damaged catalog aside and creates a valid catalog. |
| `POST /api/catalog/import` | Validates and merges imported catalog entries; local entries take precedence. |
| `POST /api/catalog/note` | Updates a backup note on an offloaded or on-disk tour; also updates an on-disk route note in the catalog and `tour_info.json` when present. |
| `POST /api/view-copies` | Starts a cancellable job to create missing reduced-width viewing copies. |
| `POST /api/delete-view-copies` | Removes viewing copies and clears their metadata. |
| `POST /api/upload-audio` | Uploads a bounded `.mp3`, `.ogg`, or `.wav` file. |
| `POST /api/select-audio` | Selects an available ambient audio track. |
| `POST /api/delete-audio` | Deletes a selected audio track after confirmation. |
| `POST /api/delete` | Retired endpoint; returns HTTP 410 and directs clients to `/api/tour/remove`. |

Job-starting routes return explicit validation/conflict errors when inputs are invalid, a destination already exists, or another job is active. `GET /api/status` reports asynchronous progress, cancellation, and result counts.

## 6. Viewer Engine

`studio/viewer.html` and `studio/viewer.js` provide an offline route viewer using Pannellum. Panorama order follows the tour-data array. The viewer:

- Loads a viewing copy when `view_file` exists and switches to the master image in HD mode; legacy tours use master images directly.
- Preserves world compass bearing when changing scenes and falls back to adjacent GPS coordinates when heading/link metadata is unavailable.
- Prevents overlapping scene changes with a loading guard and maintains a bounded preload cache for nearby panoramas.
- Supports keyboard and touch navigation, fullscreen, adjustable field of view, Autopilot, route-map navigation, Zen Mode, ambient audio, and optional historical year comparison.
- Uses capture-date/year fields when available and retains baseline labels for legacy archives.
- Enables Pannellum GPano XMP horizon correction by default; `?noxmp=1` disables it. `?hd=1` opens the viewer with master-resolution images.

The dashboard frontend under `studio/` communicates with the local REST API. Its historical route map is rendered on a local canvas and does not require an online map service.

## 7. Packaging

- `build_exe.bat` builds the one-file Windows executable described by `StreetViewStudio.spec`, including the `studio/` frontend assets.
- In a frozen build, bundled frontend assets are served from PyInstaller's `_MEIPASS` directory. Persistent configuration and the default `tours/` directory are stored beside the executable.
- The server binds to `127.0.0.1`, tries port 8080 first, and advances when the port is occupied. Launchers use the selected URL.
- Source mode is headless by default. `--window` requests the native Windows control window; `--headless` and `STUDIO_HEADLESS=1` force terminal mode, with headless taking precedence. Frozen Windows builds use the native control window by default.
- `--viewer-only` or `STUDIO_VIEWER_ONLY=1` enables read-only tour serving and disables POST operations. This mode uses Python's standard library and is supported by `termux_start.sh`.
- Instance detection probes ports 8080–8089 through `/api/ping` and reuses an existing StreetView Studio instance.
- No-console builds write output to `studio.log` next to the executable and rotate logs larger than 1 MB.
