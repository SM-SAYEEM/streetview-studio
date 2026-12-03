# StreetView Studio v4.1.0 — Current System Architecture
**Author / Creator:** Md Sayeem Sheikh  
**AI Co-Architect:** Google Gemini  
**Current Version:** `v4.1.0`

---

## 1. System Overview
**StreetView Studio** is an offline-first, portable desktop web application built with Python's standard library (`ThreadingHTTPServer`), `streetlevel==0.13.0`, and `Pannellum v2.5.6`. It archives historical Google Street View 360° equirectangular panoramas at the configured Zoom 3/4/5 tier (default Zoom 5, up to 13K/16K depending on panorama availability) along road paths and renders them in a zero-internet, browser-based virtual driving viewer.

## 2. Directory Structure & File Responsibilities
```text
StreetView_Studio/                  # Portable project root (safe to move or rename)
├── .gitignore                      # Excludes local archives, generated files, and user data
├── ARCHITECTURE.md                 # Implemented v4.1.0 architecture and API reference
├── LICENSE                         # MIT License
├── Launch_Studio.bat               # Windows source launcher; opens the server-selected local URL
├── README.md                       # Public overview, features, and setup instructions
├── StreetViewStudio.spec           # PyInstaller one-file application configuration
├── USER_GUIDE.md                   # End-user setup and usage manual in Bengali
├── build_exe.bat                   # Installs PyInstaller if needed and builds the Windows executable
├── config.json                     # Persistent app defaults and user settings
├── catalog_core.py                 # Offline catalog validation, synchronization, import/export, and locking
├── control_core.py                 # Platform-independent run-mode and native-window logic
├── control_window.py               # Optional native desktop control window (tkinter is imported lazily)
├── download_one.py                 # Validates, retries, and atomically saves a panorama image
├── helpers.py                      # Shared validation, Street View metadata, timeout, and atomic-write helpers
├── instance_probe.py               # Detects a running local Studio server via /api/ping
├── inventory.py                    # Builds historical-capture availability and coverage reports
├── jobs.py                         # Background-job state, lock, and cancellation coordination
├── match_core.py                   # Ordered, distance-aware historical capture matching
├── place_update.py                 # Saved-place routes and add-new-years support
├── request_utils.py                # Bounded and validated JSON request-body parsing
├── requirements.txt                # Pinned streetlevel and desktop downloader dependencies
├── server.py                       # Local threaded HTTP server, REST API, and archive workers
├── termux_start.sh                 # Starts the viewer-only server in Termux
├── tour_removal.py                 # Confirmed staged removal and startup cleanup
├── ui_bridge.py                    # Thread-safe bridge between HTTP requests and Tk UI
├── version_info.py                 # Application and streetlevel version reporting
├── view_copy.py                    # Creates reduced-width viewer copies while preserving metadata
├── docs/
│   ├── index.html                  # GitHub Pages landing page
│   ├── logo.png                    # Landing page brand image
│   ├── BUILD_SPEC_v4.0.md          # v4.0 implementation cards and verification notes
│   ├── BUILD_SPEC_v4.1.md          # v4.1.0 implementation cards and verification checklist
│   ├── ROADMAP_v3.md               # Product milestones and future-work backlog
│   ├── TERMUX.md                   # Android viewer-only setup and device limits
│   ├── screenshots/                # README showcase screenshots
│   ├── reference_code/             # Superseded reference modules, patches, and diagnostics
│   │   └── README.md               # Notes that live tests were migrated to tests/
│   └── reference_v4_1/             # v4.1 reference modules and implementation notes
├── tests/                          # Live unittest suite for backend, API, and v4.1.0 modules
├── studio/                         # Local dashboard and offline viewer assets
│   ├── index.html                  # Dashboard forms, scan results, tour library, and settings
│   ├── actions_menu.js             # Accessible ⋯ actions menu and mobile bottom sheet
│   ├── logo.png                    # Dashboard branding image
│   ├── pannellum.js / pannellum.css # Vendored offline Pannellum 2.5.6 viewer engine
│   ├── search_core.js              # Instant library search, including Bengali-digit normalization
│   ├── typed_confirm.js            # Typed confirmation dialog for destructive actions
│   ├── ui_state.js                 # Saved-tour library group and collapse state
│   ├── v41_ui.css                  # v4.1 dashboard components and responsive layout
│   ├── mobile_viewer.css           # Mobile viewer layout and fullscreen controls
│   ├── style.css                   # Dashboard layout, glass UI, and background slideshow styles
│   ├── studio.js                   # Dashboard API client, scan/map UI, job status, and settings
│   ├── viewer.html                 # Standalone local tour viewer page
│   ├── viewer.css                  # Viewer HUD, route map, minimap, and Zen Mode styles
│   ├── viewer.js                   # Panorama loading, navigation, comparison, and soundscape controls
│   ├── audio/                      # User-managed ambient audio tracks; (includes default_ambient.mp3)
│   └── backgrounds/                # Dashboard slideshow images, validated before display
└── tours/                          # User-managed archives (ignored by Git)
    ├── catalog.json                # Local metadata catalog; on-disk/offloaded state is derived
    └── <Tour_Name>/                # One direct-child folder per tour or capture year
        ├── tour_data.json          # Ordered panorama list; legacy fields remain compatible
        ├── tour_info.json          # Optional historical archive plan and capture-year metadata
        ├── pano_001.jpg ...        # Panorama master images
        ├── meta/ and depth/        # Optional panorama metadata and depth-map sidecars
        └── view/                   # Optional 8192 px copies; masters remain unchanged
```

## 3. Golden Rules (Backward Compatibility & Portability)
1. **`tour_data.json` Schema Lock:** Never break compatibility with existing `tour_data.json` files (`id`, `file`, `lat`, `lon`, `heading`, `links`). Any folder inside `tours/` from `v1.0` or `v2.0` must work seamlessly in future versions.
2. **Sequence by Array Order:** The viewer determines panorama playback order strictly by the array index in `tour_data.json`, NOT by filename (`pano_001.jpg`).
3. **Zero Hardcoded Paths:** In source mode, backend paths resolve relative to `os.path.abspath(__file__)`; in a PyInstaller build, bundled frontend assets resolve from `sys._MEIPASS/studio` while persistent `config.json` and the default `tours/` directory resolve beside the executable.

## 4. Environment & Critical Fixes (DO NOT REGRESS)
1. **Windows `streetlevel` Installation:** Install the pinned `streetlevel==0.13.0` version and declared desktop dependencies from `requirements.txt`. Set the no-extension flag for `pyfrpc` on Windows:
   `$env:PYFRPC_NOEXT="1"; python -m pip install -r requirements.txt`
2. **Smart Local Port Selection:** The server tries `127.0.0.1:8080` first and only advances to the next port when the address is already in use. `Launch_Studio.bat` asks the server to open the browser after binding, so it uses the selected port rather than assuming 8080.
3. **Suppressed Pannellum Loading Box:** `.pnlm-load-box { display: none !important; }` in `viewer.css` prevents black loading box flashes during transitions.
4. **Validated Background Slideshow:** `studio.js` encodes image URLs (`encodeURI`) and validates each image via `Image.onload` before adding to the rotation to prevent black screen frames on corrupt/unsupported formats.

## 5. Implemented v4.1.0 Backend REST API (`server.py`)
- `GET /api/config` & `POST /api/config`: Reads or atomically saves `config.json`. Missing config is created at server startup with default tours path, slideshow interval, Zen timeout, and panorama zoom.
- `GET /api/browse-folder`: Opens the native Windows folder picker with `tkinter.filedialog.askdirectory()` and returns the selected tours directory or a cancelled response.
- `GET /api/tours`: Scans the configured Tours Directory for valid `tour_data.json` or a readable `tour_info.json` plan, calculates total MB size recursively with `os.walk`, and returns start/end GPS coordinates. It reports `capture_year`, `place_name`, and `state` from `tour_info.json`; an in-progress plan with no saved images is still listed so it can be resumed, and folders with invalid tour JSON remain listed for verification.
- `GET /api/tour-siblings?name=...`: Finds tours from different capture years at the same place, matching `place_name` or the yearless folder base, and returns their folder names, years, image counts, and scan IDs for viewer comparison.
- **Year-aware tour cards:** Historical titles show `Place — YYYY`, non-complete saved states show an `Incomplete` badge and a **Resume / Repair** action, and the Extend action is omitted for year-specific tours.
- `POST /api/verify {name}` starts a `verify` background job. It reports malformed tour metadata, missing or undecodable images, dimension mismatches, duplicate files or panorama IDs, non-increasing route indices, capture-year inconsistencies, incomplete `complete` plans/files, and missing viewing copies without modifying tour files. The job result is returned through `GET /api/status`.
- **Dashboard verification:** Each tour card offers **Verify**. The card displays a green healthy summary or a file-by-file issue list; resumable tours receive a separate hint to use **Resume / Repair**.
- **Place grouping and folder access:** Year-specific tour cards sharing a place name (or yearless folder name) are displayed under one dashboard heading; the folders on disk are unchanged. Each card's **Folder** action calls `POST /api/open-folder`, which validates the direct-child tour path and opens it with the platform file manager.
- `GET /api/backgrounds`: Scans `studio/backgrounds/` for `.jpg/.jpeg/.png/.webp` files.
- `GET /api/audio`: Case-insensitively lists regular `.mp3`, `.ogg`, and `.wav` files in `studio/audio/` and returns the selected file URL. `POST /api/upload-audio`, `/api/select-audio`, and `/api/delete-audio` support bounded audio uploads, playback selection, and confirmed dashboard removal; upload responses include the refreshed file list.
- `GET /api/config` creates a missing configuration with the default panorama quality set to Zoom 5; an existing `config.json` value is retained, including a saved Zoom 3 or 4.
- **Tour request safety:** API requests validate the local `Host` and `Origin`; POST bodies require JSON except multipart audio uploads. Tour operations resolve names to direct children of the configured tours directory, and decoded static paths are containment-checked before serving.
- **Job manager:** `POST /api/download`, `/api/extend`, and `/api/prepend` reserve one background job with `jobs.start_job(kind, tour_name, work)`. Each job resolves its tour folder once and reads `tour_data.json` inside the worker. A concurrent job receives 409.
- **Threaded requests and folder safety:** `ThreadingHTTPServer` keeps status and UI requests responsive during route tracing/downloads. `jobs.JOB_LOCK` serializes job starts with trim, rename, removal, and Tours Directory changes. When an operation needs both locks, it acquires **`jobs.JOB_LOCK` → `catalog_core.CATALOG_LOCK`**; the reverse order is forbidden. Read-only catalog access may take `CATALOG_LOCK` alone.
- **Offline catalog:** `<TOURS_DIR>/catalog.json` stores validated tour metadata and offload history, not tour images or `tour_data.json`. The catalog is atomically saved and backed up to `catalog.json.bak`. Whether an entry is on disk or offloaded is **derived at read time** by comparing its key with existing tour folders; it is not stored as authoritative state. Sync only updates catalog metadata and never removes tours or entries. A damaged catalog is left untouched until the user explicitly repairs it by moving it aside.
- **Request logging:** `StudioHandler.log_message()` suppresses routine HTTP request logs, including periodic `/api/status` polling.
- **Atomic archive pipeline:** Metadata lookups share a `TimeoutSession` with a 20-second request timeout. Before downloading, the worker estimates image bytes from each panorama's largest offered tier and requires that estimate plus a 10% safety margin to fit in `shutil.disk_usage(TOURS_DIR).free`. Each master is downloaded at its largest offered tier (Zoom 5 when available) with JPEG quality 95, writes a `.part.jpg`, retries up to three times, verifies a full decode and the expected dimensions, then atomically replaces the final image. Existing images count as complete only after the same validation. After the first one or two saved images, their measured file sizes update the estimate for remaining images. `tour_data.json` is written through a flushed/fsynced temporary file and atomic replace, and entries are added only after the image is in place. A failed current-imagery download stops the job to preserve route continuity; a tour marked with `capture_year` records that position as failed and continues.
- **Panorama metadata archive:** Each accepted image gets an atomic `meta/pano_NNN.json` sidecar from `pano_record`, including capture date, image sizes, angles, links, source fields, and JSON-serializable address when available. Tour entries keep the legacy fields unchanged and add optional date, pitch/roll, width/height, and planned `route_index` for year tours. Trim removes the matching sidecar when present. The viewer continues to open legacy tours that have neither `meta/` nor optional fields.
- **Depth map archive:** The download worker fetches each panorama by ID with `download_depth=True`, retries the lookup without depth if that request raises, and stores an available depth map atomically as `depth/pano_NNN.npz`. Missing depth does not block the image download, and trim removes the matching depth sidecar when present.
- **Viewing copies:** After each master download, `make_view_copy` creates an 8192 px JPEG under `view/` only when the master is wider than 8192 px. Successful entries receive optional `view_file`; `POST /api/view-copies` runs a cancellable background job to backfill existing tours and atomically updates `tour_data.json` without modifying masters. `GET /api/tours` reports whether a declared viewing copy exists on disk and whether any master wider than 8192 px still needs one. `POST /api/delete-view-copies` uses `safe_tour_path` and `jobs.JOB_LOCK` to remove only `view/` and atomically clear `view_file` metadata. Dashboard cards offer confirmed Make/Delete actions or a disabled `8K Ready` state. Trim removes matching copies, and a missing `view/` asset falls back to its master.
- `POST /api/scan`: Uses `helpers.extract_coords` and `valid_point` to validate full Start & End URLs, including valid `(0, 0)` coordinates; short `maps.app.goo.gl` URLs and out-of-range points receive distinct guidance. Traverses `pano.links` using weighted target+momentum bearing (`score = diff_target*0.6 + diff_momentum*0.4`) and reports the stop reason, End panorama availability, and whether the destination was reached. It returns an estimate only for a complete route; missing Start/End panoramas, loops, lookup errors, and other incomplete traces are explicit failures.
- `POST /api/history/scan` starts a `history_scan` job. It traces Start → optional Via points → End leg by leg, removes repeated panorama IDs at leg joins, and only reports `reached` after every leg reaches its target. When End is blank, the final non-empty Via link is used as the destination, both by the dashboard and for direct API requests. It then collects current and historical candidates, verifies metadata through one `TimeoutSession`, and builds the per-year inventory without creating tour folders or downloading images. Results include route indices, coverage, gaps, undated captures, third-party skips, and lookup failures. `GET /api/history/result?scan_id=...` returns cached results for 24 hours; the completed job exposes its `scan_id` in `GET /api/status` → `result.scan_id`. No historical candidates is explicitly reported.
- The Studio historical scan panel polls job status for live progress, then renders route/destination diagnostics and selectable year cards with floored count/distance coverage, gaps, estimates, and guarded status labels. Its offline canvas plots ordered route positions and Start/End markers; selected years overlay missing positions and dashed >30 m gaps with a text list. Mouse-wheel zoom, pointer-drag pan, a -180° to +180° rotation slider, and Reset View provide interactive map inspection; route labels thin out when zoomed out and become denser when zoomed in. Multiple Via Point links can be added to steer each scan leg; when End is blank, the last non-empty Via link is the destination. It totals selected estimates and displays available free space from the additive `free_bytes` field in `GET /api/status`. Changing route or Via links invalidates the displayed result. The current-imagery action remains available beside the historical scan.
- `POST /api/history/download` consumes a cached scan result and starts one cancellable `history_download` job for the requested years. Each year gets a direct-child `<place>__<year>` folder, an atomic `tour_info.json` plan keyed by panorama ID, capture year, and route index, route-indexed master images, metadata/depth sidecars, and optional viewing copies. Each saved panorama atomically updates the ordered `tour_data.json` and plan status; a capture whose returned date belongs to another year is skipped. Progress includes per-year counters and completed folder names so the dashboard refreshes the library and offers an Open in Viewer action.
- Existing year folders return HTTP 409 with their names and resumability. The dashboard can resume an incomplete saved plan, select another archive name, or explicitly choose Redo (Backup Old); redo moves the old folder to a timestamped sibling backup and never deletes it.
- `POST /api/history/resume {name}` starts a `history_resume` job from the tour's persisted `tour_info.json`, with no dependency on an in-memory scan cache, so it remains usable after an app restart. It also resumes current-imagery plans with `capture_year: null` without adding a capture year to the tour. The worker retries every non-done plan item and revalidates done images through `download_one`; valid existing images return `skipped` without re-downloading, while metadata, depth, viewing-copy references, and ordered tour entries are repaired. Trimmed items stay trimmed, source `None` is counted as unavailable, and lookup/download errors remain failed.
- Live verification tests cover healthy read-only reports, image/metadata issues, and background API scheduling in `tests/test_verify_tour.py`.
- The worker checks estimated selected-year space with a 10% margin before creating or backing up any year folder. Resume validates the saved route, tuple identity, and canonical filenames; completed archives are not resumed or overwritten.
- **Historical matching:** `match_core.py` preserves order along the route, uses each capture and route position at most once, matches within 12 m, maximizes coverage before distance/month preference, lists alternates, and reports gaps over 30 m. Historical capture coordinates are retained; old panorama links are not used.
- **Scan estimate tier:** `POST /api/scan` estimates from the configured Zoom 3/4/5 image tier's actual width × height. General and historical download workers use the same configured tier, clamped to the largest tier each panorama offers.
- **Scan quality guidance:** The dashboard displays the saved zoom preference and recommends Zoom 5 when it is below 5. P0 measured `0.2085 bytes/pixel` for the quality-95 archive-size estimate in `docs/reference_code/inventory.py`; the probe confirmed historical captures from 2022, 2015, and 2013 at a nearby highway point.
- `POST /api/download`: Validates Start/End coordinates before scheduling. The background trace reports why it stopped and refuses to call a route complete or begin downloading unless the destination panorama is reached. The job refuses an existing destination tour, checks available disk space before creating the tour or downloading images, then saves a resumable `tour_info.json` plan with `capture_year: null` before downloading panoramas at the configured tier (clamped to the panorama's available sizes); both the plan and `tour_data.json` are updated atomically as images finish. An interrupted current-imagery tour shows `Incomplete` and can resume through `POST /api/history/resume`, while remaining eligible for `POST /api/extend` and outside `(N years)` place clusters.
- `GET /api/status`: Returns the live `jobs.job_status` snapshot (`active`, job kind/name, progress, error, and `done`/`unavailable`/`failed`/`skipped` counts), a safe copy of nested per-year results, and the current free-byte count for the configured Tours Directory.
- `POST /api/cancel`: Sets the shared cancellation event. Workers check it between images; completed images remain in the tour.
- `POST /api/extend`: Validates the last saved panorama coordinates, then appends panoramas forward using a numeric limit and an optional validated `end_link` for junction steering. When an End is supplied it reports missing End panoramas and incomplete routes explicitly. Each image filename is checked against both existing metadata and files on disk. A year-specific historical tour is rejected with HTTP 400 before the job starts to prevent mixing capture years.
- `POST /api/prepend`: Validates the first saved panorama coordinates, traces backward using reverse route bearing and an optional validated target link, and reports missing panorama or incomplete destination errors. It downloads new panoramas with non-conflicting filenames after existing indices and prepends metadata in travel order without renaming existing files. Year-specific historical tours are rejected with HTTP 400.
- **Dashboard Job Status:** Polls `GET /api/status`; displays green `Engine Ready`, orange `Downloading...` during background work, and red `Server Offline` when the status endpoint is unreachable. The progress panel has a Cancel button, shows done/unavailable/failed/skipped/remaining counts, and keeps the final success, cancellation, or error visible after the job ends.
- `POST /api/trim`: Removes a `first` or `last` panorama entry and its on-disk image plus matching `meta/`, `depth/`, and `view/` sidecars from a tour under `jobs.JOB_LOCK`. For a year-specific tour, it also recalculates `positions_covered`, adds the removed route index to `missing_route_indices`, marks the corresponding plan item `trimmed`, sets `trimmed: true`, and changes the archive state to `incomplete`. Resume preserves trimmed plan items instead of downloading them again. `POST /api/trim-last` remains as a backward-compatible alias for trimming the last image. Both refuse to trim a tour with only one image and reject trimming while a background operation is active.
- **Dashboard Trim Flow:** The `Trim (-)` card action opens a start/end choice modal. Selecting an endpoint requires an explicit irreversible-deletion `confirm(...)` before the `/api/trim` request is sent.
- `POST /api/rename`: Renames a tour folder and updates its catalog key when possible.
- `POST /api/tour/remove`: Requires the exact `DELETE TOUR` confirmation. `offload` records the tour in the catalog before removing its folder; `delete` removes both the folder and catalog entry. `POST /api/catalog/remove` removes only an offloaded catalog entry and never deletes a folder.
- `POST /api/delete`: Retired unsafe endpoint; always returns HTTP 410 and directs clients to `/api/tour/remove`.
- `POST /api/catalog/sync`, `/api/catalog/repair`, `/api/catalog/import`, `/api/catalog/note`: Synchronize on-disk metadata, move a damaged catalog aside, merge a validated import while keeping local entries, and update an offload backup note.
- `GET /api/catalog/export`: Downloads the current catalog JSON; `GET /api/tours` returns on-disk tours plus derived offloaded entries and catalog status.
- `GET /api/ping`: Returns the application identifier and version for local instance detection.
- `GET /api/place-route?name=...`: Resolves a saved route from tour metadata or catalog data for the Update / Check New Years flow.

## 6. Implemented v4.1.0 Viewer Engine (`studio/viewer.js`)
- **Compass-Locked Camera:** Preserves real-world compass bearing (`worldCompassBearing = (oldHeadingDeg + currentYaw) % 360`) across scene switches.
- **Horizon Correction:** Pannellum's GPano XMP correction remains enabled by default. `?noxmp=1` disables it for visual comparison; the owner confirmed the corrected default gives the right horizon.
- **Resolution Toggle:** The viewer uses `view_file` when available; the HUD's HD button reloads with `?hd=1` to use full-resolution masters. Tours without viewing-copy metadata display a disabled `HD (Master)` indicator; tours with copies display `HD` in viewing-copy mode and `HD ✓ (Master)` in master mode. Legacy tours continue to load their master images.
- **Historical year labels:** The viewer adds the first panorama's `capture_year` to its title and appends the current panorama's `capture_date` to the step counter when available; legacy tours without those fields retain the original title and counter.
- **Year comparison:** The HUD stays in single-year mode by default and offers a year selector plus an A/B toggle (`C`) when sibling tours exist. Shared scan IDs align by `route_index`; otherwise the nearest panorama within 12 m is used. Gaps are reported without substitution, and switching preserves compass bearing and HFOV while honoring `sceneLoading`.
- **Keyboard controls:** `W` / `PageUp` moves forward and `S` / `PageDown` backward; `A` / `D` and `ArrowLeft` / `ArrowRight` turn the camera, while `ArrowUp` / `ArrowDown` tilt it. `Home` / `End` jumps to the first / last panorama, `Space` toggles Autopilot, and `F` toggles fullscreen. `+` / `=` / `NumpadAdd` and `-` / `NumpadSubtract` smoothly adjust HFOV between 35° and 115°; `0` eases back to 100°. `M` toggles the route mini-map, `N` ambient sound, `H` HD / 8K resolution, `L` Scenic Look-Around (Sway), and `C` year comparison. `K`, `/`, or `?` toggles the shortcut guide; `Escape` closes it.
- **Pre-Jump Zoom Motion:** Narrows `hfov` (`currentHfov - 18` over `220ms`) before `loadScene()` on forward steps.
- **Scene-Load Guard & Recovery:** Sets `sceneLoading` before initial and subsequent `loadScene()` calls, blocks further step changes during loading, and clears the guard on `load` or `error`. Pannellum's error panel reports missing panorama files, after which navigation can continue.
- **Snapshot Compatibility:** Converts PNG `toDataURL()` requests to JPEG quality 0.9 only for canvases inside Pannellum's render container, avoiding the slow PNG snapshot path used by scene fades.
- **GPS Heading Fallback:** When the next panorama is absent from `links`, calculates the forward bearing from the adjacent GPS coordinates; missing `heading` and `links` are handled safely.
- **Bounded Panorama Preloader:** Maintains a `Map` of `Image` objects for the next three and previous panorama. The cache refreshes at initialization and after each index change, skips out-of-range indices, and removes stale image sources so retained preloads stay limited to the active four-image window.
- **Cinematic Autopilot Transitions:** A single `requestAnimationFrame` loop applies live yaw/pitch and zooms by 6° per step using non-animated setters. Each following scene loads at the Autopilot's starting `hfov`, then resumes zooming after the `load` event. Pannellum's scene fade is used without manual canvas snapshot overlays; optional ±10° sine-wave Sway yields to mouse and keyboard steering.
- **Stable Camera Keyboard Rotation:** Pannellum's built-in keyboard controls are disabled so arrow/A/D input is handled only by the custom smooth-rotation loop; frame delta is capped at 0.05 seconds to prevent large timing jumps.
- **Offline Interactive Route Map:** Renders the `tour_data.json` latitude/longitude route onto an auto-scaled HTML canvas, with Start/End and live position markers plus a compass-direction cone. Clicking the canvas jumps to the nearest panorama; the bottom-left glass card collapses independently and is hidden in Zen Mode, while `M` toggles its visibility.
- **Ambient Soundscape:** The Sound HUD toggle checks `GET /api/audio`; when an audio file is present it loops at volume `0.35`, and when none is present it tells the user to add an `.mp3`, `.ogg`, or `.wav` file under the Git-ignored `studio/audio/` directory.
- **Ambient Audio Settings:** The Settings modal lists available audio, uploads `.mp3`/`.ogg`/`.wav` files (maximum 100 MB), persists the selected track independently of general settings, and removes tracks only after confirmation.
- **Responsive Settings & Audio Errors:** Modal backdrops and cards scroll within short viewports. Audio list/upload/select failures surface in both the status area and a clear alert rather than silently leaving stale dropdown state.
- **Route Map Compass:** The offline mini-map labels its north, east, south, and west edges while the camera-direction cone tracks the live compass bearing.
- **Smooth Keyboard Camera Rotation:** Direction-key taps adjust yaw/pitch targets by 7°/5°; held keys advance targets at 75° per second. A frame-rate-independent exponential damper (`1 - exp(-14 * dt)`) glides current orientation to its target, and key release preserves that target. Scene loads and pointer/mouse/touch starts synchronize targets to the current camera orientation.
- **5-Second Zen Mode:** Adds `.zen-mode` after 5000ms of user inactivity to hide all HUD overlays and cursor.

## 7. Standalone Windows Packaging
- Run `build_exe.bat` from the project root on a Windows machine with Python; it installs PyInstaller for that interpreter if needed and builds `dist/StreetViewStudio.exe` as a one-file executable with the complete `studio/` frontend bundle.
- Windows users can download `StreetViewStudio.exe` from Releases and run it without installing Python or project libraries.
- The server starts at port 8080 and scans upward for an available port only when a port is already in use. It reports the selected URL; frozen builds and `Launch_Studio.bat` open that exact URL in a background thread after binding.
- When frozen, the server serves frontend resources from PyInstaller's `_MEIPASS` extraction directory and stores `config.json` and default `tours/` beside `StreetViewStudio.exe`.
- Normal `python server.py` execution prints the selected URL without opening a browser.
- Frozen Windows builds use the native control window by default; `--window` explicitly requests it, while `--headless` or `STUDIO_HEADLESS=1` forces terminal mode. For source runs, `python server.py` is headless unless `--window` is supplied. `--headless` takes precedence over `--window`.
- `--viewer-only` (or `STUDIO_VIEWER_ONLY=1`) disables every POST operation with HTTP 403 while leaving tour/viewer GET requests available; it requires only the Python standard library and is the supported Termux viewing mode.
- Startup probes `127.0.0.1` ports 8080–8089 with `GET /api/ping`; if a StreetView Studio instance is already running, a second launch reuses it instead of starting another server.
- Frozen or no-console runs write stdout and stderr to `studio.log` next to the app (rotating a log larger than 1 MB to `studio.log.1`). Routine HTTP polling logs are suppressed.

## 8. v4.1.0 Library and Mobile Behavior
- The dashboard's `⋯` menu exposes **Trim (−)**, **Offload / Remove from Disk (Keep in Catalog)**, and **Delete Permanently (Disk + Catalog)**. Offload and permanent deletion require the exact `DELETE TOUR` phrase; catalog-only removal applies to an offloaded entry.
- `catalog.json` lives inside the configured Tours Directory. The UI can export/import it; import validates and merges records, preserving local entries. The saved-tour search is immediate and normalizes Bengali digits alongside ASCII digits.
- **Update / Check New Years** retrieves the saved route from `/api/place-route` (tour metadata or catalog), scans for new captures, and will not overwrite a year already on disk or recorded as offloaded.
- In the viewer, while fullscreen on a touch device, double-tapping the upper half advances one panorama; double-tapping the lower half goes back one panorama.
